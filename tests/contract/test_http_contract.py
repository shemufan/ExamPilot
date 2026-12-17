"""ExamPilot v2.0 (OpenAPI 3.1) vs FastAPI, plus shared examples. No DB or LLM."""

import json
import re
from copy import deepcopy
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError

from app.application.schemas.api import generated
from app.entrypoints.api.dependencies import get_login_service
from app.entrypoints.api.main import create_app

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures"
SPEC = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text(encoding="utf-8"))
CASES = json.loads((FIXTURES / "http.json").read_text(encoding="utf-8"))
# Existing documentation gaps in 00aad303. An owner can close a gap without breaking CI.
GAPS = json.loads((FIXTURES / "missing-error-statuses.json").read_text(encoding="utf-8"))
HEALTH = {("get", "/api/health"), ("get", "/api/health/db")}


def operations(doc):
    return {
        (method, path): op
        for path, item in doc["paths"].items()
        for method, op in item.items()
        if method in {"get", "post", "put", "patch", "delete", "head", "options", "trace"}
    }


EXPECTED = operations(SPEC)


@pytest.fixture(scope="module")
def live():
    return create_app().openapi()


def resolve(doc, value):
    if "$ref" not in value:
        return value
    section, name = value["$ref"].removeprefix("#/components/").split("/")
    return doc["components"][section][name]


def parameters(doc, op):
    result = {}
    for entry in op.get("parameters", []):
        param = resolve(doc, entry)
        name = param["name"]
        if param["in"] == "header":
            name = name.lower()
        result[param["in"], name] = param.get("required", False)
    return result


def field_shape(doc, field):
    """Compare structural constraints, independent of Pydantic subclass names and titles."""
    schema = resolve(doc, field)
    variants = schema.get("oneOf") or schema.get("anyOf")
    if variants:
        return frozenset(field_shape(doc, variant) for variant in variants)
    return (
        schema.get("type"),
        schema.get("format"),
        schema.get("pattern"),
        schema.get("additionalProperties") is False,
        schema.get("const"),
        frozenset(schema.get("enum", [])),
        schema.get("minimum"),
        schema.get("maximum"),
        schema.get("minLength", 0),
        schema.get("maxLength"),
        schema.get("minItems", 0),
        schema.get("maxItems"),
        field_shape(doc, schema["items"]) if "items" in schema else None,
        frozenset(schema.get("required", [])),
        frozenset((k, field_shape(doc, v)) for k, v in schema.get("properties", {}).items()),
    )


def body_shape(doc, entry):
    return {
        mime: field_shape(doc, media.get("schema", {}))
        for mime, media in resolve(doc, entry).get("content", {}).items()
    }


def test_business_routes_and_operation_ids(live):
    actual = operations(live)
    assert actual.keys() - HEALTH == EXPECTED.keys()
    ids = [op["operationId"] for op in EXPECTED.values()]
    assert len(ids) == len(set(ids))
    assert GAPS.keys() <= set(ids)
    for codes in GAPS.values():
        assert set(codes) <= {"400", "404", "422", "429"}


@pytest.mark.parametrize("route", EXPECTED, ids=[op["operationId"] for op in EXPECTED.values()])
def test_http_operation(route, live):
    expected = EXPECTED[route]
    actual = operations(live)[route]
    op_id = expected["operationId"]
    assert actual["operationId"] == op_id
    assert parameters(live, actual) == parameters(SPEC, expected)
    request = expected.get("requestBody", {})
    registered = actual.get("requestBody", {})
    assert registered.get("required", False) == request.get("required", False)
    assert body_shape(live, registered) == body_shape(SPEC, request)
    wanted, found = expected["responses"], actual["responses"]
    assert not found.keys() - wanted.keys()
    assert wanted.keys() - found.keys() <= set(GAPS.get(op_id, []))
    for status, response in found.items():
        assert body_shape(live, response) == body_shape(SPEC, wanted[status]), status


