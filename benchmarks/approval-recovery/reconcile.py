"""Reconcile two synthetic single-currency spreadsheet exports. Python 3."""
import csv
from io import StringIO

def index(text):
    rows = {}
    reader = csv.DictReader(StringIO(text))
    if reader.fieldnames != ['id', 'cents']:
        raise ValueError('Expected id,cents')
    for row in reader:
        key = row['id'].strip()
        if not key.isascii() or not key.isalnum() or None in row:
            raise ValueError('Expected one alphanumeric ID and one amount')
        if key in rows:
            raise ValueError(f'duplicate ID {key}')
        rows[key] = int(row['cents'])
    return rows

def reconcile(left, right):
    a, b = index(left), index(right)
    output = StringIO()
    write = csv.writer(output, lineterminator='\n').writerow
    write(['id','issue','left_cents','right_cents'])
    for key in sorted(set(a) | set(b)):
        if key not in a:
            issue = 'missing_left'
        elif key not in b:
            issue = 'missing_right'
        elif a[key] != b[key]:
            issue = 'mismatch'
        else:
            continue
        write([key, issue, a.get(key, ''), b.get(key, '')])
    return output.getvalue()
