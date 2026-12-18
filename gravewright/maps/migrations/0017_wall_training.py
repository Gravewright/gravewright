from django.db import migrations, models
import django.db.models.deletion
import uuid


class Migration(migrations.Migration):
    dependencies = [("gravewright_maps", "0016_mapasset_builder_metadata")]
    operations = [
        migrations.CreateModel(name="WallTrainingSet", fields=[
            ("campaign", models.OneToOneField(primary_key=True, serialize=False, on_delete=django.db.models.deletion.CASCADE, to="gravewright_campaigns.campaign")),
            ("version", models.PositiveIntegerField(default=1)),
            ("classifier", models.JSONField(default=dict)),
            ("evaluation", models.JSONField(default=dict)),
        ]),
        migrations.CreateModel(name="WallTrainingSample", fields=[
            ("id", models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False, serialize=False)),
            ("source", models.CharField(max_length=64)),
            ("label", models.BooleanField()),
            ("partition", models.CharField(max_length=10)),
            ("bounds", models.JSONField()),
            ("features", models.JSONField()),
            ("dataset", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="samples", to="gravewright_maps.walltrainingset")),
            ("scene", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="gravewright_maps.scene")),
        ]),
    ]
