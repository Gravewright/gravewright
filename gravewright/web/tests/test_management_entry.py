"""Campaign entry controls follow campaign GM membership, including co-GMs."""
from datetime import date, timedelta
import re
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership, SessionPlan


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ManagementEntryTests(TestCase):
    def setUp(self):
        self.host = User.objects.create_user('entry-host@example.test', 'password-12345', name='Host', role='owner')
        self.co_gm = User.objects.create_user('entry-gm@example.test', 'password-12345', name='Co-GM')
        self.player = User.objects.create_user('entry-player@example.test', 'password-12345', name='Player')
        self.streamer = User.objects.create_user('entry-streamer@example.test', 'password-12345', name='Streamer')
        self.campaign = Campaign.objects.create(owner=self.host, name='Synthetic managed campaign')
        for user, role in ((self.host, 'gm'), (self.co_gm, 'gm'), (self.player, 'player'), (self.streamer, 'streamer')):
            Membership.objects.create(campaign=self.campaign, user=user, role=role)
        self.other = Campaign.objects.create(owner=self.host, name='Synthetic player campaign')
        for user in (self.host, self.co_gm):
            Membership.objects.create(campaign=self.other, user=user, role='player')
        self.hidden = Campaign.objects.create(owner=self.host, name='Synthetic campaign without membership')

    def preview(self, campaign=None):
        response = self.client.get(f'/inside/dialog/preview/{(campaign or self.campaign).pk}')
        self.assertEqual(response.status_code, 200, response.content)
        return response.content.decode().split('id="campaign-dialog"', 1)[1]

    def test_campaign_gms_have_management_links_in_both_home_variants_and_preview(self):
        for user in (self.host, self.co_gm):
            with self.subTest(role=user.role):
                self.client.force_login(user)
                response = self.client.get('/inside')
                # The card opens the campaign window, which holds the management link.
                card = re.search(rf'<article id="campaign-{self.campaign.pk}".*?</article>', response.content.decode(), re.S).group()
                self.assertEqual(card.count(f'/inside/dialog/preview/{self.campaign.pk}'), 3)
                self.assertNotContains(response, f'/campaigns/{self.campaign.pk}/manage')
                self.assertNotContains(response, f'href="/campaigns/{self.other.pk}/manage"')
                self.assertNotContains(response, str(self.hidden.pk))
                preview = self.preview()
                self.assertIn(f'href="/campaigns/{self.campaign.pk}/manage"', preview)
                self.assertIn(f'/inside/dialog/invite/{self.campaign.pk}', preview)
                self.assertLess(preview.index(f'/game/{self.campaign.pk}'), preview.index('/manage'))

    def test_players_and_streamers_never_receive_management_links(self):
        for user in (self.player, self.streamer):
            with self.subTest(role=user.name):
                self.client.force_login(user)
                self.assertNotContains(self.client.get('/inside'), f'/campaigns/{self.campaign.pk}/manage')
                preview = self.preview()
                self.assertNotIn(f'/campaigns/{self.campaign.pk}/manage', preview)
                self.assertNotIn(f'/inside/dialog/invite/{self.campaign.pk}', preview)

    def test_host_account_role_does_not_grant_campaign_management(self):
        self.client.force_login(self.host)
        preview = self.preview(self.other)
        self.assertNotIn(f'/campaigns/{self.other.pk}/manage', preview)
        self.assertNotIn(f'/inside/dialog/invite/{self.other.pk}', preview)
        html = self.client.get('/inside').content.decode()
        card = re.search(rf'<article id="campaign-{self.other.pk}".*?</article>', html, re.S).group()
        self.assertNotIn(f'data-backup="{self.other.pk}"', card)
        Membership.objects.filter(campaign=self.campaign, user=self.host).update(role='player')
        self.assertNotContains(self.client.get('/inside'), f'/campaigns/{self.campaign.pk}/manage')
        self.assertNotIn(f'/campaigns/{self.campaign.pk}/manage', self.preview())

    def test_management_label_uses_translator_without_translating_authored_names(self):
        self.client.force_login(self.co_gm)
        language = {'id': 'pt-BR', 'messages': {'Manage campaign': 'Gerenciar campanha'},
                    'options': [{'id': 'en', 'name': 'English'}, {'id': 'pt-BR', 'name': 'Portuguese'}]}
        with patch('gravewright.modules.localization.for_request', return_value=language):
            response = self.client.get('/inside')
            self.assertContains(response, self.campaign.name)
            preview = self.preview()
            self.assertIn('Gerenciar campanha', preview)
            self.assertNotIn('>Manage campaign<', preview)

    def test_recap_stays_with_campaign_gms_until_shared(self):
        SessionPlan.objects.create(campaign=self.campaign, title='Older session', status='completed', summary='OLD_SUMMARY',
                                   completed_at=timezone.now() - timedelta(days=9))
        SessionPlan.objects.create(campaign=self.campaign, title='The sunken gate', status='completed', summary='LAST_SUMMARY <b>',
                                   scheduled_for=date(2026, 5, 2), completed_at=timezone.now())
        SessionPlan.objects.create(campaign=self.campaign, title='Undated plan', notes='PLAN_NOTES')
        SessionPlan.objects.create(campaign=self.campaign, title='The far shore', scheduled_for=date(2026, 6, 1), notes='PLAN_NOTES')
        for user in (self.host, self.co_gm):
            self.client.force_login(user)
            preview = self.preview()
            for text in ('The sunken gate', 'LAST_SUMMARY &lt;b&gt;', '2026-05-02', 'The far shore', '2026-06-01'):
                self.assertIn(text, preview)
            for text in ('Older session', 'OLD_SUMMARY', 'Undated plan', 'PLAN_NOTES'):
                self.assertNotIn(text, preview)
        for user in (self.player, self.streamer):
            self.client.force_login(user)
            preview = self.preview()
            for text in ('sunken gate', 'LAST_SUMMARY', 'far shore', 'gw-table-modal__recap'):
                self.assertNotIn(text, preview)

    def test_players_see_the_last_shared_summary_and_nothing_else(self):
        SessionPlan.objects.create(campaign=self.campaign, title='Shared gate', status='completed', summary='SHARED_SUMMARY <b>',
                                   summary_public=True, notes='PLAN_NOTES', pending=[{'id': 'a', 'text': 'PLAN_PENDING', 'done': False}],
                                   completed_at=timezone.now() - timedelta(days=9))
        SessionPlan.objects.create(campaign=self.campaign, title='Private storm', status='completed', summary='PRIVATE_SUMMARY',
                                   completed_at=timezone.now())
        SessionPlan.objects.create(campaign=self.campaign, title='Reopened plan', summary='REOPENED_SUMMARY', summary_public=True)
        self.client.force_login(self.player)
        preview = self.preview()
        self.assertIn('Shared gate', preview)
        self.assertIn('SHARED_SUMMARY &lt;b&gt;', preview)
        for text in ('Private storm', 'PRIVATE_SUMMARY', 'PLAN_NOTES', 'PLAN_PENDING', 'Reopened plan', 'REOPENED_SUMMARY', 'Next session'):
            self.assertNotIn(text, preview)
        self.client.force_login(self.streamer)
        self.assertNotIn('Shared gate', self.preview())
        self.client.force_login(self.co_gm)
        preview = self.preview()
        self.assertIn('PRIVATE_SUMMARY', preview)
        self.assertNotIn('SHARED_SUMMARY', preview)

    def test_recap_without_sessions(self):
        self.client.force_login(self.co_gm)
        preview = self.preview()
        self.assertIn('No planned session.', preview)
        self.assertNotIn('Session summary', preview)

    def test_join_window_opens_over_the_library_and_reports_a_wrong_code(self):
        self.client.force_login(self.player)
        response = self.client.get('/inside?join=1')
        self.assertContains(response, 'id="campaign-dialog"')
        self.assertContains(response, f'id="campaign-{self.campaign.pk}"')
        self.assertContains(response, 'action="/inside/campaigns/join"')
        response = self.client.post('/inside/campaigns/join', {'code': 'AAAA-AAAA'})
        self.assertContains(response, 'class="campaign-dialog__error" role="alert">')
        self.client.force_login(self.host)
        self.assertNotContains(self.client.get('/inside?join=1'), 'id="campaign-dialog"')
