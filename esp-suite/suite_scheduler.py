"""Durable authorization and bounded processing for local scheduled campaigns."""

from contextlib import closing, contextmanager
from functools import partial
import secrets
import sqlite3
import time

import customer
from customer import admission
from model import admin
import suite_messages
import suite_campaigns


SCHEMA = """
CREATE TABLE suite_schedules (
    tenant TEXT NOT NULL, campaign TEXT NOT NULL, credential TEXT NOT NULL REFERENCES v18_credentials(id),
    actor TEXT NOT NULL REFERENCES staff(id), actor_revision INTEGER NOT NULL, reason TEXT,
    PRIMARY KEY (tenant,campaign),
    FOREIGN KEY (tenant,campaign) REFERENCES customer_campaigns(tenant,id)
)
"""
INDEX = 'CREATE INDEX suite_campaigns_due ON customer_campaigns (scheduled_at,tenant,id) WHERE state=\'scheduled\''
BATCH = 16


def require_manager(db, tenant, account, revision):
    actor = db.execute("""SELECT 1 FROM customer_members m JOIN staff s ON s.id=m.account
                          JOIN v18_tenants t ON t.id=m.tenant AND t.active=1
                          WHERE m.tenant=? AND m.account=? AND s.active=1 AND s.surface='customer'
                            AND s.role='admin' AND s.revision=?""", (tenant, account, revision)).fetchone()
    if not actor:
        raise ValueError('The owner’s scheduling authorization changed.')


def workspace_credential(db, tenant, session):
    require_manager(db, tenant, session.account, session.revision)
    # Late delivery checks need a revocable tenant identity. A NULL hash can
    # never authenticate an external API request. The caller holds BEGIN IMMEDIATE.
    row = db.execute("""SELECT id,tenant,channel FROM v18_credentials WHERE tenant=? AND channel='api'
                        AND keyhash IS NULL AND active=1 AND revoked_at IS NULL""", (tenant,)).fetchone()
    if row:
        return row
    ident = secrets.token_hex(16)
    db.execute("""INSERT INTO v18_credentials(id,tenant,channel,keyhash,active,created_at)
                  VALUES(?,?,'api',NULL,1,?)""", (ident, tenant, int(time.time())))
    admin.audit(db, tenant, 'workspace_campaign_identity', 'created')
    return {'id': ident, 'tenant': tenant, 'channel': 'api'}


@contextmanager
def campaign_attempt(path, tenant, session, form, action, *, commercial):
    failure = None
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not commercial:
            yield db
            return
        require_manager(db, tenant, session.account, session.revision)
        campaign = form.get('id', '')
        row = db.execute('SELECT state FROM customer_campaigns WHERE tenant=? AND id=?',
                         (tenant, campaign)).fetchone()
        if not row:
            raise ValueError('Campaign unavailable.')
        if row['state'] == 'paused':
            suite_campaigns.preserve_pause(db, tenant, campaign)
        db.execute('SAVEPOINT campaign_attempt')
        try:
            yield db
        except (ValueError, admission.Rejected) as error:
            # Roll back the entire reservation, including any earlier recipients.
            db.execute('ROLLBACK TO campaign_attempt')
            failure = error
        db.execute('RELEASE campaign_attempt')
        if failure is not None or row['state'] != 'queued':
            outcome = action + ' failed' if failure is not None else ('Scheduled' if action == 'Schedule' else 'Queued')
            suite_campaigns.send_event(db, tenant, campaign, session.account, outcome, int(time.time()), failure)
    if failure is not None:
        raise failure


def arm(path, tenant, session, form, *, unsubscribe_origin=None, commercial=False):
    with campaign_attempt(path, tenant, session, form, 'Schedule', commercial=commercial) as db:
        suite_campaigns.require_approval(db, tenant, form.get('id', ''), unsubscribe_origin=unsubscribe_origin,
                                        automatic_actor=session.account if commercial else None)
        credential = (workspace_credential(db, tenant, session) if commercial
                      else customer.require_api_key(db, tenant, form.get('key', '')))
        customer.schedule_campaign(db, tenant, form)
        db.execute('''INSERT INTO suite_schedules VALUES (?,?,?,?,?,NULL)
                      ON CONFLICT(tenant,campaign) DO UPDATE SET credential=excluded.credential,
                        actor=excluded.actor,actor_revision=excluded.actor_revision,reason=NULL''',
                   (tenant, form.get('id', ''), credential['id'], session.account, session.revision))


