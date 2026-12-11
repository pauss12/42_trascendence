import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("game", "0001_initial")]

    operations = [
        migrations.RenameField(model_name="match", old_name="player", new_name="player1"),
        migrations.AddField(
            model_name="match",
            name="player2",
            field=models.ForeignKey(
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="match", name="is_vs_ai", field=models.BooleanField(default=True)
        ),
        migrations.AlterField(
            model_name="match",
            name="status",
            field=models.CharField(
                choices=[
                    ("WAITING_FOR_OPPONENT", "Waiting For Opponent"),
                    ("PLACING_SHIPS", "Placing Ships"),
                    ("IN_PROGRESS", "In Progress"),
                    ("FINISHED", "Finished"),
                ],
                default="PLACING_SHIPS",
                max_length=20,
            ),
        ),
        migrations.AlterField(
            model_name="match",
            name="winner",
            field=models.CharField(
                blank=True,
                choices=[("PLAYER_1", "Player 1"), ("PLAYER_2", "Player 2"), ("AI", "Ai")],
                max_length=8,
            ),
        ),
        migrations.AlterField(
            model_name="shot",
            name="shooter",
            field=models.CharField(
                choices=[("PLAYER_1", "Player 1"), ("PLAYER_2", "Player 2"), ("AI", "Ai")],
                max_length=8,
            ),
        ),
        migrations.AddField(
            model_name="match", name="version", field=models.PositiveIntegerField(default=1)
        ),
        migrations.AddField(
            model_name="match",
            name="finish_reason",
            field=models.CharField(blank=True, max_length=16),
        ),
        migrations.AddField(
            model_name="match",
            name="player1_disconnected_at",
            field=models.DateTimeField(null=True),
        ),
        migrations.AddField(
            model_name="match",
            name="player2_disconnected_at",
            field=models.DateTimeField(null=True),
        ),
    ]
