"""Per-player tool grants augment audience/scene rules without granting GM powers."""
from uuid import uuid4
from datetime import timedelta
from django.test import TestCase
from django.utils import timezone
from api import clocks, clues, mindmaps
from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership, StreamerLink
from gravewright.journals.services import JournalError
from gravewright.maps.services import MapError
from gravewright.table import permission_services as permissions
from gravewright.table.models import ProgressClock, ProgressClue, MindMap
from gravewright.table import presentations


class ToolPermissionTests(TestCase):
    def setUp(self):
        self.gm = User.objects.create(email='tools-gm@example.test', name='GM', role='owner')
        self.player = User.objects.create(email='tools-player@example.test', name='Player')
        self.other = User.objects.create(email='tools-other@example.test', name='Other')
        self.streamer = User.objects.create(email='tools-stream@example.test', name='Streamer')
        self.campaign = Campaign.objects.create(owner=self.gm, name='Synthetic tool access')
        for user, role in ((self.gm, 'gm'), (self.player, 'player'), (self.other, 'player'), (self.streamer, 'streamer')):
            Membership.objects.create(campaign=self.campaign, user=user, role=role)
        StreamerLink.objects.create(campaign=self.campaign, guest=self.streamer,
                                    digest='synthetic-tool-permissions', expires_at=timezone.now() + timedelta(hours=1))
        self.clock = ProgressClock.objects.create(campaign=self.campaign, name='Clock', visibility='players', players_can_edit=True)
        self.clue = ProgressClue.objects.create(campaign=self.campaign, name='Clue', visibility='players', segments=4, value=4, content='Discovered content', gm_notes='PRIVATE_GM_NOTES')
        self.mindmap = MindMap.objects.create(campaign=self.campaign, name='Mind map', visibility='players', editor_ids=[str(self.player.pk)], document={'nodes': [{'id': str(uuid4()), 'label': 'Central idea'}], 'edges': []})
        self.rows = {'clocks': self.clock, 'clues': self.clue, 'mindmaps': self.mindmap}
        self.services = {'clocks': clocks, 'clues': clues, 'mindmaps': mindmaps}

    def grant(self, kind, grants):
        current = permissions.state(self.campaign.pk, self.gm.pk, kind, str(self.rows[kind].pk))
        return permissions.command(self.campaign.pk, self.gm.pk, kind, str(self.rows[kind].pk),
                                   {'version': current['version'], 'permissions': grants}, uuid4())

    def visible(self, kind, user):
        return self.services[kind].state(self.campaign.pk, user.pk)[kind]

    def test_show_players_respects_tool_grants_and_revocation(self):
        for kind, row in self.rows.items():
            self.grant(kind, {'default': 'none', str(self.player.pk): 'read' if kind == 'clues' else 'owner'})
            event = presentations.present(self.campaign.pk, self.gm.pk,
                {'kind': kind[:-1], 'id': str(row.pk)}, uuid4())['presentation']
            ticket = presentations.ticket(event, self.player.pk)
            view = presentations.resolve(ticket, self.player.pk)['view']
            self.assertEqual(view['id'], str(row.pk))
            self.assertFalse(view['canEdit'])
            self.assertFalse(view['canConfigure'])
            self.assertNotIn('gmNotes', view)
            self.assertNotIn('editorIds', view)
            with self.assertRaises(JournalError):
                presentations.resolve(presentations.ticket(event, self.other.pk), self.other.pk)
            self.grant(kind, {'default': 'none'})
            with self.assertRaises(JournalError):
                presentations.resolve(ticket, self.player.pk)

    def test_show_players_cannot_reveal_undiscovered_clues_or_private_links(self):
        event = presentations.present(self.campaign.pk, self.gm.pk,
            {'kind': 'clue', 'id': str(self.clue.pk)}, uuid4())['presentation']
        ticket = presentations.ticket(event, self.player.pk)
        self.clue.value = 0; self.clue.save(update_fields=['value'])
        with self.assertRaises(JournalError): presentations.resolve(ticket, self.player.pk)
        from gravewright.actors.models import Actor
        actor = Actor.objects.create(campaign=self.campaign, name='PRIVATE_ACTOR', permissions={})
        self.mindmap.document['nodes'][0]['links'] = [{'kind': 'actor', 'id': str(actor.pk)}]
        self.mindmap.save(update_fields=['document'])
        event = presentations.present(self.campaign.pk, self.gm.pk,
            {'kind': 'mindmap', 'id': str(self.mindmap.pk)}, uuid4())['presentation']
        view = presentations.resolve(presentations.ticket(event, self.player.pk), self.player.pk)['view']
        self.assertNotIn('PRIVATE_ACTOR', str(view))
        self.assertNotIn(str(actor.pk), str(view))
        self.assertTrue(view['document']['nodes'][0]['links'][0]['unavailable'])

    def test_legacy_access_is_preserved_until_explicit_grants(self):
        self.assertTrue(self.visible('clocks', self.player)[0]['canEdit'])
        self.assertTrue(self.visible('mindmaps', self.player)[0]['canEdit'])
        self.assertFalse(self.visible('mindmaps', self.other)[0]['canEdit'])
        self.assertNotIn('gmNotes', self.visible('clues', self.player)[0])
        for kind in self.rows:
            self.assertEqual(len(self.visible(kind, self.other)), 1)

    def test_grant_one_player_and_deny_default_and_explicit_override(self):
        for kind in self.rows:
            with self.subTest(kind=kind):
                self.grant(kind, {'default': 'none', str(self.player.pk): 'read'})
                self.assertEqual(len(self.visible(kind, self.player)), 1)
                self.assertFalse(self.visible(kind, self.player)[0]['canEdit'])
                self.assertEqual(self.visible(kind, self.other), [])
                self.assertEqual(len(self.visible(kind, self.gm)), 1)
                self.grant(kind, {'default': 'read', str(self.player.pk): 'none'})
                self.assertEqual(self.visible(kind, self.player), [])
                self.assertEqual(len(self.visible(kind, self.other)), 1)
        with self.assertRaises(MapError):
            mindmaps.read(self.campaign.pk, self.player.pk, str(self.mindmap.pk))

    def test_edit_grant_controls_progress_and_graph_but_not_configuration(self):
        for kind in ('clocks', 'mindmaps'):
            self.grant(kind, {'default': 'none', str(self.other.pk): 'owner'})
            self.assertTrue(self.visible(kind, self.other)[0]['canEdit'])
            self.assertFalse(self.visible(kind, self.other)[0]['canConfigure'])
        row = self.visible('clocks', self.other)[0]
        payload = {'id': row['id'], 'version': row['version'], 'delta': 1}
        result = clocks.command(self.campaign.pk, self.other.pk, 'advance', payload, uuid4())
        self.assertEqual(result['clock']['value'], 1)
        with self.assertRaises(MapError):
            clocks.command(self.campaign.pk, self.other.pk, 'update', {'id': row['id'], 'version': result['clock']['version'], 'name': 'Forbidden'}, uuid4())
        self.grant('clocks', {'default': 'read'})
        row = self.visible('clocks', self.other)[0]
        with self.assertRaises(MapError):
            clocks.command(self.campaign.pk, self.other.pk, 'advance', {'id': row['id'], 'version': row['version'], 'delta': 1}, uuid4())

    def test_grants_do_not_reveal_hidden_or_undiscovered_clues(self):
        self.grant('clues', {'default': 'read'})
        self.clue.value = 3; self.clue.save(update_fields=['value'])
        self.assertEqual(self.visible('clues', self.player), [])
        self.clue.value = 4; self.clue.visibility = 'gm'; self.clue.save(update_fields=['value', 'visibility'])
        self.assertEqual(self.visible('clues', self.player), [])
        self.clock.visibility = 'gm'; self.clock.save(update_fields=['visibility'])
        self.grant('clocks', {'default': 'owner'})
        self.assertEqual(self.visible('clocks', self.player), [])

    def test_streamer_is_read_only_even_with_owner_default(self):
        for kind in ('clocks', 'mindmaps'):
            self.grant(kind, {'default': 'owner'})
            self.assertFalse(self.visible(kind, self.streamer)[0]['canEdit'])

    def test_revocation_blocks_old_clock_operation_retry(self):
        row = self.visible('clocks', self.player)[0]
        payload = {'id': row['id'], 'version': row['version'], 'delta': 1}; request = uuid4()
        clocks.command(self.campaign.pk, self.player.pk, 'advance', payload, request)
        self.grant('clocks', {'default': 'none'})
        with self.assertRaises(MapError):
            clocks.command(self.campaign.pk, self.player.pk, 'advance', payload, request)

    def test_only_gm_can_configure_and_stale_revision_is_rejected(self):
        for kind in self.rows:
            row_id = str(self.rows[kind].pk)
            with self.assertRaises(JournalError):
                permissions.state(self.campaign.pk, self.player.pk, kind, row_id)
            initial = permissions.state(self.campaign.pk, self.gm.pk, kind, row_id)
            self.grant(kind, {'default': 'none'})
            with self.assertRaises(JournalError):
                permissions.command(self.campaign.pk, self.gm.pk, kind, row_id,
                                    {'version': initial['version'], 'permissions': {'default': 'read'}}, uuid4())

    def test_resource_links_follow_current_tool_grants(self):
        from gravewright.journals.services import member
        from gravewright.table.resource_links import Resolver
        for kind, singular in (('clocks', 'clock'), ('clues', 'clue'), ('mindmaps', 'mindmap')):
            reference = {'kind': singular, 'id': str(self.rows[kind].pk)}
            self.assertIsNotNone(Resolver(member(self.campaign.pk, self.player.pk)).resolve(reference))
            self.grant(kind, {'default': 'none'})
            self.assertIsNone(Resolver(member(self.campaign.pk, self.player.pk)).resolve(reference))

    def test_existing_configuration_and_grants_stay_consistent(self):
        self.grant('clocks', {'default': 'none', str(self.player.pk): 'owner', str(self.other.pk): 'none'})
        self.clock.refresh_from_db()
        self.assertFalse(self.clock.players_can_edit)
        clocks.command(self.campaign.pk, self.gm.pk, 'update',
                       {'id': str(self.clock.pk), 'version': self.clock.version, 'playersCanEdit': False, 'name': 'Renamed'}, uuid4())
        self.assertEqual(self.visible('clocks', self.other), [])
        self.clock.refresh_from_db()
        clocks.command(self.campaign.pk, self.gm.pk, 'update',
                       {'id': str(self.clock.pk), 'version': self.clock.version, 'playersCanEdit': True}, uuid4())
        self.assertEqual(self.visible('clocks', self.other), [])
        self.assertTrue(self.visible('clocks', self.player)[0]['canEdit'])
        self.grant('mindmaps', {'default': 'none', str(self.other.pk): 'owner'})
        self.mindmap.refresh_from_db()
        self.assertEqual(self.mindmap.editor_ids, [str(self.other.pk)])
        mindmaps.command(self.campaign.pk, self.gm.pk, 'update',
                         {'id': str(self.mindmap.pk), 'version': self.mindmap.version, 'editorIds': []}, uuid4())
        self.assertFalse(self.visible('mindmaps', self.other)[0]['canEdit'])
        self.assertEqual(self.visible('mindmaps', self.player), [])
