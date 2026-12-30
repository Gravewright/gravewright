from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("gravewright_tokens", "0004_token_level")]
    operations = [
        migrations.AddField(model_name="token", name="body_height", field=models.FloatField(default=0)),
        migrations.AddField(model_name="token", name="observer_height", field=models.FloatField(default=0)),
    ]