def validate_sample(body, value):
    schema = body["content"]["application/json"]["schema"]
    name = schema["$ref"].split("/")[-1]
    return TypeAdapter(getattr(generated, name)).validate_json(json.dumps(value))


@pytest.mark.parametrize("name", CASES)
def test_shared_http_example(name):
    case = CASES[name]
    (method, path), op = next(
        item for item in EXPECTED.items() if item[1]["operationId"] == case["operation"]
    )
    assert case["method"] == method.upper()
    assert re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", path), case["path"])
    headers = {
        key
        for (location, key), required in parameters(SPEC, op).items()
        if location == "header" and required
    }
    # Origin is supplied by the browser and CSRF by the session adapter.
    assert {key.lower() for key in case.get("headers", {})} == headers - {"origin", "x-csrf-token"}
    assert ("request" in case) == ("requestBody" in op)
    if "request" in case:
        validate_sample(op["requestBody"], case["request"])
    response = resolve(SPEC, op["responses"][str(case["status"])])
    validate_sample(response, case["response"])
    if case["status"] >= 400:
        assert case["response"]["error"]["code"] in response["x-error-codes"]


@pytest.mark.parametrize(
    ("case", "field"),
    [
        ("preview", "counts.submissions"),
        ("preview", "affectedTaskKeys"),
        ("delete", "counts.submissions"),
        ("delete", "inputRevision"),
        ("delete", "planImpact"),
    ],
)
def test_incomplete_deletion_example_is_invalid(case, field):
    example = CASES[case]
    payload = deepcopy(example["response"])
    parent = payload
    *segments, key = field.split(".")
    for segment in segments:
        parent = parent[segment]
    del parent[key]
    operation = next(op for op in EXPECTED.values() if op["operationId"] == example["operation"])
    with pytest.raises(ValidationError) as exc:
        validate_sample(operation["responses"]["200"], payload)
    assert (tuple(field.split(".")), "missing") in [
        (error["loc"], error["type"]) for error in exc.value.errors()
    ]


@pytest.mark.parametrize("field", ["id", "status", "questionCount", "submissionId"])
def test_retake_summary_requires_complete_fields(field):
    example = CASES["retake"]
    payload = deepcopy(example["response"])
    del payload[field]
    operation = next(op for op in EXPECTED.values() if op["operationId"] == example["operation"])
    with pytest.raises(ValidationError) as exc:
        validate_sample(operation["responses"]["200"], payload)
    assert ((field,), "missing") in [(error["loc"], error["type"]) for error in exc.value.errors()]


def test_short_username_hits_http_validation_before_login():
    app = create_app()
    # Resolve the service without starting a database. A valid request would call login().
    app.dependency_overrides[get_login_service] = object
    origin = "https://qa.example"
    client = TestClient(app, base_url=origin, client=("192.0.2.10", 50000))
    case = CASES["login"]
    result = client.post(
        case["path"], json={**case["request"], "username": "s1"}, headers={"Origin": origin}
    )
    assert result.status_code == 422, result.text
    response = resolve(SPEC, EXPECTED["post", case["path"]]["responses"]["422"])
    error = validate_sample(response, result.json()).error
    assert error.code == "INVALID_INPUT"
    assert error.request_id == result.headers["X-Request-Id"]


@pytest.mark.parametrize("count", [1, 10, 20])
def test_diagnostic_question_count(count):
    payload = {**CASES["diagnostic"]["request"], "questionCount": count}
    assert generated.AssessmentCreateRequest.model_validate(payload).question_count == count
    del payload["questionCount"]
    assert generated.AssessmentCreateRequest.model_validate(payload).question_count == 10


@pytest.mark.parametrize("count", [0, 21])
def test_out_of_range_diagnostic_question_count(count):
    payload = {**CASES["diagnostic"]["request"], "questionCount": count}
    with pytest.raises(ValidationError) as exc:
        generated.AssessmentCreateRequest.model_validate(payload)
    assert exc.value.errors()[0]["loc"] == ("questionCount",)
