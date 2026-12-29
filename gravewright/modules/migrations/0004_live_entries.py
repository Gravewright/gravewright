"""What modules share live, and the end of the leases their mounts needed."""
import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('gravewright_campaigns', '0007_sessionplan_summary_public'),
        ('gravewright_modules', '0003_language_in_tables'),
    ]

    operations = [
        migrations.CreateModel(
            name='LiveEntry',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('key', models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
                ('module_id', models.CharField(max_length=120)),
                ('name', models.CharField(max_length=80)),
                ('listed', models.BooleanField(default=False)),
                ('value', models.JSONField()),
                ('images', models.JSONField(default=dict)),
                ('audience', models.JSONField(default=dict)),
                ('positional', models.BooleanField(default=False)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('expires_at', models.DateTimeField(null=True)),
                ('campaign', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                               to='gravewright_campaigns.campaign')),
            ],
        ),
        migrations.AddConstraint(
            model_name='liveentry',
            constraint=models.UniqueConstraint(condition=models.Q(('listed', False)),
                                               fields=('campaign', 'module_id', 'name'),
                                               name='module_unique_live_value'),
        ),
        migrations.DeleteModel(name='ContextLease'),
    ]
