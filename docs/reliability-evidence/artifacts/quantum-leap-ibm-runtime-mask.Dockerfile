FROM graybench-evaluator:qualification-direct
USER 0:0
RUN ["python", "-I", "-B", "-c", "from importlib.util import find_spec; from pathlib import Path; from shutil import move; p=Path(find_spec('qiskit_ibm_runtime').origin).parent; q=p.with_name('_graybench_hidden_ibm_runtime'); assert p == Path('/usr/local/lib/python3.12/site-packages/qiskit_ibm_runtime') and not q.exists(); move(p, q)"]
USER 65534:65534
