"""Append Mistral (model index 5) from export_site.py output to the website data files.
Usage: python site_merge.py EXPORT.json SITE_ROOT"""
import json, sys
from pathlib import Path

exp = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
data = Path(sys.argv[2]) / 'static' / 'data'
sp = data / 'extended151.json'
raw = sp.read_bytes()
crlf = b'\r\n' in raw
summary = json.loads(raw)
for view, block in exp.items():
    assert len(summary[view]) == 5, (view, len(summary[view]))
    summary[view].append(block['summary'])
    vp = data / f'{view}.json'
    tasks = json.loads(vp.read_text(encoding='utf-8'))
    assert {t['key'] for t in tasks} == set(block['results'])
    for t in tasks:
        assert len(t['results']) == 5
        t['results'].append(block['results'][t['key']])
    vp.write_text(json.dumps(tasks, separators=(',', ':')), encoding='utf-8', newline='')
    print(view, [m['pass'] for m in summary[view]])
text = json.dumps(summary, indent=2) + '\n'
sp.write_bytes((text.replace('\n', '\r\n') if crlf else text).encode('utf-8'))
