from django.apps import AppConfig


class GameConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.game"

    def ready(self):
        from prometheus_client import REGISTRY

        from .metrics import GameMetricsCollector

        # ready() can run twice in the same process (tests, autoreload):
        # registering the same metric names again raises ValueError.
        try:
            REGISTRY.register(GameMetricsCollector())
        except ValueError:
            pass
