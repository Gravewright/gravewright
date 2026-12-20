"""Access answers are reused only inside a read scope, per member, and never after a failure."""

import uuid

from asgiref.sync import sync_to_async
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from gravewright.accounts.models import User
from gravewright.campaigns import read_scope
from gravewright.campaigns.models import Campaign, Membership
from gravewright.journals.services import JournalError, member
from gravewright.maps.models import Broadcast, Scene
from gravewright.maps.services import MapError, scene


class ReadScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        owner = User.objects.create_user(email='gm@scope.test', name='GM', password='test-password-123',
                                         role='owner')
        cls.player_user = User.objects.create_user(email='p@scope.test', name='P', password='test-password-123')
        cls.campaign = Campaign.objects.create(owner=owner, name='Scope')
        cls.gm = Membership.objects.create(campaign=cls.campaign, user=owner, role='gm')
        cls.player = Membership.objects.create(campaign=cls.campaign, user=cls.player_user, role='player')
        cls.visible = Scene.objects.create(campaign=cls.campaign, name='Shown', visibility='players', width=1000, height=800)
        cls.hidden = Scene.objects.create(campaign=cls.campaign, name='Hidden', visibility='gm', width=1000, height=800)
        Broadcast.objects.update_or_create(campaign=cls.campaign, defaults={'scene': cls.visible})

    def test_outside_a_scope_every_call_resolves_again(self):
        with self.assertNumQueries(2):
            member(self.campaign.pk, self.player_user.pk)
            member(self.campaign.pk, self.player_user.pk)

    def test_inside_a_scope_membership_and_scene_access_are_resolved_once(self):
        with read_scope.scope():
            who = member(self.campaign.pk, self.player_user.pk)
            with self.assertNumQueries(0):
                self.assertIs(member(self.campaign.pk, self.player_user.pk), who)
            first = scene(self.visible.pk, who)
            with self.assertNumQueries(0):
                self.assertIs(scene(self.visible.pk, who), first)
            # Another member's answer is resolved for that member.
            gm = member(self.campaign.pk, self.gm.user_id)
            self.assertEqual(gm.role, 'gm')
            self.assertEqual(scene(self.hidden.pk, gm).pk, self.hidden.pk)

    def test_a_nested_scope_joins_the_open_one_and_leaves_it_open(self):
        with read_scope.scope():
            who = member(self.campaign.pk, self.player_user.pk)
            with self.assertNumQueries(0):
                with read_scope.scope():
                    self.assertIs(member(self.campaign.pk, self.player_user.pk), who)
                self.assertIs(member(self.campaign.pk, self.player_user.pk), who)
        with self.assertNumQueries(1):
            member(self.campaign.pk, self.player_user.pk)

    def test_denials_are_not_cached_and_writes_always_check(self):
        with read_scope.scope():
            who = member(self.campaign.pk, self.player_user.pk)
            for _ in range(2):
                with self.assertRaises(MapError), CaptureQueriesContext(connection) as queries:
                    scene(self.hidden.pk, who)
                self.assertGreater(len(queries), 0, 'a denial is checked again')
            scene(self.visible.pk, who)
            with self.assertRaises(MapError):
                scene(self.visible.pk, who, write=True)  # players cannot manage scenes
            with self.assertRaises(JournalError):
                member(self.campaign.pk, uuid.uuid4())

    def test_the_scope_reaches_synchronous_calls_and_ends_with_its_block(self):
        async def deliver():
            with read_scope.scope():
                first = await sync_to_async(member)(self.campaign.pk, self.player_user.pk)
                again = await sync_to_async(member)(self.campaign.pk, self.player_user.pk)
                return first, again

        first, again = self.async_run(deliver)
        self.assertIs(first, again)
        with self.assertNumQueries(1):
            self.assertIsNot(member(self.campaign.pk, self.player_user.pk), first)

    def async_run(self, function):
        from asgiref.sync import async_to_sync
        return async_to_sync(function)()
