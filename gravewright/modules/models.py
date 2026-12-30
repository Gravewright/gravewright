"""Persistent releases, per-table activation, JSON namespaces and live entries.

Archives/assets live under MEDIA_ROOT; these rows track their authenticated
identity and selection rather than storing executable package code.
"""

import uuid

from django.db import models


class Package(models.Model):
    """An immutable module ID/version paired with its digest and signed record."""
    module_id = models.CharField(max_length=120)
    version = models.CharField(max_length=60)
    digest = models.CharField(max_length=64)
    manifest = models.JSONField()
    record = models.JSONField()
    revoked = models.BooleanField(default=False)
    global_enabled = models.BooleanField(default=False)
    locale_catalogs = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["module_id", "version"], name="module_unique_release"
            )
        ]


class ModuleSet(models.Model):
    """Exact releases and preferred UI replacements selected for one campaign."""
    campaign = models.OneToOneField(
        "gravewright_campaigns.Campaign", primary_key=True, on_delete=models.CASCADE
    )
    revision = models.CharField(max_length=32, default="0")
    modules = models.JSONField(default=dict)
    replacements = models.JSONField(default=dict)


class ModuleValue(models.Model):
    """A revisioned JSON value; an empty user_key identifies shared table storage."""
    campaign = models.ForeignKey(
        "gravewright_campaigns.Campaign", on_delete=models.CASCADE
    )
    module_id = models.CharField(max_length=120)
    user_key = models.CharField(max_length=36, blank=True)
    key = models.CharField(max_length=240)
    value = models.JSONField()
    revision = models.CharField(max_length=32)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["campaign", "module_id", "user_key", "key"],
                name="module_unique_value",
            )
        ]


class LiveEntry(models.Model):
    """One value, or one item of a list, that a module shares while the table plays.

    Each member's socket receives the entries whose ``audience`` includes them (see
    gravewright/modules/live.py). ``images`` holds the pictures an entry opens to
    that audience, by the identifier its value carries.
    """
    key = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(
        "gravewright_campaigns.Campaign", on_delete=models.CASCADE
    )
    module_id = models.CharField(max_length=120)
    name = models.CharField(max_length=80)
    listed = models.BooleanField(default=False)
    value = models.JSONField()
    images = models.JSONField(default=dict)
    audience = models.JSONField(default=dict)
    # Its visibility follows a scene or a token, so it is read again when those change.
    positional = models.BooleanField(default=False)
    revision = models.PositiveIntegerField(default=1)
    expires_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["campaign", "module_id", "name"],
                condition=models.Q(listed=False), name="module_unique_live_value",
            )
        ]


class ModuleCollection(models.Model):
    """One collection a module declared and keeps at one table.

    ``schema`` is the declaration its records follow. It outlives the package: a
    release whose own declaration does not fit the records leaves them readable
    (see gravewright/modules/database.py).
    """
    campaign = models.ForeignKey(
        "gravewright_campaigns.Campaign", on_delete=models.CASCADE
    )
    module_id = models.CharField(max_length=120)
    name = models.CharField(max_length=40)
    schema = models.JSONField()
    schema_version = models.PositiveIntegerField(default=1)
    records_count = models.PositiveIntegerField(default=0)
    bytes_used = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["campaign", "module_id", "name"], name="module_unique_collection"
            )
        ]


