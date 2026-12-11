import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [migrations.swappable_dependency(settings.AUTH_USER_MODEL)]

    operations = [
        migrations.CreateModel(
            name="Match",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("status", models.CharField(choices=[("PLACING_SHIPS", "Placing Ships"), ("IN_PROGRESS", "In Progress"), ("FINISHED", "Finished")], default="PLACING_SHIPS", max_length=16)),
                ("winner", models.CharField(blank=True, choices=[("PLAYER_1", "Player 1"), ("AI", "Ai")], max_length=8)),
                ("difficulty", models.CharField(max_length=6)),
                ("board_size", models.PositiveSmallIntegerField()),
                ("fleet_spec", models.JSONField()),
                ("player_fleet", models.JSONField(default=list)),
                ("ai_fleet", models.JSONField()),
                ("turn_number", models.PositiveIntegerField(default=1)),
                ("player", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="Shot",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("shooter", models.CharField(choices=[("PLAYER_1", "Player 1"), ("AI", "Ai")], max_length=8)),
                ("turn_number", models.PositiveIntegerField()),
                ("row", models.PositiveSmallIntegerField()),
                ("col", models.PositiveSmallIntegerField()),
                ("result", models.CharField(max_length=4)),
                ("sunk_ship_type", models.CharField(max_length=64, null=True)),
                ("sunk_cells", models.JSONField(null=True)),
                ("match", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="shots", to="game.match")),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(fields=("match", "shooter", "row", "col"), name="game_unique_shot_cell"),
                    models.UniqueConstraint(fields=("match", "turn_number"), name="game_unique_shot_turn"),
                ],
            },
        ),
    ]
