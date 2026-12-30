"""Delivery retries recover committed native changes without repeating mutations."""
from datetime import timedelta
from unittest.mock import patch
import uuid

from django.db import transaction
from django.test import TestCase, override_settings
from django.utils import timezone

from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign, Membership
from gravewright.chat.models import Message
from gravewright.realtime import dispatch, outbox
from gravewright.realtime.models import NotificationOutbox
from gravewright.modules.packages import ModuleFailure


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class NotificationOutboxTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('outbox@example.test', 'password-12345', name='GM')
        self.campaign = Campaign.objects.create(owner=self.user, name='Outbox')
        Membership.objects.create(campaign=self.campaign, user=self.user, role='gm')

    def enqueue(self):
        return outbox.enqueue(self.campaign.pk, 'changes', {
            'type': 'room.changes', 'resource': 'actors', 'action': 'save',
            'refresh': ['actors'], 'revision': 1})

    def test_intent_rolls_back_with_mutation_and_never_delivers(self):
        with patch.object(dispatch, 'send') as send:
            with self.assertRaises(RuntimeError), self.captureOnCommitCallbacks(execute=True), transaction.atomic():
                self.campaign.name = 'Rolled back'
                self.campaign.save()
                self.enqueue()
                raise RuntimeError('Synthetic rollback')
            send.assert_not_called()
        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.name, 'Outbox')
        self.assertFalse(NotificationOutbox.objects.exists())

    def test_failed_post_commit_delivery_recovers_same_identity(self):
        with patch.object(dispatch, 'send', side_effect=OSError('Synthetic transport outage')):
            with self.captureOnCommitCallbacks(execute=True):
                identifier = self.enqueue()
        row = NotificationOutbox.objects.get(pk=identifier)
        self.assertIsNone(row.delivered_at)
        self.assertEqual(row.attempts, 1)
        with patch.object(dispatch, 'send') as send:
            self.assertEqual(outbox.recover(self.campaign.pk, force=True), 1)
            self.assertEqual(send.call_args.args[1]['delivery_id'], str(identifier))
            self.assertEqual(send.call_args.args[1]['revision'], 1)
            self.assertEqual(outbox.recover(self.campaign.pk, force=True), 0)
        row.refresh_from_db()
        self.assertIsNotNone(row.delivered_at)

    def test_restart_recovery_reclaims_expired_worker_lease(self):
        identifier = self.enqueue()
        NotificationOutbox.objects.filter(pk=identifier).update(lease_until=timezone.now() - timedelta(seconds=1))
        with patch.object(dispatch, 'send') as send:
            self.assertEqual(outbox.recover(self.campaign.pk), 1)
            self.assertEqual(send.call_count, 1)

    def test_force_does_not_steal_active_lease_and_normal_retries_are_bounded(self):
        identifier = self.enqueue()
        NotificationOutbox.objects.filter(pk=identifier).update(lease_until=timezone.now() + timedelta(seconds=30))
        with patch.object(dispatch, 'send') as send:
            self.assertEqual(outbox.recover(self.campaign.pk, force=True), 0)
            NotificationOutbox.objects.filter(pk=identifier).update(lease_until=None, attempts=outbox.MAX_ATTEMPTS)
            self.assertEqual(outbox.recover(self.campaign.pk), 0)
            send.assert_not_called()
            self.assertEqual(outbox.recover(self.campaign.pk, force=True), 1)

    def test_message_intent_is_reference_only_and_reprojects_current_value(self):
        message = Message.objects.create(campaign=self.campaign, author=self.user, author_name='GM', request_id=uuid.uuid4(),
                                         text='Before', visibility='public')
        dispatch.message(self.campaign.pk, message.pk)
        row = NotificationOutbox.objects.get()
        self.assertEqual(row.payload, {'id': str(message.pk)})
        Message.objects.filter(pk=message.pk).update(text='After', visibility='gm')
        with patch.object(dispatch, 'send') as send:
            self.assertTrue(outbox.deliver(row.pk))
            envelope = send.call_args.args[1]
            self.assertEqual(envelope['message']['text'], 'After')
            self.assertEqual(envelope['audience'], [])

    def test_deleted_message_is_acknowledged_without_broadcast(self):
        dispatch.message(self.campaign.pk, 999999)
        with patch.object(dispatch, 'send') as send:
            self.assertEqual(outbox.recover(self.campaign.pk), 1)
            send.assert_not_called()

    def test_capacity_failure_rolls_back_the_domain_transaction(self):
        self.enqueue()
        with patch.object(outbox, 'MAX_PENDING', 1):
            with self.assertRaises(ModuleFailure) as failure, transaction.atomic():
                self.campaign.name = 'Uncommitted'
                self.campaign.save()
                self.enqueue()
            self.assertEqual(failure.exception.code, 'limit')
        self.campaign.refresh_from_db()
        self.assertEqual(self.campaign.name, 'Outbox')
        self.assertEqual(NotificationOutbox.objects.count(), 1)

    def test_recovery_limit_and_retention_are_explicit(self):
        old = self.enqueue()
        NotificationOutbox.objects.filter(pk=old).update(delivered_at=timezone.now() - timedelta(days=8))
        self.enqueue()
        self.enqueue()
        with patch.object(dispatch, 'send') as send:
            self.assertEqual(outbox.recover(self.campaign.pk, limit=1), 1)
            self.assertEqual(send.call_count, 1)
        self.assertFalse(NotificationOutbox.objects.filter(pk=old).exists())
        self.assertEqual(NotificationOutbox.objects.filter(delivered_at__isnull=True).count(), 1)

    def test_old_undelivered_intent_is_retained_and_requires_explicit_recovery(self):
        identifier = self.enqueue()
        NotificationOutbox.objects.filter(pk=identifier).update(created_at=timezone.now() - timedelta(days=8))
        with patch.object(dispatch, 'send') as send, self.assertLogs(outbox.logger, 'WARNING'):
            self.assertEqual(outbox.recover(self.campaign.pk), 0)
            send.assert_not_called()
        self.assertTrue(NotificationOutbox.objects.filter(pk=identifier, delivered_at__isnull=True).exists())
        with patch.object(dispatch, 'send') as send:
            self.assertEqual(outbox.recover(self.campaign.pk, force=True), 1)
            self.assertEqual(send.call_args.args[1]['delivery_id'], str(identifier))
