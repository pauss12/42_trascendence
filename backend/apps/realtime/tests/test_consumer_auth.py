import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.test import Client

from apps.realtime.close_codes import UNAUTHENTICATED
from config.asgi import application

User = get_user_model()


@sync_to_async
def session_cookie_for(user) -> str:
    client = Client()
    client.force_login(user)
    return client.cookies["sessionid"].value


@sync_to_async
def create_test_user(email="test@user.dev", username="testuser"):
    return User.objects.create_user(email=email, username=username, password="password123")


async def connect_as(user=None, match_id=1, origin=b"http://testserver"):
    headers = [(b"host", b"testserver"), (b"origin", origin)]
    if user is not None:
        cookie = await session_cookie_for(user)
        headers.append((b"cookie", f"sessionid={cookie}".encode()))
    comm = WebsocketCommunicator(application, f"/ws/matches/{match_id}/", headers=headers)
    connected, _ = await comm.connect()
    return comm, connected


@pytest.mark.django_db(transaction=True)
async def test_anonymous_is_closed_with_4401():
    comm, connected = await connect_as(user=None, match_id=1)
    assert connected
    out = await comm.receive_output(timeout=1.0)
    assert out["type"] == "websocket.close"
    assert out["code"] == UNAUTHENTICATED
    await comm.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_foreign_origin_is_refused_at_handshake():
    user = await create_test_user()
    comm, connected = await connect_as(user=user, match_id=1, origin=b"https://evil.example")
    assert not connected
    await comm.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_authenticated_user_can_ping_pong():
    user = await create_test_user(email="p1@user.dev", username="p1")
    comm, connected = await connect_as(user=user, match_id=1)
    assert connected

    # Drain initial opening messages (ready + presence echo)
    ready = await comm.receive_json_from(timeout=1.0)
    assert ready.get("event") == "ready"
    try:
        pres = await comm.receive_json_from(timeout=0.2)
        assert pres.get("event") == "presence"
    except (TimeoutError, AssertionError):
        pass

    await comm.send_json_to({"type": "ping"})
    response = await comm.receive_json_from(timeout=1.0)
    assert response == {"event": "pong"}
    await comm.disconnect()
