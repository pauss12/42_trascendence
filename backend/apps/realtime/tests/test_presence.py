import pytest

from apps.realtime import presence


class FakeAsyncPipeline:
    """In-memory simulation of atomic Redis Sorted Set pipeline."""

    def __init__(self, store):
        self.store = store
        self.ops = []

    def zremrangebyscore(self, key, min_s, max_s):
        def op():
            if key not in self.store:
                return 0
            cutoff = float(max_s)
            to_delete = [m for m, s in self.store[key].items() if s <= cutoff]
            for m in to_delete:
                del self.store[key][m]
            return len(to_delete)

        self.ops.append(op)
        return self

    def zcard(self, key):
        def op():
            return len(self.store.get(key, {}))

        self.ops.append(op)
        return self

    def zadd(self, key, mapping):
        def op():
            if key not in self.store:
                self.store[key] = {}
            for m, s in mapping.items():
                self.store[key][m] = float(s)
            return len(mapping)

        self.ops.append(op)
        return self

    def zrem(self, key, member):
        def op():
            if key in self.store and member in self.store[key]:
                del self.store[key][member]
                return 1
            return 0

        self.ops.append(op)
        return self

    def expire(self, key, seconds):
        self.ops.append(lambda: True)
        return self

    async def execute(self):
        return [op() for op in self.ops]

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        pass


class FakeAsyncRedis:
    def __init__(self):
        self.store = {}

    def pipeline(self, transaction=True):
        return FakeAsyncPipeline(self.store)


@pytest.fixture
def fake_redis(monkeypatch):
    """Provide isolated in-memory Redis client with controllable clock."""
    client = FakeAsyncRedis()
    current_time = 1000.0

    monkeypatch.setattr(presence, "get_client", lambda: client)
    monkeypatch.setattr(presence, "_clock", lambda: current_time)

    def advance_time(seconds: float):
        nonlocal current_time
        current_time += seconds

    return client, advance_time


@pytest.mark.asyncio
async def test_touch_first_tab_and_second_tab(fake_redis):
    """Test 20: First touch returns True (came online); second touch (tab 2) returns False."""
    _, _ = fake_redis

    # First tab opens
    just_came_online = await presence.touch(match_id=1, user_id=10, conn="tab_1")
    assert just_came_online is True

    # Second tab opens
    just_came_online_again = await presence.touch(match_id=1, user_id=10, conn="tab_2")
    assert just_came_online_again is False

    # User is online
    assert await presence.is_online(match_id=1, user_id=10) is True


@pytest.mark.asyncio
async def test_multi_tab_remove(fake_redis):
    """Test 21: Closing tab 1 leaves user online; closing tab 2 takes user offline."""
    _, _ = fake_redis

    await presence.touch(match_id=1, user_id=10, conn="tab_1")
    await presence.touch(match_id=1, user_id=10, conn="tab_2")

    # Close tab 1
    last_tab_closed = await presence.remove(match_id=1, user_id=10, conn="tab_1")
    assert last_tab_closed is False
    assert await presence.is_online(match_id=1, user_id=10) is True

    # Close tab 2 (last remaining tab)
    last_tab_closed = await presence.remove(match_id=1, user_id=10, conn="tab_2")
    assert last_tab_closed is True
    assert await presence.is_online(match_id=1, user_id=10) is False


@pytest.mark.asyncio
async def test_automatic_ttl_expiry_on_simulated_crash(fake_redis):
    """Test 22: Simulated crash where remove() is never called; user expires after 21s."""
    client, advance_time = fake_redis

    # User connects with two tabs
    await presence.touch(match_id=1, user_id=10, conn="tab_1")
    await presence.touch(match_id=1, user_id=10, conn="tab_2")
    assert await presence.is_online(match_id=1, user_id=10) is True

    # Advance clock by 15s (before 20s TTL)
    advance_time(15.0)
    assert await presence.is_online(match_id=1, user_id=10) is True

    # Advance clock past 20s TTL (total 25s elapsed without heartbeats)
    advance_time(10.0)
    assert await presence.is_online(match_id=1, user_id=10) is False


@pytest.mark.asyncio
async def test_spectator_isolation(fake_redis):
    """Test 23: Spectators never create presence keys."""
    client, _ = fake_redis

    # Assert that no keys exist for spectator user 99
    assert await presence.is_online(match_id=1, user_id=99) is False
    assert "match:1:presence:99" not in client.store
