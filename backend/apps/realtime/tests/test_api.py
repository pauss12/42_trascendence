import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from redis.exceptions import ConnectionError as RedisConnectionError

from apps.realtime import access, presence, timeout
from apps.realtime.timeout import TimeoutClaimResult

User = get_user_model()


@pytest.fixture
def auth_client(db):
    user = User.objects.create_user(
        id=10, email="api_player@test.dev", username="api_p1", password="password123"
    )
    client = Client()
    client.force_login(user)
    return client, user


@pytest.mark.django_db
def test_claim_timeout_unauthenticated_returns_401():
    """Unauthenticated claim request is rejected with 401."""
    client = Client()
    response = client.post("/api/realtime/matches/1/claim-timeout/")
    assert response.status_code == 401
    assert response.json() == {"detail": "Unauthorized"}


@pytest.mark.django_db
def test_claim_timeout_enforces_csrf_on_post(auth_client):
    """Mutating claim-timeout endpoint enforces CSRF verification."""
    client, user = auth_client
    csrf_client = Client(enforce_csrf_checks=True)
    csrf_client.force_login(user)
    response = csrf_client.post("/api/realtime/matches/1/claim-timeout/")
    assert response.status_code == 403


@pytest.mark.django_db
def test_claim_timeout_success_returns_200(auth_client, monkeypatch):
    """Valid timeout claim awards victory and returns 200 with result."""
    client, user = auth_client
    monkeypatch.setattr(
        timeout,
        "claim_timeout",
        lambda match_id, claimant_id: TimeoutClaimResult(
            winner="PLAYER_1", winner_id=10, finish_reason="TIMEOUT", version=5
        ),
    )

    response = client.post("/api/realtime/matches/1/claim-timeout/")
    assert response.status_code == 200
    assert response.json() == {
        "match_id": 1,
        "winner": "PLAYER_1",
        "winner_id": 10,
        "finish_reason": "TIMEOUT",
        "version": 5,
    }


@pytest.mark.django_db
@pytest.mark.parametrize("code", ["GRACE_PERIOD_RUNNING", "OPPONENT_ONLINE"])
def test_claim_timeout_reports_normal_status(auth_client, monkeypatch, code):
    client, _ = auth_client

    def mock_early_claim(match_id, claimant_id):
        if code == "GRACE_PERIOD_RUNNING":
            raise timeout.GracePeriodRunningError(seconds_left=42)
        raise timeout.OpponentOnlineError("Opponent is currently online")

    monkeypatch.setattr(timeout, "claim_timeout", mock_early_claim)

    response = client.post("/api/realtime/matches/1/claim-timeout/")
    assert response.status_code == 200
    data = response.json()
    assert data["seconds_left"] == (42 if code == "GRACE_PERIOD_RUNNING" else 0)
    assert data["code"] == code


@pytest.mark.django_db
def test_get_presence_unauthenticated_returns_401():
    """Unauthenticated presence query is rejected with 401."""
    client = Client()
    response = client.get("/api/realtime/matches/1/presence/10/")
    assert response.status_code == 401
    assert response.json() == {"detail": "Unauthorized"}


@pytest.mark.django_db
def test_get_presence_authenticated_returns_200(auth_client, monkeypatch):
    """Authorized player queries presence and receives 200."""
    client, user = auth_client
    monkeypatch.setattr(presence, "is_online_sync", lambda m, u: True)

    response = client.get("/api/realtime/matches/1/presence/10/")
    assert response.status_code == 200
    assert response.json() == {
        "match_id": 1,
        "user_id": 10,
        "is_online": True,
    }


@pytest.mark.django_db
def test_get_presence_match_not_found_returns_404(auth_client, monkeypatch):
    """Querying presence on a non-existent match returns 404."""
    client, user = auth_client
    monkeypatch.setattr(access, "resolve", lambda m, u: None)

    response = client.get("/api/realtime/matches/999/presence/10/")
    assert response.status_code == 404
    assert response.json()["code"] == "MATCH_NOT_FOUND"


@pytest.mark.django_db
def test_get_presence_forbidden_match_returns_403(auth_client, monkeypatch):
    """Querying presence on an unwatchable match returns 403."""
    client, user = auth_client
    monkeypatch.setattr(
        access, "resolve", lambda m, u: access.ConnectionInfo("SPECTATOR", 1, False)
    )

    response = client.get("/api/realtime/matches/1/presence/10/")
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"


@pytest.mark.django_db
def test_get_presence_redis_error_returns_503(auth_client, monkeypatch):
    """When Redis is unavailable, presence endpoint fails closed with 503."""
    client, user = auth_client

    def broken_presence(m, u):
        raise RedisConnectionError("Redis connection lost")

    monkeypatch.setattr(presence, "is_online_sync", broken_presence)

    response = client.get("/api/realtime/matches/1/presence/10/")
    assert response.status_code == 503
    assert response.json()["code"] == "SERVICE_UNAVAILABLE"


@pytest.mark.django_db
def test_get_presence_non_player_returns_404(auth_client, monkeypatch):
    """Querying presence for a user who is not a player returns 404 PLAYER_NOT_FOUND."""
    client, user = auth_client

    def selective_resolve(match_id, user_id):
        if user_id == 10:
            return access.ConnectionInfo("PLAYER_1", 1, True)
        return access.ConnectionInfo("SPECTATOR", 1, True)

    monkeypatch.setattr(access, "resolve", selective_resolve)

    response = client.get("/api/realtime/matches/1/presence/99/")
    assert response.status_code == 404
    assert response.json()["code"] == "PLAYER_NOT_FOUND"
