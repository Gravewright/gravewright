"""Earlier versions saved Portuguese default texts with every privacy policy."""
from django.db import migrations

FORMER_DEFAULTS = {
    'title': 'Política de Privacidade',
    'legal_basis': 'Consentimento, execução de contrato e legítimo interesse, conforme aplicável.',
    'retention_policy': 'Os dados são mantidos pelo tempo necessário para operar o serviço e cumprir obrigações legais.',
    'data_subject_rights': 'O titular pode solicitar acesso, correção, portabilidade, revogação de consentimento e exclusão de dados.',
}
STATE = ('enabled', 'updated_at')


def forget_untouched(apps, schema_editor):
    """Let a policy nobody wrote follow the reader's language; keep any edited one as it is."""
    for row in apps.get_model('gravewright_administration', 'HostSettings').objects.exclude(privacy={}):
        texts = {field: value for field, value in row.privacy.items() if field not in STATE}
        if all((value or '') == FORMER_DEFAULTS.get(field, '') for field, value in texts.items()):
            row.privacy = {field: row.privacy[field] for field in STATE if field in row.privacy}
            row.save(update_fields=['privacy'])


class Migration(migrations.Migration):
    dependencies = [('gravewright_administration', '0002_hostsettings_app_name_hostsettings_channels_linked_and_more')]
    operations = [migrations.RunPython(forget_untouched, migrations.RunPython.noop)]
