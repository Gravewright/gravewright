"""Language packages are turned on per table, like every other module.

A language package that was active for the whole installation is added to every
existing table, so no table changes language when this release is installed.
"""
import uuid

from django.db import migrations


def activate_in_tables(apps, schema_editor):
    Package = apps.get_model('gravewright_modules', 'Package')
    ModuleSet = apps.get_model('gravewright_modules', 'ModuleSet')
    Campaign = apps.get_model('gravewright_campaigns', 'Campaign')
    languages = list(Package.objects.filter(global_enabled=True, revoked=False).exclude(locale_catalogs={}))
    if not languages:
        return
    for campaign in Campaign.objects.all():
        row, _ = ModuleSet.objects.get_or_create(campaign=campaign)
        modules = dict(row.modules)
        for package in languages:
            modules.setdefault(package.module_id, package.version)
        if modules != row.modules:
            row.modules, row.revision = modules, uuid.uuid4().hex
            row.save(update_fields=['modules', 'revision'])


class Migration(migrations.Migration):
    dependencies = [
        ('gravewright_modules', '0002_package_global_enabled_package_locale_catalogs'),
        ('gravewright_campaigns', '0005_preparation'),
    ]
    operations = [migrations.RunPython(activate_in_tables, migrations.RunPython.noop)]
