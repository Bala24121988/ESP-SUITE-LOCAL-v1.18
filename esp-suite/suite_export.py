"""Table exports for surveys and forms: CSV, Excel (.xlsx), PDF, SQL and JSON. Standard library only."""
import csv
from datetime import datetime, timezone
from io import BytesIO, StringIO
import json
import re
import zipfile
from xml.sax.saxutils import escape

FORMATS = {
    'csv': ('CSV', 'text/csv; charset=utf-8', 'csv'),
    'xlsx': ('Excel', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'xlsx'),
    'pdf': ('PDF report', 'application/pdf', 'pdf'),
    'sql': ('SQL', 'application/sql; charset=utf-8', 'sql'),
    'json': ('JSON', 'application/json; charset=utf-8', 'json'),
}


def spreadsheet_safe(value):
    value = '' if value is None else str(value)
    return "'" + value if value[:1] in ('=', '+', '-', '@', '\t', '\r') else value


def to_csv(headers, rows):
    content = StringIO(newline='')
    writer = csv.writer(content)
    writer.writerow([spreadsheet_safe(h) for h in headers])
    for row in rows:
        writer.writerow([spreadsheet_safe(cell) for cell in row])
    return content.getvalue()


# ------------------------------------------------------------------ Excel
ILLEGAL_XML = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]')


def column_name(index):
    name = ''
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        name = chr(65 + rest) + name
    return name


def cell_xml(reference, value, style=0):
    styled = f' s="{style}"' if style else ''
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'<c r="{reference}"{styled}><v>{value}</v></c>'
    text = escape(ILLEGAL_XML.sub('', '' if value is None else str(value)))
    return f'<c r="{reference}" t="inlineStr"{styled}><is><t xml:space="preserve">{text}</t></is></c>'


def to_xlsx(title, headers, rows):
    """A one-sheet workbook. Text is stored as literal strings, never as formulas."""
    lines = []
    for r, values in enumerate([headers] + [list(row) for row in rows], 1):
        cells = ''.join(cell_xml(f'{column_name(c)}{r}', value, 1 if r == 1 else 0) for c, value in enumerate(values))
        lines.append(f'<row r="{r}">{cells}</row>')
    widths = ''.join(f'<col min="{i + 1}" max="{i + 1}" width="{min(60, max(12, len(str(h)) + 4))}" customWidth="1"/>'
                     for i, h in enumerate(headers))
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
             f'</sheetView></sheetViews><cols>{widths}</cols><sheetData>{"".join(lines)}</sheetData></worksheet>')
    name = escape(re.sub(r'[\\/?*\[\]:]', ' ', title)[:31].strip() or 'Responses', {'"': '&quot;'})
    files = {
        '[Content_Types].xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '</Types>',
        '_rels/.rels': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>',
        'xl/workbook.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{name}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            '</Relationships>',
        'xl/styles.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
            '</styleSheet>',
        'xl/worksheets/sheet1.xml': sheet,
    }
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path, text in files.items():
            archive.writestr(zipfile.ZipInfo(path, (2026, 1, 1, 0, 0, 0)), text.encode('utf-8'))
    return buffer.getvalue()


# ------------------------------------------------------------------ SQL and JSON
def identifier(text, used):
    base = re.sub(r'[^a-z0-9]+', '_', text.lower()).strip('_')[:48] or 'column'
    if base[0].isdigit():
        base = 'c_' + base
    name, counter = base, 2
    while name in used:
        name, counter = f'{base}_{counter}', counter + 1
    used.add(name)
    return name


def sql_value(value):
    if value is None or value == '':
        return 'NULL'
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return "'" + str(value).replace("'", "''").replace('\x00', '') + "'"


def to_sql(table, headers, rows):
    used = set()
    columns = [identifier(h, used) for h in headers]
    table = identifier(table, set())
    lines = [f'-- {len(rows)} rows exported {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC',
             '-- Works with SQLite, PostgreSQL and MySQL.']
    lines += [f'--   {column}: {header}'.replace('\n', ' ') for column, header in zip(columns, headers)]
    lines.append(f'CREATE TABLE {table} (\n  ' + ',\n  '.join(f'{column} TEXT' for column in columns) + '\n);')
    for row in rows:
        lines.append(f'INSERT INTO {table} ({", ".join(columns)}) VALUES ({", ".join(sql_value(v) for v in row)});')
    return '\n'.join(lines) + '\n'


def to_json(title, headers, rows):
    return json.dumps({'title': title, 'exported_utc': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
                       'rows': [dict(zip(headers, row)) for row in rows]}, ensure_ascii=False, indent=2)


# ------------------------------------------------------------------ PDF
# Helvetica widths (1/1000 em) for characters 32 to 126.
HELVETICA = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556,
             556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278,
             500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469,
             556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500,
             278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]


def text_width(text, size, bold=False):
    total = sum(HELVETICA[ord(c) - 32] if 32 <= ord(c) <= 126 else 556 for c in text)
    return total * size / 1000 * (1.05 if bold else 1)


