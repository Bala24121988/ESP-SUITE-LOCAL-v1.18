"""UTC delivery summaries for platform and tenant dashboards."""

from contextlib import closing
import csv
from datetime import datetime, timedelta, timezone
from io import StringIO

from model import admin


STATES = ('held', 'accepted', 'delivered', 'failed', 'unknown', 'cancelled', 'processing', 'ready')
LABELS = ('Held', 'Accepted', 'Delivered', 'Failed', 'Unknown', 'Cancelled', 'Processing', 'Ready')


def summarize(path, tenant, days, now=None):
    today = (now or datetime.now(timezone.utc)).date()
    first = today - timedelta(days=days - 1)
    start = int(datetime.combine(first, datetime.min.time(), tzinfo=timezone.utc).timestamp())
    end = int(datetime.combine(today + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc).timestamp())
    counts = {(first + timedelta(days=offset)).isoformat(): dict.fromkeys(STATES, 0) for offset in range(days)}
    with closing(admin.connect(path)) as db:
        if tenant and not db.execute('SELECT 1 FROM v18_tenants WHERE id=?', (tenant,)).fetchone():
            raise ValueError('Workspace unavailable.')
        summary = db.execute('''
            SELECT date(s.created_at,'unixepoch') AS day,
                   CASE WHEN s.state IN ('delivered','failed') THEN s.state
                        ELSE d.state END AS outcome,
                   COUNT(*) AS total
            FROM suite_message_data m JOIN v18_submissions s ON s.id=m.submission
            JOIN v18_dispatch d ON d.submission=s.id
            WHERE s.created_at>=? AND s.created_at<? AND (?='' OR s.tenant=?)
            GROUP BY day,outcome
        ''', (start, end, tenant, tenant))
        for row in summary:
            counts[row['day']][row['outcome']] = row['total']
    return [(day, sum(values.values()), *(values[state] for state in STATES)) for day, values in reversed(counts.items())]


def export(rows):
    content = StringIO(newline='')
    writer = csv.writer(content)
    writer.writerow(('date_utc', 'admitted', *STATES))
    writer.writerows(rows)
    return content.getvalue()
