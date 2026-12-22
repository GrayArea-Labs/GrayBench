"""Experiment files: one TOML declaration that the run driver turns into low-level commands."""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    StrictStr,
    ValidationError,
    model_validator,
)

from graybench.images import resolve_image

PLAN_COMMANDS = {
    "campaign": "campaign-plan",
    "native": "native-plan",
    "protected": "protected-plan",
}
CREATE_COMMANDS = {
    "campaign": "campaign-create",
    "native": "native-create",
    "protected": "protected-create",
}
SENTINEL_METHODS = {
    "checkpointed": ("--checkpointed",),
    "every-task": ("--require-every-task",),
    "smoke": (),
}
# The driver supplies these flags itself from top-level experiment fields.
RESERVED_PLAN_KEYS = {"name", "label", "image", "parser_image"}
# Plan flags whose values name files; they resolve relative to the experiment file.
PATH_PLAN_KEYS = {"task_conditions", "system_prompt", "capability_probe", "ibm_snapshot"}
PLAN_KEY = re.compile(r"^[a-z][a-z0-9_]*$")

PlanScalar = StrictStr | StrictInt | StrictFloat | StrictBool
PlanValue = PlanScalar | list[StrictStr | StrictInt | StrictFloat]


class ExperimentError(ValueError):
    """The experiment file is missing, unreadable or invalid."""


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ImagesSection(_Section):
    evaluator: Annotated[str, Field(min_length=1)]
    parser: Annotated[str, Field(min_length=1)] | None = None
    lock: Annotated[str, Field(min_length=1)] | None = None


class SentinelSection(_Section):
    controls: Annotated[str, Field(min_length=1)]
    method: Literal["checkpointed", "every-task", "smoke"] = "checkpointed"


class BatchSection(_Section):
    max_items_per_job: Annotated[int, Field(strict=True, ge=1)] | None = None
    max_input_bytes: Annotated[int, Field(strict=True, ge=1)] | None = None
    max_response_bytes: Annotated[int, Field(strict=True, ge=1)] | None = None


class ExperimentFile(_Section):
    name: Annotated[str, Field(min_length=1)]
    label: Annotated[str, Field(min_length=1)] | None = None
    track: Literal["campaign", "native", "protected"]
    model: Annotated[str, Field(min_length=1)]
    cache: Annotated[str, Field(min_length=1)]
    run_dir: Annotated[str, Field(min_length=1)]
    dispatch: Literal["live", "batch"] = "live"
    docker: Annotated[str, Field(min_length=1)] = "docker"
    images: ImagesSection
    sentinel: SentinelSection | None = None
    batch: BatchSection = BatchSection()
    plan: dict[str, PlanValue] = {}

    @model_validator(mode="after")
    def check_fields(self) -> "ExperimentFile":
        if self.track in {"native", "protected"} and self.label is None:
            raise ValueError(f"The {self.track} track requires a label")
        if self.images.parser is not None and self.track != "campaign":
            raise ValueError("images.parser applies only to the campaign track")
        for key, value in self.plan.items():
            if not PLAN_KEY.fullmatch(key):
                raise ValueError(f"plan key {key!r} must be lowercase snake_case")
            if key in RESERVED_PLAN_KEYS:
                raise ValueError(
                    f"plan key {key!r} is set by the driver; use the top-level field instead"
                )
            if key in PATH_PLAN_KEYS:
                values = value if isinstance(value, list) else [value]
                if not all(isinstance(item, str) for item in values):
                    raise ValueError(f"plan key {key!r} must name a file")
            if isinstance(value, list) and not value:
                raise ValueError(f"plan key {key!r} must not be an empty list")
        return self


@dataclass(frozen=True)
class Experiment:
    """A validated experiment file with every path resolved."""

    path: Path
    source: bytes
    spec: ExperimentFile
    model: Path
    cache: Path
    run_dir: Path
    controls: Path | None
    lock: Path | None

    @property
    def name(self) -> str:
        return self.spec.name

    @property
    def track(self) -> str:
        return self.spec.track

    @property
    def sentinel_method(self) -> str | None:
        return self.spec.sentinel.method if self.spec.sentinel else None

    def resolve(self, value: str) -> Path:
        return (self.path.parent / value).resolve()

    def images(self) -> tuple[str, str | None]:
        """Return the evaluator and optional parser image IDs."""
        evaluator = resolve_image(self.spec.images.evaluator, self.lock)
        parser = self.spec.images.parser
        return evaluator, resolve_image(parser, self.lock) if parser is not None else None

    def plan_arguments(self) -> list[str]:
        """Translate the [plan] table into flags for the track's plan command."""
        arguments = []
        for key, value in self.spec.plan.items():
            flag = "--" + key.replace("_", "-")
            if value is True:
                arguments.append(flag)
                continue
            if value is False:
                continue
            for item in value if isinstance(value, list) else [value]:
                text = str(item)
                if key in PATH_PLAN_KEYS:
                    text = str(self.resolve(text))
                arguments += [flag, text]
        return arguments

    def plan_command(self, output: Path) -> list[str]:
        evaluator, parser = self.images()
        command = [
            PLAN_COMMANDS[self.track],
            str(self.model),
            str(self.cache),
            str(output),
            "--name",
            self.spec.name,
        ]
        if self.track != "campaign":
            command += ["--label", self.spec.label]
        command += ["--image", evaluator]
        if parser is not None:
            command += ["--parser-image", parser]
        return command + self.plan_arguments()


def _format_errors(error: ValidationError) -> str:
    lines = []
    for item in error.errors():
        location = ".".join(str(part) for part in item["loc"]) or "experiment"
        message = item["msg"]
        if item["type"] == "extra_forbidden":
            message = "unknown key"
        lines.append(f"{location}: {message}")
    return "; ".join(lines)


def load_experiment(path: Path) -> Experiment:
    path = Path(path).resolve()
    try:
        source = path.read_bytes()
    except OSError as exc:
        raise ExperimentError(f"Cannot read experiment file {path}: {exc}") from exc
    try:
        raw = tomllib.loads(source.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ExperimentError(f"{path.name} is not valid TOML: {exc}") from exc
    try:
        spec = ExperimentFile.model_validate(raw)
    except ValidationError as exc:
        raise ExperimentError(f"{path.name} is invalid: {_format_errors(exc)}") from exc
    base = path.parent

    def resolved(value):
        return (base / value).resolve() if value is not None else None

    return Experiment(
        path=path,
        source=source,
        spec=spec,
        model=resolved(spec.model),
        cache=resolved(spec.cache),
        run_dir=resolved(spec.run_dir),
        controls=resolved(spec.sentinel.controls) if spec.sentinel else None,
        lock=resolved(spec.images.lock),
    )