def wrap(text, size, width, bold=False):
    lines = []
    for paragraph in str(text).replace('\r', '').split('\n'):
        words, line = paragraph.split(' '), ''
        for word in words:
            candidate = f'{line} {word}' if line else word
            if text_width(candidate, size, bold) <= width:
                line = candidate
                continue
            if line:
                lines.append(line)
            while text_width(word, size, bold) > width and len(word) > 1:
                cut = len(word)
                while cut > 1 and text_width(word[:cut], size, bold) > width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            line = word
        lines.append(line)
    return lines


def pdf_text(text):
    encoded = str(text).encode('cp1252', 'replace')
    return encoded.replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)')


def to_pdf(blocks):
    """Blocks: ('title'|'heading'|'text'|'muted', text), ('bar', label, count, share) or ('rule',)."""
    width, height, margin = 595, 842, 50
    usable = width - 2 * margin
    pages, ops, y = [], [], height - margin

    def new_page():
        nonlocal ops, y
        if ops:
            pages.append(b'\n'.join(ops))
        ops, y = [], height - margin

    def line(text, size, *, bold=False, gray=False, x=margin):
        nonlocal y
        if y - size < margin:
            new_page()
        y -= size * 1.35
        color = b'0.39 0.42 0.5 rg' if gray else b'0.08 0.08 0.16 rg'
        font = b'/F2' if bold else b'/F1'
        ops.append(color + b' BT ' + font + b' %d Tf %.1f %.1f Td (' % (size, x, y) + pdf_text(text) + b') Tj ET')

    for block in blocks:
        kind = block[0]
        if kind == 'title':
            for text in wrap(block[1], 20, usable, True):
                line(text, 20, bold=True)
            y -= 6
        elif kind == 'heading':
            y -= 8
            for text in wrap(block[1], 12, usable, True):
                line(text, 12, bold=True)
        elif kind in ('text', 'muted'):
            for text in wrap(block[1], 10, usable):
                line(text, 10, gray=kind == 'muted')
        elif kind == 'bar':
            _, label, count, share = block
            if y - 18 < margin:
                new_page()
            label_text = wrap(label, 9, 170)[0]
            y -= 16
            ops.append(b'0.08 0.08 0.16 rg BT /F1 9 Tf %.1f %.1f Td (' % (margin, y) + pdf_text(label_text) + b') Tj ET')
            ops.append(b'0.92 0.92 0.95 rg %.1f %.1f %.1f 8 re f' % (margin + 180, y - 1, 250))
            if share:
                ops.append(b'0.32 0.22 0.82 rg %.1f %.1f %.1f 8 re f' % (margin + 180, y - 1, 250 * share / 100))
            ops.append(b'0.39 0.42 0.5 rg BT /F1 9 Tf %.1f %.1f Td (' % (margin + 440, y) + pdf_text(f'{count} ({share}%)') + b') Tj ET')
        elif kind == 'rule':
            y -= 8
            ops.append(b'0.85 0.86 0.9 RG 0.5 w %.1f %.1f m %.1f %.1f l S' % (margin, y, width - margin, y))
            y -= 4
    new_page()

    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', None,
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>']
    kids = []
    for number, content in enumerate(pages):
        footer = b'0.55 0.57 0.64 rg BT /F1 8 Tf %d 28 Td (Page %d of %d) Tj ET' % (margin, number + 1, len(pages))
        stream = content + b'\n' + footer
        objects.append(b'<< /Length %d >>\nstream\n' % len(stream) + stream + b'\nendstream')
        objects.append(b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> '
                       b'/Contents %d 0 R >>' % (width, height, len(objects)))
        kids.append(len(objects))
    objects[1] = b'<< /Type /Pages /Kids [' + b' '.join(b'%d 0 R' % k for k in kids) + b'] /Count %d >>' % len(kids)
    output = BytesIO()
    output.write(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(output.tell())
        output.write(b'%d 0 obj\n' % number + body + b'\nendobj\n')
    start = output.tell()
    output.write(b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1))
    for offset in offsets:
        output.write(b'%010d 00000 n \n' % offset)
    output.write(b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, start))
    return output.getvalue()


def build(fmt, *, title, table, headers, rows, report=None):
    """Return (body, media type, file extension). `report` holds PDF blocks; a plain table is used otherwise."""
    if fmt not in FORMATS:
        raise ValueError('Choose an export format.')
    _, media, extension = FORMATS[fmt]
    if fmt == 'csv':
        body = to_csv(headers, rows)
    elif fmt == 'xlsx':
        body = to_xlsx(title, headers, rows)
    elif fmt == 'sql':
        body = to_sql(table, headers, rows)
    elif fmt == 'json':
        body = to_json(title, headers, rows)
    else:
        blocks = report or [('title', title), ('muted', f'{len(rows)} rows')] + [
            ('text', ' · '.join(f'{h}: {v}' for h, v in zip(headers, row) if v not in (None, ''))) for row in rows]
        body = to_pdf(blocks)
    return body, media, extension


def filename(title, extension):
    stem = re.sub(r'[^A-Za-z0-9]+', '-', title).strip('-').lower()[:60] or 'export'
    return f'{stem}.{extension}'
