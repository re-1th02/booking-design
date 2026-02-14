"""Fixtures for platform API tests (run against live server)."""
import os
import pytest
import httpx

# Load .env so ADMIN_TOKEN / API_BASE_URL match the server (e.g. docker-compose or local)
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Base URL of the running API (e.g. http://localhost:8000)
API_BASE_URL = os.environ.get("API_BASE_URL", "http://localhost:8000")


@pytest.fixture(scope="module")
def base_url():
    """Base URL for the running platform."""
    return API_BASE_URL.rstrip("/")


@pytest.fixture(scope="module")
def http_client(base_url):
    """HTTP client for API calls; 10s timeout."""
    with httpx.Client(base_url=base_url, timeout=10.0) as client:
        yield client


@pytest.fixture
def auth_headers(http_client):
    """
    Obtain auth headers by registering and logging in.
    Use when tests need an authenticated user (fresh each test).
    """
    username = f"platformtest_{os.urandom(4).hex()}"
    email = f"{username}@platformtest.example.com"
    password = "PlatformTestPass123"
    # Register
    r = http_client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "full_name": "Platform Test User",
        },
    )
    if r.status_code != 200:
        pytest.skip(f"Register failed: {r.status_code} {r.text}")
    # Login
    r = http_client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    if r.status_code != 200:
        pytest.skip(f"Login failed: {r.status_code} {r.text}")
    data = r.json()
    token = data.get("data", {}).get("access_token")
    if not token:
        pytest.skip("No access_token in login response")
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def admin_headers():
    """Admin Bearer token from env or .env (must match server ADMIN_TOKEN)."""
    token = os.environ.get("ADMIN_TOKEN", "change-me-admin-token")
    return {"Authorization": f"Bearer {token}"}


def register_and_login(http_client, username_suffix: str, password: str = "LiveWorkflow123"):
    """Register a user, login, return (headers, username)."""
    username = f"live_{username_suffix}_{os.urandom(3).hex()}"
    email = f"{username}@live.example.com"
    r = http_client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": email,
            "password": password,
            "full_name": f"Live User {username_suffix}",
        },
    )
    if r.status_code != 200:
        raise RuntimeError(f"Register failed: {r.status_code} {r.text}")
    token = r.json().get("data", {}).get("access_token")
    if not token:
        raise RuntimeError("No access_token in register response")
    return {"Authorization": f"Bearer {token}"}, username


@pytest.fixture
def three_users(http_client):
    """Register and return auth headers for 3 distinct users: list of (headers, username)."""
    return [
        register_and_login(http_client, "1"),
        register_and_login(http_client, "2"),
        register_and_login(http_client, "3"),
    ]
