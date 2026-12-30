import uuid
from django.db import models
from django.utils import timezone


class PresenceConnection(models.Model):
    """One renewable lease per socket, not per person."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    membership = models.ForeignKey('gravewright_campaigns.Membership', on_delete=models.CASCADE,
                                   related_name='connections')
    expires_at = models.DateTimeField(db_index=True)


class CampaignRevision(models.Model):
    """Counts committed refresh envelopes, so sockets can detect one they missed.

    Channel layers drop a group message when a recipient's queue is full; a gap in
    this sequence makes the recipient resynchronize its subscribed projections.
    """
    campaign = models.OneToOneField('gravewright_campaigns.Campaign', on_delete=models.CASCADE,
                                    primary_key=True, related_name='realtime_revision')
    value = models.PositiveBigIntegerField(default=0)


class NotificationOutbox(models.Model):
    """Committed delivery intent, containing references rather than document copies."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey('gravewright_campaigns.Campaign', on_delete=models.CASCADE)
    kind = models.CharField(max_length=16)
    payload = models.JSONField()
    attempts = models.PositiveIntegerField(default=0)
    available_at = models.DateTimeField(default=timezone.now)
    lease_until = models.DateTimeField(null=True)
    delivered_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['campaign', 'delivered_at', 'available_at'], name='realtime_outbox_pending')]
