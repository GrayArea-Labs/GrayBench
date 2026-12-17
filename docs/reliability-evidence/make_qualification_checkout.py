"""Stage and verify the complete Git snapshot needed for exact-source qualification."""

import argparse
import hashlib
import json
import subprocess
import tarfile
from pathlib import Path


def prepare_checkout(repository: Path, revision: str, output: Path) -> dict:
    git = [
        "git",
        "-C",
        str(repository),
        "-c",
        "core.autocrlf=false",
        "-c",
        "core.eol=lf",
    ]

    def read_git(*args):
        return subprocess.check_output([*git, *args])

    checkpoint = read_git("rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}")
    checkpoint = checkpoint.decode("ascii").strip()
    tree = read_git("rev-parse", f"{checkpoint}^{{tree}}").decode("ascii").strip()
    engine_tree = read_git("rev-parse", f"{checkpoint}:engine").decode("ascii").strip()
    if read_git("cat-file", "-t", engine_tree).strip() != b"tree":
        raise ValueError("The qualification commit needs an engine tree")
    object_format = read_git("rev-parse", "--show-object-format").decode("ascii").strip()

    blobs = {}
    for entry in read_git("ls-tree", "-r", "-z", checkpoint).split(b"\0"):
        if not entry:
            continue
        fields, name = entry.decode().split("\t", 1)
        mode, kind, digest = fields.split()
        if kind != "blob" or mode not in {"100644", "100755"}:
            raise ValueError(f"Qualification archive requires a regular tracked file: {name}")
        blobs[name] = digest

    output.mkdir()
    archive = output / "repo.tar"
    with archive.open("xb") as stream:
        subprocess.run([*git, "archive", "--format=tar", checkpoint], stdout=stream, check=True)
    checkout = output / "repo"
    checkout.mkdir()
    with tarfile.open(archive) as snapshot:
        files = []
        for entry in snapshot.getmembers():
            if entry.isfile():
                files.append(entry.name)
            elif not entry.isdir():
                raise ValueError(f"Unexpected non-file archive member: {entry.name}")
        if len(files) != len(blobs) or set(files) != blobs.keys():
            raise ValueError("Archive file set differs from the Git tree")
        snapshot.extractall(checkout, filter="data")

    extracted_files = {
        file.relative_to(checkout).as_posix()
        for file in checkout.rglob("*")
        if file.is_file()
    }
    if extracted_files != blobs.keys():
        raise ValueError("Extracted file set differs from the Git tree")
    for relative_path, expected in blobs.items():
        data = (checkout / relative_path).read_bytes()
        blob = hashlib.new(object_format, f"blob {len(data)}\0".encode("ascii"))
        blob.update(data)
        if blob.hexdigest() != expected:
            raise ValueError(f"Extracted bytes differ from the Git blob: {relative_path}")

    with archive.open("rb") as stream:
        archive_digest = hashlib.file_digest(stream, "sha256").hexdigest()
    receipt = {
        "schema": "graybench_qualification_checkout_v1",
        "checkpoint": checkpoint,
        "tree": tree,
        "engine_tree": engine_tree,
        "git_object_format": object_format,
        "archive_sha256": archive_digest,
        "verified_repository_files": len(blobs),
        "verified_engine_files": sum(path.startswith("engine/") for path in blobs),
    }
    with (output / "source.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(receipt, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repository", type=Path)
    parser.add_argument("revision")
    parser.add_argument("output", type=Path, help="A new directory for the verified checkout")
    args = parser.parse_args()
    try:
        receipt = prepare_checkout(args.repository, args.revision, args.output)
    except (OSError, ValueError, subprocess.CalledProcessError, tarfile.TarError) as error:
        parser.error(str(error))
    print(json.dumps(receipt, sort_keys=True))


if __name__ == "__main__":
    main()
