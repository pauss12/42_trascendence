import json

import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import Client

from apps.realtime.close_codes import INVALID_MESSAGE, RATE_LIMITED
from config.asgi import application

User = get_user_model()


@sync_to_async
def get_session_cookie(user) -> str:
    client = Client()
    client.force_login(user)
    return client.cookies["sessionid"].value


@sync_to_async
def create_authenticated_user(email="protocol@test.dev", username="proto"):
    return User.objects.create_user(email=email, username=username, password="password123")


async def create_connected_client(user):
    cookie = await get_session_cookie(user)
    communicator = WebsocketCommunicator(
        application,
        "/ws/matches/1/",
        headers=[
            (b"host", b"testserver"),
            (b"origin", b"http://testserver"),
            (b"cookie", f"sessionid={cookie}".encode()),
        ],
    )
    connected, subprotocol = await communicator.connect()
    assert connected, f"Connection failed with: {subprotocol}"

    # Drain initial opening messages (ready and presence echo)
    msg1 = await communicator.receive_json_from(timeout=1.0)
    assert msg1.get("event") == "ready"
    try:
        msg2 = await communicator.receive_json_from(timeout=0.2)
        assert msg2.get("event") == "presence"
    except (TimeoutError, AssertionError):
        pass

    return communicator


@pytest.mark.django_db(transaction=True)
async def test_ping_pong():
    """Test 8: Valid ping receives pong."""
    user = await create_authenticated_user("p1@test.dev", "p1")
    client = await create_connected_client(user)

    await client.send_json_to({"type": "ping"})
    response = await client.receive_json_from(timeout=1.0)
    assert response == {"event": "pong"}

    await client.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_invalid_json_warning_and_disconnect():
    """Test 9: Invalid JSON triggers error event; 3 invalid messages closes with 4400."""
    user = await create_authenticated_user("p2@test.dev", "p2")
    client = await create_connected_client(user)

    # 1st invalid message -> warning event
    await client.send_to(text_data="{malformed-json")
    res1 = await client.receive_json_from(timeout=1.0)
    assert res1 == {"event": "error", "code": "INVALID_MESSAGE"}

    # 2nd invalid message -> warning event
    await client.send_to(text_data="{not-json-either")
    res2 = await client.receive_json_from(timeout=1.0)
    assert res2 == {"event": "error", "code": "INVALID_MESSAGE"}

    # 3rd invalid message -> severed with code 4400
    await client.send_to(text_data="bad")
    close_event = await client.receive_output(timeout=1.0)
    assert close_event["type"] == "websocket.close"
    assert close_event["code"] == INVALID_MESSAGE

    await client.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_unknown_message_type_rejected():
    """Test 10: Valid JSON with unknown type (e.g. attempting moves via WS) is rejected."""
    user = await create_authenticated_user("p3@test.dev", "p3")
    client = await create_connected_client(user)

    await client.send_json_to({"type": "fire", "row": 0, "col": 0})
    res = await client.receive_json_from(timeout=1.0)
    assert res == {"event": "error", "code": "INVALID_MESSAGE"}

    await client.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_binary_frame_rejected():
    """Test 11: Binary frames are rejected."""
    user = await create_authenticated_user("p4@test.dev", "p4")
    client = await create_connected_client(user)

    await client.send_to(bytes_data=b"\x00\x01\x02\x03")
    res = await client.receive_json_from(timeout=1.0)
    assert res == {"event": "error", "code": "INVALID_MESSAGE"}

    await client.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_oversized_message_rejected():
    """Test 12: Messages exceeding MAX_MESSAGE_BYTES (512 bytes) are rejected."""
    user = await create_authenticated_user("p5@test.dev", "p5")
    client = await create_connected_client(user)

    huge_payload = json.dumps({"type": "ping", "junk": "A" * 600})
    await client.send_to(text_data=huge_payload)
    res = await client.receive_json_from(timeout=1.0)
    assert res == {"event": "error", "code": "INVALID_MESSAGE"}

    await client.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_rate_limit_flooding_closes_with_4429():
    """Test 13 & 14: Rapid burst exceeding rate limit closes socket with 4429, no 500 crash."""
    user = await create_authenticated_user("p6@test.dev", "p6")
    client = await create_connected_client(user)

    # Send 10 rapid messages (burst capacity is 5)
    for _ in range(10):
        await client.send_json_to({"type": "ping"})

    # Read events until close frame arrives
    closed = False
    for _ in range(10):
        event = await client.receive_output(timeout=1.0)
        if event["type"] == "websocket.close":
            assert event["code"] == RATE_LIMITED
            closed = True
            break

    assert closed, "Socket was not closed despite flooding burst"
    await client.disconnect()
