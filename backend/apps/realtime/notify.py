import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

logger = logging.getLogger(__name__)


def group_name(match_id: int) -> str:
    """Canonical Redis group name for a match."""
    return f"match_{match_id}"


def _send(match_id: int, event: dict) -> None:
    """Best-effort broadcast to the channel layer group."""
    try:
        channel_layer = get_channel_layer()
        if channel_layer is not None:
            async_to_sync(channel_layer.group_send)(group_name(match_id), event)
    except Exception:
        logger.exception(
            "Realtime broadcast failed for match %s", match_id, extra={"match_id": match_id}
        )


def notify_match_updated(match_id: int, version: int) -> None:
    """Broadcast match.updated event on transaction commit."""
    transaction.on_commit(lambda: _send(match_id, {"type": "match.updated", "seq": version}))


def notify_match_expired(match_id: int, version: int) -> None:
    """Tell every socket of the match to close, on transaction commit."""
    transaction.on_commit(lambda: _send(match_id, {"type": "match.expired", "seq": version}))
