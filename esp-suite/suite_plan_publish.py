"""Merchant-scoped, server-side publication of ESP's recurring prices."""

from contextlib import closing
from uuid import uuid4

import identity
from model import admin
from suite_razorpay import PLAN_ID, ProviderError

SCHEMA = """CREATE TABLE client_plan_publications (
    merchant TEXT NOT NULL, mode TEXT NOT NULL, plan TEXT NOT NULL REFERENCES client_plans(id),
    cadence TEXT NOT NULL CHECK(cadence IN ('monthly','annual')), amount INTEGER NOT NULL CHECK(amount>0),
    reference TEXT NOT NULL UNIQUE, provider_id TEXT, creating INTEGER NOT NULL DEFAULT 0 CHECK(creating IN (0,1)),
    PRIMARY KEY(merchant,mode,plan,cadence,amount))"""


def mapping(path, provider):
    result = dict(provider.mapping) if provider else {}
    if provider and provider.account_id:
        with closing(admin.connect(path)) as db:
            rows = db.execute("""SELECT b.plan,b.cadence,b.amount,b.provider_id,p.monthly,p.annual
                FROM client_plan_publications b JOIN client_plans p ON p.id=b.plan
                WHERE b.merchant=? AND b.mode=?""",(provider.account_id,provider.mode)).fetchall()
        # A managed interval supersedes its legacy environment setting, including after a price edit.
        for row in rows:
            result.pop(f'{row["plan"]}.{row["cadence"]}', None)
        for row in rows:
            if row['amount'] == row[row['cadence']] and row['provider_id']:
                result[f'{row["plan"]}.{row["cadence"]}'] = row['provider_id']
    return result


def find_existing(provider, reference, name, cadence, amount):
    period = 'monthly' if cadence == 'monthly' else 'yearly'
    matches = []
    for page in range(200):
        items = provider.request('GET', f'/plans?count=25&skip={page*25}').get('items')
        if not isinstance(items,list) or len(items)>25:
            raise ValueError('The gateway plan list could not be verified.')
        for plan in items:
            item = plan.get('item') or {}
            if (plan.get('period') != period or plan.get('interval') != 1 or
                    item.get('currency') != 'INR' or item.get('amount') != amount):
                continue
            notes = plan.get('notes')
            tag = notes.get('esp_publication') if isinstance(notes,dict) else None
            ident = plan.get('id','')
            if not PLAN_ID.fullmatch(ident):
                raise ValueError('The gateway returned an invalid plan reference.')
            if tag == reference:
                return ident
            if not tag and str(item.get('name','')).strip().casefold() in (
                    name.casefold(),f'{name} {cadence}'.casefold(),f'ESP {name} {cadence}'.casefold()):
                matches.append(ident)
        if len(items)<25:
            if len(matches)>1:
                raise ValueError('Multiple gateway plans match this price. Reconcile the existing plans before publishing.')
            return matches[0] if matches else None
    raise ValueError('The gateway plan inventory exceeded the lookup limit.')


def publish(path, actor, ident, cadence, expected_amount, provider):
    if not provider or not provider.account_id:
        raise ValueError('Configure the payment gateway merchant credentials to publish this price.')
    if cadence not in ('monthly','annual') or ident=='free':
        raise ValueError('Choose a paid monthly or annual price.')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        plan=db.execute('SELECT * FROM client_plans WHERE id=? AND listed=1',(ident,)).fetchone()
        if not plan or plan[cadence] <= 0 or str(plan[cadence]) != expected_amount:
            raise ValueError('The catalog price changed. Reload and review the price before publishing.')
        amount, name = plan[cadence], plan['name']
        key=(provider.account_id, provider.mode, ident, cadence, amount)
        row=db.execute("""SELECT reference,provider_id FROM client_plan_publications
            WHERE merchant=? AND mode=? AND plan=? AND cadence=? AND amount=?""",key).fetchone()
        if row and row['provider_id']:
            return row['provider_id']
        reference=row['reference'] if row else uuid4().hex
        if not row:
            db.execute('INSERT INTO client_plan_publications VALUES(?,?,?,?,?,?,NULL,0)', (*key,reference))
    # Verify the inventory first. Reserve the only allowed POST before making the network call.
    remote = find_existing(provider, reference, name, cadence, amount)
    if not remote:
        with closing(admin.connect(path)) as db, db:
            changed = db.execute("""UPDATE client_plan_publications SET creating=1
                WHERE reference=? AND creating=0 AND provider_id IS NULL""",(reference,)).rowcount
        if not changed:
            raise ValueError('Publication is pending. Retry to reconcile the existing gateway request.')
        try:
            result=provider.request('POST','/plans',{'period':'monthly' if cadence=='monthly' else 'yearly',
                'interval':1,'item':{'name':f'{name} {cadence.title()}','currency':'INR','amount':amount},
                'notes':{'esp_publication':reference,'esp_catalog_entry':f'{ident}.{cadence}'}})
        except ProviderError as error:
            if error.rejected:
                with closing(admin.connect(path)) as db, db:
                    db.execute('UPDATE client_plan_publications SET creating=0 WHERE reference=? AND provider_id IS NULL',(reference,))
            raise
        remote=result.get('id')
    if not isinstance(remote,str) or not PLAN_ID.fullmatch(remote):
        raise ValueError('The gateway returned an unconfirmed plan reference. Reconcile before retrying.')
    provider.checked_plan(ident,cadence,amount,ident=remote)
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('UPDATE client_plan_publications SET provider_id=?,creating=0 WHERE reference=?',(remote,reference))
        identity.audit(db,actor,ident,'plan-price-published-'+cadence)
    return remote
