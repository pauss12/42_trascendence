from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("game", "0007_shot_cross_attack")]
    operations = [
        migrations.AddField(
            model_name="shot", name="is_big_boom_shot", field=models.BooleanField(default=False)
        ),
    ]