class ModuleRecord(models.Model):
    """One JSON record. ``owner_id`` is the member it belongs to, when its collection has owners."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    collection = models.ForeignKey(
        ModuleCollection, on_delete=models.CASCADE, related_name="records"
    )
    owner_id = models.CharField(max_length=36, blank=True)
    data = models.JSONField()
    size = models.PositiveIntegerField()
    version = models.PositiveIntegerField(default=1)
    created_at = models.BigIntegerField()
    updated_at = models.BigIntegerField()


class Operation(models.Model):
    """A bounded native batch, its retry identity and guarded inverse commands."""
    campaign = models.ForeignKey("gravewright_campaigns.Campaign", on_delete=models.CASCADE)
    module_id = models.CharField(max_length=120)
    request_id = models.UUIDField()
    user_id = models.UUIDField()
    payload = models.JSONField()
    result = models.JSONField()
    inverse = models.JSONField(default=list)
    guards = models.JSONField(default=list)
    stored_bytes = models.PositiveIntegerField(default=0)
    reverted_by = models.UUIDField(null=True)
    invalidated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["campaign", "module_id", "request_id"], name="module_operation_request")]


class Workflow(models.Model):
    """Durable browser work. A lease authorizes coordination, never domain writes."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey("gravewright_campaigns.Campaign", on_delete=models.CASCADE)
    module_id = models.CharField(max_length=120)
    caller_module = models.CharField(max_length=120)
    request_id = models.UUIDField()
    name = models.CharField(max_length=80)
    declaration = models.JSONField()
    owner_id = models.UUIDField()
    input = models.JSONField()
    state = models.CharField(max_length=16, default="pending")
    approved = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)
    checkpoint = models.JSONField(default=dict)
    controls = models.JSONField(default=dict)
    result = models.JSONField(null=True)
    stored_bytes = models.PositiveIntegerField(default=0)
    coordinator_id = models.UUIDField(null=True)
    lease = models.UUIDField(null=True)
    generation = models.PositiveIntegerField(default=0)
    lease_until = models.DateTimeField(null=True)
    deadline = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["campaign", "caller_module", "request_id"], name="module_workflow_request")]
        indexes = [models.Index(fields=["campaign", "module_id", "state"], name="module_workflow_pending")]


class WorkflowStep(models.Model):
    """One immutable step identity, including private choices and native receipts."""
    workflow = models.ForeignKey(Workflow, on_delete=models.CASCADE, related_name="steps")
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=16)
    payload = models.JSONField()
    result = models.JSONField(null=True)
    recipient_id = models.UUIDField(null=True)
    version = models.PositiveIntegerField(default=1)
    completed = models.BooleanField(default=False)
    deadline = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workflow", "name"], name="module_workflow_step")]


class CommittedEvent(models.Model):
    """An internal ordered journal; its sequence is never exposed to a package."""
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    campaign = models.ForeignKey("gravewright_campaigns.Campaign", on_delete=models.CASCADE)
    type = models.CharField(max_length=80)
    operation_id = models.UUIDField()
    resource = models.JSONField()
    data = models.JSONField()
    audience = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["campaign", "id"], name="module_event_order")]


class EventCursor(models.Model):
    """Opaque, audience-bound continuation. No signed plaintext sequence leaks."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey("gravewright_campaigns.Campaign", on_delete=models.CASCADE)
    module_id = models.CharField(max_length=120)
    user_id = models.UUIDField()
    query = models.JSONField()
    role = models.CharField(max_length=16)
    position = models.PositiveBigIntegerField(default=0)
    expires_at = models.DateTimeField()


class Presentation(models.Model):
    """A bounded declarative presentation with a shared authoritative clock."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey("gravewright_campaigns.Campaign", on_delete=models.CASCADE)
    module_id = models.CharField(max_length=120)
    package_version = models.CharField(max_length=60)
    definition = models.JSONField()
    audience = models.JSONField(default=dict)
    expected = models.JSONField(default=list)
    ready = models.JSONField(default=dict)
    policy = models.CharField(max_length=12, default="start")
    late_join = models.CharField(max_length=12, default="seek")
    state = models.CharField(max_length=12, default="playing")
    revision = models.PositiveIntegerField(default=1)
    starts_at = models.BigIntegerField()
    position = models.FloatField(default=0)
    expires_at = models.DateTimeField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["campaign", "module_id", "expires_at"], name="module_presentation_active")]


class PresentationReceipt(models.Model):
    """Retry identity retained independently of the presentation's current revision."""
    campaign = models.ForeignKey("gravewright_campaigns.Campaign", on_delete=models.CASCADE)
    module_id = models.CharField(max_length=120)
    request_id = models.UUIDField()
    user_id = models.UUIDField()
    payload = models.JSONField()
    result = models.JSONField()
    invalidated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["campaign", "module_id", "request_id"], name="module_presentation_request")]
