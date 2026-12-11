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
