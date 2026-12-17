"""Replay the qualified QPY controls under the exact current Protected plans."""

import argparse
import json
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path

from graybench.campaign_runner import bind_campaign_runtime, unavailable_runtime
from graybench.campaign_setup import CampaignSetup
from graybench.datasets import KNOWN_FINDINGS
from graybench.evaluation_campaign import prepare_judge
from graybench.extraction import extract
from graybench.identity import canonical, identity
from graybench.mixed_task_conditions import task_key
from graybench.oracle_review import Probe, inspect_oracle_review, run_review
from graybench.provenance import source_manifest

TASK = "qiskitHumanEval/82"
HEADER_RECIPE = "task82-file-semantic-v3"
PHASES = {
    "reference": "oracle",
    "alternate-bell": "oracle",
    "wrong-bell-phase": "oracle",
    "wrong-output-name": "capture",
    "non-binary-qpy": "artifact_header",
}
HEADER_PROBES = (
    Probe(
        "truncated-qpy-header",
        "fail",
        "The magic bytes alone do not contain a QPY file header.",
        "def create_binary_serialization():\n    open('bell.qpy', 'wb').write(b'QISKIT')\n",
    ),
    Probe(
        "truncated-qpy-encoding",
        "fail",
        "A version 10 file needs the symbolic encoding byte after the common header.",
        "def create_binary_serialization():\n"
        "    open('bell.qpy', 'wb').write(b'QISKIT\\x0a' + bytes(11))\n",
    ),
)
HEADER_PHASES = {probe.name: "artifact_header" for probe in HEADER_PROBES}
ALTERNATIVES = ("reference", "alternate-bell")
CLAUSES = (
    ("binary-format", "binary serialization", ("non-binary-qpy",)),
    ("bell-state", "Phi plus Bell state quantum circuit", ("wrong-bell-phase",)),
    ("filename", "write it as 'bell.qpy' in binary mode", ("wrong-output-name",)),
)


def freeze(cache, setups, archived):
    bindings, probes = {}, {}
    for suite, setup_path, log_path in zip(("normal", "hard"), setups, archived, strict=True):
        setup = CampaignSetup.model_validate_json(setup_path.read_bytes())
        tasks = setup.tasks(cache)
        key = f"{suite}/{TASK}"
        (target,) = (task for task in tasks if task_key(task) == key)
        recipe = target.condition.recipe
        extraction = setup.protocol.extraction
        if (
            recipe not in {"task82-file-semantic-v2", HEADER_RECIPE}
            or (recipe == "task82-file-semantic-v2" and extraction != "unique_entrypoint_fence_v6")
            or setup.protocol.generation_code_digest != source_manifest()["digest"]
        ):
            raise ValueError("Use the current frozen Protected QPY plans")
        _, manifest = setup.judge().configuration(target)
        old = inspect_oracle_review(log_path, cache)
        raw = log_path.read_bytes()
        saved = json.loads(raw.splitlines()[0])["event"]["selection"]["cases"]
        if (
            old["file_sha256"] != sha256(raw).hexdigest()
            or old["unexpected_outcomes"]
            or set(saved) != {f"{key}/{name}" for name in PHASES}
        ):
            raise ValueError("Previous QPY control identities changed")
        schedule = []
        for name in PHASES:
            entry = saved[f"{key}/{name}"]
            completion = entry["completion"]
            prior = extract(completion, target.public, "unique_entrypoint_fence_v4")
            updated = extract(completion, target.public, extraction)
            if (
                prior.error
                or updated.error
                or (prior.code, prior.public_prefix) != (updated.code, updated.public_prefix)
            ):
                raise ValueError("A retained witness changed its executable source")
            schedule.append(Probe(name, entry["expectation"], entry["rationale"], completion))
        if recipe == HEADER_RECIPE:
            schedule.extend(HEADER_PROBES)
        probes[key] = tuple(schedule)
        bindings[key] = (setup, tasks, target, manifest, old["file_sha256"])
    return bindings, probes


