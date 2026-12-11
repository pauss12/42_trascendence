from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("game", "0006_shot_line_attack")]
    operations = [
        migrations.AddField(
            model_name="shot", name="is_cross_shot", field=models.BooleanField(default=False)
        ),
    ]
