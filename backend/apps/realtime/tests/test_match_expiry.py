import asyncio
import json
from datetime import timedelta

import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import Client
from django.utils import timezone

from apps.game.models import Match
from apps.realtime import access, expiry, presence
from apps.realtime.close_codes import FORBIDDEN
from config.asgi import application

REAL_RESOLVE = access.resolve
pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def room(db, monkeypatch, settings):
    monkeypatch.setattr(access, "resolve", REAL_RESOLVE)
    monkeypatch.setattr(presence, "is_online_sync", lambda m, u: False)
    settings.REALTIME = {**settings.REALTIME, "MATCH_MAX_SECONDS": 3600}
    users = [
        get_user_model().objects.create_user(username=n, email=f"{n}@test.dev")
        for n in ("host", "guest", "viewer")
    ]
    match = Match.objects.create(
        player1=users[0],
        player2=users[1],
        status=Match.Status.IN_PROGRESS,
        is_vs_ai=False,
        difficulty="",
        board_size=10,
        fleet_spec=[],
        ai_fleet=[],
        started_at=timezone.now(),
    )
    clients = []
    for user in users:
        client = Client()
        client.force_login(user)
        clients.append(client)
    return match, clients


def start_ago(match, seconds):
    Match.objects.filter(pk=match.pk).update(started_at=timezone.now() - timedelta(seconds=seconds))


async def open_socket(client, match):
    ws = WebsocketCommunicator(
        application,
        f"/ws/matches/{match.pk}/",
        headers=[
            (b"host", b"testserver"),
            (b"origin", b"http://testserver"),
            (b"cookie", f"sessionid={client.cookies['sessionid'].value}".encode()),
        ],
    )
    assert (await ws.connect())[0]
    return ws


async def settle(ws):
    """Consume `ready` and the player's own presence echo."""
    assert json.loads((await ws.receive_output(timeout=1))["text"])["event"] == "ready"
    while not await ws.receive_nothing(timeout=0.1):
        assert json.loads((await ws.receive_output())["text"])["event"] == "presence"


async def drain(ws):
    """Events until the server closes, and the close code."""
    events = []
    while True:
        out = await ws.receive_output(timeout=3)
        if out["type"] == "websocket.close":
            return events, out["code"]
        events.append(json.loads(out["text"])["event"])


async def test_everyone_is_kicked_at_the_deadline(room):
    match, clients = room
    await sync_to_async(start_ago)(match, 3599)
    sockets = [await open_socket(c, match) for c in clients]
    for ws in sockets:
        events, code = await drain(ws)
        assert events[0] == "ready"
        assert events[-1] == "match_updated"
        assert code == FORBIDDEN
    await match.arefresh_from_db()
    assert (match.status, match.finish_reason, match.winner) == ("CANCELLED", "EXPIRED", "")
    assert match.version == 2
    for ws in sockets:
        await ws.disconnect()


async def test_host_socket_opened_before_join_is_armed_by_the_join(room, settings):
    _, (host, guest, _) = room
    settings.REALTIME = {**settings.REALTIME, "MATCH_MAX_SECONDS": 1}
    match_id = (await sync_to_async(host.post)("/api/matches/remote/")).json()["id"]
    match = await Match.objects.aget(pk=match_id)
    ws = await open_socket(host, match)
    await settle(ws)
    assert await ws.receive_nothing(timeout=1.3)
    joined = await sync_to_async(guest.post)(f"/api/matches/{match_id}/join/")
    assert joined.status_code == 200
    events, code = await drain(ws)
    assert events == ["match_updated", "match_updated"]
    assert code == FORBIDDEN
    await ws.disconnect()


async def test_finished_match_is_left_alone(room):
    match, (host, *_) = room
    await sync_to_async(start_ago)(match, 3599)
    ws = await open_socket(host, match)
    await settle(ws)
    await Match.objects.filter(pk=match.pk).aupdate(status="FINISHED", winner="PLAYER_1")
    await asyncio.sleep(1.3)
    assert await ws.receive_nothing()
    await match.arefresh_from_db()
    assert (match.status, match.winner) == ("FINISHED", "PLAYER_1")
    await ws.disconnect()


async def test_late_reconnect_is_told_and_closed(room):
    match, (host, *_) = room
    await sync_to_async(start_ago)(match, 3601)
    await sync_to_async(expiry.expire_if_due)(match.pk)
    ws = await open_socket(host, match)
    events, code = await drain(ws)
    assert (events[0], events[-1], code) == ("ready", "match_updated", FORBIDDEN)
    await ws.disconnect()


async def test_disconnect_cancels_the_timer(room):
    match, (host, *_) = room
    before = asyncio.all_tasks()
    ws = await open_socket(host, match)
    await settle(ws)
    assert [t for t in asyncio.all_tasks() - before if "_expire_at_deadline" in repr(t)]
    await ws.disconnect()
    await asyncio.sleep(0.05)
    assert not [t for t in asyncio.all_tasks() - before if "_expire_at_deadline" in repr(t)]


async def test_expiry_through_http_closes_open_sockets(room):
    """The broadcast alone is enough, even if a socket's own timer is far away."""
    match, (host, guest, _) = room
    ws = await open_socket(host, match)
    await settle(ws)
    await sync_to_async(start_ago)(match, 3601)
    await sync_to_async(guest.get)(f"/api/matches/{match.pk}/")
    events, code = await drain(ws)
    assert (events, code) == (["match_updated"], FORBIDDEN)
    await ws.disconnect()


async def test_database_error_is_retried(room, monkeypatch):
    match, (host, *_) = room
    monkeypatch.setattr("apps.realtime.consumers.EXPIRY_RETRY_SECONDS", 0.1)
    real, calls = expiry.expire_if_due, []

    def flaky(match_id):
        calls.append(match_id)
        if len(calls) == 1:
            raise RuntimeError("database down")
        return real(match_id)

    monkeypatch.setattr(expiry, "expire_if_due", flaky)
    await sync_to_async(start_ago)(match, 3601)
    ws = await open_socket(host, match)
    assert (await drain(ws))[1] == FORBIDDEN
    assert len(calls) >= 2
    await ws.disconnect()


def test_http_rejects_moves_and_reports_expired(room):
    match, (host, guest, viewer) = room
    url = f"/api/matches/{match.pk}/"
    assert viewer.get("/api/matches/live/").json()["matches"] == [{"id": match.pk}]
    start_ago(match, 3601)
    assert viewer.get("/api/matches/live/").json()["matches"] == []
    shot = {"row": 0, "col": 0, "turn_number": 1}
    late = host.post(url + "fire/", shot, content_type="application/json")
    assert (late.status_code, late.json()["detail"]) == (409, "MATCH_EXPIRED")
    assert host.post(url + "forfeit/").status_code == 409
    claim = host.post(f"/api/realtime/matches/{match.pk}/claim-timeout/")
    assert (claim.status_code, claim.json()["code"]) == (409, "MATCH_NOT_ACTIVE")
    for client in (host, guest, viewer):
        body = client.get(url).json()
        assert (body["status"], body["finish_reason"], body["winner"]) == (
            "CANCELLED",
            "EXPIRED",
            None,
        )
        assert body["version"] == 2


def test_not_due_and_ai_matches_are_untouched(room):
    match, _ = room
    start_ago(match, 3500)
    assert expiry.expire_if_due(match.pk).expired is False
    ai = Match.objects.create(
        player1=match.player1, difficulty="easy", board_size=10, fleet_spec=[], ai_fleet=[]
    )
    assert expiry.expire_if_due(ai.pk).seconds_left is None
    assert expiry.expire_if_due(999999) is None
