"""Native triggers run real authored actions, atomically and once per receipt."""
import uuid
from unittest.mock import patch

from django.test import TestCase, override_settings

from gravewright.maps import services
from gravewright.maps.models import AutomationRun, Receipt
from gravewright.tokens import services as tokens
from gravewright.tokens.test_visibility import SightScene
from .test_blueprint_events import definition, graph, set_value
from .test_levers import node


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class NativeTriggerTests(SightScene, TestCase):
    def owner(self, event, *actions):
        door = self.wall(3, kind='door')
        door.data['blueprint'] = definition(**{event: graph(event, *(actions or (set_value('Triggered'),)))})
        door.save(update_fields=['data'])
        return door

    def activate(self, rid=None):
        return services.command(self.campaign.pk, self.gm.pk, 'activate', {'mapId': str(self.scene.pk)}, rid or uuid.uuid4())

    def configure(self, *, values=None, rid=None, user=None):
        self.token.refresh_from_db()
        return tokens.command(self.campaign.pk, (user or self.gm).pk, 'configure',
            {'mapId': str(self.scene.pk), 'tokenIds': [str(self.token.pk)], 'expectedVersion': self.token.version,
             'values': values or {'rotation': 90}}, rid or uuid.uuid4())

    def test_scene_activation_executes_once_and_keeps_native_receipt(self):
        owner = self.owner('scene:activate')
        rid = uuid.uuid4()
        self.activate(rid); self.activate(rid)
        owner.refresh_from_db()
        self.assertTrue(owner.data['automationVariables']['Triggered']['value'])
        self.assertEqual(AutomationRun.objects.filter(scene=self.scene).count(), 1)
        self.assertEqual(Receipt.objects.filter(request_id=rid).count(), 1)

    def test_configuration_passes_token_context_and_ignores_noops_and_movement(self):
        owner = self.owner('token:configure')
        self.configure(user=self.player)
        run = AutomationRun.objects.get(scene=self.scene)
        self.assertEqual(run.data['context']['tokenId'], str(self.token.pk))
        self.assertEqual(run.data['context']['actorId'], str(self.actor.pk))
        self.configure(user=self.player)
        self.assertEqual(AutomationRun.objects.count(), 1)
        self.token.refresh_from_db()
        tokens.command(self.campaign.pk, self.gm.pk, 'move', {'mapId': str(self.scene.pk),
            'id': str(self.token.pk), 'expectedVersion': self.token.version, 'gridX': 1.5, 'gridY': 1, 'path': []}, uuid.uuid4())
        self.assertEqual(AutomationRun.objects.count(), 1)

    def test_configuration_retry_does_not_repeat_trigger(self):
        self.owner('token:configure')
        rid = uuid.uuid4()
        self.configure(rid=rid); self.configure(rid=rid)
        self.assertEqual(AutomationRun.objects.count(), 1)

    def test_failed_trigger_rolls_back_configuration_and_receipt(self):
        self.owner('token:configure', node('invalid', 'state', targetState='invalid-state'))
        rid = uuid.uuid4()
        with self.assertRaises(services.MapError):
            self.configure(rid=rid)
        self.token.refresh_from_db()
        self.assertEqual(self.token.rotation, 0)
        self.assertFalse(Receipt.objects.filter(request_id=rid).exists())
        self.assertFalse(AutomationRun.objects.exists())

    def test_paused_automation_keeps_configuration_without_authored_actions(self):
        owner = self.owner('token:configure')
        self.scene.settings['automationPaused'] = True; self.scene.save(update_fields=['settings'])
        self.configure()
        owner.refresh_from_db()
        self.assertNotIn('Triggered', owner.data.get('automationVariables', {}))
        self.token.refresh_from_db(); self.assertEqual(self.token.rotation, 90)

    def test_handler_bound_rejects_before_mutating_any_owner(self):
        owner = self.owner('scene:activate')
        with patch('gravewright.maps.blueprint_native_events.MAX_CHAIN_OPERATIONS', 0):
            with self.assertRaisesMessage(services.MapError, '32 element operations'):
                self.activate()
        owner.refresh_from_db()
        self.assertNotIn('Triggered', owner.data.get('automationVariables', {}))
        self.assertFalse(AutomationRun.objects.exists())
