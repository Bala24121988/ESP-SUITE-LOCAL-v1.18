"""Tenant-managed anonymous surveys.

Surveys created before ENG-059 have one question (`form` is NULL) and keep their original behaviour.
Newer surveys store a title, an introduction and up to 25 typed questions as JSON in `form`.
"""
from contextlib import closing
import csv
from datetime import datetime, timezone
from hashlib import sha256
from io import StringIO
import json
import re
import secrets
import time

from model import admin
import suite_export
import suite_share
import views
from views import esc, operation_button
from customer_views import empty_state, form, hidden

SCHEMA = (
    """CREATE TABLE workspace_surveys (
        id TEXT PRIMARY KEY, tenant TEXT NOT NULL REFERENCES v18_tenants(id), question TEXT NOT NULL,
        choices TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('draft','open','closed')))""",
    """CREATE INDEX workspace_surveys_tenant ON workspace_surveys(tenant)""",
    """CREATE TABLE workspace_survey_answers (
        survey TEXT NOT NULL REFERENCES workspace_surveys(id), browser TEXT NOT NULL, choice INTEGER NOT NULL,
        PRIMARY KEY(survey,browser))""",
)
FORM_COLUMN = 'ALTER TABLE workspace_surveys ADD COLUMN form TEXT'
RESPONSES = """CREATE TABLE IF NOT EXISTS workspace_survey_responses (
        survey TEXT NOT NULL REFERENCES workspace_surveys(id), browser TEXT NOT NULL, answers TEXT NOT NULL,
        submitted_at INTEGER NOT NULL, PRIMARY KEY(survey,browser))"""
ID = re.compile(r'[a-f0-9]{32}')
TYPES = {'choice': 'Radio buttons', 'checkbox': 'Checkboxes', 'range': 'Range', 'dropdown': 'Dropdown',
         'open': 'Open text', 'email': 'Email', 'content': 'Text content'}
DESCRIPTIONS = {'choice': 'Select a single answer from a list of options',
                'checkbox': 'Select multiple answers from a list of options',
                'range': 'Select a score from a range', 'dropdown': 'Select one answer from a dropdown menu',
                'open': 'Collect written feedback', 'email': 'Collect an email address',
                'content': 'Add a text block between questions'}
OPTION_TYPES = frozenset(('choice', 'checkbox', 'dropdown'))
OTHER_TYPES = frozenset(('choice', 'checkbox'))
RANGES = {'1-5': (1, 5), '0-10': (0, 10), '1-10': (1, 10)}
TEXT_LIMIT, OTHER_LIMIT, EMAIL_LIMIT = 2000, 200, 254
MAX_QUESTIONS, MAX_OPTIONS = 30, 12
BUILDER_LIMIT = 65536
RESPONSE_LIMIT, RESPONSE_FIELDS = 65536, 400


def upgrade(db):
    """Schema 24: typed multi-question surveys and their responses."""
    if 'form' not in {row[1] for row in db.execute('PRAGMA table_info(workspace_surveys)')}:
        db.execute(FORM_COLUMN)
    db.execute(RESPONSES)


def line(value, label, limit, *, required=True):
    value = (value or '').strip()
    if (required and not value) or len(value) > limit or not value.isprintable():
        raise ValueError(f'{label} must be one line of at most {limit} characters.')
    return value


def block_text(value, label, limit):
    value = (value or '').strip()
    if not value or len(value) > limit or any(not (char.isprintable() or char in '\r\n') for char in value):
        raise ValueError(f'{label} needs text of at most {limit} characters.')
    return value


