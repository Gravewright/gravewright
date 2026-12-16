from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('gravewright_campaigns', '0005_preparation')]

    operations = [
        migrations.AddField(
            model_name='onboarding',
            name='entry_settings_dismissed',
            field=models.BooleanField(default=False),
        ),
    ]
