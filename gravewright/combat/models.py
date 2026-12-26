from django.db import models
from django.conf import settings

class Encounter(models.Model):
    scene = models.OneToOneField('gravewright_maps.Scene', primary_key=True, on_delete=models.CASCADE)
    active = models.BooleanField(default=False)
    round = models.PositiveIntegerField(default=0)
    turn = models.PositiveIntegerField(default=0)
    combatants = models.JSONField(default=list)
    history = models.JSONField(default=list)
    config = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=1)


class Sighting(models.Model):
    """A participant this member's board has shown, so the tracker keeps listing it."""
    encounter = models.ForeignKey(Encounter, related_name='sightings', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, related_name='+', on_delete=models.CASCADE)
    token = models.ForeignKey('gravewright_tokens.Token', related_name='+', on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['encounter', 'user', 'token'],
                                                name='combat_unique_sighting')]


class InitiativeBatchReceipt(models.Model):
    """Private batch outcomes are isolated from cross-domain command receipts."""
    campaign = models.ForeignKey('gravewright_campaigns.Campaign', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    request_id = models.UUIDField()
    scene_id = models.UUIDField()
    payload_hash = models.CharField(max_length=64)
    result = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['campaign', 'user', 'request_id'],
                                                name='combat_unique_initiative_batch')]
