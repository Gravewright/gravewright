import uuid
import json

from django.test import TestCase

from gravewright.maps import levels, objects, services
from gravewright.maps.models import SceneLevel, SceneObject, SceneState
from gravewright.tokens import services as tokens
from gravewright.tokens.test_visibility import SightScene


class LevelTests(SightScene, TestCase):
    def floor(self, **changes):
        return SceneLevel.objects.create(scene=self.scene, name='Upper floor', bottom=3, top=6, visibility='players', **changes)

    def select(self, level, user=None, rid=None):
        return levels.command(self.campaign.pk, (user or self.gm).pk, 'select',
                              {'sceneId': str(self.scene.pk), 'levelId': str(level.pk) if level else None}, rid or uuid.uuid4())

    def test_private_levels_never_reach_players_and_selecting_does_not_move_a_token(self):
        public = self.floor()
        secret = SceneLevel.objects.create(scene=self.scene, name='Secret', bottom=6, top=9)
        value = levels.state(self.campaign.pk, self.player.pk, self.scene.pk)
        self.assertEqual([row['id'] for row in value['levels']], [str(public.pk)])
        with self.assertRaises(services.MapError):
            self.select(secret, self.player)
        self.select(public, self.player)
        self.token.refresh_from_db()
        self.assertIsNone(self.token.level_id)
        token_state = tokens.state(self.campaign.pk, self.player.pk, self.scene.pk)
        self.assertEqual(token_state['levelId'], str(public.pk))
        self.assertEqual(token_state['tokens'], [])
        self.assertIsNone(tokens.state(self.campaign.pk, self.gm.pk, self.scene.pk)['levelId'])

    def test_objects_tokens_lighting_and_fog_are_projected_only_from_the_selected_floor(self):
        floor = self.floor()
        upper = self.enemy(3, level=floor, elevation=3)
        wall = self.wall(4); wall.level = floor; wall.save()
        self.select(floor, self.player)
        scene = services.scene(self.scene.pk, self.who)
        state = objects.layer_state(scene, self.who)
        self.assertEqual(state['levelId'], str(floor.pk))
        self.assertEqual([row['id'] for row in state['walls']], [str(wall.pk)])
        self.assertEqual(state['lighting']['mode'], 'none')
        self.assertEqual([row['id'] for row in tokens.rows(scene, self.who)], [str(upper.pk)])
        with self.assertRaises(services.MapError):
            tokens.get(self.token.pk, self.who)
        self.select(None, self.player)
        scene = services.scene(self.scene.pk, self.who)
        self.assertIsNone(tokens.state(self.campaign.pk, self.player.pk, self.scene.pk)['levelId'])
        self.assertEqual(objects.layer_state(scene, self.who)['walls'], [])
        self.assertEqual(objects.environment(scene).pk, self.state.pk)

    def test_native_edits_and_new_objects_stay_on_the_selected_floor(self):
        floor = self.floor(); self.select(floor)
        who = services.member(self.campaign.pk, self.gm.pk)
        scene = services.scene(self.scene.pk, who)
        created = SceneObject.objects.create(scene=scene, kind='walls', data=objects.wall({'x1': 1, 'y1': 0, 'x2': 1, 'y2': 30}))
        self.assertEqual(created.level_id, floor.pk)
        self.assertEqual(objects.environment(scene).pk, floor.pk)
        self.select(None)
        with self.assertRaises(services.MapError):
            objects.get_object(services.scene(self.scene.pk, who), created.pk)

    def test_assign_is_atomic_and_retries_do_not_apply_again(self):
        floor = self.floor(); wall = self.wall(4)
        payload = {'sceneId': str(self.scene.pk), 'levelId': str(floor.pk),
                   'tokens': [{'id': str(self.token.pk), 'expectedVersion': self.token.version}],
                   'objects': [{'id': str(wall.pk), 'expectedVersion': wall.version + 1}]}
        rid = uuid.uuid4()
        with self.assertRaises(services.MapError):
            levels.command(self.campaign.pk, self.gm.pk, 'assign', payload, rid)
        self.token.refresh_from_db(); self.assertIsNone(self.token.level_id)
        payload['objects'][0]['expectedVersion'] = wall.version
        levels.command(self.campaign.pk, self.gm.pk, 'assign', payload, rid)
        self.token.refresh_from_db(); revision = self.token.version
        self.assertEqual(self.token.level_id, floor.pk); self.assertEqual(self.token.elevation, 3)
        levels.command(self.campaign.pk, self.gm.pk, 'assign', payload, rid)
        self.token.refresh_from_db(); self.assertEqual(self.token.version, revision)
        payload['levelId'] = None
        with self.assertRaises(services.MapError):
            levels.command(self.campaign.pk, self.gm.pk, 'assign', payload, rid)

    def test_creation_checks_revision_bounds_and_gm_role(self):
        payload = {'sceneId': str(self.scene.pk), 'expectedVersion': self.scene.version, 'name': 'Floor', 'bottom': 3, 'top': 6}
        with self.assertRaises(services.MapError):
            levels.command(self.campaign.pk, self.player.pk, 'create', payload, uuid.uuid4())
        result = levels.command(self.campaign.pk, self.gm.pk, 'create', payload, uuid.uuid4())
        self.assertEqual(len(result['levels']), 1)
        with self.assertRaises(services.MapError):
            levels.command(self.campaign.pk, self.gm.pk, 'create', payload, uuid.uuid4())

    def test_removal_requires_an_explicit_destination_and_preserves_objects(self):
        floor = self.floor(); wall = self.wall(4); wall.level = floor; wall.save()
        payload = {'sceneId': str(self.scene.pk), 'levelId': str(floor.pk), 'expectedVersion': floor.version}
        with self.assertRaises(services.MapError):
            levels.command(self.campaign.pk, self.gm.pk, 'remove', payload, uuid.uuid4())
        payload['destinationId'] = None
        rid = uuid.uuid4()
        levels.command(self.campaign.pk, self.gm.pk, 'remove', payload, rid)
        wall.refresh_from_db(); self.assertIsNone(wall.level_id)
        levels.command(self.campaign.pk, self.gm.pk, 'remove', payload, rid)

    def test_deleting_a_scene_still_removes_its_floors_and_content(self):
        floor = self.floor(); self.enemy(3, level=floor)
        wall = self.wall(4); wall.level = floor; wall.save()
        self.scene.delete()
        self.assertFalse(SceneLevel.objects.filter(pk=floor.pk).exists())

    def test_campaign_copy_remaps_floors_and_keeps_their_environment(self):
        from gravewright.administration.archives import export_campaign, import_campaign
        from gravewright.maps.models import Scene
        floor = self.floor()
        floor.fog = {'enabled': True, 'baseline': 'hide_all', 'ops': [], 'version': 2}
        floor.save()
        wall = self.wall(4); wall.level = floor; wall.save()
        token = self.enemy(3, level=floor)
        copied = import_campaign(export_campaign(self.campaign), self.gm, 'Floor copy')
        scene = Scene.objects.get(campaign=copied)
        other = SceneLevel.objects.get(scene=scene)
        self.assertNotEqual(other.pk, floor.pk)
        self.assertEqual(other.fog, floor.fog)
        self.assertEqual(scene.elements.get().level_id, other.pk)
        self.assertEqual(scene.tokens.get(actor__name=token.actor.name).level_id, other.pk)
        self.assertEqual(wall.level_id, floor.pk)

    def test_cross_scene_archive_links_are_rejected(self):
        floor = self.floor()
        from django.core import serializers
        rows = serializers.serialize('python', [floor])
        rows.append({'model': 'gravewright_tokens.token', 'pk': str(uuid.uuid4()),
                     'fields': {'scene': str(uuid.uuid4()), 'level': str(floor.pk)}})
        with self.assertRaises(services.MapError):
            levels.validate_archive(rows)

    def test_floor_fog_and_pointer_identity_do_not_follow_another_floor(self):
        from gravewright.maps import fog, cursors, drawings
        floor = self.floor()
        floor.fog = {'enabled': True, 'baseline': 'hide_all', 'ops': [], 'version': 1}
        floor.lighting = {'mode': 'manual'}
        floor.drawings = {'version': 7, 'rows': []}; floor.save()
        self.select(floor, self.player)
        scene = services.scene(self.scene.pk, self.who)
        self.assertFalse(fog.current(scene).point(0, 0))
        self.assertEqual(drawings.replay(scene, self.who)['version'], 7)
        self.assertEqual(cursors.identity(self.who, scene.pk)['levelId'], str(floor.pk))
        self.select(None, self.player)
        base = services.scene(self.scene.pk, self.who)
        self.assertIsNone(fog.current(base))
        self.assertIsNone(cursors.identity(self.who, scene.pk)['levelId'])

    def test_removing_floor_environment_requires_explicit_discard(self):
        floor = self.floor(); floor.lighting = {'mode': 'dynamic'}; floor.save()
        payload = {'sceneId': str(self.scene.pk), 'levelId': str(floor.pk),
                   'expectedVersion': floor.version, 'destinationId': None}
        with self.assertRaises(services.MapError):
            levels.command(self.campaign.pk, self.gm.pk, 'remove', payload, uuid.uuid4())
        self.assertTrue(SceneLevel.objects.filter(pk=floor.pk).exists())
        levels.command(self.campaign.pk, self.gm.pk, 'remove', {**payload, 'discardState': True}, uuid.uuid4())

    def test_get_endpoint_cannot_mutate_and_does_not_expose_private_floors(self):
        floor = self.floor()
        self.client.force_login(self.player)
        path = f'/api/tables/{self.campaign.pk}/api'
        response = self.client.get(path, {'question': json.dumps({'domain': 'levels', 'method': 'list',
            'payload': {'sceneId': str(self.scene.pk)}})})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['value']['levels'][0]['id'], str(floor.pk))
        denied = self.client.get(path, {'question': json.dumps({'domain': 'levels', 'method': 'remove',
            'payload': {'sceneId': str(self.scene.pk), 'levelId': str(floor.pk)}})})
        self.assertEqual(denied.status_code, 403)
        self.assertTrue(SceneLevel.objects.filter(pk=floor.pk).exists())

    def test_level_selection_from_another_scene_is_refused(self):
        from gravewright.maps.models import Scene
        other = Scene.objects.create(campaign=self.campaign, name='Other', width=1000, height=1000)
        floor = SceneLevel.objects.create(scene=other, name='Other floor', bottom=3, top=6, visibility='players')
        with self.assertRaises(services.MapError):
            self.select(floor)
        self.assertIsNone(levels.state(self.campaign.pk, self.gm.pk, self.scene.pk)['selected'])

    def test_view_binding_cannot_reuse_another_readers_selected_floor(self):
        from gravewright.tokens import visibility
        floor = self.floor(); self.select(floor)
        gm = services.member(self.campaign.pk, self.gm.pk)
        token = self.enemy(3, level=floor)
        token.scene = services.scene(self.scene.pk, gm)
        self.assertTrue(visibility.receives(token, gm))
        self.assertFalse(visibility.receives(token, self.who))
        self.assertTrue(visibility.receives(token, gm))

    def test_upper_floor_does_not_deliver_the_base_raster_and_old_tile_urls_expire(self):
        from io import BytesIO
        from PIL import Image
        from django.core.files.base import ContentFile
        from gravewright.maps.models import Tile
        picture = BytesIO(); Image.new('RGB', (512, 512), 'red').save(picture, 'WEBP')
        tile = Tile(scene=self.scene, lod=0, x=0, y=0)
        tile.file.save('level-fixture.webp', ContentFile(picture.getvalue()))
        self.client.force_login(self.player)
        path = f'/api/maps/{self.scene.pk}/tiles/0/0/0.webp'
        floor = self.floor(); self.select(floor, self.player)
        response = self.client.get(path, {'floor': str(floor.pk)})
        self.assertEqual(response.status_code, 200)
        with Image.open(BytesIO(response.content)) as image:
            self.assertEqual(image.getchannel('A').getextrema(), (0, 0))
        self.assertEqual(self.client.get(path, {'floor': ''}).status_code, 404)

    def test_floor_assignment_is_in_the_post_commit_refresh_set(self):
        from gravewright.realtime.dispatch import refreshes
        names = set(refreshes(self.campaign.pk, 'maps', 'update', {'levels': True}))
        self.assertTrue({'maps', 'maps.layers', 'tokens', 'resources:audio', 'resources:cards', 'resources:combat', 'live'} <= names)

    def test_snapshot_restores_floor_ids_and_legacy_content_stays_on_base(self):
        from gravewright.administration.archives import export_campaign, import_campaign
        floor = self.floor(); wall = self.wall(4); wall.level = floor; wall.save()
        self.select(floor, self.player)
        raw = export_campaign(self.campaign, snapshot=True)
        floor.name = 'Changed'; floor.save()
        wall.level = None; wall.save()
        import_campaign(raw, self.gm, target=self.campaign)
        floor.refresh_from_db(); wall.refresh_from_db(); self.token.refresh_from_db()
        self.assertEqual(floor.name, 'Upper floor'); self.assertEqual(wall.level_id, floor.pk)
        self.assertIsNone(self.token.level_id)
        self.assertIsNone(levels.state(self.campaign.pk, self.player.pk, self.scene.pk)['selected'])
