"""Manual review of 'unsupported' Protected results: run the extracted answer with the
pinned upstream test as plain Python in the Extended 151 evaluator image (no network)."""
import json, sqlite3, subprocess, sys
from pathlib import Path
from graybench.datasets import load_suite
from graybench.extraction import extract

HERE = Path(__file__).parent
CACHE = HERE.parent.parent / 'GrayBench/data/datasets'
IMAGE = 'graybench-evaluator:extended-151'
OUT = HERE / 'review'

def blob(c, d):
    b = c.execute('select content from blobs where digest=?', (d,)).fetchone()[0]
    return b if isinstance(b, str) else bytes(b).decode()

results = {}
for view in ['protected-normal', 'protected-hard']:
    suite = view.split('-')[1]
    tasks = {f'{suite}/{t.public.task_id}': t for t in load_suite(suite, CACHE)}
    c = sqlite3.connect(HERE / f'{view}.sqlite')
    for key, gen in c.execute('select s.task_key, g.content from samples s join judgments j on j.sample_id=s.id '
                              'join generations g on g.sample_id=s.id where j.outcome="unsupported"'):
        task = tasks[key]
        text = json.loads(blob(c, gen))
        text = text if isinstance(text, str) else text.get('text') or text.get('content')
        ex = extract(text, task.public, 'unique_entrypoint_fence_v7')
        prog = ex.public_prefix + '\n' + ex.code + '\n\n' + task.upstream_test + f'\n\ncheck({task.public.entry_point})\nprint("REVIEW_PASS")\n'
        name = f"{view}-{key.split('/')[-1]}"
        (OUT / f'{name}.py').write_text(prog, encoding='utf-8')
        p = subprocess.run(['docker', 'run', '--rm', '-i', '--network', 'none', '--entrypoint', 'python', IMAGE, '-'],
                           input=prog, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
        log = p.stdout[-1500:] + '\n---stderr---\n' + p.stderr[-3000:]
        (OUT / f'{name}.log').write_text(log, encoding='utf-8')
        last = [l for l in p.stderr.strip().splitlines() if l.strip()][-1:] 
        verdict = 'pass' if 'REVIEW_PASS' in p.stdout else ('fail' if last and last[0].startswith('AssertionError') else 'error')
        results[f'{view}|{key}'] = dict(verdict=verdict, method=ex.method if hasattr(ex, 'method') else None, last=last)
        print(view, key, verdict, last)
(HERE / 'review-results.json').write_text(json.dumps(results, indent=1))
