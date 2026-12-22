"""Tenant-managed, anonymous single-question surveys."""
from contextlib import closing
from hashlib import sha256
import json
import re
import secrets

from model import admin
from views import esc, operation_button
from customer_views import form, hidden

SCHEMA = (
    """CREATE TABLE workspace_surveys (
        id TEXT PRIMARY KEY, tenant TEXT NOT NULL REFERENCES v18_tenants(id), question TEXT NOT NULL,
        choices TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('draft','open','closed')))""",
    """CREATE INDEX workspace_surveys_tenant ON workspace_surveys(tenant)""",
    """CREATE TABLE workspace_survey_answers (
        survey TEXT NOT NULL REFERENCES workspace_surveys(id), browser TEXT NOT NULL, choice INTEGER NOT NULL,
        PRIMARY KEY(survey,browser))""",
)
ID = re.compile(r'[a-f0-9]{32}')


def manage(path, tenant, fields):
    operation = fields.get('operation')
    with closing(admin.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if operation == 'create':
            question = fields.get('question','').strip()
            options = [s.strip() for s in fields.get('choices','').splitlines() if s.strip()]
            if not (1 <= len(question) <= 180 and question.isprintable() and 2 <= len(options) <= 8
                    and all(len(s)<=100 and s.isprintable() for s in options)
                    and len({s.casefold() for s in options}) == len(options)):
                raise ValueError('Enter a question and two to eight different answers, one per line.')
            if db.execute('SELECT COUNT(*) FROM workspace_surveys WHERE tenant=?',(tenant,)).fetchone()[0] >= 100:
                raise ValueError('This workspace has reached its limit of 100 surveys.')
            db.execute("INSERT INTO workspace_surveys VALUES(?,?,?,?,'draft')",
                       (secrets.token_hex(16),tenant,question,json.dumps(options)))
        elif operation in ('publish','close'):
            before,after = ('draft','open') if operation=='publish' else ('open','closed')
            active = db.execute('SELECT active FROM v18_tenants WHERE id=?',(tenant,)).fetchone()
            if operation=='publish' and (not active or not active[0]):
                raise ValueError('Workspace approval is required before publishing a survey.')
            if not db.execute('UPDATE workspace_surveys SET state=? WHERE tenant=? AND id=? AND state=?',
                              (after,tenant,fields.get('survey',''),before)).rowcount:
                raise ValueError('That survey is unavailable for this action.')
        else:
            raise ValueError('Choose a survey action.')
        admin.audit(db,tenant,'survey-'+operation,'ok')


def dashboard(path, tenant, session, origin):
    with closing(admin.connect(path)) as db:
        rows=db.execute('SELECT * FROM workspace_surveys WHERE tenant=? ORDER BY rowid DESC',(tenant,)).fetchall()
        counts={(r[0],r[1]):r[2] for r in db.execute("""SELECT a.survey,a.choice,COUNT(*) FROM workspace_survey_answers a
             JOIN workspace_surveys s ON s.id=a.survey WHERE s.tenant=? GROUP BY a.survey,a.choice""",(tenant,))}
    parts=['<h1>Surveys</h1>']
    if session.can_manage:
        fields = ('<label>Question<input name="question" maxlength="180" required></label>'
                  '<label>Answers, one per line<textarea name="choices" rows="4" maxlength="820" required></textarea></label>')
        parts.append('<section class="panel form-panel"><h2>New survey</h2>'+form('/surveys',session,fields,
                     operation_button('create','Save draft','primary'))+'</section>')
    for row in rows:
        ident=row['id']
        items=''.join(f'<li>{esc(option)} — {counts.get((ident,index),0)}</li>' for index,option in enumerate(json.loads(row['choices'])))
        parts.append(f'<section class="panel form-panel"><h2>{esc(row["question"])}</h2><p>{esc(row["state"].title())}</p><ol>{items}</ol>')
        if row['state']=='open':
            url=esc(f'{origin}/survey/{ident}')
            parts.append(f'<p>Survey link for your campaign: <a href="{url}">{url}</a></p>')
        if session.can_manage and row['state']!='closed':
            op='publish' if row['state']=='draft' else 'close'
            parts.append(form('/surveys',session,hidden('survey',ident),operation_button(op,op.title()+' survey')))
        parts.append('</section>')
    return ''.join(parts)


def respond(path, ident, browser, answer=None):
    with closing(admin.connect(path)) as db, db:
        if answer is not None:
            db.execute('BEGIN IMMEDIATE')
        row=db.execute("""SELECT question,choices FROM workspace_surveys s JOIN v18_tenants t ON t.id=s.tenant
            WHERE s.id=? AND s.state='open' AND t.active=1""",(ident,)).fetchone()
        if not row:
            return None
        options=json.loads(row['choices'])
        if answer is not None:
            if not browser or answer not in {str(i) for i in range(len(options))}:
                raise ValueError('Open the survey and choose an answer.')
            digest=sha256((ident+browser).encode()).hexdigest()
            db.execute('INSERT OR IGNORE INTO workspace_survey_answers VALUES(?,?,?)',(ident,digest,int(answer)))
            return '<h1>Thank you</h1><p>Your response has been recorded.</p>'
        fields=''.join(f'<label class="check-field"><input type="radio" name="choice" value="{i}" required>{esc(s)}</label>' for i,s in enumerate(options))
        return f'<form class="panel form-panel" method="post"><h1>{esc(row["question"])}</h1><fieldset><legend>Choose one answer</legend>{fields}</fieldset><button class="primary">Submit answer</button></form>'
