"""Privacy policy texts: English by default, translated only while nobody edited them."""
from importlib import import_module

from django.apps import apps
from django.test import TestCase

from gravewright.accounts.models import User
from .models import HostSettings
from .preferences import DEFAULT_PRIVACY, public_privacy, read, update

migration = import_module('gravewright.administration.migrations.0003_untouched_privacy_defaults')
PORTUGUESE = {'Privacy Policy': 'Política de Privacidade'}


class PrivacyLanguageTests(TestCase):
    def saved(self, **privacy):
        HostSettings.objects.update_or_create(pk=1, defaults={'privacy': privacy})
        migration.forget_untouched(apps, None)
        return HostSettings.objects.get(pk=1).privacy

    def test_untouched_former_defaults_become_english(self):
        self.assertEqual(self.saved(enabled=True, updated_at='2026-01-02', content='', **migration.FORMER_DEFAULTS),
                         {'enabled': True, 'updated_at': '2026-01-02'})
        self.assertEqual(public_privacy()['title'], 'Privacy Policy')
        self.assertEqual(public_privacy(PORTUGUESE)['title'], 'Política de Privacidade')

    def test_an_edited_policy_is_never_changed(self):
        for edit in ({'content': 'Regras da casa'}, {'legal_basis': 'Consentimento.'}, {'contact_email': 'gm@example.org'}):
            with self.subTest(edit=edit):
                policy = {'enabled': True, 'updated_at': None, **migration.FORMER_DEFAULTS, **edit}
                self.assertEqual(self.saved(**policy), policy)
                shown = public_privacy({**PORTUGUESE, 'Política de Privacidade': 'X'})
                self.assertEqual(shown['title'], 'Política de Privacidade')

    def test_saving_the_translated_defaults_does_not_freeze_a_language(self):
        owner = User.objects.create_user(email='owner@example.org', name='Owner', role='owner')
        update(owner, 'privacy', {'title': 'Política de Privacidade', 'content': 'Texto'}, PORTUGUESE)
        self.assertEqual(HostSettings.objects.get(pk=1).privacy['title'], DEFAULT_PRIVACY['title'])
        self.assertEqual(read()['privacy']['title'], 'Privacy Policy')
        self.assertEqual(read(PORTUGUESE)['privacy']['content'], 'Texto')
