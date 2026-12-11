from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("game", "0002_remote_rooms")]

    operations = [
        migrations.AddField(
            model_name="match", name="player2_fleet", field=models.JSONField(default=list)
        ),
    ]
