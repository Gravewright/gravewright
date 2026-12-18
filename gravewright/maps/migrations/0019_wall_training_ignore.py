from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("gravewright_maps", "0018_walltrainingsample_mask")]
    operations = [migrations.AlterField(
        model_name="walltrainingsample", name="label", field=models.BooleanField(null=True),
    )]
