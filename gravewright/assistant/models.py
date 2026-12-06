"""Bearer credentials that let a campaign GM's MCP client call the campaign tools."""

import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class McpToken(models.Model):
    """One GM's access to one campaign's tools; only a keyed digest is stored.

    A token grants nothing by itself: every request also requires the user's
    current GM membership in the campaign. Tokens are not part of campaign
    archives, snapshots or clones.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey('gravewright_campaigns.Campaign', on_delete=models.CASCADE,
                                 related_name='+')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    name = models.CharField(max_length=80, blank=True)
    prefix = models.CharField(max_length=8)
    digest = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f'{self.prefix} ({self.name or "MCP token"})'


class AssistantSession(models.Model):
    """The table assistant's continuing conversation for one GM in one campaign.

    ``session_id`` belongs to the configured CLI, which keeps the transcript
    itself; ``messages`` is only what the table modal shows.
    """
    campaign = models.ForeignKey('gravewright_campaigns.Campaign', on_delete=models.CASCADE,
                                 related_name='+')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    cli = models.CharField(max_length=16, blank=True)
    model = models.CharField(max_length=120, blank=True)
    session_id = models.CharField(max_length=200, blank=True)
    messages = models.JSONField(default=list)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['campaign', 'user'], name='assistant_one_session')]


class ComfyImageJob(models.Model):
    """Durable generation receipts; no network request holds a DB transaction."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey('gravewright_campaigns.Campaign', on_delete=models.CASCADE, related_name='+')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    server_url = models.CharField(max_length=500)
    arguments = models.JSONField(default=dict)
    prompt_id = models.CharField(max_length=100, blank=True)
    status = models.CharField(max_length=20, default='submitting')
    outputs = models.JSONField(default=list)
    output_nodes = models.JSONField(default=list)
    error = models.CharField(max_length=600, blank=True)
    created_at = models.DateTimeField(default=timezone.now)


class AssistantImageUpload(models.Model):
    """Private, bounded multipart transfer; completed rows are retry receipts."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey('gravewright_campaigns.Campaign', on_delete=models.CASCADE, related_name='+')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='+')
    name = models.CharField(max_length=240)
    total_bytes = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64)
    received = models.PositiveIntegerField(default=0)
    parts = models.JSONField(default=dict)
    result = models.JSONField(default=dict)
    created_at = models.DateTimeField(default=timezone.now)


class AssistantImageChunk(models.Model):
    upload = models.ForeignKey(AssistantImageUpload, on_delete=models.CASCADE, related_name='chunks')
    offset = models.PositiveIntegerField()
    data = models.BinaryField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=['upload', 'offset'], name='assistant_image_chunk_once')]


class AssistantChange(models.Model):
    """A document created or changed through one token, for links and undo.

    The table assistant issues one token per request, so a token's changes are
    exactly what that request did. ``detail`` keeps what undo needs, such as the
    journal revision saved before an update.
    """
    token = models.ForeignKey(McpToken, on_delete=models.CASCADE, related_name='changes')
    kind = models.CharField(max_length=16)
    object_id = models.CharField(max_length=64)
    title = models.CharField(max_length=120, blank=True)
    action = models.CharField(max_length=8)
    detail = models.JSONField(default=dict)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['id']
        constraints = [models.UniqueConstraint(fields=['token', 'kind', 'object_id', 'action'],
                                               name='assistant_change_once')]
