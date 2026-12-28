import django.db.models.deletion
import uuid
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('gravewright_campaigns', '0006_onboarding_entry_settings_dismissed'),
        ('gravewright_maps', '0019_wall_training_ignore'),
    ]

    operations = [
        migrations.CreateModel(
            name='HexMap',
            fields=[
                ('scene', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, primary_key=True, related_name='hexes', serialize=False, to='gravewright_maps.scene')),
                ('terrain', models.JSONField(default=dict)),
                ('version', models.PositiveIntegerField(default=1)),
            ],
        ),
        migrations.AddField(
            model_name='scene',
            name='parent',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='layers', to='gravewright_maps.scene'),
        ),
        migrations.CreateModel(
            name='HexRegion',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('name', models.CharField(max_length=120)),
                ('color', models.CharField(max_length=7)),
                ('notes', models.TextField(blank=True, default='')),
                ('cells', models.JSONField(default=list)),
                ('version', models.PositiveIntegerField(default=1)),
                ('layer', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='gravewright_maps.scene')),
                ('scene', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='hex_regions', to='gravewright_maps.scene')),
            ],
            options={
                'ordering': ['name', 'id'],
            },
        ),
        migrations.CreateModel(
            name='HexTerrain',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('name', models.CharField(max_length=60)),
                ('color', models.CharField(max_length=7)),
                ('cost', models.FloatField(default=1, null=True)),
                ('version', models.PositiveIntegerField(default=1)),
                ('campaign', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='gravewright_campaigns.campaign')),
                ('image', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='gravewright_maps.mapasset')),
            ],
            options={
                'ordering': ['name', 'id'],
            },
        ),
        migrations.CreateModel(
            name='HexPlace',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('q', models.IntegerField()),
                ('r', models.IntegerField()),
                ('name', models.CharField(blank=True, default='', max_length=120)),
                ('notes', models.TextField(blank=True, default='')),
                ('points', models.JSONField(default=list)),
                ('version', models.PositiveIntegerField(default=1)),
                ('scene', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='hex_places', to='gravewright_maps.scene')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('scene', 'q', 'r'), name='map_unique_hex_place')],
            },
        ),
    ]