def parse_form(fields):
    """Validate the builder submission and return (title, intro, questions)."""
    title = line(fields.get('title'), 'The survey title', 120)
    intro = (fields.get('description') or '').strip()
    if len(intro) > 1000 or any(not (char.isprintable() or char in '\r\n') for char in intro):
        raise ValueError('Keep the introduction under 1,000 characters.')
    try:
        raw = json.loads(fields.get('questions') or '[]')
    except ValueError as error:
        raise ValueError('The questions could not be read. Reload the page and try again.') from error
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_QUESTIONS:
        raise ValueError(f'Add between 1 and {MAX_QUESTIONS} sections.')
    questions = []
    for number, item in enumerate(raw, 1):
        if not isinstance(item, dict) or item.get('type') not in TYPES:
            raise ValueError(f'Section {number} has an unknown type.')
        kind = item['type']
        if kind == 'content':
            questions.append({'type': kind, 'text': block_text(item.get('text'), f'Text content in section {number}', 1000)})
            continue
        question = {'text': line(item.get('text'), f'The question title in section {number}', 200), 'type': kind,
                    'required': item.get('required') is True}
        if kind in OPTION_TYPES:
            options = item.get('options')
            if not isinstance(options, list):
                raise ValueError(f'Section {number} needs answer options.')
            options = [line(option, f'An option in section {number}', 100)
                       for option in options if isinstance(option, str) and option.strip()]
            if not 2 <= len(options) <= MAX_OPTIONS or len({o.casefold() for o in options}) != len(options):
                raise ValueError(f'Section {number} needs 2 to {MAX_OPTIONS} different options.')
            question['options'] = options
            if kind in OTHER_TYPES:
                question['other'] = item.get('other') is True
        elif kind == 'range':
            if item.get('values') not in RANGES:
                raise ValueError(f'Choose the range values for section {number}.')
            question['values'] = item['values']
            question['low'] = line(item.get('low'), f'The low label in section {number}', 40, required=False)
            question['high'] = line(item.get('high'), f'The high label in section {number}', 40, required=False)
        questions.append(question)
    if not any(q['type'] != 'content' for q in questions):
        raise ValueError('Add at least one question.')
    return title, intro, questions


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
            limit(db, tenant)
            db.execute("INSERT INTO workspace_surveys(id,tenant,question,choices,state) VALUES(?,?,?,?,'draft')",
                       (secrets.token_hex(16),tenant,question,json.dumps(options)))
        elif operation in ('save-form', 'update-form'):
            title, intro, questions = parse_form(fields)
            document = json.dumps({'intro': intro, 'questions': questions}, separators=(',', ':'))
            if operation == 'save-form':
                limit(db, tenant)
                db.execute("INSERT INTO workspace_surveys(id,tenant,question,choices,state,form) VALUES(?,?,?,'[]','draft',?)",
                           (secrets.token_hex(16), tenant, title, document))
            elif not db.execute("""UPDATE workspace_surveys SET question=?,form=? WHERE tenant=? AND id=?
                                   AND state='draft' AND form IS NOT NULL""",
                                (title, document, tenant, fields.get('survey', ''))).rowcount:
                raise ValueError('Only draft surveys can be edited.')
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


def limit(db, tenant):
    if db.execute('SELECT COUNT(*) FROM workspace_surveys WHERE tenant=?',(tenant,)).fetchone()[0] >= 100:
        raise ValueError('This workspace has reached its limit of 100 surveys.')


def document(row):
    return json.loads(row['form']) if row['form'] else None


def draft(path, tenant, ident):
    """Builder values for an editable draft, or None."""
    with closing(admin.connect(path)) as db:
        row = db.execute("""SELECT * FROM workspace_surveys WHERE tenant=? AND id=? AND state='draft'
                            AND form IS NOT NULL""", (tenant, ident)).fetchone()
    if row is None:
        return None
    data = document(row)
    return {'survey': row['id'], 'title': row['question'], 'description': data['intro'],
            'questions': json.dumps(data['questions'])}


# ------------------------------------------------------------------ Owner pages
STATE_TONES = {'draft': 'neutral', 'open': 'good', 'closed': 'warning'}
STATE_LABELS = {'draft': 'Draft', 'open': 'Collecting responses', 'closed': 'Closed'}


def dashboard(path, tenant, session, origin):
    with closing(admin.connect(path)) as db:
        rows=db.execute('SELECT * FROM workspace_surveys WHERE tenant=? ORDER BY rowid DESC',(tenant,)).fetchall()
        counts={(r[0],r[1]):r[2] for r in db.execute("""SELECT a.survey,a.choice,COUNT(*) FROM workspace_survey_answers a
             JOIN workspace_surveys s ON s.id=a.survey WHERE s.tenant=? GROUP BY a.survey,a.choice""",(tenant,))}
        responses = {}
        for record in db.execute("""SELECT r.survey,r.answers,r.submitted_at FROM workspace_survey_responses r
                                    JOIN workspace_surveys s ON s.id=r.survey WHERE s.tenant=?
                                    ORDER BY r.submitted_at DESC""", (tenant,)):
            responses.setdefault(record['survey'], []).append(record)
    actions = ''
    if session.can_manage:
        actions = f'<div class="page-actions"><a class="button primary" href="/surveys/new">{views.icon("plus")}Create survey</a></div>'
    parts = [f'<div class="page-title"><div><h1>Surveys</h1><p class="muted">Ask your audience questions and see the answers in one place.</p></div>{actions}</div>']
    if not rows:
        button = (f'<a class="button primary" href="/surveys/new">{views.icon("plus")}Create survey</a>'
                  if session.can_manage else '')
        parts.append(empty_state('form', 'Create your first survey',
                                 'Build a survey with multiple choice, checkbox, rating and written questions. '
                                 'Share its link in a campaign and watch the results come in.', button))
    cards = []
    shares = suite_share.links(path, tenant, 'survey') if session.can_manage else {}
    for row in rows:
        data = document(row)
        cards.append(survey_card(row, data, session, origin, counts, responses.get(row['id'], []), shares.get(row['id'], {})))
    if cards:
        parts.append('<div class="survey-list">' + ''.join(cards) + '</div>')
    return ''.join(parts)


