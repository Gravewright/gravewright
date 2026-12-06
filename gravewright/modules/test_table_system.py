"""The table modules panel lists every installed system and switches the table's one."""

from unittest.mock import patch

from django.test import TestCase

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership

SYSTEMS = [{'systemId': 'gravewright-pdf-system', 'title': 'Gravewright PDF System'},
           {'systemId': 'publisher.saga', 'title': 'Saga'}]


class TableSystemTests(TestCase):
    def setUp(self):
        self.gm = User.objects.create_user(email='gm-system@example.test', password='a-long-password',
                                           name='GM', role='owner')
        self.player = User.objects.create_user(email='player-system@example.test', password='a-long-password',
                                               name='Player')
        self.campaign = Campaign.objects.create(owner=self.gm, name='Table', system='gravewright-pdf-system')
        Membership.objects.create(campaign=self.campaign, user=self.gm, role='gm')
        Membership.objects.create(campaign=self.campaign, user=self.player, role='player')
        for patcher in (patch('gravewright.campaigns.catalog.list_rulesets', return_value=SYSTEMS),
                        # Both stand-ins behave as built-in systems: no package to select.
                        patch('gravewright.campaigns.catalog.bundled', return_value=True)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client.force_login(self.gm)

    def switch(self, system):
        return self.client.post(f'/api/tables/{self.campaign.pk}/modules/system', {'system': system},
                                content_type='application/json')

    def test_state_lists_every_system_and_marks_the_table_one(self):
        state = self.client.get(f'/api/tables/{self.campaign.pk}/modules').json()
        self.assertEqual(state['systems'], [
            {'id': 'gravewright-pdf-system', 'title': 'Gravewright PDF System', 'active': True},
            {'id': 'publisher.saga', 'title': 'Saga', 'active': False}])

    def test_gm_switches_the_system(self):
        response = self.switch('publisher.saga')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual([s['id'] for s in response.json()['systems'] if s['active']], ['publisher.saga'])
        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.system, 'publisher.saga')

    def test_players_and_unknown_systems_are_refused(self):
        self.assertEqual(self.switch('nope.system').status_code, 400)
        self.client.force_login(self.player)
        self.assertEqual(self.switch('publisher.saga').status_code, 403)
        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.system, 'gravewright-pdf-system')
        self.assertEqual(self.client.post(f'/api/tables/{self.campaign.pk}/modules/system', {'other': 1},
                                          content_type='application/json').status_code, 400)
