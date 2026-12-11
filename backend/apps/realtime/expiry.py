"""Hard time limit for remote matches: no winner in MATCH_MAX_SECONDS, no match."""

from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.game.models import Match

from . import notify

EXPIRED = "EXPIRED"
ACTIVE = (Match.Status.PLACING_SHIPS, Match.Status.IN_PROGRESS)


@dataclass(frozen=True)
class ExpiryState:
    expired: bool
    version: int
    seconds_left: float | None


def cutoff():
    """Matches started at or before this moment are over the limit."""
    return timezone.now() - timedelta(seconds=settings.REALTIME["MATCH_MAX_SECONDS"])


def is_expired(match: Match) -> bool:
    return match.status == Match.Status.CANCELLED and match.finish_reason == EXPIRED


def seconds_left(match: Match) -> float | None:
    if is_expired(match):
        return 0.0
    if match.started_at is None or match.status not in ACTIVE:
        return None
    return max(0.0, (match.started_at - cutoff()).total_seconds())


def is_overdue(match: Match) -> bool:
    """Still active in the database, but past its deadline."""
    return match.status in ACTIVE and seconds_left(match) == 0.0


def _state(match: Match) -> ExpiryState:
    return ExpiryState(is_expired(match), match.version, seconds_left(match))


def expire_if_due(match_id: int) -> ExpiryState | None:
    """Cancel the match if its time is up. Idempotent: any number of callers may race."""
    match = Match.objects.filter(pk=match_id).first()
    if match is None:
        return None
    if not is_overdue(match):
        return _state(match)

    with transaction.atomic():
        match = Match.objects.select_for_update().filter(pk=match_id).first()
        if match is None:
            return None
        if is_overdue(match):
            match.status = Match.Status.CANCELLED
            match.finish_reason = EXPIRED
            match.version += 1
            match.save(update_fields=["status", "finish_reason", "version"])
            notify.notify_match_expired(match_id, match.version)
    return _state(match)
