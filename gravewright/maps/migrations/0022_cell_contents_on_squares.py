from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('gravewright_maps', '0021_builder_project_layer'),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name='hexplace',
            name='map_unique_hex_place',
        ),
        migrations.AddField(
            model_name='hexplace',
            name='square',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='hexregion',
            name='square',
            field=models.BooleanField(default=False),
        ),
        migrations.AddConstraint(
            model_name='hexplace',
            constraint=models.UniqueConstraint(fields=('scene', 'square', 'q', 'r'), name='map_unique_cell_place'),
        ),
    ]
