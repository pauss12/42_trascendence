import pytest
from asgiref.sync import sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import Client

from apps.realtime import access, notify
from apps.realtime.access import ConnectionInfo
from config.asgi import application

User = get_user_model()


@sync_to_async
def get_session_cookie(user) -> str:
    client = Client()
    client.force_login(user)
    return client.cookies["sessionid"].value


@sync_to_async
def create_test_user():
    return User.objects.create_user(id=10, email="notify_test@test.dev", username="notify_user")


async def connect_player(user, match_id=1):
    cookie = await get_session_cookie(user)
    communicator = WebsocketCommunicator(
        application,
        f"/ws/matches/{match_id}/",
        headers=[
            (b"host", b"testserver"),
            (b"origin", b"http://testserver"),
            (b"cookie", f"sessionid={cookie}".encode()),
        ],
    )
    connected, _ = await communicator.connect()
    assert connected
    # Drain initial opening messages (ready and presence)
    msg1 = await communicator.receive_json_from(timeout=1.0)
    assert msg1.get("event") == "ready"
    try:
        msg2 = await communicator.receive_json_from(timeout=0.2)
        assert msg2.get("event") == "presence"
    except (TimeoutError, AssertionError):
        pass
    return communicator


@pytest.fixture(autouse=True)
def mock_access_for_player(monkeypatch):
    """Ensure user 10 is always treated as authorized PLAYER_1 of match 1."""
    monkeypatch.setattr(
        access,
        "resolve",
        lambda match_id, user_id: ConnectionInfo(role="PLAYER_1", version=1, watchable=True),
    )


@pytest.mark.django_db(transaction=True)
async def test_rollback_emits_nothing():
    """Test 17: If a transaction rolls back, on_commit hooks are discarded (nothing broadcasted)."""
    user = await create_test_user()
    client = await connect_player(user, match_id=1)

    # Simulate a transaction that triggers notify_match_updated, but rolls back
    def run_failing_transaction():
        try:
            with transaction.atomic():
                notify.notify_match_updated(match_id=1, version=2)
                raise RuntimeError("Simulated database failure")
        except RuntimeError:
            pass

    await sync_to_async(run_failing_transaction)()

    # Assert that nothing was sent down the socket
    assert await client.receive_nothing(timeout=0.5)

    await client.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_commit_emits_match_updated():
    """Test 18: If a transaction commits, the on_commit hook fires and sends match_updated."""
    user = await create_test_user()
    client = await connect_player(user, match_id=1)

    # Simulate a successful transaction that commits
    def run_successful_transaction():
        with transaction.atomic():
            notify.notify_match_updated(match_id=1, version=2)

    await sync_to_async(run_successful_transaction)()

    # Assert the socket received the update
    msg = await client.receive_json_from(timeout=1.0)
    assert msg == {"event": "match_updated", "seq": 2}

    await client.disconnect()


@pytest.mark.django_db(transaction=True)
async def test_channel_layer_error_does_not_crash_caller(monkeypatch):
    """Test 19: If Channel Layer fails, notify_match_updated logs without raising."""
    channel_layer = get_channel_layer()

    async def broken_group_send(group, message):
        raise ConnectionError("Redis connection lost")

    monkeypatch.setattr(channel_layer, "group_send", broken_group_send)

    # Calling notify directly (or via on_commit) must not raise ConnectionError
    def run_transaction_with_broken_redis():
        with transaction.atomic():
            notify.notify_match_updated(match_id=1, version=3)

    # Should execute cleanly without raising an unhandled exception
    await sync_to_async(run_transaction_with_broken_redis)()
