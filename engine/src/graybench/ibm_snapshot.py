"""Capture public backend metadata from a single IBM Quantum Open Plan instance."""

import re
from datetime import UTC, datetime
from typing import Annotated, Literal
from urllib.parse import parse_qs, urlsplit

import httpx
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from graybench.contracts import Contract
from graybench.identity import contains_credential_value
from graybench.transport import parse_provider_json

_IAM_URL = "https://iam.cloud.ibm.com/identity/token"
_RESOURCE_HOST = "resource-controller.cloud.ibm.com"
_RESOURCE_PATH = "/v2/resource_instances"
_RESOURCE_URL = f"https://{_RESOURCE_HOST}{_RESOURCE_PATH}"
_BACKENDS_URL = "https://quantum.cloud.ibm.com/api/v1/backends"
_API_VERSION = "2026-04-15"
_REGION = "us-east"
_INSTANCE_FILTERS = {
    "resource_id": "b6049020-80f4-11eb-a0f7-e35ec9b4054f",
    "resource_plan_id": "850b21a7-71de-4e53-9441-1abdd202f35d",
    "state": "active",
}
_QUANTUM_CRN = re.compile(
    r"crn:v1:bluemix:public:quantum-computing:([a-z0-9-]+):a/([A-Za-z0-9]+):[A-Za-z0-9-]+::"
)

_Name = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
_QubitCount = Annotated[int, Field(gt=0)]
_Count = Annotated[int, Field(ge=0)]
_Probability = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
_ErrorValue = TypeAdapter(_Probability | None)


class BackendSnapshot(Contract):
    """Immutable backend metadata with error vectors indexed by physical qubit."""

    model_config = ConfigDict(hide_input_in_errors=True)

    name: _Name
    num_qubits: _QubitCount
    operational: bool
    pending_jobs: _Count | None
    coupling_map: tuple[tuple[int, int], ...]
    readout_errors: tuple[_Probability | None, ...]
    rz_errors: tuple[_Probability | None, ...]
    operations: tuple[_Name, ...]

    @field_validator("coupling_map", "operations")
    @classmethod
    def normalize_set_fields(cls, value: tuple) -> tuple:
        return tuple(sorted(set(value)))

    @model_validator(mode="after")
    def validate_qubit_axes(self) -> "BackendSnapshot":
        if len(self.readout_errors) != self.num_qubits or len(self.rz_errors) != self.num_qubits:
            raise ValueError("Backend error vectors must cover the full qubit axis")
        for source, target in self.coupling_map:
            if source == target or not (
                0 <= source < self.num_qubits and 0 <= target < self.num_qubits
            ):
                raise ValueError("Backend coupling edges must join distinct in-range qubits")
        return self


