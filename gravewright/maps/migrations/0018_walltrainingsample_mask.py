from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("gravewright_maps", "0017_wall_training")]
    operations = [migrations.AddField(
        model_name="walltrainingsample", name="mask",
        field=models.JSONField(null=True, default=None),
    )]
