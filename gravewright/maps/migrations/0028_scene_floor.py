from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("gravewright_maps", "0027_scenelevel_sceneobject_level_scenelevelselection"),
    ]

    operations = [
        migrations.AddField(
            model_name="scene",
            name="floor",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