class ObservedRuntimeJob(Contract):
    """Timestamps from one authenticated job-history observation."""

    created_at: AwareDatetime
    observed_at: AwareDatetime

    @field_validator("created_at", "observed_at")
    @classmethod
    def normalize_time(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def validate_order(self) -> "ObservedRuntimeJob":
        if self.observed_at < self.created_at:
            raise ValueError("IBM job observation predates job creation")
        return self


class IbmSnapshot(Contract):
    """Versioned backend observations suitable for binding to a frozen benchmark."""

    model_config = ConfigDict(hide_input_in_errors=True)

    schema_version: Literal["1"] = "1"
    backends: tuple[BackendSnapshot, ...]
    captured_at: AwareDatetime
    observed_job: ObservedRuntimeJob | None = Field(
        default=None, exclude_if=lambda value: value is None
    )

    @field_validator("captured_at")
    @classmethod
    def normalize_time(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)

    @field_validator("backends")
    @classmethod
    def normalize_backends(cls, value: tuple[BackendSnapshot, ...]) -> tuple[BackendSnapshot, ...]:
        if len({backend.name for backend in value}) != len(value):
            raise ValueError("Backend names must be unique")
        return tuple(sorted(value, key=lambda backend: backend.name))


class IbmSnapshotError(ValueError):
    """Capture failed without retaining credentials or raw response details."""


class _IbmResponse(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")


class _IamToken(_IbmResponse):
    access_token: str = Field(pattern=r"^[A-Za-z0-9._~+/-]+=*$")


class _Resource(_IbmResponse):
    name: str | None = None
    crn: str | None = None
    id: str | None = None
    resource_id: str | None = None
    resource_plan_id: str | None = None
    region_id: str | None = None
    state: str | None = None


class _ResourcePage(_IbmResponse):
    resources: list[_Resource]
    next_url: str | None = None


class _Device(_IbmResponse):
    name: _Name
    device_class: str | None = Field(default=None, alias="class")
    is_simulator: bool = False


class _DeviceList(_IbmResponse):
    devices: list[_Device]


class _Configuration(_IbmResponse):
    backend_name: _Name
    n_qubits: _QubitCount
    coupling_map: list[list[int]]
    basis_gates: list[_Name]
    supported_instructions: list[_Name] = Field(default_factory=list)
    simulator: bool = False


class _Metric(_IbmResponse):
    name: str
    value: JsonValue = None


class _Gate(_IbmResponse):
    gate: str
    qubits: list[int | str]
    parameters: list[_Metric]


class _Properties(_IbmResponse):
    backend_name: _Name
    qubits: list[list[_Metric] | None] | None = None
    gates: list[_Gate] | None = None


class _Status(_IbmResponse):
    state: bool
    length_queue: _Count | None = None


def _request[R: _IbmResponse](
    client: httpx.Client,
    response_type: type[R],
    stage: str,
    url: str,
    *,
    data: dict[str, str] | None = None,
    params: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> R:
    # Build a standalone request so a supplied client's defaults cannot add auth, cookies or params.
    request_headers = {"Accept": "application/json", "User-Agent": "GrayBench"} | (headers or {})
    try:
        request = httpx.Request(
            "GET" if data is None else "POST",
            url,
            headers=request_headers,
            params=params,
            data=data,
        )
        response = client.send(request, auth=None, follow_redirects=False)
    except (httpx.HTTPError, httpx.InvalidURL, RuntimeError, ValueError):
        response = None
    if response is None:
        raise IbmSnapshotError(f"IBM {stage} request failed")
    if response.status_code != 200:
        raise IbmSnapshotError(f"IBM {stage} failed with HTTP {response.status_code}")
    try:
        document = parse_provider_json(response.content.decode("utf-8"))
        return response_type.model_validate(document)
    except (ValueError, RecursionError):
        pass
    raise IbmSnapshotError(f"IBM {stage} returned invalid metadata")


def _pagination_token(next_url: str) -> str:
    # The Resource Controller documents a URL, but only the opaque start token is needed.
    try:
        parts = urlsplit(next_url)
    except ValueError:
        parts = None
    if (
        parts is None
        or (parts.scheme, parts.netloc) not in {("", ""), ("https", _RESOURCE_HOST)}
        or parts.path != _RESOURCE_PATH
        or parts.fragment
        or any(character.isspace() for character in next_url)
    ):
        raise IbmSnapshotError("Invalid IBM resource instance pagination URL")
    tokens = parse_qs(parts.query, keep_blank_values=True).get("start", [])
    if len(tokens) != 1 or not tokens[0]:
        raise IbmSnapshotError("Invalid IBM resource instance pagination token")
    return tokens[0]


def _select_instance(
    client: httpx.Client, access_token: str, instance: str | None, api_key: str
) -> tuple[str, str]:
    matches: dict[str, str] = {}
    seen_tokens: set[str] = set()
    params = _INSTANCE_FILTERS
    headers = {"Authorization": f"Bearer {access_token}"}
    while True:
        page = _request(
            client,
            _ResourcePage,
            "resource instances",
            _RESOURCE_URL,
            params=params,
            headers=headers,
        )
        for resource in page.resources:
            if (
                resource.resource_id != _INSTANCE_FILTERS["resource_id"]
                or resource.resource_plan_id != _INSTANCE_FILTERS["resource_plan_id"]
                or resource.state not in (None, "active")
                or resource.region_id not in (None, _REGION)
            ):
                continue
            crn = resource.crn or resource.id or ""
            parsed_crn = _QUANTUM_CRN.fullmatch(crn)
            if parsed_crn is None:
                raise IbmSnapshotError("IBM resource instances returned an invalid Quantum CRN")
            region, account = parsed_crn.groups()
            if region == _REGION and (instance is None or instance in (crn, resource.name)):
                matches[crn] = account

        if not page.next_url:
            break
        token = _pagination_token(page.next_url)
        if token in seen_tokens or api_key in token or access_token in token:
            raise IbmSnapshotError("Invalid IBM resource instance pagination token")
        seen_tokens.add(token)
        params = {"start": token}

    if not matches:
        raise IbmSnapshotError("No active us-east IBM Quantum Open Plan instance matched")
    if len(matches) != 1:
        raise IbmSnapshotError(
            "Multiple active us-east IBM Quantum Open Plan instances matched. Specify an exact CRN."
        )
    return next(iter(matches.items()))


def _error_value(metrics: list[_Metric], name: str) -> float | None:
    values = [metric.value for metric in metrics if metric.name == name]
    if len(values) > 1:
        raise ValueError("Repeated calibration metric")
    return _ErrorValue.validate_python(values[0] if values else None, strict=True)


def _calibration(
    properties: _Properties, num_qubits: int
) -> tuple[list[float | None], list[float | None]]:
    qubits = properties.qubits or []
    if len(qubits) > num_qubits:
        raise IbmSnapshotError("IBM backend properties exceed the configured qubit axis")
    try:
        readout = [_error_value(metrics or [], "readout_error") for metrics in qubits]
        readout.extend([None] * (num_qubits - len(readout)))
        rz: list[float | None] = [None] * num_qubits
        measured: set[int] = set()
        for gate in properties.gates or []:
            if gate.gate != "rz":
                continue
            (axis,) = gate.qubits
            # The IBM example uses integer indices and the schema declares string indices.
            if isinstance(axis, str):
                if not re.fullmatch(r"[0-9]+", axis):
                    raise ValueError("Invalid RZ index")
                axis = int(axis)
            if not 0 <= axis < num_qubits or axis in measured:
                raise ValueError("Invalid or repeated RZ index")
            measured.add(axis)
            rz[axis] = _error_value(gate.parameters, "gate_error")
        return readout, rz
    except ValueError:
        pass
    raise IbmSnapshotError("IBM backend properties returned invalid calibration data")


def _capture_backend(
    client: httpx.Client, name: str, headers: dict[str, str], private_values: tuple[str, ...]
) -> BackendSnapshot | None:
    url = f"{_BACKENDS_URL}/{name}"
    configuration = _request(
        client, _Configuration, "backend configuration", f"{url}/configuration", headers=headers
    )
    if name != configuration.backend_name:
        raise IbmSnapshotError("IBM backend configuration names a different device")
    if configuration.simulator:
        return None
    operations = tuple(configuration.basis_gates + configuration.supported_instructions)
    if any(contains_credential_value(operations, value) for value in private_values):
        raise IbmSnapshotError("IBM backend configuration contains private identifiers")

    properties = _request(
        client, _Properties, "backend properties", f"{url}/properties", headers=headers
    )
    if name != properties.backend_name:
        raise IbmSnapshotError("IBM backend properties name a different device")
    readout, rz = _calibration(properties, configuration.n_qubits)
    status = _request(client, _Status, "backend status", f"{url}/status", headers=headers)
    try:
        return BackendSnapshot(
            name=name,
            num_qubits=configuration.n_qubits,
            operational=status.state,
            pending_jobs=status.length_queue,
            coupling_map=tuple(tuple(edge) for edge in configuration.coupling_map),
            readout_errors=tuple(readout),
            rz_errors=tuple(rz),
            operations=operations,
        )
    except ValidationError:
        pass
    raise IbmSnapshotError("IBM backend metadata failed snapshot validation")


def capture_ibm_snapshot(
    api_key: str, *, client: httpx.Client, instance: str | None = None
) -> IbmSnapshot:
    """Read the us-east Open Plan fleet, optionally selecting an exact instance name or CRN."""
    if not isinstance(api_key, str) or not api_key.strip():
        raise IbmSnapshotError("An IBM Cloud API key is required")
    if instance is not None and (not isinstance(instance, str) or not instance.strip()):
        raise IbmSnapshotError("An IBM instance selector must be an exact name or CRN")
    if any(client.event_hooks.get(phase) for phase in ("request", "response")):
        raise IbmSnapshotError("IBM snapshot capture requires an HTTP client without event hooks")

    token = _request(
        client,
        _IamToken,
        "IAM token exchange",
        _IAM_URL,
        data={"grant_type": "urn:ibm:params:oauth:grant-type:apikey", "apikey": api_key},
    ).access_token
    if api_key in token:
        raise IbmSnapshotError("IBM IAM returned an invalid access token")
    crn, account = _select_instance(client, token, instance, api_key)
    runtime_headers = {
        "Authorization": f"Bearer {token}",
        "Service-CRN": crn,
        "IBM-API-Version": _API_VERSION,
    }
    listing = _request(
        client,
        _DeviceList,
        "backend list",
        _BACKENDS_URL,
        params={"include_mocks": "false"},
        headers=runtime_headers,
    )
    names = [
        device.name
        for device in listing.devices
        if device.device_class != "mock" and not device.is_simulator
    ]
    if len(names) != len(set(names)):
        raise IbmSnapshotError("IBM backend list contains repeated device names")
    private_values = (api_key, token, crn, account)
    if any(contains_credential_value(names, value) for value in private_values):
        raise IbmSnapshotError("IBM backend list contains private identifiers")

    backends = []
    for name in sorted(names):
        backend = _capture_backend(client, name, runtime_headers, private_values)
        if backend is not None:
            backends.append(backend)
    return IbmSnapshot(backends=tuple(backends), captured_at=datetime.now(UTC))