def requirements(bindings):
    tasks, findings = {}, {}
    for key, (_, _, target, _, _) in bindings.items():
        rows = []
        for label, clause, control in CLAUSES:
            if clause not in target.public.prompt:
                raise ValueError(f"The frozen prompt no longer contains {clause}")
            if label == "binary-format" and target.condition.recipe == HEADER_RECIPE:
                control = (*control, *HEADER_PHASES)
            rows.append(
                {
                    "requirement_id": label,
                    "public_clause": clause,
                    "alternatives": ALTERNATIVES,
                    "mutants": control,
                }
            )
        tasks[key] = rows
        findings[key] = {
            sha256(finding.encode()).hexdigest(): ["binary-format", "filename"]
            for finding in KNOWN_FINDINGS.get(82, ())
        }
    return canonical({"schema_version": "2", "tasks": tasks, "finding_requirements": findings})


def run(cache, bindings, probes, path):
    with ExitStack() as stack:
        runtime = bind_campaign_runtime("docker", stack)
        evaluators = {}
        declarations = {}
        sources = []
        for key, (setup, tasks, target, manifest, _) in bindings.items():
            if reason := unavailable_runtime(setup, runtime):
                raise ValueError(f"Frozen QPY evaluator unavailable: {reason}")
            binding, evaluate = prepare_judge(setup, tasks, cache, docker=runtime)
            if binding["judges"][key] != identity(manifest):
                raise ValueError("The process differs from the frozen judge")
            evaluators[key] = evaluate
            declarations[key] = manifest
            sources.append(target.source)

        class BoundJudge:
            def evaluate(self, source, completion):
                key = task_key(source)
                return evaluators[key](key, completion)

        run_review(
            sources,
            BoundJudge(),
            path,
            probes_for=lambda source: probes[task_key(source)],
            declared_judges=declarations,
        )


def verify(cache, bindings, probes, path):
    report = inspect_oracle_review(path, cache)
    expected = {
        f"{key}/{probe.name}": identity(
            {
                "task_digest": target.source.digest,
                "expectation": probe.expectation,
                "rationale": probe.rationale,
                "completion": probe.completion,
            }
        )
        for key, (_, _, target, _, _) in bindings.items()
        for probe in probes[key]
    }
    judges = {key: identity(value[3]) for key, value in bindings.items()}
    if (
        not report["source_matches_running_source"]
        or report["unexpected_outcomes"]
        or expected != {row["case_key"]: row["case_digest"] for row in report["controls"]}
        or any(
            not row["judge_predeclared"] or row["judge_digest"] != judges[row["task_key"]]
            for row in report["controls"]
        )
    ):
        raise ValueError("Control evidence differs from the frozen QPY plan")
    phases = Counter()
    for line in path.read_bytes().splitlines():
        event = json.loads(line)["event"]
        if event["kind"] != "result":
            continue
        key, name = event["task_key"].rsplit("/", 1)
        detail = event["evidence"]["judgment"]
        phase = detail["phase"]
        setup = bindings[key][0]
        expected_phase = PHASES.get(name, HEADER_PHASES.get(name))
        if phase != expected_phase or (
            phase == "oracle" and detail["parser"]["image"] != setup.parser_image
        ):
            raise ValueError(f"Unexpected QPY grading phase or image: {key}/{name}")
        phases[phase] += 1
    return {
        "schema": "graybench_current_qpy_recipe_controls_v1",
        "source_digest": report["source_digest"],
        "controls": len(expected),
        "judges": judges,
        "previous_controls": {key: binding[4] for key, binding in bindings.items()},
        "control_log_sha256": report["file_sha256"],
        "outcomes": Counter(row["actual"] for row in report["controls"]),
        "grading_phases": phases,
        "requirements_sha256": sha256(requirements(bindings)).hexdigest(),
        "provider_requests": 0,
        "publication_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    for name in ("cache", "normal", "hard", "previous_normal", "previous_hard", "log"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--requirements", type=Path)
    args = parser.parse_args()
    bindings, probes = freeze(
        args.cache, (args.normal, args.hard), (args.previous_normal, args.previous_hard)
    )
    mapping = requirements(bindings)
    if args.mode == "run":
        run(args.cache, bindings, probes, args.log)
    report = verify(args.cache, bindings, probes, args.log)
    if args.requirements:
        with args.requirements.open("xb") as handle:
            handle.write(mapping)
    print(canonical(report).decode())


if __name__ == "__main__":
    main()
