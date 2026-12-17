from datetime import UTC, datetime, timedelta, timezone
from urllib.parse import parse_qs

import httpx
import pytest
from pydantic import ValidationError

from graybench.ibm_snapshot import (
    BackendSnapshot,
    IbmSnapshot,
    IbmSnapshotError,
    capture_ibm_snapshot,
)

CAPTURED = datetime(2026, 12, 11, 17, 0, tzinfo=UTC)
QUANTUM_SERVICE = "b6049020-80f4-11eb-a0f7-e35ec9b4054f"
OPEN_PLAN = "850b21a7-71de-4e53-9441-1abdd202f35d"
ACCOUNT = "acc1230000000000000000000000099"
CRN = f"crn:v1:bluemix:public:quantum-computing:us-east:a/{ACCOUNT}:001-test::"
SECOND_CRN = CRN.replace("001-test", "002-test")
INSTANCE = "sandbox-open-instance"
KEY = "test-only+iam&key=example"
TOKEN = "test-only.bearer.example"
RESOURCE_PATH = "/v2/resource_instances"
BACKENDS_PATH = "/api/v1/backends"


def backend(**changes):
    fields = {
        "name": "ibm_sample",
        "num_qubits": 3,
        "operational": True,
        "pending_jobs": None,
        "coupling_map": ((2, 0), (0, 2), (1, 2), (2, 0)),
        "readout_errors": (0.1, None, 0),
        "rz_errors": (0, None, 1),
        "operations": ("x", "rz", "measure", "rz"),
    }
    return BackendSnapshot(**(fields | changes))


def test_snapshot_sort_order_and_digest_are_canonical():
    first = backend()
    second = backend(name="ibm_other")
    local_time = CAPTURED.astimezone(timezone(timedelta(hours=-7)))
    snapshot = IbmSnapshot(backends=(first, second), captured_at=local_time)

    assert snapshot.backends == (second, first)
    assert first.coupling_map == ((0, 2), (1, 2), (2, 0))
    assert first.operations == ("measure", "rz", "x")
    assert snapshot.captured_at.tzinfo is UTC
    assert snapshot.schema_version == "1"
    assert snapshot.digest == IbmSnapshot(backends=(second, first), captured_at=CAPTURED).digest
    assert IbmSnapshot.model_validate_json(snapshot.model_dump_json()) == snapshot


@pytest.mark.parametrize(
    "changes",
    [
        {"num_qubits": 0},
        {"pending_jobs": -1},
        {"readout_errors": (None, None)},
        {"rz_errors": (0, 0, 0, 0)},
        {"readout_errors": (float("nan"), None, 0)},
        {"readout_errors": (float("inf"), None, 0)},
        {"rz_errors": (-0.01, 0, 0)},
        {"rz_errors": (1.01, 0, 0)},
        {"rz_errors": (True, 0, 0)},
        {"coupling_map": ((0, 3),)},
        {"coupling_map": ((-1, 0),)},
        {"coupling_map": ((1, 1),)},
        {"name": "../jobs"},
    ],
)
def test_backend_rejects_invalid_manifest_data(changes):
    with pytest.raises(ValidationError):
        backend(**changes)


def test_snapshot_rejects_duplicate_backend_names_and_naive_times():
    with pytest.raises(ValidationError, match="unique"):
        IbmSnapshot(backends=(backend(), backend()), captured_at=CAPTURED)
    with pytest.raises(ValidationError, match="timezone"):
        IbmSnapshot(backends=(backend(),), captured_at=CAPTURED.replace(tzinfo=None))


def instance_record(crn=CRN, name=INSTANCE, **fields):
    return {
        "id": crn,
        "crn": crn,
        "name": name,
        "resource_id": QUANTUM_SERVICE,
        "resource_plan_id": OPEN_PLAN,
        "region_id": "us-east",
        "account_id": ACCOUNT,
        "state": "active",
        "type": "service_instance",
        "extensions": {"backends": ["not_the_instance_backend_list"]},
    } | fields


def instances_response(resources, next_url=None):
    return {"resources": resources, "next_url": next_url, "rows_count": len(resources)}


