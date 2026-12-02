import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def test_app():
    test_app = FastAPI()

    # Reuse the exception handlers registered in the main application.
    for exception_type, handler in app.exception_handlers.items():
        test_app.add_exception_handler(exception_type, handler)

    @test_app.get("/validation")
    def validation_endpoint(required_value: int):
        return {"value": required_value}

    @test_app.get("/unexpected")
    def unexpected_endpoint():
        raise RuntimeError("Sensitive internal database details")

    @test_app.get("/safe-http-error")
    def safe_http_error_endpoint():
        raise HTTPException(
            status_code=502,
            detail="The document question-answering service failed.",
        )

    return test_app


def test_validation_error_returns_safe_response(test_app):
    client = TestClient(test_app)

    response = client.get("/validation")

    assert response.status_code == 422

    body = response.json()
    assert "detail" in body
    assert isinstance(body["detail"], list)

    # Internal request input must not be exposed.
    assert "input" not in body["detail"][0]


def test_unexpected_exception_returns_generic_500(test_app):
    client = TestClient(
        test_app,
        raise_server_exceptions=False,
    )

    response = client.get("/unexpected")

    assert response.status_code == 500
    assert response.json() == {
    "detail": "An unexpected server error occurred."
}

    # Internal exception details must not reach the client.
    assert "Sensitive internal database details" not in response.text


def test_safe_http_exception_preserves_502_detail(test_app):
    client = TestClient(test_app)

    response = client.get("/safe-http-error")

    assert response.status_code == 502
    assert response.json() == {
        "detail": "The document question-answering service failed."
    }