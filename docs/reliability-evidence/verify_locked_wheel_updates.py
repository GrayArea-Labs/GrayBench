"""Check that locked, non-editable installs follow edits to packaged engine source."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

INSTALLED_SOURCE = """
import json
from pathlib import Path
from graybench import provenance
print(json.dumps({
    "package": str(Path(provenance.__file__).resolve().parent),
    "source": provenance.source_manifest(),
}))
"""


def source_files(package):
    return {
        path.relative_to(package).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(package.rglob("*.py"))
    }


def sync(project, env_path, package, label):
    env = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(env_path)}
    subprocess.run(
        ["uv", "sync", "--locked", "--no-editable", "--no-dev", "--offline"],
        cwd=project,
        env=env,
        check=True,
        stdout=subprocess.PIPE,
    )
    python = env_path / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    result = json.loads(
        subprocess.check_output(
            [str(python), "-IB", "-c", INSTALLED_SOURCE],
            cwd=project,
            env=env,
        )
    )
    installed = result["source"]["files"]
    expected = source_files(package)
    differences = sorted(
        name
        for name in installed.keys() | expected.keys()
        if installed.get(name) != expected.get(name)
    )
    return {
        "step": label,
        "installed_in_venv": Path(result["package"]).is_relative_to(env_path.resolve()),
        "source_digest": result["source"]["digest"],
        "different_files": differences,
    }


def check(source):
    with tempfile.TemporaryDirectory(prefix="gb-wheel-cache-") as temp:
        base = Path(temp)
        project = base / "engine"
        project.mkdir()
        for name in ("pyproject.toml", "uv.lock"):
            shutil.copy2(source / name, project / name)
        shutil.copytree(
            source / "src", project / "src", ignore=shutil.ignore_patterns("__pycache__")
        )
        package = project / "src/graybench"
        existing = base / "existing"
        fresh = base / "fresh"
        lock_bytes = (project / "uv.lock").read_bytes()
        metadata = (project / "pyproject.toml").read_bytes()

        steps = [sync(project, existing, package, "initial")]
        path = package / "provenance.py"
        with path.open("ab") as handle:
            handle.write(b"\n# Wheel cache verification edit to an existing source file.\n")
        steps.append(sync(project, existing, package, "edit-in-existing-environment"))
        steps.append(sync(project, fresh, package, "edit-in-fresh-environment"))

        nested = package / "_wheel_cache_verification"
        nested.mkdir()
        (nested / "__init__.py").write_text("", encoding="utf-8")
        leaf = nested / "nested.py"
        leaf.write_bytes(b"PROBE = 1\n")
        steps.append(sync(project, existing, package, "add-nested-module"))
        leaf.write_bytes(b"PROBE = 123\n")
        steps.append(sync(project, existing, package, "edit-nested-module"))
        leaf.unlink()
        steps.append(sync(project, existing, package, "remove-nested-module"))

        if (project / "uv.lock").read_bytes() != lock_bytes:
            raise ValueError("A locked sync modified uv.lock")
        if (project / "pyproject.toml").read_bytes() != metadata:
            raise ValueError("The source check modified project metadata")
    return steps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", type=Path, help="checkout's engine directory")
    args = parser.parse_args()
    steps = check(args.engine.resolve())
    passed = all(step["installed_in_venv"] and not step["different_files"] for step in steps)
    print(json.dumps({"passed": passed, "steps": steps}, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
