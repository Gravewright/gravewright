from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("gravewright_maps", "0015_builderobjectpreset")]
    operations = [migrations.AddField(
        model_name="mapasset", name="builder_metadata",
        field=models.JSONField(blank=True, default=dict),
    )]
