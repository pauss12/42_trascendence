import pytest
from asgiref.sync import sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import Client

from apps.realtime import access
from apps.realtime.access import ConnectionInfo
from apps.realtime.close_codes import FORBIDDEN, MATCH_NOT_FOUND
from config.asgi import application

User = get_user_model()


@sync_to_async
def get_session_cookie(user) -> str:
    client = Client()
    client.force_login(user)
    return client.cookies["sessionid"].value


@sync_to_async
def create_user_with_id(uid: int, email: str, username: str):
    return User.objects.create_user(id=uid, email=email, username=username, password="password123")


async def connect_client(user, path):
    cookie = await get_session_cookie(user)
    communicator = WebsocketCommunicator(
        application,
        path,
        headers=[
            (b"host", b"testserver"),
            (b"origin", b"http://testserver"),
            (b"cookie", f"sessionid={cookie}".encode()),
        ],
    )
    connected, subprotocol = await communicator.connect()
    return communicator, connected


@pytest.fixture(autouse=True)
def mock_access_resolve(monkeypatch):
    """
    Mock access.resolve for pure authorization testing:
    - match 1 exists (version 5)
    - user 10 -> PLAYER_1
    - user 20 -> PLAYER_2
    - user 30 -> SPECTATOR (match is IN_PROGRESS -> watchable=True)
    - user 40 -> SPECTATOR (match is WAITING -> watchable=False)
    - any other match id -> does not exist (None)
    """

    def fake_resolve(match_id: int, user_id: int):
        if match_id != 1:
            return None
        if user_id == 10:
            return ConnectionInfo(role="PLAYER_1", version=5, watchable=True)
        if user_id == 20:
            return ConnectionInfo(role="PLAYER_2", version=5, watchable=True)
        if user_id == 30:
            return ConnectionInfo(role="SPECTATOR", version=5, watchable=True)
        if user_id == 40:
            return ConnectionInfo(role="SPECTATOR", version=5, watchable=False)
        return None

    monkeypatch.setattr(access, "resolve", fake_resolve)


@pytest.mark.django_db(transaction=True)
async def test_non_existent_match_closes_with_4404():
    """Test 3: Connecting to a match that does not exist closes with 4404."""
    user = await create_user_with_id(10, "p10@test.dev", "u10")
    client, connected = await connect_client(user, "/ws/matches/999/")
    assert connected

    event = await client.receive_output(timeout=1.0)
    assert event["type"] == "websocket.close"
    assert event["code"] == MATCH_NOT_FOUND
    await client.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_non_numeric_path_is_rejected():
    """Test 4: Paths with non-numeric IDs are rejected by routing regex before reaching consumer."""
    user = await create_user_with_id(11, "p11@test.dev", "u11")
    with pytest.raises(ValueError, match="No route found"):
        await connect_client(user, "/ws/matches/abc/")


@pytest.mark.django_db(transaction=True)
async def test_players_receive_ready_with_correct_role():
    """Test 5: Players 1 and 2 receive 'ready' event with their assigned role and version."""
    p1 = await create_user_with_id(10, "p1@test.dev", "player1")
    p2 = await create_user_with_id(20, "p2@test.dev", "player2")

    c1, _ = await connect_client(p1, "/ws/matches/1/")
    msg1 = await c1.receive_json_from(timeout=1.0)
    assert msg1 == {"event": "ready", "seq": 5, "role": "PLAYER_1"}

    c2, _ = await connect_client(p2, "/ws/matches/1/")
    msg2 = await c2.receive_json_from(timeout=1.0)
    assert msg2 == {"event": "ready", "seq": 5, "role": "PLAYER_2"}

    await c1.disconnect()
    await c2.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_spectator_blocked_on_non_in_progress_match():
    """Test 6: Spectator trying to watch a match not IN_PROGRESS is closed with 4403."""
    user = await create_user_with_id(40, "blocked_spec@test.dev", "spec_blocked")
    client, connected = await connect_client(user, "/ws/matches/1/")
    assert connected

    event = await client.receive_output(timeout=1.0)
    assert event["type"] == "websocket.close"
    assert event["code"] == FORBIDDEN
    await client.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_spectator_allowed_on_in_progress_match():
    """Test 7: Spectator on an IN_PROGRESS match receives 'ready' with role SPECTATOR."""
    user = await create_user_with_id(30, "live_spec@test.dev", "spec_live")
    client, connected = await connect_client(user, "/ws/matches/1/")
    assert connected

    msg = await client.receive_json_from(timeout=1.0)
    assert msg == {"event": "ready", "seq": 5, "role": "SPECTATOR"}
    await client.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_group_broadcast_reaches_all_with_exact_keys():
    """Test 15: match.updated broadcast reaches all connected sockets with exact keys (no leak)."""
    p1 = await create_user_with_id(10, "b_p1@test.dev", "bp1")
    p2 = await create_user_with_id(20, "b_p2@test.dev", "bp2")
    sp = await create_user_with_id(30, "b_sp@test.dev", "bsp")

    c1, _ = await connect_client(p1, "/ws/matches/1/")
    c2, _ = await connect_client(p2, "/ws/matches/1/")
    csp, _ = await connect_client(sp, "/ws/matches/1/")

    # Drain initial ready and presence messages for all connected sockets:
    # c1 (player 1) receives: ready + presence(p1) + presence(p2) = 3 messages
    for _ in range(3):
        await c1.receive_json_from(timeout=1.0)
    # c2 (player 2) receives: ready + presence(p2) = 2 messages
    for _ in range(2):
        await c2.receive_json_from(timeout=1.0)
    # csp (spectator) receives: ready = 1 message
    await csp.receive_json_from(timeout=1.0)

    # Broadcast update via Channels Channel Layer to group "match_1"
    channel_layer = get_channel_layer()
    await channel_layer.group_send("match_1", {"type": "match.updated", "seq": 6})

    # Assert all three clients receive the identical, sanitized signal
    for client in (c1, c2, csp):
        msg = await client.receive_json_from(timeout=1.0)
        assert msg == {"event": "match_updated", "seq": 6}

    await c1.disconnect()
    await c2.disconnect()
    await csp.disconnect()