def survey_card(row, data, session, origin, counts, responses, share_info=None):
    ident = row['id']
    state = row['state']
    badge = views.badge(STATE_LABELS[state], STATE_TONES[state])
    if data is None:
        options = json.loads(row['choices'])
        total = sum(counts.get((ident, index), 0) for index in range(len(options)))
        summary = f'1 question · {total} {"response" if total == 1 else "responses"}'
        results = bars([(option, counts.get((ident, index), 0)) for index, option in enumerate(options)], total)
    else:
        total = len(responses)
        size = sum(1 for question in data['questions'] if question['type'] != 'content')
        summary = f'{size} {"question" if size == 1 else "questions"} · {total} {"response" if total == 1 else "responses"}'
        results = summarize(data['questions'], responses)
    buttons = []
    if state == 'open':
        url = esc(f'{origin}/survey/{ident}')
        share = (f'<div class="survey-share"><span class="muted">Survey link for your campaign:</span> '
                 f'<a href="{url}">{url}</a></div>')
    else:
        share = ''
    dialogs = ''
    if session.can_manage:
        share_info = share_info or {}
        if state == 'draft' and data is not None:
            buttons.append(f'<a class="button quiet" href="/surveys/new?survey={ident}">Edit</a>')
        if data is not None:
            buttons.append(f'<a class="button quiet" href="/surveys/preview?survey={ident}">Preview</a>')
        buttons.append(f'<a class="button quiet" href="#share-{ident}">{views.icon("send")}Share</a>')
        dialogs += suite_share.share_dialog(session, kind='survey', target=ident, title=row['question'], origin=origin,
                                            public=f'/survey/{ident}', short=share_info.get('short'), live=state == 'open')
        buttons.append(suite_share.export_menu(session, kind='survey', target=ident, title=row['question'], origin=origin,
                                               feed_token=share_info.get('feed'), count=total))
        if state != 'closed':
            op = 'publish' if state == 'draft' else 'close'
            buttons.append(form('/surveys', session, hidden('survey', ident),
                                operation_button(op, op.title() + ' survey', 'primary' if op == 'publish' else 'quiet')))
    heading = esc(row['question'])
    return (f'<article class="panel survey-card"><header class="survey-card-head"><div>'
            f'<h2>{heading}</h2><p class="muted">{summary}</p></div>{badge}</header>{share}'
            f'<div class="survey-card-actions">{"".join(buttons)}</div>'
            f'<details class="survey-results"{" open" if total else ""}><summary>Results</summary>{results}</details>'
            f'</article>{dialogs}')


def bars(items, total):
    rows = []
    for label, count in items:
        share = round(100 * count / total) if total else 0
        rows.append(f'<li><span class="bar-label">{esc(label)}</span><span class="bar-track"><span class="bar-fill bar-{share // 5 * 5}">'
                    f'</span></span><span class="bar-value">{count} · {share}%</span></li>')
    return f'<ul class="result-bars">{"".join(rows)}</ul>'


