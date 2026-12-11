import math
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone
from redis.exceptions import RedisError

from apps.game.models import Match

from . import expiry, notify, presence

RECONNECT_GRACE_SECONDS = 60


class ClaimError(Exception):
    code: str = "CLAIM_ERROR"


class MatchNotFoundError(ClaimError):
    code = "MATCH_NOT_FOUND"


class ForbiddenError(ClaimError):
    code = "FORBIDDEN"


class MatchNotActiveError(ClaimError):
    code = "MATCH_NOT_ACTIVE"


class OpponentOnlineError(ClaimError):
    code = "OPPONENT_ONLINE"


class GracePeriodRunningError(ClaimError):
    code = "GRACE_PERIOD_RUNNING"

    def __init__(self, seconds_left: int):
        self.seconds_left = max(1, int(seconds_left))
        super().__init__(f"Opponent grace period running: {self.seconds_left}s remaining")


class ServiceUnavailableError(ClaimError):
    code = "SERVICE_UNAVAILABLE"


@dataclass(frozen=True)
class TimeoutClaimResult:
    winner: str
    finish_reason: str
    version: int
    winner_id: int | None = None


def claim_timeout(match_id: int, claimant_id: int) -> TimeoutClaimResult:
    """Evaluates timeout deadline under row lock and awards victory if offline >= 60s."""
    with transaction.atomic():
        try:
            match = Match.objects.select_for_update().get(pk=match_id)
        except Match.DoesNotExist as exc:
            raise MatchNotFoundError(f"Match {match_id} not found") from exc

        p1_id = match.player1_id
        p2_id = match.player2_id
        if claimant_id not in (p1_id, p2_id):
            raise ForbiddenError("Only match players can claim a timeout victory")

        if match.status not in (Match.Status.PLACING_SHIPS, Match.Status.IN_PROGRESS):
            raise MatchNotActiveError(f"Cannot claim timeout on match in status {match.status}")

        if expiry.is_overdue(match):
            raise MatchNotActiveError("The match reached its time limit")

        if claimant_id == p1_id:
            opponent_id = p2_id
            opp_disconnected_at = match.player2_disconnected_at
            opp_field = "player2_disconnected_at"
        else:
            opponent_id = p1_id
            opp_disconnected_at = match.player1_disconnected_at
            opp_field = "player1_disconnected_at"

        if opponent_id is None or match.is_vs_ai:
            raise MatchNotActiveError("Timeout claims are not available against the AI")

        try:
            opp_online = presence.is_online_sync(match_id, opponent_id)
        except RedisError as exc:
            raise ServiceUnavailableError(
                "Cannot verify opponent presence: Redis unavailable"
            ) from exc

        now = timezone.now()

        if opp_online:
            if opp_disconnected_at is not None:
                if claimant_id == p1_id:
                    match.player2_disconnected_at = None
                else:
                    match.player1_disconnected_at = None
                match.version += 1
                match.save(update_fields=[opp_field, "version"])
                notify.notify_match_updated(match_id, match.version)
            outcome = ("opponent_online", None)
        elif opp_disconnected_at is None:
            if claimant_id == p1_id:
                match.player2_disconnected_at = now
            else:
                match.player1_disconnected_at = now
            match.version += 1
            match.save(update_fields=[opp_field, "version"])
            notify.notify_match_updated(match_id, match.version)
            outcome = ("grace", RECONNECT_GRACE_SECONDS)
        else:
            elapsed = (now - opp_disconnected_at).total_seconds()
            if elapsed < RECONNECT_GRACE_SECONDS:
                seconds_left = max(1, math.ceil(RECONNECT_GRACE_SECONDS - elapsed))
                outcome = ("grace", seconds_left)
            else:
                winner_side = Match.Side.PLAYER_1 if claimant_id == p1_id else Match.Side.PLAYER_2
                match.status = Match.Status.FINISHED
                match.winner = winner_side
                match.finish_reason = "TIMEOUT"
                match.version += 1
                match.save(update_fields=["status", "winner", "finish_reason", "version"])
                notify.notify_match_updated(match_id, match.version)
                outcome = (
                    "won",
                    TimeoutClaimResult(
                        winner=winner_side,
                        finish_reason="TIMEOUT",
                        version=match.version,
                        winner_id=claimant_id,
                    ),
                )

    if outcome[0] == "opponent_online":
        raise OpponentOnlineError("Opponent is currently online")
    if outcome[0] == "grace":
        raise GracePeriodRunningError(seconds_left=outcome[1])

    return outcome[1]
