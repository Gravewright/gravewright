"""Entry prompts are opt-out preferences belonging to one participant and campaign."""
import json

from django.conf import settings
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership, Onboarding


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class EntryPreferencesTests(TestCase):
    def setUp(self):
        self.gm = User.objects.create_user('entry-gm@example.test', 'password-12345', name='GM', role='owner')
        self.player = User.objects.create_user('entry-player@example.test', 'password-12345', name='Player')
        self.other = User.objects.create_user('entry-other@example.test', 'password-12345', name='Other')
        self.table = Campaign.objects.create(owner=self.gm, name='Entry settings')
        self.second = Campaign.objects.create(owner=self.gm, name='Another table')
        self.member = Membership.objects.create(campaign=self.table, user=self.player)
        Membership.objects.create(campaign=self.second, user=self.player)
        Membership.objects.create(campaign=self.table, user=self.gm, role='gm')
        self.path = f'/api/containers/{self.table.pk}/entry-preferences'
        self.client = Client(enforce_csrf_checks=True)
        self.client.force_login(self.player)
        self.client.get('/api/security/csrf')

    def post(self, data):
        return self.client.post(self.path, json.dumps(data), content_type='application/json',
            HTTP_X_CSRF_TOKEN=self.client.cookies[settings.CSRF_COOKIE_NAME].value)

    def test_show_until_explicit_opt_out_and_scope_to_membership(self):
        for _ in range(2):
            self.assertEqual(self.client.get(self.path).json(), {'dismissed': False})
        self.assertFalse(Onboarding.objects.exists())
        self.assertEqual(self.post({'dismissed': True}).json(), {'dismissed': True})
        self.assertEqual(self.client.get(self.path).json(), {'dismissed': True})
        self.assertEqual(self.client.get(f'/api/containers/{self.second.pk}/entry-preferences').json(), {'dismissed': False})
        Membership.objects.create(campaign=self.table, user=self.other)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(self.path).json(), {'dismissed': False})
        self.client.force_login(self.player)
        self.assertEqual(self.post({'dismissed': False}).json(), {'dismissed': False})
        self.assertEqual(Onboarding.objects.filter(membership=self.member).count(), 1)

    def test_validation_and_permission_denials(self):
        for data in ({}, {'dismissed': None}, {'dismissed': 1}, {'dismissed': 'true'}):
            self.assertEqual(self.post(data).status_code, 400)
        self.assertEqual(self.client.post(self.path, {'dismissed': True}, content_type='application/json').status_code, 403)
        self.assertFalse(Onboarding.objects.exists())
        for user in (self.other,):
            self.client.force_login(user)
            self.assertIn(self.client.get(self.path).status_code, (403, 404))
            self.assertIn(self.post({'dismissed': True}).status_code, (403, 404))
        self.member.role = 'streamer'; self.member.save(update_fields=['role'])
        self.client.force_login(self.player)
        self.assertIn(self.client.get(self.path).status_code, (403, 404))
        self.assertIn(self.post({'dismissed': True}).status_code, (403, 404))
        self.assertFalse(Onboarding.objects.exists())

    def test_gm_and_player_entry_settings_are_independent_of_legacy_onboarding(self):
        for user in (self.gm, self.player):
            membership = Membership.objects.get(campaign=self.table, user=user)
            shown_at = timezone.now()
            row = Onboarding.objects.create(membership=membership, dismissed=True, player_shown_at=shown_at)
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.path).json(), {'dismissed': False})
            self.assertEqual(self.post({'dismissed': True}).json(), {'dismissed': True})
            row.refresh_from_db()
            self.assertTrue(row.dismissed)
            self.assertEqual(row.player_shown_at, shown_at)
            self.assertTrue(row.entry_settings_dismissed)
            row.dismissed = False
            row.save(update_fields=['dismissed'])
            self.assertEqual(self.client.get(self.path).json(), {'dismissed': True})
            self.assertEqual(self.post({'dismissed': False}).json(), {'dismissed': False})
            row.refresh_from_db()
            self.assertFalse(row.dismissed)
