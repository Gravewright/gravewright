from django.conf import settings
from django.db import models


class Submission(models.Model):
    """A durable claim prevents retries, tabs or workers from rerolling a request."""
    campaign = models.ForeignKey('gravewright_campaigns.Campaign', on_delete=models.CASCADE)
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    request_id = models.UUIDField()
    expires_at = models.DateTimeField()
    error = models.CharField(max_length=512, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['campaign', 'author', 'request_id'],
                                                name='dice_unique_submission')]


def default_tray_faces():
    return ['2', '3', '4', '5', '6', '7', '8', '10', '12', '14', '16', '20', '24', '30', '50', '60', '100', 'F']


class TrayPreference(models.Model):
    """The GM's shared palette; dice grammar remains independent of shortcuts."""
    campaign = models.OneToOneField('gravewright_campaigns.Campaign', primary_key=True, on_delete=models.CASCADE)
    faces = models.JSONField(default=default_tray_faces)
    version = models.PositiveIntegerField(default=1)


class TrayPreferenceReceipt(models.Model):
    campaign = models.ForeignKey('gravewright_campaigns.Campaign', on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    request_id = models.UUIDField()
    result = models.JSONField(default=dict)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['campaign', 'user', 'request_id'],
                                                name='dice_unique_tray_preference_command')]