def schedule_details(path, tenant):
    with closing(admin.connect(path)) as db:
        return {row['campaign']: row['reason'] for row in db.execute(
            'SELECT campaign,reason FROM suite_schedules WHERE tenant=?', (tenant,))}


def check_manual_hold(path, tenant, campaign):
    with closing(admin.connect(path)) as db:
        if db.execute('''SELECT 1 FROM customer_campaigns c JOIN suite_schedules s
                         ON s.tenant=c.tenant AND s.campaign=c.id
                         WHERE c.tenant=? AND c.id=? AND c.state='scheduled' ''', (tenant, campaign)).fetchone():
            raise ValueError('This campaign is armed for automatic queueing.')


def active_authority(db, schedule):
    credential = db.execute('''SELECT c.id,c.tenant,c.channel FROM v18_credentials c
                               JOIN v18_tenants t ON t.id=c.tenant
                               WHERE c.id=? AND c.tenant=? AND c.channel='api'
                                 AND c.active=1 AND c.revoked_at IS NULL AND t.active=1''',
                            (schedule['credential'], schedule['tenant'])).fetchone()
    if credential is None:
        raise ValueError('The workspace or scheduled API key is inactive.')
    require_manager(db, schedule['tenant'], schedule['actor'], schedule['actor_revision'])
    return credential


def process_due(path, now, *, unsubscribe_origin=None, commercial=False):
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        schedules = db.execute('''SELECT c.*,s.credential,s.actor,s.actor_revision FROM customer_campaigns c
                                  JOIN suite_schedules s ON s.tenant=c.tenant AND s.campaign=c.id
                                  WHERE c.state='scheduled' AND c.scheduled_at<=?
                                  ORDER BY c.scheduled_at,c.tenant,c.id LIMIT ?''', (now, BATCH)).fetchall()
        for schedule in schedules:
            db.execute('SAVEPOINT scheduled_campaign')
            try:
                suite_campaigns.require_approval(db, schedule['tenant'], schedule['id'], unsubscribe_origin=unsubscribe_origin,
                                                automatic_actor=schedule['actor'] if commercial else None)
                credential = active_authority(db, schedule)
                reserve = partial(suite_messages.queue_template, db, credential, unsubscribe_origin=unsubscribe_origin)
                customer.record_campaign(db, schedule, now, reserve=reserve)
                if commercial:
                    suite_campaigns.send_event(db, schedule['tenant'], schedule['id'], schedule['actor'], 'Queued', now)
            except (ValueError, admission.Rejected) as error:
                db.execute('ROLLBACK TO scheduled_campaign')
                db.execute("UPDATE customer_campaigns SET state='paused',recorded_at=? WHERE tenant=? AND id=?",
                           (now, schedule['tenant'], schedule['id']))
                db.execute('UPDATE suite_schedules SET reason=? WHERE tenant=? AND campaign=?',
                           (str(error), schedule['tenant'], schedule['id']))
                admin.audit(db, schedule['tenant'], 'suite_schedule_blocked', 'paused')
                if commercial:
                    suite_campaigns.send_event(db, schedule['tenant'], schedule['id'], schedule['actor'],
                                               'Scheduled send failed', now, error)
            db.execute('RELEASE scheduled_campaign')
        return len(schedules)


def serve(path, mutations, stopped, *, unsubscribe_origin=None, commercial=False):
    reporting_error = False
    while not stopped.is_set():
        with mutations:
            if stopped.is_set():
                break
            try:
                now = int(time.time())
                if not commercial:
                    suite_campaigns.process_template_reviews(path, now, unsubscribe_origin=unsubscribe_origin)
                process_due(path, now, unsubscribe_origin=unsubscribe_origin, commercial=commercial)
                reporting_error = False
            except sqlite3.Error:
                if not reporting_error:
                    print('Local scheduler could not read or update its workspace. It will retry.', flush=True)
                    reporting_error = True
        stopped.wait(2 if reporting_error else 1)
