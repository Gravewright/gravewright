"""Permissions, source isolation, retry safety and held-out classifier metrics."""
from io import BytesIO
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from uuid import uuid4

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings, SimpleTestCase
from PIL import Image

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership
from gravewright.maps import wall_training as lab
from gravewright.maps.models import Scene, Tile, WallTrainingSet, WallTrainingSample
from gravewright.maps.services import MapError


class MetricTests(SimpleTestCase):
    def test_full_raster_accepts_all_classes_without_a_sample_quota(self):
        import numpy as np
        labels = np.tile(np.repeat([1, 2, 3], [12, 12, 8]), (1024, 32)).astype(np.uint8)
        row = Scene(width=1024, height=1024)
        dataset = WallTrainingSet()
        with Image.new('RGB', (1024, 1024), (30, 60, 90)) as image, Image.fromarray(labels) as mask:
            samples = lab.mask_samples(dataset, row, 'source', image, [], mask, 'train')
        self.assertEqual(len(samples), 3072)
        self.assertEqual(sum(sample.label is None for sample in samples), 1024)
        with lab.annotation_mask((1024, 1024), samples) as restored:
            np.testing.assert_array_equal(np.asarray(restored), labels)

    def test_ignored_records_never_change_training_or_evaluation(self):
        rows = [SimpleNamespace(partition='train', source='train', label=value, features=[int(value)])
                for _ in range(4) for value in (False, True)]
        ignored = SimpleNamespace(partition='train', source='ignored', label=None, features=[])
        model = lab.fit(rows)
        self.assertEqual(lab.fit(rows+[ignored]), model)
        evaluated = [SimpleNamespace(partition='evaluation', source='held-out', label=value, features=[int(value)])
                     for _ in range(2) for value in (False, True)]
        ignored.partition = 'evaluation'
        self.assertEqual(lab.evaluate(model, evaluated+[ignored]), lab.evaluate(model, evaluated))

    def test_marks_override_predictions_and_forced_short_wall_survives_cleanup(self):
        import numpy as np
        from gravewright.maps import wall_pixels
        prediction = np.ones((128, 128), dtype=np.float32)
        marks = np.ones((128, 128), dtype=np.uint8)
        marks[40:43, 50:59] = 2
        mask, forced = wall_pixels.detection_mask(prediction, marks)
        np.testing.assert_array_equal(mask, marks == 2)
        self.assertEqual(len(wall_pixels.segments(prediction, 1, annotations=marks)), 1)
        prediction[:] = 0
        np.testing.assert_array_equal(wall_pixels.detection_mask(prediction, marks)[0], forced)

    def test_ignore_clips_finished_wall_at_exact_borders_without_boundary_lines(self):
        import numpy as np
        from gravewright.maps import wall_pixels
        prediction = np.zeros((128, 128), dtype=np.float32)
        prediction[50:59, 10:118] = 1
        marks = np.zeros_like(prediction, dtype=np.uint8)
        marks[20:100, 50:70] = 3
        for mode in wall_pixels.ARCHITECTURES:
            original = wall_pixels.segments(prediction, 1, mode)
            clipped = wall_pixels.segments(prediction, 1, mode, marks)
            self.assertEqual(len(original), 1)
            self.assertEqual(len(clipped), 2)
            self.assertEqual(clipped[0][:2], original[0][:2])
            self.assertEqual(clipped[0][2], 50)
            self.assertEqual(clipped[1][0], 70)
            self.assertEqual(clipped[1][2:], original[0][2:])
            self.assertTrue(all(y == original[0][1] for s in clipped for y in s[1::2]))
        marks[:] = 3
        self.assertEqual(wall_pixels.segments(prediction, 1, annotations=marks), [])

    def test_ignore_splits_diagonals_and_multiple_holes_exactly(self):
        import numpy as np
        from gravewright.maps.wall_clipping import clip
        excluded = np.zeros((40, 40), dtype=bool)
        excluded[10:13, :] = True
        excluded[20:24, :] = True
        line = [([1.5, 1.5], [35.5, 35.5])]
        result = clip(line, excluded)
        np.testing.assert_allclose(result, [([1.5,1.5],[10,10]),([13,13],[20,20]),([24,24],[35.5,35.5])])
        reverse = clip([(line[0][1], line[0][0])], excluded)
        np.testing.assert_allclose(reverse, [(b,a) for a,b in reversed(result)])

    def test_cleanup_uses_isolation_and_preserves_connected_short_walls(self):
        import numpy as np
        from gravewright.maps import wall_pixels
        prediction = np.zeros((128, 128), dtype=np.float32)
        prediction[20:25, 10:110] = 1
        prediction[20:36, 60:65] = 1
        prediction[70:76, 70:76] = 1
        mask, _ = wall_pixels.detection_mask(prediction)
        self.assertFalse(mask[70:76, 70:76].any())
        self.assertTrue(mask[30, 62])
        lines = wall_pixels.segments(prediction, 1)
        self.assertTrue(any(max(s[1::2]) > 30 for s in lines))

    def test_straight_intersects_snapped_horizontal_diagonal_and_vertical_lines(self):
        import numpy as np
        from gravewright.maps import wall_pixels
        lines = [([10,20],[51,21]),([51,21],[80,53]),([80,53],[81,95])]
        result = wall_pixels.straighten(lines, np.ones((128,128), dtype=bool))
        self.assertEqual(result[0][1], result[1][0])
        self.assertEqual(result[1][1], result[2][0])
        self.assertEqual(result[0][0][1], result[0][1][1])
        self.assertEqual(result[2][0][0], result[2][1][0])
        a,b = result[1]
        self.assertAlmostEqual(b[0]-a[0], b[1]-a[1])

    def test_ground_weight_is_applied_after_class_balancing(self):
        import numpy as np
        from gravewright.maps import wall_pixels
        # Identical descriptors expose the class prior even with 10x more ground.
        rows = [SimpleNamespace(partition='train', features=[0], label=False) for _ in range(100)]
        rows += [SimpleNamespace(partition='train', features=[0], label=True) for _ in range(10)]
        planes = np.zeros((1, 1, 1), dtype=np.float32)
        balanced = lab.fit(rows, wall_pixels.ALGORITHM)
        weighted = lab.fit(rows, wall_pixels.ALGORITHM, ground_weight=1.5)
        self.assertAlmostEqual(float(wall_pixels.probabilities(balanced, planes)[0, 0]), .5, places=5)
        self.assertAlmostEqual(float(wall_pixels.probabilities(weighted, planes)[0, 0]), .4, places=5)

    def test_architecture_preserves_curves_or_aligns_nearly_straight_walls(self):
        import numpy as np
        from PIL import ImageDraw
        from gravewright.maps import wall_pixels
        image = Image.new('F', (256, 256))
        draw = ImageDraw.Draw(image)
        draw.ellipse((30, 30, 226, 226), outline=1, width=14)
        curve = np.asarray(image)
        organic = wall_pixels.segments(curve, 1, 'organic')
        hybrid = wall_pixels.segments(curve, 1, 'hybrid')
        straight = wall_pixels.segments(curve, 1, 'straight')
        self.assertGreater(len(organic), len(hybrid))
        self.assertGreaterEqual(len(hybrid), len(straight))
        image = Image.new('F', (128, 128))
        ImageDraw.Draw(image).rectangle((10, 10, 118, 118), outline=1, width=9)
        lines = wall_pixels.segments(np.asarray(image), 1, 'straight')
        self.assertEqual(len(lines), 4)
        self.assertTrue(all(x1 == x2 or y1 == y2 for x1, y1, x2, y2 in lines))
        # Strong diagonals must remain diagonal, not become a staircase.
        diamond = [(64, 10), (118, 64), (64, 118), (10, 64), (64, 10)]
        lines = list(zip(diamond, diamond[1:]))
        np.testing.assert_allclose(wall_pixels.straighten(lines, np.ones((128, 128), dtype=bool)), lines)

    def test_rooms_have_one_centerline_loop_each_without_losing_any_rooms(self):
        import numpy as np
        from PIL import ImageDraw
        from gravewright.maps import wall_pixels
        image = Image.new('F', (800, 800))
        draw = ImageDraw.Draw(image)
        for y in range(10, 800, 80):
            for x in range(10, 800, 80):
                draw.rectangle((x, y, x+60, y+60), outline=1, width=7)
        result = wall_pixels.segments(np.asarray(image), 2)
        self.assertLessEqual(len(result), 1024)
        rings = []
        current = []
        for segment in result:
            if current:
                self.assertEqual(current[-1][2:], segment[:2])
            current.append(segment)
            if current[0][:2] == segment[2:]:
                rings.append(current)
                current = []
        self.assertFalse(current)
        self.assertEqual(len(rings), 100)
        # One internal loop per room, including the last room; no doubled borders.
        cells = {}
        for ring in rings:
            key = (int(min(s[0] for s in ring) // 160), int(min(s[1] for s in ring) // 160))
            cells[key] = cells.get(key, 0) + 1
        self.assertEqual(cells, {(x, y): 1 for x in range(10) for y in range(10)})

    def test_thin_and_thick_walls_produce_one_internal_line(self):
        import numpy as np
        from gravewright.maps import wall_pixels
        for width in (3, 15):
            probability = np.zeros((256, 256), dtype=np.float32)
            probability[10:218, 60:60+width] = 1
            for mode in wall_pixels.ARCHITECTURES:
                with self.subTest(width=width, mode=mode):
                    result = wall_pixels.segments(probability, 1, mode)
                    self.assertEqual(len(result), 1)
                    x1, y1, x2, y2 = result[0]
                    self.assertEqual(x1, 60+width/2)
                    self.assertEqual(x2, x1)
                    self.assertGreater(abs(y2-y1), 180)

    def test_junctions_share_endpoints_and_short_spurs_are_removed(self):
        import numpy as np
        from collections import Counter
        from gravewright.maps import wall_pixels
        probability = np.zeros((256, 256), dtype=np.float32)
        probability[45:56, 20:221] = 1
        probability[45:221, 115:126] = 1
        probability[42:46, 60:63] = 1
        for mode in wall_pixels.ARCHITECTURES:
            result = wall_pixels.segments(probability, 1, mode)
            self.assertEqual(len(result), 3)
            degree = Counter(tuple(point) for s in result for point in (s[:2], s[2:]))
            self.assertEqual(sorted(degree.values()), [1, 1, 1, 3])

    def test_passages_stay_open_and_simplification_stays_inside_walls(self):
        import numpy as np
        from scipy import ndimage
        from gravewright.maps import wall_pixels
        probability = np.zeros((256, 256), dtype=np.float32)
        probability[45:56, 20:111] = 1
        probability[45:56, 120:221] = 1
        probability[45:221, 210:221] = 1
        mask = ndimage.gaussian_filter(probability, .8) > .5
        for mode in wall_pixels.ARCHITECTURES:
            result = wall_pixels.segments(probability, 1, mode)
            self.assertGreaterEqual(len(result), 3)
            for x1, y1, x2, y2 in result:
                values = np.linspace([x1, y1], [x2, y2], 1000).astype(int)
                self.assertTrue(mask[values[:, 1], values[:, 0]].all())
                self.assertFalse(min(x1, x2) < 111 and max(x1, x2) >= 120)

    def test_uncertain_aligned_gap_is_joined_but_doors_and_marks_remain_open(self):
        import numpy as np
        from collections import Counter
        from gravewright.maps import wall_pixels
        prediction = np.zeros((128, 128), dtype=np.float32)
        prediction[50:59, 10:118] = 1
        for confidence, label, join in ((.45, 0, True), (0, 0, False),
                                        (.45, 1, False), (.45, 3, False)):
            prediction[50:59, 61:65] = confidence
            marks = np.zeros_like(prediction, dtype=np.uint8)
            marks[:, 61:65] = label
            for mode in wall_pixels.ARCHITECTURES:
                with self.subTest(confidence=confidence, label=label, mode=mode):
                    lines = wall_pixels.segments(prediction, 1, mode, marks)
                    degree = Counter(tuple(p) for s in lines for p in (s[:2], s[2:]))
                    self.assertEqual(sum(n == 1 for n in degree.values()), 2 if join else 4)
                    if not join:
                        self.assertFalse(any(min(s[::2]) < 61 and max(s[::2]) >= 65 for s in lines))

    def test_gap_repair_rejects_offset_ends_and_perpendicular_passage_edges(self):
        import numpy as np
        from gravewright.maps.wall_gaps import repair
        mask = np.ones((64, 64), dtype=bool)
        confidence = np.ones((64, 64), dtype=np.float32)
        for tracks in ([[(5.5,20.5),(20.5,20.5)],[(27.5,27.5),(42.5,27.5)]],
                       [[(5.5,20.5),(20.5,20.5)],[(27.5,20.5),(27.5,40.5)]]):
            repaired, _ = repair(tracks, mask, confidence)
            self.assertEqual(repaired, tracks)

    def test_long_uncertain_opening_is_not_repaired_as_a_wall(self):
        import numpy as np
        from collections import Counter
        from gravewright.maps import wall_pixels
        prediction = np.zeros((128, 128), dtype=np.float32)
        prediction[50:59, 10:118] = 1
        prediction[50:59, 55:69] = .45
        for mode in wall_pixels.ARCHITECTURES:
            lines = wall_pixels.segments(prediction, 1, mode)
            degree = Counter(tuple(p) for s in lines for p in (s[:2], s[2:]))
            self.assertEqual(sum(n == 1 for n in degree.values()), 4)
            self.assertFalse(any(min(s[::2]) < 55 and max(s[::2]) >= 69 for s in lines))

    def test_longer_thin_spur_is_pruned_but_marked_tip_and_real_branch_survive(self):
        import numpy as np
        from gravewright.maps.wall_centerlines import graph, prune
        mask = np.zeros((80, 80), dtype=bool)
        mask[40, 10:71] = True
        mask[30:40, 40] = True
        radius = np.full(mask.shape, 4.)
        radius[30:40, 40] = 1
        forced = np.zeros_like(mask)
        network = graph(mask)
        prune(network, radius, forced)
        self.assertFalse(any(y < 40 for x, y in network))
        self.assertEqual(len(network), 61)
        forced[30, 40] = True
        network = graph(mask)
        prune(network, radius, forced)
        self.assertIn((40,30), network)
        forced[:] = False
        radius[:] = 4
        network = graph(mask)
        prune(network, radius, forced)
        self.assertIn((40,30), network)

    def test_snapping_cannot_move_a_passage_corner_through_negative_pixels(self):
        import numpy as np
        from gravewright.maps import wall_pixels
        mask = np.ones((80, 80), dtype=bool)
        mask[21, 30] = False
        lines = [([10,20],[30,20]),([30,20],[50,24])]
        result = wall_pixels.straighten(lines, mask)
        # The fitted line is at y=22, but the corner's swept path crosses y=21.
        self.assertEqual(result[0][1], [30.,20.])
        self.assertEqual(result[0][1], result[1][0])

    def test_irreducible_geometry_is_rejected_instead_of_truncated(self):
        import numpy as np
        from gravewright.maps import wall_pixels
        probability = np.zeros((800, 800), dtype=np.float32)
        for y in range(5, 800, 24):
            for x in range(5, 800, 24):
                probability[y:y+20, x:x+3] = 1
        with self.assertRaisesMessage(MapError, 'Detection is too complex.'):
            wall_pixels.segments(probability, 1)

    def test_majority_class_does_not_meet_target(self):
        rows = [SimpleNamespace(source='reserved', partition='evaluation', label=i >= 98, features=[0]) for i in range(100)]
        model = {'algorithm': 'extra-trees-v1', 'trees': [{'left': [1, -1, -1], 'right': [2, -1, -1], 'feature': [0, -2, -2], 'threshold': [.5, -2, -2], 'probability': [.5, 0, 1]}]}
        result = lab.evaluate(model, rows)
        self.assertEqual(result['balancedAccuracy'], .5)
        self.assertEqual(result['confusion'], [98, 0, 2, 0])
        self.assertFalse(result['targetMet'])

    def test_mean_weights_maps_equally_and_excludes_incomplete_maps(self):
        def row(source, label, feature):
            return SimpleNamespace(source=source, partition='evaluation', label=label, features=[feature])
        model = {'algorithm': 'extra-trees-v1', 'trees': [{'left': [1, -1, -1], 'right': [2, -1, -1], 'feature': [0, -2, -2], 'threshold': [.5, -2, -2], 'probability': [.5, 0, 1]}]}
        rows = [row('large', False, 0), row('large', True, 1)] * 20
        rows += [row('small', False, 0), row('small', True, 0)] * 2
        rows += [row('incomplete', False, 0)] * 5
        result = lab.evaluate(model, rows)
        self.assertEqual(result['balancedAccuracy'], .75)
        self.assertEqual(result['unevaluatedMaps'], 1)
        self.assertTrue(result['targetMet'])
        self.assertIsNone(lab.evaluate(model, [])['balancedAccuracy'])

    def test_extra_trees_learns_nonlinear_classes_and_survives_numeric_json_roundtrip(self):
        import json
        rows = [SimpleNamespace(partition='train', label=bool(x != y), features=[x, y])
                for _ in range(8) for x in (0, 1) for y in (0, 1)]
        model = lab.fit(rows)
        restored = json.loads(json.dumps(model))
        self.assertEqual(model, lab.fit(rows))
        self.assertEqual(len(model['trees']), 64)
        self.assertTrue(all(len(tree['left']) <= 255 for tree in model['trees']))
        for row in rows:
            self.assertEqual(lab.predict(restored, row.features), row.label)

    def test_vector_pixel_predictions_match_portable_tree_evaluation(self):
        import json
        import numpy as np
        from gravewright.maps import wall_pixels
        rng = np.random.default_rng(7)
        planes = rng.random((24, 24, 19), dtype=np.float32)
        rows = [SimpleNamespace(partition='train', features=p.tolist(), label=bool(p[0] > p[1]))
                for p in planes.reshape(-1, 19)]
        model = json.loads(json.dumps(lab.fit(rows, wall_pixels.ALGORITHM)))
        probability = wall_pixels.probabilities(model, planes)
        expected = np.array([lab.predict(model, p) for p in planes.reshape(-1, 19)]).reshape(24, 24)
        np.testing.assert_array_equal(probability > .5, expected)

    def test_architecture_descriptors_and_serialized_predictions_stay_consistent(self):
        import json
        import numpy as np
        from gravewright.maps import wall_pixels
        rng = np.random.default_rng(9)
        image = Image.fromarray(rng.integers(0, 256, (24, 24, 3), dtype=np.uint8))
        for architecture in wall_pixels.ARCHITECTURES:
            with self.subTest(architecture=architecture):
                planes = wall_pixels.features(image, architecture)
                count = planes.shape[-1]
                self.assertEqual(count, wall_pixels.FEATURE_COUNTS[architecture])
                self.assertEqual(planes.dtype, np.float32)
                self.assertTrue(np.isfinite(planes).all())
                # Train from real computed descriptors, then exercise both readers.
                rows = [SimpleNamespace(partition='train', features=p.tolist(), label=bool(p[0] > p[1]))
                        for p in planes.reshape(-1, count)]
                model = json.loads(json.dumps(lab.fit(rows, wall_pixels.PROFILE_ALGORITHM,
                                                     architecture=architecture)))
                probability = wall_pixels.probabilities(model, planes)
                expected = np.array([lab.predict(model, p) for p in planes.reshape(-1, count)]).reshape(24, 24)
                np.testing.assert_array_equal(probability > .5, expected)
                with self.assertRaises(MapError):
                    wall_pixels.probabilities(model, wall_pixels.features(image))
                with self.assertRaises(MapError):
                    lab.predict(model, rows[0].features[:-1])
        with self.assertRaisesMessage(MapError, 'Invalid wall architecture.'):
            wall_pixels.features(image, 'unknown')

    def test_organic_descriptors_do_not_prefer_horizontal_over_vertical_curves(self):
        import numpy as np
        from PIL import ImageDraw
        from gravewright.maps import wall_pixels
        image = Image.new('RGB', (64, 64), 'white')
        ImageDraw.Draw(image).arc((5, 10, 59, 53), 10, 260, fill='black', width=7)
        rotated = image.transpose(Image.Transpose.ROTATE_90)
        original = wall_pixels.features(image, 'organic')
        np.testing.assert_allclose(wall_pixels.features(rotated, 'organic'),
                                   np.rot90(original), atol=1e-6)
        straight = wall_pixels.features(image, 'straight')
        self.assertFalse(np.allclose(wall_pixels.features(rotated, 'straight')[...,17:],
                                     np.rot90(straight)[...,17:]))

    def test_three_distinct_estimators_match_sklearn_after_json_roundtrip(self):
        import json
        import numpy as np
        from unittest.mock import patch
        from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier, GradientBoostingClassifier
        from gravewright.maps import wall_classifier, wall_pixels
        expected_types = {'straight': ExtraTreesClassifier, 'organic': RandomForestClassifier,
                          'hybrid': GradientBoostingClassifier}
        factory = wall_classifier.make_estimator
        for architecture, expected_type in expected_types.items():
            fitted = []
            def capture(kind, weights):
                estimator = factory(kind, weights)
                fitted.append(estimator)
                return estimator
            with self.subTest(architecture=architecture), patch.object(wall_classifier, 'make_estimator', capture):
                count = wall_pixels.FEATURE_COUNTS[architecture]
                rng = np.random.default_rng(12)
                x = rng.random((240, count), dtype=np.float32)
                rows = [SimpleNamespace(partition='train', features=p.tolist(), label=bool(p[0]+p[-1] > 1)) for p in x]
                model = json.loads(json.dumps(lab.fit(rows, wall_pixels.PROFILE_ALGORITHM,
                                                     ground_weight=1.25, architecture=architecture)))
                self.assertIsInstance(fitted[0], expected_type)
                probes = rng.random((9, 7, count), dtype=np.float32)
                expected = fitted[0].predict_proba(probes.reshape(-1, count))[:, 1].reshape(9, 7)
                np.testing.assert_allclose(wall_pixels.probabilities(model, probes), expected, atol=1e-7)
                scalar = [wall_classifier.probability(model, p) for p in probes.reshape(-1, count)]
                np.testing.assert_allclose(np.array(scalar).reshape(9, 7), expected, atol=1e-12)
                self.assertEqual(model['estimator'], wall_classifier.ARCHITECTURE_MODELS[architecture])

    def test_all_estimators_balance_classes_and_keep_negative_weight(self):
        import numpy as np
        from gravewright.maps import wall_pixels
        for architecture, count in wall_pixels.FEATURE_COUNTS.items():
            rows = [SimpleNamespace(partition='train', features=[0]*count, label=False) for _ in range(100)]
            rows += [SimpleNamespace(partition='train', features=[0]*count, label=True) for _ in range(10)]
            model = lab.fit(rows, wall_pixels.PROFILE_ALGORITHM, ground_weight=1.25, architecture=architecture)
            result = float(wall_pixels.probabilities(model, np.zeros((1, 1, count), dtype=np.float32))[0, 0])
            # Bootstrap sampling adds finite-forest variation for Random Forest.
            self.assertAlmostEqual(result, 1/2.25, delta=.04)

    def test_v3_extra_trees_profiles_remain_readable_for_every_architecture(self):
        import numpy as np
        from gravewright.maps import wall_pixels
        from gravewright.maps.wall_features import LEGACY_ALGORITHM
        for architecture, count in wall_pixels.FEATURE_COUNTS.items():
            rows = [SimpleNamespace(partition='train', features=[v]*count, label=bool(v))
                    for _ in range(4) for v in (0, 1)]
            model = lab.fit(rows, LEGACY_ALGORITHM, architecture=architecture)
            self.assertNotIn('estimator', model)
            planes = np.array([r.features for r in rows], dtype=np.float32).reshape(2, 4, count)
            np.testing.assert_array_equal(wall_pixels.probabilities(model, planes) > .5,
                                          [[False, True, False, True]]*2)



@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class RefinementTests(SimpleTestCase):
    def setUp(self):
        import numpy as np
        self.probability = np.ones((128, 128), dtype=np.float32)
        self.marks = np.zeros((128, 128), dtype=np.uint8)

    def refine(self, lines, architecture='organic', scale=1):
        from gravewright.maps.wall_refinement import refine
        return refine(lines, self.probability, scale, architecture, self.marks)

    def normalized(self, lines):
        return {tuple(sorted((tuple(s[:2]), tuple(s[2:])))) for s in lines}

    def test_isolates_removed_before_joining_and_independent_closed_pillar_survives(self):
        pillar = [[80,80,82,80], [82,80,82,82], [82,82,80,82], [80,82,80,80]]
        # Otherwise these short facing strokes could join into a substantial wall.
        strokes = [[10,20,14,20], [16,20,20,20]]
        for architecture in ('straight', 'organic', 'hybrid'):
            self.assertEqual(self.normalized(self.refine(strokes+pillar, architecture)), self.normalized(pillar))

    def test_attached_solid_link_collapses_before_short_tails_can_be_pruned(self):
        link = [[40,40,44,38], [44,38,48,40], [48,40,44,42], [44,42,40,40]]
        tails = [[37,40,40,40], [48,40,51,40]]
        self.assertEqual(self.normalized(self.refine(link+tails)), self.normalized([[37,40,51,40]]))
        # A single attached loop disappears into its junction, leaving the trunk.
        loop = [[40,40,42,38], [42,38,40,36], [40,36,38,38], [38,38,40,40]]
        self.assertEqual(self.normalized(self.refine(loop+[[10,40,40,40],[40,40,90,40]])),
                         self.normalized([[10,40,90,40]]))

    def test_hollow_attached_loop_and_painted_link_are_not_collapsed(self):
        link = [[40,40,44,38], [44,38,48,40], [48,40,44,42], [44,42,40,40]]
        trunk = [[10,40,40,40], [48,40,90,40]]
        self.probability[39:42, 43:46] = 0
        self.assertGreaterEqual(len(self.refine(link+trunk)), 6)
        self.probability[:] = 1
        self.marks[37:43, 40:49] = 2
        self.assertEqual(self.normalized(self.refine(link+trunk)), self.normalized(link+trunk))

    def test_spurs_pruned_but_marked_branches_and_substantial_walls_survive(self):
        lines = [[10,40,40,40], [40,40,90,40], [40,40,40,35], [90,40,90,60]]
        self.assertEqual(self.normalized(self.refine(lines)), self.normalized([[10,40,90,40],[90,40,90,60]]))
        self.marks[35:40,40] = 2
        self.assertEqual(self.normalized(self.refine(lines)), self.normalized(lines))

    def test_only_aligned_supported_gaps_join_and_exclusions_remain_open(self):
        lines = [[10,42,50,42], [54,42,110,42]]
        self.probability[:] = 0
        self.probability[40:45,10:111] = 1
        self.probability[40:45,50:54] = .45
        self.assertEqual(self.normalized(self.refine(lines)), self.normalized([[10,42,110,42]]))
        for label in (1, 3):
            self.marks[:,50:54] = label
            self.assertEqual(self.normalized(self.refine(lines)), self.normalized(lines))
        self.marks[:] = 0
        self.probability[40:45,50:54] = 0
        self.assertEqual(self.normalized(self.refine(lines)), self.normalized(lines))
        self.probability[:] = 1
        incompatible = [[10,42,50,42], [54,42,54,90]]
        self.assertEqual(self.normalized(self.refine(incompatible)), self.normalized(incompatible))

    def test_final_clip_preserves_exact_ignore_border_and_image_edge_at_world_scale(self):
        self.marks[:,50:70] = 3
        self.marks[:,90:94] = 1
        # Refine can receive already-clipped lines whose endpoint is the image edge.
        lines = [[0,84,100,84], [140,84,180,84], [188,84,256,84]]
        self.assertEqual(self.normalized(self.refine(lines, scale=2)), self.normalized(lines))
        self.assertEqual(self.normalized(self.refine([[0,84,256,84]], scale=2)), self.normalized(lines))

    def test_architecture_alignment_preserves_shared_corners_and_green_anchors(self):
        lines = [[10,20,51,21], [51,21,80,53], [80,53,81,95]]
        result = self.refine(lines, 'straight')
        from gravewright.maps.wall_refinement import tracks
        paths, _ = tracks([(s[:2], s[2:]) for s in result])
        self.assertEqual(len(paths), 1)
        self.assertEqual(len(result), 3)
        for x1,y1,x2,y2 in result:
            self.assertTrue(abs(x2-x1)<1e-6 or abs(y2-y1)<1e-6 or abs(abs(x2-x1)-abs(y2-y1))<1e-6)
        self.assertEqual(self.normalized(self.refine(lines, 'organic')), self.normalized(lines))
        self.marks[19:23,10:52] = 2
        result = self.normalized(self.refine(lines, 'straight'))
        self.assertIn(tuple(sorted(((10,20),(51,21)))), result)

    def test_chorded_blob_with_three_connections_becomes_a_tree(self):
        from gravewright.maps.wall_refinement import cyclic_blocks, connected_edges
        # Adjacent triangles sharing a diagonal are not two parallel tracks.
        blob = [[30,40,40,30], [40,30,50,40], [50,40,40,50],
                [40,50,30,40], [40,30,40,50]]
        trunk = [[5,40,30,40], [50,40,100,40], [40,50,40,100]]
        result = self.refine(blob+trunk)
        blocks, graph = cyclic_blocks(connected_edges([(s[:2], s[2:]) for s in result]))
        self.assertFalse(blocks)
        self.assertEqual({p for p in graph if len(graph[p]) == 1}, {(5,40), (100,40), (40,100)})
        self.assertLessEqual(len(result), 3)

    def test_midsegment_attachment_collapses_loop_and_deduplicates_overlaps(self):
        from gravewright.maps.wall_refinement import tracks
        # The trunk has no endpoint at the attachment; the old graph classified
        # this as an independent pillar. A genuinely separate pillar must stay.
        trunk = [[10,40,110,40], [30,40,60,40]]
        loop = [[50,40,58,30], [58,30,66,40], [66,40,50,40]]
        pillar = [[80,80,86,80], [86,80,86,86], [86,86,80,86], [80,86,80,80]]
        result = self.refine(trunk+loop+pillar)
        self.assertEqual(self.normalized(result), self.normalized([trunk[0]]+pillar))
        paths, _ = tracks([(s[:2],s[2:]) for s in result])
        self.assertEqual(len(paths), 2)

    def test_concave_cluster_of_attached_polygons_collapses_without_filling_its_hull(self):
        import numpy as np
        from PIL import ImageDraw
        from gravewright.maps.wall_refinement import cyclic_blocks, connected_edges
        # A chorded blob followed by a tilted box, like the cave-wall artifact.
        # The outer boundary is concave: its convex hull includes real floor.
        points = [(0,155),(72,155),(110,126),(198,100),(198,116),
                  (166,171),(127,209),(133,353)]
        lines = list(zip(points,points[1:])) + [
            ((72,155),(127,209)), ((110,126),(166,171)),
            ((198,100),(220,56)), ((220,56),(269,50)),
            ((269,50),(258,105)), ((258,105),(198,116))]
        polygons = [points[1:7], [(198,100),(220,56),(269,50),(258,105),(198,116)]]
        lines = [(tuple(np.array(a)*.18),tuple(np.array(b)*.18)) for a,b in lines]
        with Image.new('L', (128,128)) as image:
            draw = ImageDraw.Draw(image)
            for a,b in lines:
                draw.line([a,b],fill=255,width=7)
            for polygon in polygons:
                draw.polygon([tuple(np.array(p)*.18) for p in polygon],fill=255)
            self.probability = np.asarray(image,dtype=np.float32)/255
        result = self.refine([[*a,*b] for a,b in lines])
        blocks, graph = cyclic_blocks(connected_edges([(s[:2],s[2:]) for s in result]))
        self.assertFalse(blocks)
        self.assertLessEqual(len(result), 4)
        tips = {p for p in graph if len(graph[p]) == 1}
        original_tips = {lines[0][0], lines[6][1]}
        self.assertTrue(original_tips <= tips)
        # The substantial upper-right extension must become a line, not vanish.
        self.assertEqual(len(tips), 3)
        tip, = tips-original_tips
        self.assertGreater(tip[0], 40)
        self.assertLess(tip[1], 20)

    def test_visible_isolates_removed_without_deleting_short_connected_walls(self):
        strokes = [[10,15,24,15], [40,20,52,27]]
        trunk = [[10,60,90,60], [90,60,90,74]]
        self.assertEqual(self.normalized(self.refine(strokes+trunk)), self.normalized(trunk))
        for label in (1, 3):
            self.marks[:] = 0
            self.marks[15,25] = label
            # A small stroke terminating next to an exclusion is preserved.
            result = self.normalized(self.refine(strokes+trunk))
            self.assertIn(tuple(sorted(((10,15),(24,15)))), result)
        self.marks[:] = 0
        self.marks[15,10:25] = 2
        self.assertIn(tuple(sorted(((10,15),(24,15)))), self.normalized(self.refine(strokes+trunk)))

    def test_unsupported_shortcut_does_not_prevent_simplifying_rest_of_chain(self):
        from gravewright.maps.wall_refinement import simplify_supported
        points = [(10,40), (20,41), (30,40), (40,41), (50,40),
                  (60,41), (70,40), (80,41), (90,40)]
        # A local obstacle blocks a long shortcut, but leaves its two sides
        # available. This must not restore every original intermediate point.
        def support(a, b):
            return not (a[0] < 50 < b[0])
        result = simplify_supported(points, 2, support)
        self.assertLess(len(result), len(points))
        self.assertEqual((result[0],result[-1]), (points[0],points[-1]))
        self.assertTrue(all(support(a,b) for a,b in zip(result,result[1:])))

    def test_redundant_collinear_green_segments_merge_without_moving_geometry(self):
        lines = [[x,40,x+2,40] for x in range(10,110,2)]
        self.marks[40,10:111] = 2
        self.assertEqual(self.refine(lines), [[10,40,110,40]])

    def test_thin_curved_wall_stays_supported_with_fewer_segments(self):
        import numpy as np
        from PIL import ImageDraw
        points = [(x, 50 + .006*(x-60)**2) for x in range(10,111,2)]
        with Image.new('L', (128,128)) as image:
            ImageDraw.Draw(image).line(points, fill=255, width=7)
            self.probability = np.asarray(image, dtype=np.float32)/255
        lines = [[*a,*b] for a,b in zip(points,points[1:])]
        result = self.refine(lines)
        self.assertLess(len(result), len(lines)//3)
        for x1,y1,x2,y2 in result:
            samples = np.linspace((x1,y1),(x2,y2),max(2,int(np.hypot(x2-x1,y2-y1)*2))).astype(int)
            self.assertTrue(self.probability[samples[:,1],samples[:,0]].all())

    def test_uncertain_single_pixel_hole_does_not_leave_an_attached_micro_loop(self):
        # Texture inside a thick wall can create a one-pixel hole and a tiny
        # skeleton ring. A separate closed pillar must still remain closed.
        self.probability[40,40] = .25
        loop = [[39,39,41,39], [41,39,41,41], [41,41,39,41], [39,41,39,39]]
        trunk = [[10,39,39,39], [39,39,90,39]]
        pillar = [[80,80,84,80], [84,80,84,84], [84,84,80,84], [80,84,80,80]]
        self.assertEqual(self.normalized(self.refine(loop+trunk+pillar)),
                         self.normalized([[10,39,90,39]]+pillar))

    def test_painted_wavy_run_simplifies_inside_its_marks_without_losing_a_junction(self):
        import numpy as np
        points = [(x,40+2*np.sin((x-10)*np.pi/12)) for x in range(10,111,2)]
        # A continuous broad stroke, not a pin on every two-pixel subdivision.
        self.marks[36:45,9:112] = 2
        lines = [[*a,*b] for a,b in zip(points,points[1:])]
        result = self.refine(lines)
        self.assertLessEqual(len(result), 3)
        for x1,y1,x2,y2 in result:
            samples = np.linspace((x1,y1),(x2,y2),200).astype(int)
            self.assertTrue((self.marks[samples[:,1],samples[:,0]] == 2).all())
        # A real branch at a shared endpoint must retain its connection.
        junction = points[25]
        lines.append([*junction,junction[0],80])
        from gravewright.maps.wall_refinement import tracks
        _, degree = tracks([(s[:2],s[2:]) for s in self.refine(lines)])
        self.assertEqual(degree[junction], 3)

    def test_curve_cleanup_does_not_bridge_confident_floor_or_painted_gaps(self):
        self.probability[:] = 0
        self.probability[35:46,10:111] = 1
        self.probability[:,59:62] = 0
        lines = [[10,40,58,40], [62,40,110,40]]
        self.assertEqual(self.normalized(self.refine(lines)),self.normalized(lines))
        for label in (1,3):
            self.probability[:] = 1
            self.marks[:,59:62] = label
            result = self.refine([[10,40,50,41],[50,41,110,40]])
            self.assertTrue(all(max(s[0],s[2]) <= 59 or min(s[0],s[2]) >= 62 for s in result))

    def test_small_isolated_fork_is_noise_but_painted_fork_survives(self):
        fork = [[40,40,34,34], [40,40,46,34], [40,40,40,48]]
        self.assertEqual(self.refine(fork), [])
        self.marks[34:49,34:47] = 2
        self.assertEqual(self.normalized(self.refine(fork)), self.normalized(fork))

    def test_nested_spurs_are_pruned_without_eroding_a_long_branch(self):
        trunk = [[10,80,60,80], [60,80,110,80]]
        # A fork prevents the old single-pass pruning from seeing the stem.
        fork = [[60,80,60,74], [60,74,56,70], [60,74,64,70]]
        self.assertEqual(self.normalized(self.refine(trunk+fork)),
                         self.normalized([[10,80,110,80]]))
        long_fork = [[60,80,60,68], [60,68,54,62], [60,68,66,62]]
        from gravewright.maps.wall_refinement import tracks
        _, degree = tracks([(s[:2],s[2:]) for s in self.refine(trunk+long_fork)])
        self.assertEqual(degree[(60,80)], 3)

    def test_organic_refinement_preserves_shallow_curves_even_in_broad_wall(self):
        import numpy as np
        points = [(float(x), float(40+6*np.sin((x-10)*np.pi/100)))
                  for x in range(10,111,2)]
        result = self.refine([[*a,*b] for a,b in zip(points,points[1:])])
        self.assertGreater(len(result), 1)
        # Bound actual geometric displacement, not just the number of vertices.
        for point in np.asarray(points):
            distances = []
            for x1,y1,x2,y2 in result:
                a, b = np.array((x1,y1)), np.array((x2,y2))
                delta = b-a
                along = np.clip((point-a) @ delta / (delta @ delta), 0, 1)
                distances.append(np.linalg.norm(point-a-along*delta))
            self.assertLessEqual(min(distances), 4.000001)

    def test_bent_solid_link_collapses_along_wall_instead_of_cutting_corner(self):
        import numpy as np
        from PIL import ImageDraw
        from gravewright.maps.wall_refinement import cyclic_blocks, connected_edges
        ring = [(30,50),(30,40),(50,40),(50,60),(40,60),(40,50)]
        loop = [[*a,*b] for a,b in zip(ring,ring[1:]+ring[:1])]
        tails = [[5,45,30,45], [45,60,45,100]]
        with Image.new('L', (128,128)) as image:
            draw = ImageDraw.Draw(image)
            draw.polygon(ring,fill=255)
            for x1,y1,x2,y2 in tails:
                draw.line([(x1,y1),(x2,y2)],fill=255,width=5)
            self.probability = np.asarray(image,dtype=np.float32)/255
        result = self.refine(loop+tails)
        blocks, graph = cyclic_blocks(connected_edges([(s[:2],s[2:]) for s in result]))
        self.assertFalse(blocks)
        self.assertEqual({p for p in graph if len(graph[p])==1}, {(5,45),(45,100)})
        # The open lower-left corner must not acquire a diagonal wall.
        for x1,y1,x2,y2 in result:
            samples = np.linspace((x1,y1),(x2,y2),100)
            self.assertFalse(((samples[:,0]<39)&(samples[:,1]>51)).any())

    def test_solid_loop_with_unsupported_middle_keeps_one_existing_route(self):
        from gravewright.maps.wall_refinement import loop_centerline, cyclic_blocks
        ring = [((10,20),(20,10)), ((20,10),(30,20)),
                ((30,20),(20,25)), ((20,25),(10,20))]
        _, graph = cyclic_blocks(ring)
        # The center cannot be used. Collapse by removal only, without drawing
        # a new unsupported chord or leaving both redundant routes behind.
        result = loop_centerline(graph, [(10,20),(30,20)], lambda a,b: False)
        self.assertEqual(result, [((10,20),(20,25)),((20,25),(30,20))])


class WallTrainingTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        settings = override_settings(MEDIA_ROOT=directory.name)
        settings.enable(); self.addCleanup(settings.disable)
        self.gm = User.objects.create_user('lab@example.test', 'test-password')
        self.player = User.objects.create_user('player@example.test', 'test-password')
        self.foreign = User.objects.create_user('foreign@example.test', 'test-password')
        self.campaign = Campaign.objects.create(owner=self.gm, name='Synthetic lab')
        for user, role in ((self.gm, 'gm'), (self.player, 'player')):
            Membership.objects.create(campaign=self.campaign, user=user, role=role)
        self.scene = self.make_scene()
        self.url = f'/api/maps/{self.scene.pk}/wall-training'
        self.client.force_login(self.gm)

    def make_scene(self, offset=0):
        row = Scene.objects.create(campaign=self.campaign, name='Synthetic map', width=256, height=256)
        image = Image.new('RGB', (256, 256), (230-offset, 220, 210))
        image.paste((20+offset, 25, 30), (0, 0, 128, 256))
        stream = BytesIO(); image.save(stream, 'WEBP', lossless=True)
        Tile.objects.create(scene=row, lod=0, x=0, y=0, file=ContentFile(stream.getvalue(), name=f'{uuid4()}.webp'))
        image.close()
        return row

    def state(self, row=None):
        return lab.state((row or self.scene).pk, self.gm.pk)

    def payload(self, action='add', row=None, **data):
        current = self.state(row)
        return {'request_id': str(uuid4()), 'version': current['version'], 'source': current['source'],
                'action': action, 'bounds': [0, 0, 32], 'label': True, 'partition': 'train', **data}

    def send(self, action='add', row=None, **data):
        return lab.command((row or self.scene).pk, self.gm.pk, self.payload(action, row, **data))

    def train_samples(self):
        for y in (8, 40, 72, 136, 168, 200, 232):
            for x in (8, 24, 104, 120):
                self.send('paint', points=[[x, y]], diameter=3, label=2)
        for y in range(0, 160, 32):
            self.send(bounds=[160, y, 32], label=False)

    def test_minimum_wall_regions_blocks_training_and_tracks_undo_relabel_and_reload(self):
        self.send('paint', points=[[200, 200]], diameter=8, label=1)
        for y in range(10, 150, 10):
            self.send('paint', points=[[20, y]], diameter=3, label=2)
        before = self.state()
        self.assertEqual(before['wallRegions'], 14)
        self.assertEqual(before['minimumWallRegions'], 15)
        for action in ('train', 'detect'):
            with self.assertRaisesMessage(MapError, 'Mark at least 15 separate wall regions.'):
                self.send(action)
            self.assertEqual(self.state(), before)
        last = self.send('paint', points=[[20, 160]], diameter=3, label=2)
        self.assertEqual(last['wallRegions'], 15)
        self.assertTrue(self.send('train')['trained'])
        undone = self.send('restore', edit=last['edit'])
        self.assertEqual(undone['wallRegions'], 14)
        self.assertEqual(self.send('restore', edit=undone['edit'])['wallRegions'], 15)
        for label in (0, 1, 3):
            changed = self.send('paint', points=[[20, 160]], diameter=3, label=label)
            self.assertEqual(changed['wallRegions'], 14)
            self.send('paint', points=[[20, 160]], diameter=3, label=2)
        self.assertEqual(self.client.get(self.url).json()['wallRegions'], 15)

    def test_region_count_merges_cells_and_repeated_marks_within_each_scene(self):
        stroke = dict(points=[[10, 20], [230, 20]], diameter=3, label=2)
        first = self.send('paint', **stroke)
        self.assertGreater(first['counts']['train'][1], 1)
        self.assertEqual(first['wallRegions'], 1)
        self.assertEqual(self.send('paint', **stroke)['wallRegions'], 1)
        duplicate = self.make_scene()
        self.assertEqual(self.send('paint', row=duplicate, **stroke)['wallRegions'], 1)
        reserved = self.make_scene(3)
        self.assertEqual(self.send('paint', row=reserved, partition='evaluation', **stroke)['wallRegions'], 0)
        other = self.make_scene(5)
        self.assertEqual(self.send('paint', row=other, **stroke)['wallRegions'], 1)

    def test_new_scene_cannot_borrow_counts_labels_or_a_model_even_with_the_same_image(self):
        self.train_samples()
        trained = self.send('detect')
        before = self.state()['samples']
        for offset in (0, 5):
            other = self.make_scene(offset)
            with self.subTest(offset=offset):
                current = self.state(other)
                self.assertEqual(current['samples'], [])
                self.assertEqual(current['wallRegions'], 0)
                self.assertEqual(current['counts'], {'train': [0,0], 'evaluation': [0,0]})
                self.assertIsNone(current['partition'])
                self.assertFalse(current['trained'])
                self.assertEqual(current['evaluation'], {})
                for action in ('train', 'detect'):
                    with self.assertRaisesMessage(MapError, 'Mark at least 15 separate wall regions.'):
                        self.send(action, row=other)
                with self.assertRaises(MapError):
                    lab.preview(other.pk, self.gm.pk, 32, trained['version'])
                with self.assertRaises(MapError):
                    self.send('confirm', row=other, token=trained['preview']['token'])
                current = self.send('paint', row=other, points=[[50,50]], diameter=3, label=2)
                self.assertEqual(current['wallRegions'], 1)
                self.assertEqual(self.state()['samples'], before)
                self.assertEqual(self.state()['wallRegions'], 28)

    def test_classifier_fits_only_current_scene_and_ignores_unrelated_stale_training_images(self):
        from unittest.mock import patch
        self.train_samples()
        other = self.make_scene(5)
        self.send('paint', row=other, points=[[200,200]], diameter=8, label=2)
        # Old labels in another scene must not affect or prevent local detection.
        other.tiles.all().delete()
        before = list(WallTrainingSample.objects.filter(scene=other).values())
        for action in ('train', 'detect'):
            with patch.object(lab, 'fit', wraps=lab.fit) as fit:
                result = self.send(action)
                rows = fit.call_args.args[0]
                self.assertTrue(rows)
                self.assertEqual({s.source for s in rows}, {result['source']})
            self.assertTrue(result['trained'])
            model = WallTrainingSet.objects.get().classifier
            self.assertEqual(model['scene'], str(self.scene.pk))
            self.assertEqual(model['source'], result['source'])
        self.assertEqual(list(WallTrainingSample.objects.filter(scene=other).values()), before)

    def test_unscoped_old_models_and_preview_receipts_require_retraining(self):
        self.train_samples()
        payload = self.payload('detect')
        result = lab.command(self.scene.pk, self.gm.pk, payload)
        dataset = WallTrainingSet.objects.get()
        dataset.classifier.pop('scene')
        dataset.classifier.pop('source')
        dataset.save()
        self.assertFalse(self.state()['trained'])
        self.assertEqual(self.state()['wallRegions'], 28)
        with self.assertRaises(MapError):
            lab.preview(self.scene.pk, self.gm.pk, 32, result['version'])
        with self.assertRaises(MapError):
            lab.command(self.scene.pk, self.gm.pk, payload)
        with self.assertRaises(MapError):
            self.send('confirm', token=result['preview']['token'])
        self.assertTrue(self.send('detect')['trained'])

    def test_permissions_and_campaign_isolation_for_all_routes(self):
        for user in (self.player, self.foreign):
            with self.subTest(user=user.pk):
                self.client.force_login(user)
                for suffix in ('', '/image', '/preview?size=32&version=1'):
                    self.assertIn(self.client.get(self.url+suffix).status_code, (400, 403))
                self.assertIn(self.client.post(self.url, self.payload(), content_type='application/json').status_code, (400, 403))
        self.assertFalse(WallTrainingSet.objects.exists())

    def test_save_retry_conflict_and_no_scene_wall_mutation(self):
        payload = self.payload()
        first = lab.command(self.scene.pk, self.gm.pk, payload)
        self.assertEqual(first, lab.command(self.scene.pk, self.gm.pk, payload))
        self.assertEqual(WallTrainingSample.objects.count(), 1)
        with self.assertRaises(MapError) as caught:
            lab.command(self.scene.pk, self.gm.pk, {**payload, 'request_id': str(uuid4())})
        self.assertEqual(caught.exception.code, 'conflict')
        self.assertEqual(self.scene.elements.count(), 0)

    def test_rejects_invalid_payload_and_overlapping_crops(self):
        for patch in ({'label': 'true'}, {'bounds': [float('nan'), 0, 32]}, {'bounds': [-32, 0, 32]},
                      {'bounds': [0, 0, 1000000]}, {'bounds': [256, 0, 32]}, {'bounds': [True, 0, 32]},
                      {'bounds': [1, 0, 32]}, {'partition': 'both'}):
            with self.subTest(patch=patch), self.assertRaises(MapError):
                self.send(**patch)
        self.send()
        with self.assertRaises(MapError):
            self.send(bounds=[0, 0, 64], label=False)
        self.assertEqual(WallTrainingSample.objects.count(), 1)

    def test_identical_image_cannot_leak_into_evaluation(self):
        self.send()
        duplicate = self.make_scene()
        self.assertEqual(self.state()['source'], self.state(duplicate)['source'])
        with self.assertRaisesMessage(MapError, 'Use a different map image for evaluation.'):
            self.send(row=duplicate, partition='evaluation', bounds=[160, 0, 32], label=False)

    def test_changed_source_and_deleted_scene_invalidate_predictions(self):
        self.train_samples(); self.send('train')
        old = self.payload(bounds=[32, 192, 32])
        tile = self.scene.tiles.get()
        data = BytesIO(); Image.new('RGB', (256, 256), 'red').save(data, 'WEBP')
        tile.file.save(f'{uuid4()}.webp', ContentFile(data.getvalue()))
        with self.assertRaises(MapError) as caught:
            lab.command(self.scene.pk, self.gm.pk, old)
        self.assertEqual(caught.exception.code, 'conflict')
        self.scene.delete()
        other = self.make_scene(5)
        self.assertFalse(self.state(other)['trained'])
        with self.assertRaises(MapError):
            lab.preview(other.pk, self.gm.pk, 32, 12)

    def test_train_evaluate_preview_and_remove_persist(self):
        with self.assertRaises(MapError): self.send('train')
        self.train_samples()
        current = self.send('train')
        self.assertTrue(current['trained'])
        self.assertIsNone(current['evaluation']['balancedAccuracy'])
        reserved = self.make_scene(3)
        for y in (0, 64):
            self.send(row=reserved, partition='evaluation', bounds=[0, y, 32], label=True)
            self.send(row=reserved, partition='evaluation', bounds=[160, y, 32], label=False)
        current = self.send('train')
        self.assertEqual(current['evaluation']['balancedAccuracy'], 1)
        self.assertEqual(current['evaluation']['confusion'], [2, 0, 0, 2])
        result = lab.preview(self.scene.pk, self.gm.pk, 32, current['version'])
        self.assertEqual(len(result['regions']), 32)
        self.assertTrue(all(x < 128 for x, _, _ in result['regions']))
        self.assertEqual(self.state()['evaluation'], current['evaluation'])
        self.assertEqual(self.state(reserved)['evaluation'], {})
        removed = self.send('remove', row=reserved, sample_id=self.state(reserved)['samples'][0]['id'])
        self.assertFalse(removed['trained'])
        self.assertEqual(len(removed['samples']), 3)

    def test_missing_tile_is_an_error_not_an_empty_training_image(self):
        self.scene.tiles.all().delete()
        with self.assertRaises(MapError): self.state()
        response = self.client.get(self.url + '/image')
        self.assertEqual(response.status_code, 400)

    def test_http_json_bounds_and_authentication(self):
        for value in ([], None, {'action': 'add'}):
            response = self.client.post(self.url, value, content_type='application/json')
            self.assertEqual(response.status_code, 400)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def painted(self):
        return lab.annotation_mask((256, 256), WallTrainingSample.objects.filter(scene=self.scene))

    def test_continuous_brush_relabel_and_eraser_preserve_untouched_pixels(self):
        first = self.send('paint', points=[[16, 16], [112, 16]], diameter=8, label=2)
        with self.painted() as mask:
            self.assertEqual(mask.getpixel((64, 16)), 2)
            self.assertEqual(mask.getpixel((64, 25)), 0)
        self.send('paint', points=[[64, 16]], diameter=8, label=1)
        with self.painted() as mask:
            self.assertEqual(mask.getpixel((64, 16)), 1)
            self.assertEqual(mask.getpixel((16, 16)), 2)
        self.send('paint', points=[[64, 16]], diameter=4, label=0)
        with self.painted() as mask:
            self.assertEqual(mask.getpixel((64, 16)), 0)
            self.assertEqual(mask.getpixel((61, 16)), 1)
            self.assertEqual(mask.getpixel((112, 16)), 2)
        self.assertEqual(first['counts']['train'], [0, 4])
        self.assertEqual(self.scene.elements.count(), 0)

    def test_brush_preserves_legacy_samples_and_retries_atomically(self):
        self.send(bounds=[0, 0, 32])
        payload = self.payload('paint', points=[[80, 80], [80, 160]], diameter=8, label=1)
        first = lab.command(self.scene.pk, self.gm.pk, payload)
        self.assertEqual(first, lab.command(self.scene.pk, self.gm.pk, payload))
        with self.painted() as mask:
            self.assertEqual(mask.getpixel((0, 0)), 2)
            self.assertEqual(mask.getpixel((31, 31)), 2)
            self.assertEqual(mask.getpixel((80, 120)), 1)
        for data in ({'points': [[-1, 0]]}, {'points': [[True, 1]]}, {'points': []},
                     {'points': [[0, 0]] * 2049}, {'diameter': 10000}, {'label': True}):
            before = self.state()
            with self.assertRaises(MapError):
                self.send('paint', points=data.get('points', [[1, 1]]), diameter=data.get('diameter', 8), label=data.get('label', 2))
            self.assertEqual(self.state(), before)
        duplicate = self.make_scene()
        with self.assertRaises(MapError):
            self.send('paint', row=duplicate, points=[[20, 20]], diameter=8, label=1, partition='evaluation')

    def test_masked_features_exclude_unpainted_colour_and_model_becomes_stale(self):
        self.train_samples(); self.send('train')
        current = self.send('paint', points=[[125, 16]], diameter=4, label=2)
        self.assertFalse(current['trained'])
        sample = WallTrainingSample.objects.get(scene=self.scene, bounds=[96, 0, 32], label=True)
        self.assertAlmostEqual(sample.features[0], 20 / 255)
        self.assertAlmostEqual(sample.features[3], 0)

    def test_other_maps_do_not_limit_painting_ignore_or_legacy_samples(self):
        other = Scene.objects.create(campaign=self.campaign, name='Pending map', width=1024, height=1024)
        dataset = WallTrainingSet.objects.create(campaign=self.campaign)
        rows = [WallTrainingSample(dataset=dataset, scene=other, source='pending', label=False,
                                   partition='train', bounds=[x, y, 16], features=[0]*12)
                for y in range(0, 1024, 16) for x in range(0, 1024, 16)]
        WallTrainingSample.objects.bulk_create(rows)
        self.send('paint', shape='rectangle', points=[[0, 0], [31, 255]], diameter=1, label=3)
        self.send(bounds=[64, 64, 32])
        painted = self.send('paint', points=[[120, 120]], diameter=4, label=2)
        undone = self.send('restore', edit=painted['edit'])
        self.send('restore', edit=undone['edit'])
        with self.painted() as mask:
            self.assertEqual(mask.getpixel((16, 128)), 3)
            self.assertEqual(mask.getpixel((64, 64)), 2)
            self.assertEqual(mask.getpixel((120, 120)), 2)
        self.assertEqual(WallTrainingSample.objects.filter(scene=other).count(), len(rows))

    def test_confirmation_discards_training_and_history_only_for_its_scene(self):
        from gravewright.maps.models import Receipt
        other = self.make_scene(5)
        other_edit = self.send('paint', row=other, points=[[16, 16]], diameter=4, label=3)['edit']
        other_samples = self.state(other)['samples']
        self.train_samples()
        WallTrainingSample.objects.create(dataset=WallTrainingSet.objects.get(), scene=self.scene,
                                          source='previous-image', partition='train', label=True,
                                          bounds=[0, 0, 16], features=[0]*12)
        edit = self.send('paint', points=[[200, 200]], diameter=8, label=3)['edit']
        detected = self.send('detect', architecture='straight')
        refined = self.send('refine', token=detected['preview']['token'])
        payload = self.payload('confirm', token=refined['preview']['token'])
        result = lab.command(self.scene.pk, self.gm.pk, payload)
        self.assertFalse(WallTrainingSample.objects.filter(scene=self.scene).exists())
        dataset = WallTrainingSet.objects.get()
        self.assertEqual((dataset.classifier, dataset.evaluation), ({}, {}))
        self.assertEqual(result['samples'], [])
        self.assertEqual(result['wallRegions'], 0)
        self.assertFalse(result['trained'])
        self.assertEqual(list(Receipt.objects.filter(result__wallTraining=str(self.scene.pk))
                              .values_list('result', flat=True)),
                         [{'wallTraining': str(self.scene.pk), 'confirmed': result['confirmed']}])
        self.assertEqual(lab.command(self.scene.pk, self.gm.pk, payload), result)
        self.assertEqual(self.scene.elements.count(), result['confirmed'])
        self.assertEqual(self.state(other)['samples'], other_samples)
        self.assertTrue(Receipt.objects.filter(request_id=other_edit).exists())
        with self.assertRaises(MapError):
            self.send('restore', edit=edit)

    def test_failed_confirmation_retains_pending_training_and_history(self):
        from unittest.mock import patch
        from gravewright.maps.models import Receipt, SceneObject
        self.train_samples()
        preview = self.send('detect', architecture='straight')['preview']
        before = self.state()
        receipts = list(Receipt.objects.order_by('pk').values())
        with patch.object(SceneObject.objects, 'bulk_create', side_effect=RuntimeError('write failed')):
            with self.assertRaisesMessage(RuntimeError, 'write failed'):
                self.send('confirm', token=preview['token'])
        self.assertEqual(self.state(), before)
        self.assertEqual(list(Receipt.objects.order_by('pk').values()), receipts)
        self.assertEqual(self.scene.elements.count(), 0)

    def test_detection_uses_selected_model_and_confirmation_adds_exact_preview_once(self):
        from gravewright.maps.models import SceneState
        from pathlib import Path
        from django.conf import settings
        before_files = sorted(str(p) for p in Path(settings.MEDIA_ROOT).rglob('*') if p.is_file())
        self.train_samples()
        result = self.send('detect')
        self.assertEqual(WallTrainingSet.objects.get().classifier['algorithm'], 'wall-ensemble-pixels-v4')
        self.assertEqual(WallTrainingSet.objects.get().classifier['estimator'], 'gradient-boosting')
        self.assertEqual(self.scene.elements.count(), 0)
        self.assertTrue(result['preview']['segments'])
        self.assertEqual(len(result['preview']['segments']), 1)
        payload = self.payload('confirm', token=result['preview']['token'])
        with self.captureOnCommitCallbacks(execute=True):
            saved = lab.command(self.scene.pk, self.gm.pk, payload)
        self.assertEqual(saved['confirmed'], 1)
        self.assertEqual(saved, lab.command(self.scene.pk, self.gm.pk, payload))
        self.assertEqual(SceneState.objects.get(scene=self.scene).version, 2)
        self.assertEqual({tuple(obj.data[k] for k in ('x1','y1','x2','y2')) for obj in self.scene.elements.all()},
                         {tuple(segment) for segment in result['preview']['segments']})
        self.assertEqual(before_files, sorted(str(p) for p in Path(settings.MEDIA_ROOT).rglob('*') if p.is_file()))

    def test_detection_confirmation_rejects_tampering_cross_scene_and_scene_changes(self):
        from gravewright.maps.models import SceneState
        self.train_samples()
        result = self.send('detect')
        other = self.make_scene()
        for action in ('refine', 'confirm'):
            with self.assertRaises(MapError): self.send(action, token=result['preview']['token']+'x')
            with self.assertRaises(MapError): self.send(action, row=other, token=result['preview']['token'])
        env = SceneState.objects.get(scene=self.scene); env.version += 1; env.save()
        for action in ('refine', 'confirm'):
            with self.assertRaises(MapError): self.send(action, token=result['preview']['token'])
        self.assertEqual(self.scene.elements.count(), 0)

    def test_refine_updates_only_preview_retries_once_and_confirms_exact_reviewed_lines(self):
        from unittest.mock import patch
        from pathlib import Path
        from django.conf import settings
        from gravewright.maps.models import SceneState
        import numpy as np
        self.train_samples()
        noisy = [[20,100,60,100], [60,100,100,100], [60,100,60,95], [180,180,183,180]]
        with patch.object(lab.wall_pixels, 'segments', return_value=noisy):
            original = self.send('detect', architecture='organic')['preview']
        model = WallTrainingSet.objects.get().classifier
        before_files = sorted(str(p) for p in Path(settings.MEDIA_ROOT).rglob('*') if p.is_file())
        before_scene = SceneState.objects.get(scene=self.scene).version
        payload = self.payload('refine', token=original['token'])
        with patch.object(lab, 'fit', side_effect=AssertionError('Refine must reuse the trained model')), \
                patch.object(lab.wall_pixels, 'probabilities', return_value=np.ones((256,256), dtype=np.float32)), \
                self.captureOnCommitCallbacks(execute=True) as callbacks:
            result = lab.command(self.scene.pk, self.gm.pk, payload)
            self.assertEqual(lab.command(self.scene.pk, self.gm.pk, payload), result)
        self.assertEqual(callbacks, [])
        self.assertEqual(self.scene.elements.count(), 0)
        self.assertEqual(SceneState.objects.get(scene=self.scene).version, before_scene)
        self.assertEqual(WallTrainingSet.objects.get().classifier, model)
        self.assertEqual(before_files, sorted(str(p) for p in Path(settings.MEDIA_ROOT).rglob('*') if p.is_file()))
        preview = result['preview']
        self.assertTrue(preview['refined'])
        self.assertEqual(preview['segments'], [[20,100,100,100]])
        for action in ('refine', 'confirm'):
            with self.assertRaises(MapError): self.send(action, token=original['token'])
        # Repeated cleanup cannot progressively erode a previously refined preview.
        with patch.object(lab.wall_pixels, 'features', side_effect=AssertionError('Already refined')):
            repeated = self.send('refine', token=preview['token'])['preview']
        self.assertEqual(repeated['segments'], preview['segments'])
        confirmed = self.send('confirm', token=repeated['token'])
        self.assertEqual(confirmed['confirmed'], 1)
        self.assertEqual([list(obj.data[k] for k in ('x1','y1','x2','y2')) for obj in self.scene.elements.all()],
                         repeated['segments'])

    def test_more_samples_invalidates_refinement_without_changing_saved_labels(self):
        self.train_samples()
        preview = self.send('detect')['preview']
        self.send('paint', points=[[80,80]], diameter=8, label=3)
        before = self.state()
        with self.assertRaises(MapError): self.send('refine', token=preview['token'])
        self.assertEqual(self.state(), before)
        self.assertEqual(self.scene.elements.count(), 0)

    def test_architecture_validation_and_weighted_detection_retry(self):
        self.train_samples()
        version = self.state()['version']
        for invalid in (None, [], {}, True, 'unknown'):
            with self.assertRaisesMessage(MapError, 'Invalid wall architecture.'):
                self.send('detect', architecture=invalid)
            self.assertEqual(self.state()['version'], version)
        for architecture in ('straight', 'organic', 'hybrid'):
            payload = self.payload('detect', architecture=architecture)
            result = lab.command(self.scene.pk, self.gm.pk, payload)
            self.assertEqual(result['preview']['architecture'], architecture)
            classifier = WallTrainingSet.objects.get().classifier
            self.assertEqual(classifier['groundWeight'], 1.25)
            self.assertEqual(classifier['architecture'], architecture)
            self.assertTrue(self.state()['trained'])
            # The legacy patch preview must also use the saved profile.
            preview = lab.preview(self.scene.pk, self.gm.pk, 32, result['version'])
            self.assertTrue(preview['regions'])
            self.assertEqual(result, lab.command(self.scene.pk, self.gm.pk, payload))
            self.assertEqual(self.scene.elements.count(), 0)

    def test_architecture_applies_to_training_and_held_out_maps_without_relabelling(self):
        self.train_samples()
        reserved = self.make_scene(3)
        for y in (0, 64):
            self.send(row=reserved, partition='evaluation', bounds=[0, y, 32], label=True)
            self.send(row=reserved, partition='evaluation', bounds=[160, y, 32], label=False)
        before = list(WallTrainingSample.objects.order_by('pk').values())
        for architecture in ('straight', 'organic', 'hybrid'):
            result = self.send('detect', architecture=architecture)
            self.assertEqual(result['evaluation']['balancedAccuracy'], 1)
            self.assertEqual(len(result['evaluation']['maps']), 1)
            self.assertEqual(result['evaluation']['maps'][0]['source'], self.state(reserved)['source'])
            self.assertEqual(result['preview']['architecture'], architecture)
            self.assertEqual(list(WallTrainingSample.objects.order_by('pk').values()), before)

    def test_sampling_and_detection_do_not_broadcast_scene_reload(self):
        from unittest.mock import patch
        with patch('gravewright.maps.views.notify') as reload_scene, patch.object(lab, 'notify_walls') as walls:
            with self.captureOnCommitCallbacks(execute=True):
                self.train_samples()
                result = self.send('detect')
            reload_scene.assert_not_called(); walls.assert_not_called()
            with self.captureOnCommitCallbacks(execute=True):
                self.send('confirm', token=result['preview']['token'])
            reload_scene.assert_not_called(); walls.assert_called_once_with(self.campaign.pk)

    def test_history_restores_overlapping_labels_ignore_and_eraser_exactly(self):
        import numpy as np
        from unittest.mock import patch
        from gravewright.maps.models import Receipt
        def labels():
            with lab.annotation_mask((256, 256), WallTrainingSample.objects.filter(scene=self.scene)) as mask:
                return np.asarray(mask).copy()
        snapshots = [labels()]
        edits = []
        for value in (2, 1, 3, 0):
            result = self.send('paint', points=[[40,40],[80,80]], diameter=12, shape='rectangle', label=value)
            edits.append(result['edit']); snapshots.append(labels())
        redos = []
        with patch.object(lab, 'notify_walls') as notify:
            for edit, expected in zip(reversed(edits), reversed(snapshots[:-1])):
                request = self.payload('restore', edit=edit)
                result = lab.command(self.scene.pk, self.gm.pk, request)
                self.assertEqual(result, lab.command(self.scene.pk, self.gm.pk, request))
                self.assertEqual(Receipt.objects.filter(request_id=request['request_id']).count(), 1)
                redos.append(result['edit'])
                np.testing.assert_array_equal(labels(), expected)
            for edit, expected in zip(reversed(redos), snapshots[1:]):
                self.send('restore', edit=edit)
                np.testing.assert_array_equal(labels(), expected)
            notify.assert_not_called()
        self.assertFalse(WallTrainingSet.objects.get().classifier)
        self.assertEqual(self.scene.elements.count(), 0)

    def test_history_rejects_other_users_scenes_and_overwritten_marks(self):
        result = self.send('paint', points=[[40,40]], diameter=12, label=2)
        edit = result['edit']
        other = self.make_scene()
        with self.assertRaises(MapError): self.send('restore', row=other, edit=edit)
        Membership.objects.create(campaign=self.campaign, user=self.foreign, role='gm')
        with self.assertRaises(MapError):
            lab.command(self.scene.pk, self.foreign.pk, self.payload('restore', edit=edit))
        with self.assertRaises(MapError): self.send('restore', edit=str(uuid4()))
        self.send('paint', points=[[40,40]], diameter=12, label=1)
        before = self.state()
        with self.assertRaisesMessage(MapError, 'Wall training changed.'):
            self.send('restore', edit=edit)
        self.assertEqual(self.state(), before)

    def test_history_preserves_unrelated_strokes_and_does_not_record_empty_edits(self):
        import numpy as np
        first = self.send('paint', points=[[40,40]], diameter=12, label=2)
        unchanged = self.send('paint', points=[[40,40]], diameter=12, label=2)
        self.assertNotIn('edit', unchanged)
        self.send('paint', points=[[180,180]], diameter=12, label=3)
        self.send('restore', edit=first['edit'])
        with lab.annotation_mask((256,256), WallTrainingSample.objects.filter(scene=self.scene)) as mask:
            data = np.asarray(mask)
            self.assertEqual(data[40,40], 0)
            self.assertEqual(data[180,180], 3)

    def test_more_samples_invalidates_old_preview_and_confirmation_preserves_existing_walls(self):
        from gravewright.maps.models import SceneObject
        from gravewright.maps.objects import wall
        existing = SceneObject.objects.create(scene=self.scene, kind='walls', data=wall({'x1':1,'y1':1,'x2':20,'y2':20}))
        self.train_samples()
        old = self.send('detect')['preview']
        self.send('paint', points=[[40, 40]], diameter=8, label=2)
        with self.assertRaises(MapError): self.send('confirm', token=old['token'])
        new = self.send('detect')['preview']
        self.send('confirm', token=new['token'])
        existing.refresh_from_db()
        self.assertEqual(existing.data['x1'], 1)
        self.assertEqual(self.scene.elements.count(), len(new['segments'])+1)

    def test_rectangle_polygon_line_and_eraser_share_exclusive_labels(self):
        self.send('paint', shape='rectangle', points=[[20, 20], [80, 80]], diameter=1, label=1)
        self.send('paint', shape='polygon', points=[[30, 30], [70, 30], [50, 70]], diameter=1, label=2)
        self.send('paint', shape='line', points=[[40, 50], [60, 50]], diameter=3, label=0)
        with self.painted() as mask:
            self.assertEqual(mask.getpixel((25, 25)), 1)
            self.assertEqual(mask.getpixel((50, 40)), 2)
            self.assertEqual(mask.getpixel((50, 50)), 0)
            self.assertEqual(mask.getpixel((50, 53)), 2)
            self.assertEqual(mask.getpixel((19, 19)), 0)
        for shape, points in (('triangle', [[1,1]]), ('polygon', [[1,1],[2,2]]),
                              ('polygon', [[1,1],[2,2],[3,3]]), ('line', [[1,1]]),
                              ('rectangle', [[1,1],[1,10]]), ('line', [[1,1],[1,1]])):
            before = self.state()
            with self.subTest(shape=shape, points=points), self.assertRaises(MapError):
                self.send('paint', shape=shape, points=points, diameter=3, label=2)
            self.assertEqual(before, self.state())

    def test_pixel_detection_retains_a_thin_wall_inside_mixed_blocks(self):
        tile = self.scene.tiles.get()
        image = Image.new('RGB', (256, 256), '#282828')
        image.paste('#dddddd', (101, 0, 104, 256))
        stream = BytesIO(); image.save(stream, 'WEBP', lossless=True)
        tile.file.save(f'{uuid4()}.webp', ContentFile(stream.getvalue()))
        for y in range(5, 245, 16):
            self.send('paint', shape='line', points=[[102, y],[102, y+6]], diameter=1, label=2)
        self.send('paint', shape='rectangle', points=[[20, 10],[70, 80]], diameter=1, label=1)
        segments = self.send('detect')['preview']['segments']
        self.assertTrue(segments)
        self.assertTrue(all(99 <= x <= 106 for segment in segments for x in segment[::2]), segments)
        self.assertTrue(any(max(segment[1::2]) >= 250 for segment in segments), segments)

    def test_ignore_persists_excludes_training_and_can_be_erased_or_relabelled(self):
        import numpy as np
        from gravewright.maps import wall_pixels
        self.send('paint', shape='rectangle', points=[[20,20],[60,60]], diameter=1, label=2)
        self.send('paint', shape='rectangle', points=[[30,30],[50,50]], diameter=1, label=3)
        self.assertTrue(any(s['label'] is None for s in self.state()['samples']))
        with lab.annotation_mask((256,256), WallTrainingSample.objects.all()) as mask:
            self.assertEqual(mask.getpixel((40,40)), 3)
            rows = wall_pixels.sample_rows(np.zeros((256,256,19)), np.asarray(mask), 'train', 'source', limit=1024)
            self.assertEqual(len(rows), 41*41-21*21)
        ignored = WallTrainingSample.objects.filter(label__isnull=True)
        self.assertTrue(ignored.exists())
        self.assertTrue(all(s.features == [] for s in ignored))
        self.send('paint', points=[[40,40]], diameter=3, label=0)
        with lab.annotation_mask((256,256), WallTrainingSample.objects.all()) as mask:
            self.assertEqual(mask.getpixel((40,40)), 0)
            self.assertEqual(mask.getpixel((35,35)), 3)
        self.send('paint', points=[[35,35]], diameter=3, label=1)
        with lab.annotation_mask((256,256), WallTrainingSample.objects.all()) as mask:
            self.assertEqual(mask.getpixel((35,35)), 1)

    def test_detection_honors_ignore_and_red_even_when_model_predicts_wall(self):
        import numpy as np
        from unittest.mock import patch
        self.train_samples()
        self.send('paint', shape='rectangle', points=[[40,0],[80,255]], diameter=1, label=3)
        prediction = np.zeros((256,256), dtype=np.float32)
        prediction[100:109,:] = 1
        with patch.object(lab.wall_pixels, 'probabilities', return_value=prediction):
            result = self.send('detect')
        self.assertTrue(result['preview']['segments'])
        for line in result['preview']['segments']:
            points = np.linspace(line[:2], line[2:], 100)[1:-1]
            self.assertFalse(((points[:,0] > 40) & (points[:,0] < 81)).any())
        # A newer stroke replaces Ignore with a true negative training label.
        self.send('paint', shape='rectangle', points=[[0,90],[255,120]], diameter=1, label=1)
        with patch.object(lab.wall_pixels, 'probabilities', return_value=prediction):
            result = self.send('detect')
        self.assertTrue(all(not 90 < y < 121 for line in result['preview']['segments'] for y in line[1::2]))
