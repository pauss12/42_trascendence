from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("game", "0005_match_started_at")]

    operations = [
        migrations.AddField(
            model_name="shot", name="shot_index", field=models.PositiveSmallIntegerField(default=0)
        ),
        migrations.AddField(
            model_name="shot", name="is_line_shot", field=models.BooleanField(default=False)
        ),
        migrations.RemoveConstraint(model_name="shot", name="game_unique_shot_turn"),
        migrations.AddConstraint(
            model_name="shot",
            constraint=models.UniqueConstraint(
                fields=("match", "turn_number", "shot_index"), name="game_unique_shot_in_turn"
            ),
        ),
    ]
