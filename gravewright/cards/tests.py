"""Card projections keep private faces and bounded library query costs."""

from django.test import TestCase, override_settings

from gravewright.journals.services import member
from gravewright.table.models import DocumentAccess
from gravewright.table.tests import test_modules as fixtures
from . import services
from .models import Card, Deck


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CardProjectionTests(TestCase):
    setUp = fixtures.TableModuleTests.setUp

    def test_scene_projection_preserves_faces_and_excludes_hands(self):
        deck = Deck.objects.create(campaign=self.campaign, name='Deck', back='synthetic-back.png')
        face_down = Card.objects.create(deck=deck, name='Secret face', front='synthetic-front.png',
                                       zone='scene', scene=self.scene, owner=self.player)
        face_up = Card.objects.create(deck=deck, name='Public face', front='public.png',
                                     zone='scene', scene=self.scene, revealed=True)
        Card.objects.create(deck=deck, name='Private hand', zone='hand', owner=self.player)
        for user in (self.gm, self.player):
            who = member(self.campaign.pk, user.pk)
            expected = services.state(who, str(self.scene.pk))['cards']
            # A player's cards also depend on the scene's lighting.
            with self.assertNumQueries(1 if who.role == 'gm' else 2):
                rows = services.scene_cards(self.scene, who)
            self.assertEqual(rows, expected)
            by_id = {row['id']: row for row in rows}
            self.assertEqual(set(by_id), {str(face_down.pk), str(face_up.pk)})
            self.assertEqual(by_id[str(face_down.pk)]['name'], 'Card')
            self.assertIsNone(by_id[str(face_down.pk)]['frontUrl'])
            self.assertEqual(by_id[str(face_up.pk)]['name'], 'Public face')

    def test_library_counts_are_batched_and_keep_denied_decks_private(self):
        decks = [Deck.objects.create(campaign=self.campaign, name=f'Deck {index:02}') for index in range(20)]
        Card.objects.bulk_create([Card(deck=deck, name=zone, zone=zone)
                                 for deck in decks for zone in ('draw', 'draw', 'discard', 'hand')])
        DocumentAccess.objects.create(campaign=self.campaign, kind='cards', resource_id=str(decks[0].pk),
                                      grants={str(self.player.pk): 'none'})
        for user, expected_count, queries in ((self.gm, 20, 2), (self.player, 19, 3)):
            who = member(self.campaign.pk, user.pk)
            with self.assertNumQueries(queries):
                value = services.state(who)
            self.assertEqual(len(value['decks']), expected_count)
            self.assertTrue(all((row['draw_count'], row['discard_count']) == (2, 1)
                                for row in value['decks']))

    def test_scene_query_cost_does_not_grow_with_unrelated_decks(self):
        who = member(self.campaign.pk, self.player.pk)
        for count in (0, 30):
            Deck.objects.bulk_create([Deck(campaign=self.campaign, name=f'Unused {i}') for i in range(count)])
            with self.assertNumQueries(2 if Card.objects.filter(scene=self.scene).exists() else 1):
                self.assertEqual(services.scene_cards(self.scene, who), [])


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class CardIdentityTests(TestCase):
    """A face-down card must not say which card it was when somebody saw its face."""
    setUp = fixtures.TableModuleTests.setUp
    command = fixtures.TableModuleTests.command
    state = fixtures.TableModuleTests.state

    def deck(self, count=12):
        return self.command('cards', 'create', {'name': 'Deck', 'cards': [f'Face {i}' for i in range(count)]})['id']

    def draw(self, deck, face, count=1, user=None, **data):
        return self.command('cards', 'draw', {'deck_instance_id': deck, 'count': count, 'face_state': face,
                                              'sceneId': str(self.scene.pk), 'destination': 'scene', **data}, user)['cards']

    def seen(self, user=None):
        return self.state('cards', user or self.player)['cards']

    def test_a_reshuffled_card_shares_nothing_with_the_one_that_was_seen(self):
        deck = self.deck()
        self.draw(deck, 'face_up', 12)
        shown = self.seen()
        marked = shown[0]
        row = Card.objects.get(pk=marked['id'])
        self.command('cards', 'move', {'id': marked['id'], 'version': row.version, 'x': 5, 'y': 6,
                                       'rotation': 90, 'scale': 2, 'z_index': 4})
        self.command('cards', 'reset', {'deck_instance_id': deck, 'version': Deck.objects.get(pk=deck).version})
        self.draw(deck, 'face_down', 12)
        hidden = self.seen()
        self.assertFalse({row['id'] for row in shown} & {row['id'] for row in hidden})
        self.assertEqual({row['name'] for row in hidden}, {'Card'})
        poses = {tuple(row[key] for key in ('version', 'x', 'y', 'rotation', 'scale', 'z_index')) for row in hidden}
        self.assertEqual(len(poses), 1)

    def test_the_list_order_does_not_follow_the_deck(self):
        self.draw(self.deck(), 'face_down', 12)
        rows = [row['id'] for row in self.seen()]
        self.assertEqual(rows, sorted(rows))

    def test_a_card_that_changes_hands_is_not_recognised_by_the_giver(self):
        card = self.draw(self.deck(), 'face_up', destination='hand')[0]
        given = self.command('cards', 'give', {'id': card['id'], 'version': card['version'],
                                               'recipient': str(self.player.pk)})['card']
        [held] = self.state('cards', self.player)['hand']
        self.command('cards', 'place', {'id': held['id'], 'version': held['version'], 'x': 1, 'y': 1, 'reveal': False,
                                        'sceneId': str(self.scene.pk)}, self.player)
        [placed] = self.seen(self.gm)
        self.assertNotIn(placed['id'], {card['id'], given['id']})

    def test_a_card_turned_or_moved_on_the_table_stays_the_same(self):
        card = self.draw(self.deck(), 'face_up')[0]
        moved = self.command('cards', 'move', {'id': card['id'], 'version': card['version'], 'x': 9, 'y': 9})['card']
        turned = self.command('cards', 'flip', {'id': card['id'], 'version': moved['version']})['card']
        self.assertEqual({moved['id'], turned['id']}, {card['id']})
        self.assertEqual(turned['version'], card['version'] + 2)

    def test_the_chat_does_not_name_a_card_drawn_face_down(self):
        from gravewright.chat.models import Message
        self.command('cards', 'draw', {'deck_instance_id': self.deck(1), 'destination': 'chat', 'face_state': 'face_down'})
        self.assertNotIn(str(Card.objects.get().pk), str(Message.objects.latest('created_at').metadata))
