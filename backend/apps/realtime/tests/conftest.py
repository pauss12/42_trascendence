import pytest
from channels.layers import channel_layers

from apps.realtime import access, presence
from apps.realtime.access import ConnectionInfo
from apps.realtime.tests.fakes import FakeAsyncRedis


@pytest.fixture(autouse=True)
def in_memory_channel_layer(settings):
    """Isolate channel layers using InMemoryChannelLayer for all tests."""
    settings.CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    settings.ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
    channel_layers.backends.clear()
    yield
    channel_layers.backends.clear()


@pytest.fixture(autouse=True)
def fake_presence_redis(monkeypatch):
    """Isolate Redis presence using in-memory FakeAsyncRedis across all tests."""
    client = FakeAsyncRedis()
    monkeypatch.setattr(presence, "get_client", lambda: client)
    return client


@pytest.fixture(autouse=True)
def default_player_access(monkeypatch):
    """
    Default access mock: treats connecting user as authorized PLAYER_1 of match 1.
    Individual tests (e.g. test_authorization_and_groups) override this with their own fixture.
    """
    monkeypatch.setattr(access, "resolve", lambda m, u: ConnectionInfo("PLAYER_1", 1, True))
