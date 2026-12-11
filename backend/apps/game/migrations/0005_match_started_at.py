from django.db import migrations, models
from django.utils import timezone


def start_clock_for_active_matches(apps, schema_editor):
    """Matches already being played get a full time limit from now."""
    apps.get_model("game", "Match").objects.filter(
        is_vs_ai=False, status__in=("PLACING_SHIPS", "IN_PROGRESS")
    ).update(started_at=timezone.now())


class Migration(migrations.Migration):
    dependencies = [("game", "0004_match_status_cancelled")]

    operations = [
        migrations.AddField(
            model_name="match", name="started_at", field=models.DateTimeField(null=True)
        ),
        migrations.RunPython(start_clock_for_active_matches, migrations.RunPython.noop),
    ]
