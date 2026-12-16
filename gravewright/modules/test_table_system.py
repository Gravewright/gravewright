"""The table menu exposes its system without allowing it to be replaced or disabled."""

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

    def test_gm_cannot_switch_the_system_from_the_table(self):
        response = self.switch('publisher.saga')
        self.assertEqual(response.status_code, 403, response.content)
        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.system, 'gravewright-pdf-system')

    def test_current_system_request_is_a_read_only_noop(self):
        response = self.switch('gravewright-pdf-system')
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual([s['id'] for s in response.json()['systems'] if s['active']], ['gravewright-pdf-system'])

    def test_system_cannot_be_removed_or_replaced_through_module_selection(self):
        from gravewright.modules.models import ModuleSet
        ModuleSet.objects.create(campaign=self.campaign, modules={'gravewright-pdf-system':'1.0.0'})
        for modules in ({}, {'gravewright-pdf-system':'2.0.0'}):
            response=self.client.post(f'/api/tables/{self.campaign.pk}/modules', {
                'modules':modules, 'replacements':{}, 'expectedRevision':'0',
            }, content_type='application/json')
            self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(ModuleSet.objects.get(campaign=self.campaign).modules, {'gravewright-pdf-system':'1.0.0'})

    def test_players_and_unknown_systems_are_refused(self):
        self.assertEqual(self.switch('nope.system').status_code, 403)
        self.client.force_login(self.player)
        self.assertEqual(self.switch('publisher.saga').status_code, 403)
        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.system, 'gravewright-pdf-system')
        self.assertEqual(self.client.post(f'/api/tables/{self.campaign.pk}/modules/system', {'other': 1},
                                          content_type='application/json').status_code, 400)
