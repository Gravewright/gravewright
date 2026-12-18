"""Training computes without write locks and rejects candidates made stale before commit."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from unittest.mock import patch

from django.db import connection, connections
from django.test import TransactionTestCase
from django.utils import timezone

from gravewright.campaigns.models import Membership
from gravewright.maps import wall_training as lab, wall_refinement
from gravewright.maps.models import Receipt, SceneState, Tile, WallTrainingSet, WallTrainingSample
from gravewright.maps.services import MapError
from gravewright.realtime.models import PresenceConnection
from gravewright.realtime.services import renew
from . import test_wall_training as fixtures


class WallTrainingTransactionTests(TransactionTestCase):
    setUp = fixtures.WallTrainingTests.setUp
    make_scene = fixtures.WallTrainingTests.make_scene
    state = fixtures.WallTrainingTests.state
    payload = fixtures.WallTrainingTests.payload
    send = fixtures.WallTrainingTests.send

    def seed_samples(self):
        dataset = WallTrainingSet.objects.create(campaign=self.campaign)
        with lab.raster(self.scene) as image:
            source = lab.source_key(image)
            bounds = [(True, [x, y, 3]) for x in (8, 24, 104, 120) for y in (8, 40, 72, 104)]
            bounds += [(False, [x, y, 32]) for x in (160, 224) for y in (0, 64)]
            WallTrainingSample.objects.bulk_create([
                WallTrainingSample(dataset=dataset, scene=self.scene, source=source,
                                   label=label, partition='train', bounds=region, features=lab.descriptor(image, region))
                for label, region in bounds
            ])

    def interrupted(self, payload, mutation):
        original = lab.prepare
        def prepare(*args, **kwargs):
            result = original(*args, **kwargs)
            mutation()
            return result
        with patch.object(lab, 'prepare', side_effect=prepare), self.assertRaises(MapError) as error:
            lab.command(self.scene.pk, self.gm.pk, payload)
        self.assertIn(error.exception.code, ('conflict', 'forbidden'))
        self.assertFalse(Receipt.objects.filter(request_id=payload['request_id']).exists())

    def test_heavy_work_and_replay_leave_presence_writes_unblocked(self):
        self.seed_samples()
        membership = Membership.objects.get(campaign=self.campaign, user=self.gm)
        lease = PresenceConnection.objects.create(membership=membership, expires_at=timezone.now())
        calls = set()
        def presence():
            try:
                if connection.vendor == 'sqlite':
                    with connection.cursor() as cursor:
                        cursor.execute('PRAGMA busy_timeout=250')
                return renew(lease.pk, membership.pk)
            finally:
                connections.close_all()
        def guarded(name, function, probe=False):
            def run(*args, **kwargs):
                self.assertFalse(connection.in_atomic_block, name)
                calls.add(name)
                if probe:
                    with ThreadPoolExecutor(max_workers=1) as executor:
                        self.assertFalse(executor.submit(presence).result(timeout=2))
                return function(*args, **kwargs)
            return run
        with ExitStack() as stack:
            for module, name, probe in [
                (lab, 'raster', False), (lab, 'fit', True), (lab, 'mask_samples', True),
                (lab, 'projection', False), (lab, 'wall_region_count', False),
                (lab.wall_pixels, 'features', False), (lab.wall_pixels, 'probabilities', False),
                (lab.wall_pixels, 'segments', False), (wall_refinement, 'refine', True),
            ]:
                stack.enter_context(patch.object(module, name, side_effect=guarded(name, getattr(module, name), probe)))
            self.send('train')
            detection = self.payload('detect', architecture='straight')
            result = lab.command(self.scene.pk, self.gm.pk, detection)
            self.assertEqual(lab.command(self.scene.pk, self.gm.pk, detection), result)
            refined = self.send('refine', token=result['preview']['token'])
            self.send('confirm', token=refined['preview']['token'])
            painted = self.send('paint', points=[[210, 210]], diameter=12, label=1)
            self.send('restore', edit=painted['edit'])
        self.assertTrue({'fit', 'refine', 'mask_samples', 'segments', 'projection'} <= calls)
        lease.refresh_from_db()
        self.assertGreater(lease.expires_at, timezone.now())

    def test_new_sample_during_detection_wins_and_discarded_model_has_no_receipt(self):
        self.seed_samples()
        payload = self.payload('detect', architecture='straight')
        original = lab.prepare
        winner = {}
        def prepare(*args, **kwargs):
            result = original(*args, **kwargs)
            with patch.object(lab, 'prepare', original):
                winner.update(self.send('paint', points=[[210, 210]], diameter=12, label=1))
            return result
        with patch.object(lab, 'prepare', side_effect=prepare), self.assertRaises(MapError) as error:
            lab.command(self.scene.pk, self.gm.pk, payload)
        self.assertEqual(error.exception.code, 'conflict')
        self.assertEqual(self.state()['samples'], winner['samples'])
        self.assertEqual(self.state()['version'], winner['version'])
        self.assertFalse(WallTrainingSet.objects.get().classifier)
        self.assertFalse(Receipt.objects.filter(request_id=payload['request_id']).exists())

    def test_scene_changes_during_detect_refine_or_confirm_discard_candidate(self):
        self.seed_samples()
        for action in ('detect', 'refine', 'confirm'):
            preview = self.send('detect', architecture='straight')['preview']
            before = self.state()
            payload = self.payload(action, architecture='straight', token=preview['token'])
            def change_scene():
                env = SceneState.objects.get(scene=self.scene)
                env.version += 1
                env.save(update_fields=['version'])
            with self.subTest(action=action):
                self.interrupted(payload, change_scene)
                self.assertEqual(self.state(), before)
                self.assertEqual(self.scene.elements.count(), 0)

    def test_changed_raster_and_revoked_permission_cannot_commit_paint(self):
        payload = self.payload('paint', points=[[20, 20]], diameter=8, label=2)
        tile = Tile.objects.get(scene=self.scene)
        original_name = tile.file.name
        self.interrupted(payload, lambda: Tile.objects.filter(pk=tile.pk).update(file='changed.webp'))
        self.assertFalse(WallTrainingSet.objects.exists())
        Tile.objects.filter(pk=tile.pk).update(file=original_name)
        self.interrupted(payload, lambda: Membership.objects.filter(campaign=self.campaign, user=self.gm).update(role='player'))
        self.assertFalse(WallTrainingSet.objects.exists())

    def test_held_out_raster_is_rechecked_before_model_commit(self):
        self.seed_samples()
        other = self.make_scene(offset=10)
        for label, x in ((True, 0), (False, 160)):
            for y in (0, 64):
                self.send(row=other, bounds=[x, y, 32], label=label, partition='evaluation')
        payload = self.payload('detect', architecture='straight')
        version = WallTrainingSet.objects.get().version
        self.interrupted(payload, lambda: Tile.objects.filter(scene=other).update(file='changed-evaluation.webp'))
        self.assertEqual(WallTrainingSet.objects.get().version, version)
        self.assertFalse(WallTrainingSet.objects.get().classifier)

    def test_same_request_committed_while_preparing_replays_once(self):
        payload = self.payload('paint', points=[[20, 20]], diameter=8, label=2)
        original = lab.prepare
        winner = {}
        def prepare(*args, **kwargs):
            result = original(*args, **kwargs)
            with patch.object(lab, 'prepare', original):
                winner.update(lab.command(self.scene.pk, self.gm.pk, payload))
            return result
        with patch.object(lab, 'prepare', side_effect=prepare):
            result = lab.command(self.scene.pk, self.gm.pk, payload)
        self.assertEqual(result, winner)
        self.assertEqual(WallTrainingSet.objects.get().version, 2)
        self.assertEqual(Receipt.objects.filter(request_id=payload['request_id']).count(), 1)
        self.assertEqual(result['samples'], self.state()['samples'])
