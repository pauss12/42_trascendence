from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from redis.exceptions import ConnectionError as RedisConnectionError

from apps.game.models import Match
from apps.realtime import access, presence
from apps.realtime.timeout import (
    ForbiddenError,
    GracePeriodRunningError,
    MatchNotActiveError,
    MatchNotFoundError,
    OpponentOnlineError,
    ServiceUnavailableError,
    claim_timeout,
)

User = get_user_model()


@pytest.fixture
def match_env(db, monkeypatch):
    p1 = User.objects.create_user(
        username="p1_timeout", email="p1_timeout@test.com", password="password"
    )
    p2 = User.objects.create_user(
        username="p2_timeout", email="p2_timeout@test.com", password="password"
    )
    match = Match.objects.create(
        player1=p1,
        player2=p2,
        status=Match.Status.IN_PROGRESS,
        is_vs_ai=False,
        difficulty="",
        board_size=10,
        fleet_spec=[],
        ai_fleet=[],
        turn_number=1,
        version=1,
    )
    monkeypatch.setattr(presence, "is_online_sync", lambda m, u: False)
    return match


@pytest.mark.django_db(transaction=True)
def test_mark_disconnected_sets_timestamp_and_bumps_version(match_env):
    """Player 1 disconnects on active match: timestamp set and version bumped."""
    match = match_env
    assert match.player1_disconnected_at is None
    assert match.version == 1

    marked = access.mark_disconnected(match_id=match.pk, user_id=match.player1_id)
    assert marked is True
    match.refresh_from_db()
    assert match.player1_disconnected_at is not None
    assert match.version == 2


@pytest.mark.django_db(transaction=True)
def test_mark_disconnected_aborts_when_user_online(match_env, monkeypatch):
    """If player is online in Redis, mark_disconnected aborts without writing timestamp."""
    match = match_env
    monkeypatch.setattr(presence, "is_online_sync", lambda m, u: True)

    marked = access.mark_disconnected(match_id=match.pk, user_id=match.player1_id)
    assert marked is False
    match.refresh_from_db()
    assert match.player1_disconnected_at is None
    assert match.version == 1


@pytest.mark.django_db(transaction=True)
def test_mark_reconnected_clears_timestamp_and_bumps_version(match_env):
    """Player 1 reconnects: timestamp cleared and version bumped."""
    match = match_env
    match.player1_disconnected_at = timezone.now()
    match.version = 2
    match.save()

    cleared = access.mark_reconnected(match_id=match.pk, user_id=match.player1_id)
    assert cleared is True
    match.refresh_from_db()
    assert match.player1_disconnected_at is None
    assert match.version == 3


@pytest.mark.django_db(transaction=True)
def test_disconnect_on_inactive_match_ignored(match_env):
    """Disconnect during WAITING_FOR_OPPONENT: no timestamp set."""
    match = match_env
    match.status = Match.Status.WAITING_FOR_OPPONENT
    match.save()

    marked = access.mark_disconnected(match_id=match.pk, user_id=match.player1_id)
    assert marked is False
    match.refresh_from_db()
    assert match.player1_disconnected_at is None


@pytest.mark.django_db(transaction=True)
def test_claim_at_under_60s_raises_grace_period_running(match_env, monkeypatch):
    """Claim at 30s offline raises GracePeriodRunningError with seconds_left."""
    match = match_env
    match.player2_disconnected_at = timezone.now() - timedelta(seconds=30)
    match.save()
    monkeypatch.setattr(presence, "is_online_sync", lambda m, u: False)

    with pytest.raises(GracePeriodRunningError) as exc_info:
        claim_timeout(match_id=match.pk, claimant_id=match.player1_id)

    assert exc_info.value.seconds_left <= 30


@pytest.mark.django_db(transaction=True)
def test_claim_at_over_60s_awards_victory(match_env, monkeypatch):
    """Claim at 65s offline awards victory by TIMEOUT to Player 1."""
    match = match_env
    match.player2_disconnected_at = timezone.now() - timedelta(seconds=65)
    match.save()
    monkeypatch.setattr(presence, "is_online_sync", lambda m, u: False)

    result = claim_timeout(match_id=match.pk, claimant_id=match.player1_id)
    assert result.winner == Match.Side.PLAYER_1
    assert result.winner_id == match.player1_id
    assert result.finish_reason == "TIMEOUT"
    match.refresh_from_db()
    assert match.status == Match.Status.FINISHED
    assert match.version == 2


