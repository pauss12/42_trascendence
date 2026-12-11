import asyncio
import json
import logging
import time

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from django.conf import settings

from . import access, expiry, presence
from .close_codes import (
    FORBIDDEN,
    INVALID_MESSAGE,
    MATCH_NOT_FOUND,
    RATE_LIMITED,
    UNAUTHENTICATED,
)
from .metrics import metric_role, websocket_connections
from .notify import group_name

logger = logging.getLogger(__name__)

EXPIRY_RETRY_SECONDS = 5


class MatchConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.role = None
        self._expiry_task = None
        self._kicked = False
        self.match_id = int(self.scope["url_route"]["kwargs"]["match_id"])
        self.group = group_name(self.match_id)
        self.user = self.scope.get("user")

        self._tokens = float(settings.REALTIME["RATE_BURST"])
        self._last_refill = time.monotonic()
        self._invalid = 0

        await self.accept()

        if not self.user or not self.user.is_authenticated:
            return await self.close(code=UNAUTHENTICATED)

        try:
            info = await database_sync_to_async(access.resolve)(self.match_id, self.user.id)
        except Exception:
            logger.exception("Database error during resolve", extra={"match_id": self.match_id})
            return await self.close(code=1011)

        if info is None:
            return await self.close(code=MATCH_NOT_FOUND)

        if not info.watchable:
            return await self.close(code=FORBIDDEN)

        try:
            await self.channel_layer.group_add(self.group, self.channel_name)
        except Exception:
            logger.exception("Redis error during group_add", extra={"match_id": self.match_id})
            return await self.close(code=1011)

        self.role = info.role
        websocket_connections.labels(role=metric_role(self.role)).inc()
        self._reconnect_pending = False

        if self.is_player:
            try:
                just_came_online = await presence.touch(
                    self.match_id, self.user.id, self.channel_name
                )
                try:
                    await database_sync_to_async(access.mark_reconnected)(
                        self.match_id, self.user.id
                    )
                except Exception:
                    self._reconnect_pending = True
                    logger.exception(
                        "mark_reconnected failed on connect, marked pending",
                        extra={"match_id": self.match_id},
                    )
                if just_came_online:
                    await self._broadcast_presence(online=True)
            except Exception:
                logger.exception(
                    "Presence touch failed on connect", extra={"match_id": self.match_id}
                )

        await self._send({"event": "ready", "seq": info.version, "role": info.role})
        self._start_expiry_timer(info.seconds_left)

    async def disconnect(self, code):
        if self._expiry_task is not None:
            self._expiry_task.cancel()
        if self.role is not None:
            websocket_connections.labels(role=metric_role(self.role)).dec()
            try:
                await self.channel_layer.group_discard(self.group, self.channel_name)
                if self.is_player:
                    last_tab_closed = await presence.remove(
                        self.match_id, self.user.id, self.channel_name
                    )
                    if last_tab_closed:
                        marked = await database_sync_to_async(access.mark_disconnected)(
                            self.match_id, self.user.id
                        )
                        is_still_online = await presence.is_online(self.match_id, self.user.id)
                        if marked or not is_still_online:
                            await self._broadcast_presence(online=False)
            except Exception:
                logger.exception(
                    "Error leaving group or cleaning presence on disconnect",
                    extra={"match_id": self.match_id, "user_id": getattr(self.user, "id", None)},
                )

    async def receive(self, text_data=None, bytes_data=None):
        if self.role is None:
            return

        if not self._take_token():
            logger.warning(
                "Rate limit exceeded on match %s by user %s", self.match_id, self.user.id
            )
            return await self.close(code=RATE_LIMITED)

        if (
            bytes_data is not None
            or text_data is None
            or len(text_data) > settings.REALTIME["MAX_MESSAGE_BYTES"]
        ):
            return await self._invalid_message()

        try:
            msg = json.loads(text_data)
        except ValueError:
            return await self._invalid_message()

        if not isinstance(msg, dict) or msg.get("type") != "ping":
            return await self._invalid_message()

        if self.is_player:
            try:
                just_came_online = await presence.touch(
                    self.match_id, self.user.id, self.channel_name
                )
                if just_came_online or self._reconnect_pending:
                    await database_sync_to_async(access.mark_reconnected)(
                        self.match_id, self.user.id
                    )
                    self._reconnect_pending = False
                if just_came_online:
                    await self._broadcast_presence(online=True)
            except Exception:
                logger.exception("Presence renew failed on ping", extra={"match_id": self.match_id})

        await self._send({"event": "pong"})

    async def match_updated(self, event):
        await self._send({"event": "match_updated", "seq": event["seq"]})
        if self._expiry_task is None:
            await self._arm_expiry_timer()

    async def match_expired(self, event):
        await self._kick(event["seq"])

    async def match_presence(self, event):
        await self._send(
            {"event": "presence", "user_id": event["user_id"], "online": event["online"]}
        )

    @property
    def is_player(self) -> bool:
        return self.role in ("PLAYER_1", "PLAYER_2")

    def _start_expiry_timer(self, seconds_left: float | None):
        if seconds_left is not None and self._expiry_task is None:
            self._expiry_task = asyncio.create_task(self._expire_at_deadline(seconds_left))

    async def _arm_expiry_timer(self):
        """The host connects while waiting: the deadline only exists after the join."""
        try:
            info = await database_sync_to_async(access.resolve)(self.match_id, self.user.id)
        except Exception:
            logger.exception("Could not arm expiry timer", extra={"match_id": self.match_id})
            return
        if info is not None:
            self._start_expiry_timer(info.seconds_left)

    async def _expire_at_deadline(self, seconds_left: float):
        while True:
            await asyncio.sleep(seconds_left)
            try:
                state = await database_sync_to_async(expiry.expire_if_due)(self.match_id)
            except Exception:
                logger.exception("Match expiry failed", extra={"match_id": self.match_id})
                seconds_left = EXPIRY_RETRY_SECONDS
                continue
            if state is None or state.seconds_left is None:
                return
            if state.expired:
                return await self._kick(state.version)
            seconds_left = state.seconds_left

    async def _kick(self, version: int):
        """Send the final state first, so the client refetches, then close."""
        if self._kicked:
            return
        self._kicked = True
        await self._send({"event": "match_updated", "seq": version})
        await self.close(code=FORBIDDEN)

    async def _broadcast_presence(self, online: bool):
        await self.channel_layer.group_send(
            self.group,
            {
                "type": "match.presence",
                "user_id": self.user.id,
                "online": online,
            },
        )

    def _take_token(self) -> bool:
        now = time.monotonic()
        elapsed = now - self._last_refill
        refill = elapsed / settings.REALTIME["RATE_REFILL_SECONDS"]
        self._tokens = min(float(settings.REALTIME["RATE_BURST"]), self._tokens + refill)
        self._last_refill = now

        if self._tokens >= 1.0:
            self._tokens -= 1.0
            return True
        return False

    async def _invalid_message(self):
        self._invalid += 1
        if self._invalid >= settings.REALTIME["MAX_INVALID_MESSAGES"]:
            return await self.close(code=INVALID_MESSAGE)
        await self._send({"event": "error", "code": "INVALID_MESSAGE"})

    async def _send(self, payload: dict):
        await self.send(text_data=json.dumps(payload))
