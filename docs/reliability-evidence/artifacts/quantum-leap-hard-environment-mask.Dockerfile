FROM graybench-evaluator:qualification-direct
USER 0:0
RUN ["python", "-I", "-B", "-c", "from importlib.util import find_spec; from pathlib import Path; from shutil import move; root=Path('/usr/local/lib/python3.12/site-packages'); names=('qiskit_ibm_runtime','qiskit_qasm3_import'); paths=[(Path(find_spec(n).origin).parent,root/('_graybench_hidden_'+n)) for n in names]; assert all(p == root/n and not q.exists() for n,(p,q) in zip(names,paths,strict=True)); [move(p,q) for p,q in paths]"]
USER 65534:65534
