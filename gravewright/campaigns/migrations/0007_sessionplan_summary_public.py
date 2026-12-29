from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('gravewright_campaigns', '0006_onboarding_entry_settings_dismissed')]

    operations = [
        migrations.AddField(
            model_name='sessionplan',
            name='summary_public',
            field=models.BooleanField(default=False),
        ),
    ]