def backend_responses(name, *, operational=True, queue=0):
    def property_(name, value, unit=""):
        return {"name": name, "value": value, "unit": unit, "date": "2026-12-11T00:00:00Z"}

    return {
        f"{BACKENDS_PATH}/{name}/configuration": {
            "backend_name": name,
            "backend_version": "1.0.0",
            "basis_gates": ["x", "cz", "rz"],
            "conditional": False,
            "coords": [[0, 0], [0, 1], [0, 2]],
            "coupling_map": [[2, 1], [1, 0], [0, 1]],
            "gates": [],
            "local": False,
            "memory": True,
            "n_qubits": 3,
            "online_date": "2026-12-10T00:00:00Z",
            "simulator": False,
            "supported_instructions": ["measure", "rz", "delay", "x"],
        },
        f"{BACKENDS_PATH}/{name}/properties": {
            "backend_name": name,
            "backend_version": "1.0.0",
            "last_update_date": "2026-12-11T00:00:00Z",
            "general": [],
            "gates": [
                {"gate": "rz", "name": "rz2", "qubits": [2], "parameters": []},
                {
                    "gate": "rz",
                    "name": "rz1",
                    "qubits": [1],
                    "parameters": [property_("gate_error", 0), property_("gate_length", 0, "ns")],
                },
                {
                    "gate": "x",
                    "name": "x0",
                    "qubits": [0],
                    "parameters": [property_("gate_error", 0.25)],
                },
            ],
            "qubits": [
                [property_("readout_error", 0)],
                [property_("T1", 2, "us")],
                [property_("readout_error", 0.125)],
            ],
        },
        f"{BACKENDS_PATH}/{name}/status": {
            "state": operational,
            "length_queue": queue,
            "status": "active" if operational else "offline",
            "message": "available" if operational else "unavailable",
            "backend_version": "1.0.0",
        },
    }


def capture_routes(resources, names, **overrides):
    routes = {
        RESOURCE_PATH: instances_response(resources),
        BACKENDS_PATH: {
            "devices": [
                {
                    "name": name,
                    "status": {"name": "online"},
                    "queue_length": 12,
                    "qubits": 3,
                    "is_simulator": False,
                    "instances": [CRN],
                }
                for name in names
            ],
        },
    }
    for name in names:
        routes.update(backend_responses(name))
    return routes | overrides


def mock_ibm(routes, *, selected=CRN, **client_options):
    requests = []

    def handle(request):
        requests.append(request)
        path = request.url.path
        assert request.url.scheme == "https"
        assert "cookie" not in request.headers
        assert "x-unrelated-secret" not in request.headers
        assert "leak" not in request.url.params
        if request.url.host == "iam.cloud.ibm.com":
            assert (request.method, path) == ("POST", "/identity/token")
            assert request.url.query == b""
            assert "authorization" not in request.headers
            assert "service-crn" not in request.headers
            assert request.headers["content-type"] == "application/x-www-form-urlencoded"
            assert parse_qs(request.content.decode()) == {
                "grant_type": ["urn:ibm:params:oauth:grant-type:apikey"],
                "apikey": [KEY],
            }
            return httpx.Response(200, json={"access_token": TOKEN, "token_type": "Bearer"})

        assert request.method == "GET"
        assert request.content == b""
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        assert KEY not in str(request.url)
        assert TOKEN not in str(request.url)
        if path == RESOURCE_PATH:
            assert request.url.host == "resource-controller.cloud.ibm.com"
            assert "service-crn" not in request.headers
            assert "ibm-api-version" not in request.headers
            if request.url.params.get("start") is None:
                assert request.url.params["resource_id"] == QUANTUM_SERVICE
                assert request.url.params["resource_plan_id"] == OPEN_PLAN
                assert request.url.params["state"] == "active"
        else:
            assert request.url.host == "quantum.cloud.ibm.com"
            assert request.headers["service-crn"] == selected
            assert request.headers["ibm-api-version"] == "2026-04-15"
            if path == BACKENDS_PATH:
                assert request.url.params["include_mocks"] == "false"
        route = routes.get(f"{path}?{request.url.params}", routes.get(path))
        assert route is not None, (request.method, request.url.host, path)
        if isinstance(route, httpx.Response):
            return route
        return httpx.Response(200, json=route)

    return httpx.Client(transport=httpx.MockTransport(handle), **client_options), requests


