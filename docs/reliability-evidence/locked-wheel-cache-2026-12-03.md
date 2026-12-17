# Locked engine wheel cache verification

A source-only edit could leave an older GrayBench wheel installed after
`uv sync --locked --no-editable`. A fresh environment sharing the warm
cache could receive the same older wheel. This happened during
qualification when the installed source digest still described the
previous revision.

The engine's uv configuration now includes the packaged Python files
and `pyproject.toml` in its cache keys. uv uses these paths to decide
when to rebuild a local package. [uv caching rules](https://docs.astral.sh/uv/concepts/cache/#dynamic-metadata)

## Observed results

The check compared all installed module hashes with the scratch
checkout and checked that the package was loaded from each new virtual
environment. Windows and WSL Linux used uv 0.12.9 and Python 3.12.14.

| Install and edit sequence | Default cache keys | Source-aware cache keys |
| --- | --- | --- |
| Initial locked install | Source matched | Source matched |
| Edit a module and sync the existing environment | Older module installed | Source matched |
| Install afterward into a fresh environment with the same cache | Older module installed | Source matched |
| Add, edit, and remove a nested module | Older source installed at all three steps | Source matched at all three steps |

The final Windows and Linux runs produced identical installed source
digests in all six steps. The initial digest matched the pinned engine
source `1328ce312e5b5aea20e00f9d27bf8f457c88e0b5719d824356d04fb010d42d6a`.
The lockfile check passed, and 28 checkout and adapter provenance tests
passed.

The verification script uses a warm uv cache and a temporary copy of
the engine source. Run it from the repository root.

```sh
python -IB docs/reliability-evidence/verify_locked_wheel_updates.py engine
```
