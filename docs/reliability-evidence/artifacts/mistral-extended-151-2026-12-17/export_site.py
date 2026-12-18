"""Export the four Extended 151 Mistral ledgers into the website's public record fields.

Usage: python export_site.py OUT.json
Writes {view: {"summary": {...}, "results": {task_key: record}}} for merging into the site data.
"""
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent
VIEWS = ['native-normal', 'native-hard', 'protected-normal', 'protected-hard']
# Manual review (review.py): answer + pinned upstream test run as plain Python in the evaluator image.
REVIEW = {k: {'pass': 'pass', 'fail': 'fail', 'error': 'candidate_error'}[v['verdict']]
          for k, v in json.loads((HERE / 'review-results.json').read_text()).items()}
SERVICE = {43, 97, 98, 122, 129, 133, 134, 146}


def blob(c, digest):
    b = c.execute('select content from blobs where digest=?', (digest,)).fetchone()[0]
    return b if isinstance(b, str) else bytes(b).decode()


def final_chunk(delivery):
    body = delivery.get('response_body') or ''
    lines = [json.loads(x) for x in body.splitlines() if x.strip()]
    text = ''.join(x.get('message', {}).get('content', '') for x in lines)
    last = lines[-1] if lines else {}
    return last, text


def find(obj, key):
    """Yield every value stored under key anywhere in obj."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == key:
                yield v
            yield from find(v, key)
    elif isinstance(obj, list):
        for v in obj:
            yield from find(v, key)


def stage(outcome, judgment, protected):
    if outcome == 'pass':
        return 'test'
    if outcome == 'fail':
        return 'correctness_check'
    if outcome == 'timeout':
        return 'execution_timeout'
    method = next(find(judgment, 'extraction_method'), None)
    if method in (None, 'rejected'):
        return 'extraction'
    etype = ' '.join(str(x) for x in find(judgment, 'exception_type'))
    detail = ' '.join(str(x) for x in find(judgment, 'detail'))
    if re.search(r'SyntaxError|IndentationError', etype + ' ' + detail):
        return 'compilation'
    if re.search(r'ImportError|ModuleNotFoundError', etype + ' ' + detail):
        return 'import'
    if protected:
        return 'candidate_execution' if 'startup' in [str(x) for x in find(judgment, 'stage')] else 'candidate_call'
    return 'candidate_during_test' if 'test' in [str(x) for x in find(judgment, 'phase')] else 'candidate_execution'


def main(out):
    result = {}
    for view in VIEWS:
        c = sqlite3.connect(HERE / f'{view}.sqlite')
        rows = c.execute(
            """select s.task_key, j.outcome, j.evidence, d.evidence
               from samples s join generations g on g.sample_id=s.id
               join deliveries d on d.attempt_id=g.attempt_id
               join judgments j on j.sample_id=s.id""").fetchall()
        keys = [r[0] for r in rows]
        assert len(keys) == len(set(keys)) == 151, (view, len(keys), len(set(keys)))
        records, tokens, output = {}, 0, 0
        for key, outcome, jev, dev in rows:
            original = outcome
            if outcome == 'unsupported':
                outcome = REVIEW[f'{view}|{key}']
            assert outcome in ('pass', 'fail', 'candidate_error', 'timeout'), (view, key, outcome)
            judgment = json.loads(blob(c, jev))
            judgment.pop('cohort', None)
            last, text = final_chunk(json.loads(blob(c, dev)))
            assert last.get('done') is True, (view, key)
            t_in, t_out = last.get('prompt_eval_count', 0), last.get('eval_count', 0)
            tokens += t_in + t_out
            output += t_out
            records[key] = dict(
                outcome=outcome, original=original,
                stage='contract_review' if original != outcome else stage(outcome, judgment, view.startswith('protected')),
                finish=last.get('done_reason', 'stop'), tokens=t_in + t_out,
                final='nonempty_final_answer' if text.strip() else 'empty_final_answer', cost=None)
        count = Counter(r['outcome'] for r in records.values())
        summary = dict(name='Mistral-Small-3.2-24B-Qiskit',
                       id='graybench-mistral-small-32-24b-qiskit-q4km-x151',
                       **{k: count.get(k, 0) for k in ('pass', 'fail', 'candidate_error', 'timeout')},
                       standard=None, tokens=tokens, output=output, reasoning=None,
                       empty=sum(r['final'] != 'nonempty_final_answer' for r in records.values()))
        offline = sum(r['outcome'] == 'pass' for k, r in records.items() if int(k.split('/')[-1]) not in SERVICE)
        print(view, summary['pass'], '/151', f"{summary['pass'] * 100 / 151:.1f}%",
              'offline', offline, '/143', dict(count), Counter(r['stage'] for r in records.values()))
        result[view] = dict(summary=summary, results=records)
    Path(out).write_text(json.dumps(result, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main(sys.argv[1])