def test_capture_reads_only_ibm_metadata_and_preserves_measurement_axes():
    paid = instance_record(resource_plan_id="another-plan")
    other_service = instance_record(resource_id="another-service")
    inactive = instance_record(state="provisioning")
    european = instance_record(crn=CRN.replace("us-east", "eu-de"), region_id="eu-de")
    routes = capture_routes(
        [paid, other_service, inactive, european, instance_record()], ["ibm_beta", "ibm_alpha"]
    )
    routes.update(backend_responses("ibm_beta", operational=False, queue=None))
    routes[BACKENDS_PATH]["devices"].append({"name": "ibm_mock", "class": "mock"})
    client, requests = mock_ibm(
        routes,
        auth=("foreign-user", "foreign-password"),
        base_url="https://irrelevant.test/",
        cookies={"foreign-cookie": "foreign-password"},
        follow_redirects=True,
        headers={
            "service-crn": "foreign-crn",
            "x-unrelated-secret": "foreign-secret",
            "user-agent": "foreign-agent",
        },
        params={"leak": "foreign-password"},
    )
    started = datetime.now(UTC)
    with client:
        snapshot = capture_ibm_snapshot(KEY, client=client)

    assert started <= snapshot.captured_at <= datetime.now(UTC)
    assert tuple(item.name for item in snapshot.backends) == ("ibm_alpha", "ibm_beta")
    alpha, beta = snapshot.backends
    assert alpha.operational is True
    assert alpha.pending_jobs == 0
    assert beta.operational is False
    assert beta.pending_jobs is None
    assert alpha.num_qubits == 3
    assert alpha.coupling_map == ((0, 1), (1, 0), (2, 1))
    assert alpha.operations == ("cz", "delay", "measure", "rz", "x")
    assert alpha.readout_errors == (0, None, 0.125)
    assert alpha.rz_errors == (None, 0, None)
    assert {request.url.path for request in requests[3:]} == {
        f"{BACKENDS_PATH}/{backend_name}/{field}"
        for backend_name in ("ibm_alpha", "ibm_beta")
        for field in ("configuration", "properties", "status")
    }
    assert len(requests) == 9
    assert {request.headers.get("user-agent") for request in requests} == {"GrayBench"}
    assert all(
        value not in snapshot.model_dump_json() for value in (KEY, TOKEN, ACCOUNT, CRN, INSTANCE)
    )


@pytest.mark.parametrize("selector", ["second Open instance", SECOND_CRN])
def test_capture_selects_exact_name_or_crn_across_resource_pages(selector):
    routes = capture_routes([instance_record()], ["ibm_sample"])
    routes[RESOURCE_PATH]["next_url"] = f"{RESOURCE_PATH}?start=page-2&account_id={ACCOUNT}"
    routes[f"{RESOURCE_PATH}?start=page-2"] = instances_response(
        [instance_record(SECOND_CRN, "second Open instance")]
    )
    client, requests = mock_ibm(routes, selected=SECOND_CRN)
    with client:
        snapshot = capture_ibm_snapshot(KEY, client=client, instance=selector)

    assert tuple(item.name for item in snapshot.backends) == ("ibm_sample",)
    assert requests[2].url.query == b"start=page-2"


@pytest.mark.parametrize(
    ("resources", "selector", "issue"),
    [
        ([], None, "No active"),
        ([instance_record()], "not-the-instance", "No active"),
        ([instance_record(), instance_record(SECOND_CRN, "second")], None, "Multiple"),
        ([instance_record(), instance_record(SECOND_CRN)], INSTANCE, "Multiple"),
    ],
)
def test_capture_never_chooses_an_instance_without_a_unique_match(resources, selector, issue):
    client, requests = mock_ibm({RESOURCE_PATH: instances_response(resources)})
    with client, pytest.raises(IbmSnapshotError, match=issue) as failure:
        capture_ibm_snapshot(KEY, client=client, instance=selector)

    assert len(requests) == 2
    assert not any(value in str(failure.value) for value in (KEY, TOKEN, ACCOUNT, CRN, INSTANCE))


def test_capture_rejects_cross_origin_resource_pagination():
    urls = {
        RESOURCE_PATH: instances_response(
            [], "https://elsewhere.test/v2/resource_instances?start=2"
        )
    }
    client, requests = mock_ibm(urls)
    with client, pytest.raises(IbmSnapshotError, match="pagination"):
        capture_ibm_snapshot(KEY, client=client)

    assert len(requests) == 2