@pytest.mark.django_db(transaction=True)
def test_claim_while_opponent_online_raises_error(match_env, monkeypatch):
    """Claim while opponent is online in Redis raises OpponentOnlineError."""
    match = match_env
    match.player2_disconnected_at = timezone.now() - timedelta(seconds=70)
    match.save()
    monkeypatch.setattr(presence, "is_online_sync", lambda m, u: True)

    with pytest.raises(OpponentOnlineError):
        claim_timeout(match_id=match.pk, claimant_id=match.player1_id)


@pytest.mark.django_db(transaction=True)
def test_claim_when_disconnected_at_null_starts_clock(match_env, monkeypatch):
    """Opponent offline but disconnected_at is None starts grace clock."""
    match = match_env
    assert match.player2_disconnected_at is None
    monkeypatch.setattr(presence, "is_online_sync", lambda m, u: False)

    with pytest.raises(GracePeriodRunningError) as exc:
        claim_timeout(match_id=match.pk, claimant_id=match.player1_id)

    assert exc.value.seconds_left == 60
    assert exc.value.code == "GRACE_PERIOD_RUNNING"
    match.refresh_from_db()
    assert match.player2_disconnected_at is not None
    assert match.version == 2


@pytest.mark.django_db(transaction=True)
def test_claim_by_spectator_raises_forbidden(match_env):
    """Claim by non-player raises ForbiddenError."""
    match = match_env
    with pytest.raises(ForbiddenError):
        claim_timeout(match_id=match.pk, claimant_id=99999)


@pytest.mark.django_db(transaction=True)
def test_claim_when_redis_unavailable_raises_service_unavailable(match_env, monkeypatch):
    """If Redis fails during presence check, fail-closed with ServiceUnavailableError."""
    match = match_env
    match.player2_disconnected_at = timezone.now() - timedelta(seconds=70)
    match.save()

    def broken_redis(m, u):
        raise RedisConnectionError("Cannot reach Redis")

    monkeypatch.setattr(presence, "is_online_sync", broken_redis)

    with pytest.raises(ServiceUnavailableError):
        claim_timeout(match_id=match.pk, claimant_id=match.player1_id)

    match.refresh_from_db()
    assert match.status == Match.Status.IN_PROGRESS


@pytest.mark.django_db(transaction=True)
def test_parallel_claims_second_claim_raises_not_active(match_env, monkeypatch):
    """After first claim finishes the match, second claim raises MatchNotActiveError."""
    match = match_env
    match.player2_disconnected_at = timezone.now() - timedelta(seconds=70)
    match.save()
    monkeypatch.setattr(presence, "is_online_sync", lambda m, u: False)

    result = claim_timeout(match_id=match.pk, claimant_id=match.player1_id)
    assert result.finish_reason == "TIMEOUT"
    match.refresh_from_db()
    assert match.status == Match.Status.FINISHED

    with pytest.raises(MatchNotActiveError):
        claim_timeout(match_id=match.pk, claimant_id=match.player1_id)


@pytest.mark.django_db(transaction=True)
def test_claim_against_ai_match_is_rejected(match_env):
    """Timeout claim against AI match is rejected."""
    match = match_env
    ai_match = Match.objects.create(
        player1=match.player1,
        player2=None,
        is_vs_ai=True,
        status=Match.Status.IN_PROGRESS,
        difficulty="medium",
        board_size=10,
        fleet_spec=[],
        ai_fleet=[],
    )

    with pytest.raises(MatchNotActiveError) as exc:
        claim_timeout(match_id=ai_match.pk, claimant_id=match.player1_id)

    assert exc.value.code == "MATCH_NOT_ACTIVE"
    assert "Timeout claims are not available against the AI" in str(exc.value)


def test_claim_error_codes_are_machine_readable():
    """Claim exceptions expose standard machine-readable codes for REST/WebSockets."""
    assert MatchNotFoundError("").code == "MATCH_NOT_FOUND"
    assert ForbiddenError("").code == "FORBIDDEN"
    assert MatchNotActiveError("").code == "MATCH_NOT_ACTIVE"
    assert OpponentOnlineError("").code == "OPPONENT_ONLINE"
    assert GracePeriodRunningError(10).code == "GRACE_PERIOD_RUNNING"
    assert ServiceUnavailableError("").code == "SERVICE_UNAVAILABLE"


@pytest.mark.django_db(transaction=True)
def test_claim_when_opponent_online_with_stale_timestamp_heals_clock(match_env, monkeypatch):
    """Claiming while opponent online clears stale disconnected_at."""
    match = match_env
    match.player2_disconnected_at = timezone.now() - timedelta(seconds=30)
    match.save()
    monkeypatch.setattr(presence, "is_online_sync", lambda m, u: True)

    with pytest.raises(OpponentOnlineError):
        claim_timeout(match_id=match.pk, claimant_id=match.player1_id)

    match.refresh_from_db()
    assert match.player2_disconnected_at is None
    assert match.version == 2