def summarize(questions, responses):
    if not responses:
        return '<p class="muted">No responses yet. Publish the survey and share its link.</p>'
    answers = [json.loads(record['answers']) for record in responses]
    blocks = []
    number = 0
    for index, question in enumerate(questions):
        kind = question['type']
        if kind == 'content':
            continue
        number += 1
        values = [entry[index] if index < len(entry) else None for entry in answers]
        given = [value for value in values if value not in (None, [])]
        head = (f'<h3><span class="q-number">{number}</span>{esc(question["text"])}</h3>'
                f'<p class="muted">{TYPES[kind]} · {len(given)} of {len(values)} answered</p>')
        if kind in OPTION_TYPES:
            tally = [0] * len(question['options'])
            others = []
            for value in given:
                for choice in (value if isinstance(value, list) else [value]):
                    if isinstance(choice, int) and 0 <= choice < len(tally):
                        tally[choice] += 1
                    elif isinstance(choice, str):
                        others.append(choice)
            items = list(zip(question['options'], tally))
            if question.get('other'):
                items.append(('Other', len(others)))
            body = bars(items, len(given))
            if others:
                body += '<p class="muted">Other answers</p>' + text_list(others)
        elif kind == 'range':
            low, high = RANGES[question['values']]
            numbers = [value for value in given if isinstance(value, int)]
            average = f'{sum(numbers) / len(numbers):.1f}' if numbers else '–'
            body = (f'<p class="rating-average"><strong>{average}</strong> <span class="muted">average on a {low} to {high} scale</span></p>'
                    + bars([(str(score), numbers.count(score)) for score in range(high, low - 1, -1)], len(numbers)))
        else:
            body = text_list([value for value in given if isinstance(value, str)])
        blocks.append(f'<section class="result-block">{head}{body}</section>')
    return ''.join(blocks)


def text_list(values):
    if not values:
        return '<p class="muted">No written answers yet.</p>'
    body = '<ul class="text-answers">' + ''.join(f'<li>{esc(value)}</li>' for value in values[:20]) + '</ul>'
    if len(values) > 20:
        body += f'<p class="muted">Showing the latest 20 of {len(values)}. Export CSV for all answers.</p>'
    return body


def builder(session, values=None, message=''):
    """Survey builder page. survey-builder.js turns the JSON field into editable section cards."""
    values = values or {}
    editing = bool(values.get('survey'))
    questions = values.get('questions') or json.dumps([
        {'text': '', 'type': 'choice', 'required': False, 'options': ['', ''], 'other': False}])
    operation = 'update-form' if editing else 'save-form'
    survey = hidden('survey', values['survey']) if editing else ''
    title = 'Edit survey' if editing else 'Create survey'
    catalogue = json.dumps({'types': TYPES, 'descriptions': DESCRIPTIONS, 'ranges': list(RANGES)})
    return f'''<div class="page-title"><div><a class="breadcrumb-link" href="/surveys">← Surveys</a><h1>{title}</h1>
<p class="muted">Add sections with the ⊕ buttons. Save a draft, then publish it from the Surveys page.</p></div></div>
{views.notice(message)}
<form class="survey-builder" id="survey-builder" method="post" action="/surveys">{form_token(session)}{survey}
<input type="hidden" name="operation" value="{operation}">
<input type="hidden" name="questions" id="survey-questions" value="{esc(questions)}">
<input type="hidden" id="survey-catalogue" value="{esc(catalogue)}">
<section class="panel survey-intro-card"><p class="builder-kicker">Introduction</p>
<label>Survey title<input name="title" maxlength="120" required value="{esc(values.get('title', ''))}" placeholder="What would you like to learn?"></label>
<label>Welcome text <span class="muted">(optional)</span><textarea name="description" rows="3" maxlength="1000"
placeholder="Explain how feedback will be used, any instructions, and any perks for completing the survey.">{esc(values.get('description', ''))}</textarea></label>
</section>
<div id="question-list" class="question-list"></div>
<noscript><p class="notice warning">Turn on JavaScript to add and edit survey sections.</p></noscript>
<footer class="builder-bar"><span class="muted" id="question-count" role="status"></span><a class="button quiet" href="/surveys">Cancel</a>
<button class="primary" type="submit">{'Save changes' if editing else 'Save draft'}</button></footer>
</form>'''


def form_token(session):
    return f'<input type="hidden" name="csrf" value="{esc(session.csrf)}">'


def stamp(value):
    return datetime.fromtimestamp(value, timezone.utc).strftime('%Y-%m-%d %H:%M UTC')


