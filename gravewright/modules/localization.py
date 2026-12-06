"""Declarative, installation-wide language packs; no package Python is imported."""
from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path
import re

from .models import ModuleSet, Package

PLACEHOLDERS = re.compile(r'\{(?:[A-Za-z_][A-Za-z0-9_.]*|\d+)\}')


@lru_cache(maxsize=1)
def reviewed_portuguese():
    """Host UI copy corrections, kept separate from signed module artifacts."""
    path = Path(__file__).with_name('locale_overrides') / 'pt-BR.json'
    return json.loads(path.read_text(encoding='utf-8'))


@lru_cache(maxsize=1)
def reviewed_spanish():
    path = Path(__file__).with_name('locale_overrides') / 'es.json'
    return json.loads(path.read_text(encoding='utf-8'))


def validate_catalog(messages):
    from .packages import ModuleFailure
    if not isinstance(messages, dict) or not messages or len(messages) > 15000:
        raise ModuleFailure('invalid_data')
    for source, translation in messages.items():
        if (not isinstance(source, str) or not isinstance(translation, str)
                or not source.strip() or not translation.strip()
                or max(len(source), len(translation)) > 12000
                or sorted(PLACEHOLDERS.findall(source)) != sorted(PLACEHOLDERS.findall(translation))):
            raise ModuleFailure('invalid_data')


def catalogs(campaign_id=None):
    """Languages offered to a page: every installed language package, or only the
    ones a table activated in its modules when ``campaign_id`` is given."""
    from .packages import compatible
    result = {'en': {'name': 'English', 'messages': {}}}
    selected = None
    if campaign_id is not None:
        selected = ModuleSet.objects.filter(campaign_id=campaign_id).values_list('modules', flat=True).first() or {}
    for package in Package.objects.filter(revoked=False).exclude(locale_catalogs={}).order_by('pk'):
        if selected is not None and selected.get(package.module_id) != package.version:
            continue
        if compatible(package.manifest.get('sdk', {}).get('requires')):
            result.update(deepcopy(package.locale_catalogs))
            if package.module_id == 'gravewright.translator' and 'pt-BR' in package.locale_catalogs:
                result['pt-BR']['messages'].update(reviewed_portuguese())
            if package.module_id == 'gravewright.translator' and 'es' in package.locale_catalogs:
                result['es']['messages'].update(reviewed_spanish())
    return result


def for_request(request, campaign_id=None):
    """Resolve the page language; a table page passes its campaign to use its own languages."""
    if campaign_id is None and hasattr(request, '_gravewright_language'):
        return request._gravewright_language
    from django.conf import settings
    from gravewright.accounts.models import UserPreference
    from gravewright.administration.models import HostSettings
    available = catalogs(campaign_id)
    locale = request.get_signed_cookie('gravewright-language', default='')
    if request.user.is_authenticated:
        locale = UserPreference.objects.filter(user=request.user).values_list('locale', flat=True).first() or ''
    if not locale:
        from gravewright.administration.preferences import fallback
        locale = (HostSettings.objects.filter(pk=1).values_list('default_locale', flat=True).first()
                  or fallback('DEFAULT_LOCALE'))
    locale = locale if locale in available else 'en'
    value = {'id': locale, 'messages': available[locale]['messages'],
             'options': [{'id': key, 'name': item['name']} for key, item in available.items()]}
    request._gravewright_language = value
    return value
