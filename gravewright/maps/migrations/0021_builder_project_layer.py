from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('gravewright_maps', '0020_hexcrawl'),
    ]

    operations = [
        migrations.AddField(
            model_name='mapbuilderproject',
            name='layer',
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