def table(path, tenant, ident):
    """(title, headers, rows, pdf report) for one survey, or None."""
    with closing(admin.connect(path)) as db:
        row = db.execute('SELECT * FROM workspace_surveys WHERE tenant=? AND id=?', (tenant, ident)).fetchone()
        if row is None:
            return None
        if row['form'] is None:
            options = json.loads(row['choices'])
            counts = dict(db.execute('SELECT choice,COUNT(*) FROM workspace_survey_answers WHERE survey=? GROUP BY choice',
                                     (ident,)).fetchall())
            total = sum(counts.values())
            rows = [[option, counts.get(index, 0)] for index, option in enumerate(options)]
            report = [('title', row['question']), ('muted', f'{total} responses · exported {stamp(time.time())}'), ('rule',)]
            report += [('bar', option, count, round(100 * count / total) if total else 0) for option, count in rows]
            return row['question'], ['answer', 'responses'], rows, report
        records = db.execute('SELECT answers,submitted_at FROM workspace_survey_responses WHERE survey=? ORDER BY submitted_at',
                             (ident,)).fetchall()
    data = document(row)
    questions = data['questions']
    asked = [(index, q) for index, q in enumerate(questions) if q['type'] != 'content']
    headers = ['submitted_utc'] + [q['text'] for _, q in asked]
    rows, parsed = [], []
    for record in records:
        answers = json.loads(record['answers'])
        parsed.append(answers)
        cells = [datetime.fromtimestamp(record['submitted_at'], timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')]
        for index, question in asked:
            value = answers[index] if index < len(answers) else None
            if value is None:
                cells.append('')
            elif question['type'] in OPTION_TYPES:
                picked = value if isinstance(value, list) else [value]
                cells.append('; '.join(question['options'][c] if isinstance(c, int) and 0 <= c < len(question['options'])
                                       else f'Other: {c}' for c in picked))
            else:
                cells.append(value)
        rows.append(cells)
    report = [('title', row['question'])]
    if data['intro']:
        report.append(('text', data['intro']))
    report += [('muted', f'{len(rows)} responses · {len(asked)} questions · exported {stamp(time.time())}'), ('rule',)]
    for number, (index, question) in enumerate(asked, 1):
        values = [entry[index] if index < len(entry) else None for entry in parsed]
        given = [value for value in values if value not in (None, [])]
        report.append(('heading', f'{number}. {question["text"]}'))
        report.append(('muted', f'{TYPES[question["type"]]} · {len(given)} of {len(values)} answered'))
        if question['type'] in OPTION_TYPES:
            tally, others = [0] * len(question['options']), 0
            for value in given:
                for choice in (value if isinstance(value, list) else [value]):
                    if isinstance(choice, int) and 0 <= choice < len(tally):
                        tally[choice] += 1
                    else:
                        others += 1
            labels = list(question['options']) + (['Other'] if question.get('other') else [])
            counts = tally + ([others] if question.get('other') else [])
            report += [('bar', label, count, round(100 * count / len(given)) if given else 0) for label, count in zip(labels, counts)]
        elif question['type'] == 'range':
            low, high = RANGES[question['values']]
            numbers = [value for value in given if isinstance(value, int)]
            if numbers:
                report.append(('text', f'Average {sum(numbers) / len(numbers):.1f} on a {low} to {high} scale'))
            report += [('bar', str(score), numbers.count(score), round(100 * numbers.count(score) / len(numbers)) if numbers else 0)
                       for score in range(high, low - 1, -1)]
        else:
            report += [('text', f'• {value}') for value in given[:100] if isinstance(value, str)]
    return row['question'], headers, rows, report


def export(path, tenant, ident, fmt='csv'):
    found = table(path, tenant, ident)
    if found is None:
        return None
    title, headers, rows, report = found
    body, media, extension = suite_export.build(fmt, title=title, table='survey_responses', headers=headers,
                                                rows=rows, report=report)
    return body, media, suite_export.filename(title, extension)


# ------------------------------------------------------------------ Public survey
EMAIL = re.compile(r'[^@\s]{1,64}@[^@\s]+\.[^@\s]+')


def collect(questions, fields):
    answers, missing, number = [], [], 0
    for index, question in enumerate(questions):
        kind, name = question['type'], f'q{index}'
        if kind == 'content':
            answers.append(None)
            continue
        number += 1
        other = (fields.get(f'{name}_other', '') or '').strip()
        if len(other) > OTHER_LIMIT or not other.isprintable():
            raise ValueError(f'Keep the "Other" answer for question {number} under {OTHER_LIMIT} characters.')
        if kind == 'checkbox':
            value = [choice for choice in range(len(question['options'])) if fields.get(f'{name}_{choice}') == 'on']
            if question.get('other') and fields.get(f'{name}_o') == 'on' and other:
                value.append(other)
        elif kind in ('choice', 'dropdown', 'range'):
            raw = fields.get(name, '')
            low, high = RANGES[question['values']] if kind == 'range' else (0, len(question['options']) - 1)
            if raw == '':
                value = None
            elif raw == 'other' and question.get('other'):
                value = other or None
            elif raw.isdigit() and low <= int(raw) <= high:
                value = int(raw)
            else:
                raise ValueError('Choose one of the listed answers.')
        elif kind == 'email':
            value = fields.get(name, '').strip()
            if value and (len(value) > EMAIL_LIMIT or not EMAIL.fullmatch(value)):
                raise ValueError(f'Enter a valid email address for question {number}.')
            value = value or None
        else:
            value = fields.get(name, '').strip()
            if len(value) > TEXT_LIMIT or any(not (char.isprintable() or char in '\r\n') for char in value):
                raise ValueError(f'Keep answer {number} under {TEXT_LIMIT} characters.')
            value = value or None
        if question['required'] and value in (None, []):
            missing.append(number)
        answers.append(value)
    if missing:
        listed = ', '.join(str(n) for n in missing)
        raise ValueError(f'Please answer the required {"question" if len(missing) == 1 else "questions"}: {listed}.')
    return answers


def render(title, data, *, values=None, error='', action=True, respondent=''):
    values = values or {}
    cards = []
    number = 0
    for index, question in enumerate(data['questions']):
        name, kind = f'q{index}', question['type']
        if kind == 'content':
            cards.append(f'<div class="survey-content">{paragraphs(question["text"])}</div>')
            continue
        number += 1
        required = ' required' if question['required'] else ''
        mark = '<abbr class="required-mark" title="required">*</abbr>' if question['required'] else ''
        legend = f'<span class="q-number">{number}</span><span>{esc(question["text"])}{mark}</span>'
        other_text = (f'<input class="other-text" name="{name}_other" maxlength="{OTHER_LIMIT}" aria-label="Other answer" '
                      f'placeholder="Please specify" value="{esc(values.get(name + "_other", ""))}">')
        if kind in ('choice', 'checkbox'):
            control = 'radio' if kind == 'choice' else 'checkbox'
            items = []
            for choice, option in enumerate(question['options']):
                field = name if kind == 'choice' else f'{name}_{choice}'
                value = str(choice) if kind == 'choice' else 'on'
                checked = ' checked' if values.get(field) == value else ''
                items.append(f'<label class="answer-option"><input type="{control}" name="{field}" value="{value}"'
                             f'{required if kind == "choice" else ""}{checked}><span>{esc(option)}</span></label>')
            if question.get('other'):
                field, value = (name, 'other') if kind == 'choice' else (f'{name}_o', 'on')
                checked = ' checked' if values.get(field) == value else ''
                items.append(f'<label class="answer-option answer-other"><input type="{control}" name="{field}" value="{value}"'
                             f'{required if kind == "choice" else ""}{checked}><span>Other</span>{other_text}</label>')
            hint = '<p class="q-hint">Choose all that apply.</p>' if kind == 'checkbox' else ''
            cards.append(f'<fieldset class="question-card"><legend>{legend}</legend>{hint}'
                         f'<div class="answer-options">{"".join(items)}</div></fieldset>')
            continue
        if kind == 'range':
            low, high = RANGES[question['values']]
            items = ''.join(f'<label class="rating-option"><input type="radio" name="{name}" value="{score}"{required}'
                            f'{" checked" if values.get(name) == str(score) else ""}><span>{score}</span></label>'
                            for score in range(low, high + 1))
            ends = ''
            if question.get('low') or question.get('high'):
                ends = f'<div class="rating-ends"><span>{esc(question.get("low", ""))}</span><span>{esc(question.get("high", ""))}</span></div>'
            cards.append(f'<fieldset class="question-card"><legend>{legend}</legend>'
                         f'<div class="rating-scale scale-{high - low + 1}">{items}</div>{ends}</fieldset>')
            continue
        if kind == 'dropdown':
            options = ''.join(f'<option value="{choice}"{" selected" if values.get(name) == str(choice) else ""}>{esc(option)}</option>'
                              for choice, option in enumerate(question['options']))
            body = f'<select name="{name}" id="{name}"{required}><option value="">Choose an answer</option>{options}</select>'
        elif kind == 'email':
            body = (f'<input type="email" name="{name}" id="{name}" maxlength="{EMAIL_LIMIT}"{required} autocomplete="email" '
                    f'value="{esc(values.get(name, ""))}" placeholder="youremail@example.com">')
        else:
            body = (f'<textarea name="{name}" id="{name}" rows="4" maxlength="{TEXT_LIMIT}"{required} '
                    f'placeholder="Answer goes here…">{esc(values.get(name, ""))}</textarea>')
        cards.append(f'<div class="question-card"><label class="q-label" for="{name}">{legend}</label>{body}</div>')
    intro = f'<div class="survey-intro">{paragraphs(data["intro"])}</div>' if data['intro'] else ''
    required_note = ('<p class="survey-required"><abbr class="required-mark" title="required">*</abbr> Required</p>'
                     if any(q.get('required') for q in data['questions']) else '')
    button = ('<button class="primary" type="submit">Submit</button>' if action else
              '<button class="primary" type="button" disabled>Submit (preview)</button>')
    alert = views.notice(error) if error else ''
    method = 'method="post"' if action else ''
    token = f'<input type="hidden" name="respondent" value="{esc(respondent)}">' if respondent else ''
    return (f'<form class="survey-form" {method}>{token}<header class="survey-header"><h1>{esc(title)}</h1>{intro}{required_note}</header>'
            f'{alert}{"".join(cards)}<div class="survey-submit">{button}</div></form>')


def paragraphs(text):
    return ''.join(f'<p>{esc(part)}</p>' for part in re.split(r'\n\s*\n', text.strip()) if part.strip()).replace('\n', '<br>')


def preview(path, tenant, ident):
    with closing(admin.connect(path)) as db:
        row = db.execute('SELECT * FROM workspace_surveys WHERE tenant=? AND id=? AND form IS NOT NULL',
                         (tenant, ident)).fetchone()
    if row is None:
        return None
    return ('<div class="preview-banner notice info">Preview. Answers are not recorded. '
            '<a href="/surveys">Back to surveys</a></div>' + render(row['question'], document(row), action=False))


def respond(path, ident, browser, fields=None, *, respondent=''):
    with closing(admin.connect(path)) as db, db:
        if fields is not None:
            db.execute('BEGIN IMMEDIATE')
        row=db.execute("""SELECT question,choices,form FROM workspace_surveys s JOIN v18_tenants t ON t.id=s.tenant
            WHERE s.id=? AND s.state='open' AND t.active=1""",(ident,)).fetchone()
        if not row:
            return None
        thanks = ('<section class="survey-form survey-thanks"><span class="empty-icon">' + views.icon('check') +
                  '</span><h1>Thank you</h1><p>Your response has been recorded.</p></section>')
        data = document(row)
        if data is not None:
            if fields is None:
                return render(row['question'], data, respondent=respondent)
            if not browser:
                raise ValueError('Open the survey link again, then submit your answers.')
            try:
                answers = collect(data['questions'], fields)
            except ValueError as error:
                return render(row['question'], data, values=fields, error=str(error), respondent=browser)
            digest = sha256((ident + browser).encode()).hexdigest()
            db.execute('INSERT OR IGNORE INTO workspace_survey_responses VALUES(?,?,?,?)',
                       (ident, digest, json.dumps(answers, separators=(',', ':')), int(time.time())))
            return thanks
        options=json.loads(row['choices'])
        if fields is not None:
            answer = fields.get('choice', '')
            if not browser or answer not in {str(i) for i in range(len(options))}:
                raise ValueError('Open the survey and choose an answer.')
            digest=sha256((ident+browser).encode()).hexdigest()
            db.execute('INSERT OR IGNORE INTO workspace_survey_answers VALUES(?,?,?)',(ident,digest,int(answer)))
            return thanks
        items=''.join(f'<label class="answer-option"><input type="radio" name="choice" value="{i}" required><span>{esc(s)}</span></label>'
                      for i,s in enumerate(options))
        token = f'<input type="hidden" name="respondent" value="{esc(respondent)}">' if respondent else ''
        return (f'<form class="survey-form" method="post">{token}<header class="survey-header"><h1>{esc(row["question"])}</h1></header>'
                f'<fieldset class="question-card"><legend>Choose one answer</legend><div class="answer-options">{items}</div></fieldset>'
                '<div class="survey-submit"><button class="primary">Submit answer</button></div></form>')
