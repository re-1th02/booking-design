"""E2E: health and root endpoints."""
import pytest
from fastapi.testclient import TestClient
from main import app


@pytest.fixture
def client():
    return TestClient(app)


def test_health_returns_200(client: TestClient):
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "environment" in data


def test_root_returns_api_info(client: TestClient):
    response = client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["message"] == "Flight Booking System API"
    assert data["version"] == "1.0.0"
    assert data["docs"] == "/docs"


def test_docs_available(client: TestClient):
    response = client.get("/docs")
    assert response.status_code == 200
