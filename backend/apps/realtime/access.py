import logging
from dataclasses import dataclass

from django.db import transaction
from django.utils import timezone
from redis.exceptions import RedisError

from apps.game.models import Match

from . import expiry, notify, presence

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ConnectionInfo:
    role: str
    version: int
    watchable: bool
    seconds_left: float | None = None


def resolve(match_id: int, user_id: int) -> ConnectionInfo | None:
    """Resolve user role and authorization for a given match."""
    try:
        match = Match.objects.get(pk=match_id)
    except Match.DoesNotExist:
        return None

    if user_id == match.player1_id:
        role = Match.Side.PLAYER_1
    elif user_id == match.player2_id:
        role = Match.Side.PLAYER_2
    else:
        role = "SPECTATOR"

    watchable = not match.is_vs_ai and (
        role in (Match.Side.PLAYER_1, Match.Side.PLAYER_2)
        or match.status == Match.Status.IN_PROGRESS
    )

    return ConnectionInfo(
        role=role,
        version=match.version,
        watchable=watchable,
        seconds_left=expiry.seconds_left(match),
    )


def mark_disconnected(match_id: int, user_id: int) -> bool:
    """Record player disconnected timestamp under row lock if verified offline."""
    with transaction.atomic():
        try:
            match = Match.objects.select_for_update().get(pk=match_id)
        except Match.DoesNotExist:
            return False

        if match.status not in (
            Match.Status.PLACING_SHIPS,
            Match.Status.IN_PROGRESS,
        ):
            return False

        if match.is_vs_ai:
            return False

        try:
            if presence.is_online_sync(match_id, user_id):
                return False
        except RedisError:
            logger.warning(
                "Redis presence check failed during mark_disconnected",
                extra={"match_id": match_id, "user_id": user_id},
            )
            return False

        now = timezone.now()
        updated = False

        if user_id == match.player1_id and match.player1_disconnected_at is None:
            match.player1_disconnected_at = now
            updated = True
        elif user_id == match.player2_id and match.player2_disconnected_at is None:
            match.player2_disconnected_at = now
            updated = True

        if updated:
            match.version += 1
            match.save(
                update_fields=["player1_disconnected_at", "player2_disconnected_at", "version"]
            )
            notify.notify_match_updated(match_id, match.version)
            return True

    return False


def mark_reconnected(match_id: int, user_id: int) -> bool:
    """Clear pending player disconnect timestamp and bump version."""
    with transaction.atomic():
        try:
            match = Match.objects.select_for_update().get(pk=match_id)
        except Match.DoesNotExist:
            return False

        cleared = False
        if user_id == match.player1_id and match.player1_disconnected_at is not None:
            match.player1_disconnected_at = None
            cleared = True
        elif user_id == match.player2_id and match.player2_disconnected_at is not None:
            match.player2_disconnected_at = None
            cleared = True

        if cleared:
            match.version += 1
            match.save(
                update_fields=["player1_disconnected_at", "player2_disconnected_at", "version"]
            )
            notify.notify_match_updated(match_id, match.version)
            return True

    return False