def test_capture_rejects_pagination_that_places_the_bearer_in_a_request_url():
    routes = {RESOURCE_PATH: instances_response([], f"{RESOURCE_PATH}?start={TOKEN}")}
    client, requests = mock_ibm(routes)
    with client, pytest.raises(IbmSnapshotError, match="pagination") as failure:
        capture_ibm_snapshot(KEY, client=client)

    assert len(requests) == 2
    assert TOKEN not in str(failure.value)


def test_capture_rejects_ambiguous_backend_listing_json():
    routes = capture_routes([instance_record()], [])
    routes[BACKENDS_PATH] = httpx.Response(
        200, content=b'{"devices":[{"name":"ibm_sample"}],"devices":[]}'
    )
    client, _ = mock_ibm(routes)
    with client, pytest.raises(IbmSnapshotError, match="backend list"):
        capture_ibm_snapshot(KEY, client=client)


def test_capture_stops_on_http_redirect_even_when_the_client_follows_redirects():
    response = httpx.Response(307, headers={"location": f"https://elsewhere.test/{ACCOUNT}"})
    client, requests = mock_ibm(
        {RESOURCE_PATH: instances_response([instance_record()]), BACKENDS_PATH: response},
        follow_redirects=True,
    )
    with client, pytest.raises(IbmSnapshotError, match="backend list.*307") as failure:
        capture_ibm_snapshot(KEY, client=client)

    assert len(requests) == 3
    assert ACCOUNT not in str(failure.value)


def test_capture_does_not_expose_error_body_or_redirect_location():
    response = httpx.Response(403, text=f"Forbidden {CRN} {TOKEN} {KEY}")
    client, _ = mock_ibm({RESOURCE_PATH: response})
    with client, pytest.raises(IbmSnapshotError, match="resource instances.*403") as failure:
        capture_ibm_snapshot(KEY, client=client)

    assert all(value not in str(failure.value) for value in (KEY, TOKEN, ACCOUNT, CRN))
    assert failure.value.__cause__ is None
    assert failure.value.__context__ is None


def test_capture_rejects_calibration_with_an_out_of_bounds_rz_axis():
    name = "ibm_sample"
    routes = capture_routes([instance_record()], [name])
    routes[f"{BACKENDS_PATH}/{name}/properties"]["gates"][0]["qubits"] = [3]
    client, _ = mock_ibm(routes)
    with client, pytest.raises(IbmSnapshotError, match="backend properties"):
        capture_ibm_snapshot(KEY, client=client)


def test_capture_accepts_the_string_rz_axis_from_the_openapi_schema():
    name = "ibm_sample"
    routes = capture_routes([instance_record()], [name])
    routes[f"{BACKENDS_PATH}/{name}/properties"]["gates"][1]["qubits"] = ["1"]
    client, _ = mock_ibm(routes)
    with client:
        snapshot = capture_ibm_snapshot(KEY, client=client)

    assert snapshot.backends[0].rz_errors == (None, 0, None)


def test_capture_sanitizes_malformed_status_with_no_operational_state():
    name = "ibm_sample"
    routes = capture_routes([instance_record()], [name])
    routes[f"{BACKENDS_PATH}/{name}/status"] = {"length_queue": 0, "message": CRN}
    client, _ = mock_ibm(routes)
    with client, pytest.raises(IbmSnapshotError, match="backend status") as failure:
        capture_ibm_snapshot(KEY, client=client)

    assert ACCOUNT not in str(failure.value)
    assert failure.value.__context__ is None


def test_capture_rejects_instance_account_echo_in_operation_names():
    name = "ibm_sample"
    routes = capture_routes([instance_record()], [name])
    routes[f"{BACKENDS_PATH}/{name}/configuration"]["supported_instructions"].append(ACCOUNT)
    client, _ = mock_ibm(routes)
    with client, pytest.raises(IbmSnapshotError) as failure:
        capture_ibm_snapshot(KEY, client=client)

    assert ACCOUNT not in str(failure.value)


def test_capture_refuses_client_hooks_that_can_replace_requests():
    def hook(request):
        pytest.fail("client hooks cannot receive the API key or instance credentials")

    client, requests = mock_ibm({}, event_hooks={"request": [hook]})
    with client, pytest.raises(IbmSnapshotError, match="hooks"):
        capture_ibm_snapshot(KEY, client=client)

    assert requests == []
