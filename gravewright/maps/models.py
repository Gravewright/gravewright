"""Scene rasters, object layers, broadcasts and shared resource command receipts."""

import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone


class Folder(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(
        "gravewright_campaigns.Campaign", on_delete=models.CASCADE, related_name="+"
    )
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL)
    label = models.CharField(max_length=60)
    color = models.CharField(max_length=7, default="#c9a44c")
    tone = models.CharField(max_length=10, default="accent")
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["label", "id"]


class Scene(models.Model):
    """Raster scene metadata; block_id is the stable chat/scene context identifier."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(
        "gravewright_campaigns.Campaign", on_delete=models.CASCADE, related_name="+"
    )
    soundscape = models.ForeignKey('gravewright_audio.Playlist', null=True, blank=True, on_delete=models.SET_NULL)
    sound_version = models.PositiveIntegerField(default=1)
    block_id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    folder = models.ForeignKey(Folder, null=True, blank=True, on_delete=models.SET_NULL)
    # The map this one details. A map and its layers share one folder (layers.py).
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="layers")
    # Nonempty metadata makes this child map a physical floor of its parent.
    floor = models.JSONField(default=dict, blank=True)
    name = models.CharField(max_length=120)
    visibility = models.CharField(
        max_length=8, default="players", choices=[("players", "Players"), ("gm", "GM")]
    )
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    tile_size = models.PositiveIntegerField(default=512)
    max_lod = models.PositiveSmallIntegerField(default=0)
    settings = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "id"]


class Tile(models.Model):
    """One authenticated raster tile at a level of detail and grid coordinate."""
    byte_size = models.PositiveIntegerField(default=0)
    scene = models.ForeignKey(Scene, related_name="tiles", on_delete=models.CASCADE)
    lod = models.PositiveSmallIntegerField()
    x = models.PositiveIntegerField()
    y = models.PositiveIntegerField()
    file = models.FileField(upload_to="maps/tiles/%Y/%m/")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["scene", "lod", "x", "y"], name="map_unique_tile"
            )
        ]


class WallTrainingSet(models.Model):
    """Private, campaign-local image classifier and its evaluation snapshot."""
    campaign = models.OneToOneField("gravewright_campaigns.Campaign", on_delete=models.CASCADE, primary_key=True)
    version = models.PositiveIntegerField(default=1)
    classifier = models.JSONField(default=dict)
    evaluation = models.JSONField(default=dict)


class WallTrainingSample(models.Model):
    """A labelled raster crop; features are extracted by the server, never supplied by clients."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    dataset = models.ForeignKey(WallTrainingSet, related_name="samples", on_delete=models.CASCADE)
    scene = models.ForeignKey(Scene, on_delete=models.CASCADE)
    source = models.CharField(max_length=64)
    label = models.BooleanField(null=True)  # None marks an excluded, non-training region.
    partition = models.CharField(max_length=10)
    bounds = models.JSONField()
    features = models.JSONField()
    mask = models.JSONField(null=True, default=None)


class Broadcast(models.Model):
    """The single scene selected for a campaign's player and streamer audience."""
    campaign = models.OneToOneField(
        "gravewright_campaigns.Campaign", primary_key=True, on_delete=models.CASCADE
    )
    scene = models.ForeignKey(Scene, null=True, on_delete=models.SET_NULL)


class SceneNavigation(models.Model):
    """A member's private scene selection; null follows the campaign broadcast."""
    membership = models.OneToOneField(
        "gravewright_campaigns.Membership", primary_key=True, on_delete=models.CASCADE
    )
    scene = models.ForeignKey(Scene, null=True, blank=True, on_delete=models.SET_NULL)


class SceneAssignment(models.Model):
    """A GM-assigned player destination; absence follows the campaign broadcast."""
    membership = models.OneToOneField(
        "gravewright_campaigns.Membership", primary_key=True, on_delete=models.CASCADE,
    )
    scene = models.ForeignKey(Scene, on_delete=models.CASCADE)


class Receipt(models.Model):
    """Retry result shared by maps, actors, tokens and table.domain resources."""
    campaign = models.ForeignKey(
        "gravewright_campaigns.Campaign", on_delete=models.CASCADE, related_name="+"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+"
    )
    request_id = models.UUIDField()
    result = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["campaign", "user", "request_id"], name="map_unique_command"
            )
        ]


class SceneState(models.Model):
    """Versioned scene-wide environment state, separate from individual objects."""
    scene = models.OneToOneField(
        Scene, related_name="environment", primary_key=True, on_delete=models.CASCADE
    )
    lighting = models.JSONField(default=dict)
    fog = models.JSONField(default=dict)
    drawings = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=1)


class SceneObject(models.Model):
    """A typed object such as a wall, light, marker, zone or spatial sound."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scene = models.ForeignKey(Scene, related_name="elements", on_delete=models.CASCADE)
    level = models.ForeignKey("SceneLevel", null=True, blank=True, on_delete=models.RESTRICT, related_name="elements")
    kind = models.CharField(max_length=16)
    data = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["scene", "kind"], name="map_objects_kind")]

    def save(self, *args, **kwargs):
        if self._state.adding and self.level_id is None and "scene" in self._state.fields_cache:
            self.level_id = getattr(self.scene, "_level_id", None)
        super().save(*args, **kwargs)


class SceneLevel(models.Model):
    """A physical floor in one scene; the original scene remains the implicit base floor."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scene = models.ForeignKey(Scene, on_delete=models.CASCADE, related_name="floors")
    name = models.CharField(max_length=120)
    bottom = models.FloatField()
    top = models.FloatField()
    visibility = models.CharField(max_length=8, default="gm")
    version = models.PositiveIntegerField(default=1)
    lighting = models.JSONField(default=dict)
    fog = models.JSONField(default=dict)
    drawings = models.JSONField(default=dict)
    cells = models.JSONField(default=dict)
    moving = models.BooleanField(default=True)
    sight = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ["bottom", "id"]


class SceneLevelSelection(models.Model):
    """A member's viewing floor; selecting it never moves a token or grants access."""
    membership = models.ForeignKey("gravewright_campaigns.Membership", on_delete=models.CASCADE)
    scene = models.ForeignKey(Scene, on_delete=models.CASCADE)
    level = models.ForeignKey(SceneLevel, null=True, blank=True, on_delete=models.SET_NULL)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["membership", "scene"], name="map_level_selection")]


class AutomationRun(models.Model):
    """A GM-only record of one object blueprint execution, kept per scene.

    Rows are diagnostics, not campaign content: archives do not export them and
    each scene keeps only its most recent runs. ``door_id`` is not a foreign key
    so a run stays readable after its door is deleted.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scene = models.ForeignKey(Scene, related_name="automation_runs", on_delete=models.CASCADE)
    door_id = models.UUIDField()
    outcome = models.CharField(max_length=16)
    data = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["scene", "-created_at"], name="map_automation_recent")]


class AutomationDelay(models.Model):
    """A private durable wait or named timer; never exported as campaign content."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scene = models.ForeignKey(Scene, related_name="automation_delays", on_delete=models.CASCADE)
    element = models.ForeignKey(SceneObject, related_name="automation_delays", on_delete=models.CASCADE)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    chain_id = models.UUIDField()
    request_id = models.UUIDField()
    role = models.CharField(max_length=8)
    kind = models.CharField(max_length=8, default="delay")
    name = models.CharField(max_length=64, blank=True)
    event = models.CharField(max_length=80)
    node_id = models.CharField(max_length=64)
    graph_hash = models.CharField(max_length=64)
    seconds = models.FloatField()
    due_at = models.DateTimeField()
    status = models.CharField(max_length=16, default="pending")
    data = models.JSONField(default=dict)
    message = models.CharField(max_length=240, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["due_at", "created_at", "id"]
        indexes = [models.Index(fields=["status", "due_at"], name="map_delay_due"),
                   models.Index(fields=["scene", "status"], name="map_delay_scene")]
        constraints = [models.UniqueConstraint(fields=["element", "name"],
            condition=models.Q(kind="timer", status="pending"), name="map_timer_pending_name")]


class MapAsset(models.Model):
    folder = models.ForeignKey(
        "AssetFolder", null=True, blank=True, on_delete=models.SET_NULL
    )
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(
        "gravewright_campaigns.Campaign", on_delete=models.CASCADE
    )
    generated_for = models.ForeignKey(
        Scene, null=True, blank=True, on_delete=models.CASCADE,
        related_name="generated_builder_assets",
    )
    name = models.CharField(max_length=240)
    file = models.FileField(upload_to="maps/assets/%Y/%m/")
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    builder_metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class AssetFolder(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(
        "gravewright_campaigns.Campaign", on_delete=models.CASCADE
    )
    name = models.CharField(max_length=80)


class HexTerrain(models.Model):
    """What one image or color of the Map Builder costs to cross, on any map of the campaign."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(
        "gravewright_campaigns.Campaign", on_delete=models.CASCADE, related_name="+"
    )
    name = models.CharField(max_length=60)
    color = models.CharField(max_length=7)
    image = models.ForeignKey(MapAsset, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # What it is, one of terrain.KINDS or nothing: what a system's costs are given for.
    kind = models.CharField(max_length=12, blank=True, default="")
    # How many times harder than open ground, and zero cannot be crossed; null leaves what
    # the campaign's system says of its kind.
    cost = models.FloatField(null=True, blank=True)
    # Its roll table of encounters and the chance of a check, in percent; null leaves what
    # the map says. The table is a journal that may have been deleted since.
    table = models.UUIDField(null=True, blank=True)
    chance = models.PositiveSmallIntegerField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["name", "id"]


class HexMap(models.Model):
    """Terrain of one scene's cells, and the version of everything written on them.

    ``terrain`` maps each terrain to runs of cells (hexcrawl.encode). It is read from the
    Map Builder project of the scene for the grid the scene has (terrain.py).
    """
    scene = models.OneToOneField(
        Scene, related_name="hexes", primary_key=True, on_delete=models.CASCADE
    )
    terrain = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=1)


class HexRegion(models.Model):
    """Named cells of a map that may open another map with their details.

    ``square`` tells the cells of a square grid, (column, row), from hexagons. Each kind
    is kept and hidden while the scene uses the other.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scene = models.ForeignKey(Scene, related_name="hex_regions", on_delete=models.CASCADE)
    layer = models.ForeignKey(Scene, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    name = models.CharField(max_length=120)
    color = models.CharField(max_length=7)
    notes = models.TextField(blank=True, default="")
    cells = models.JSONField(default=list)
    square = models.BooleanField(default=False)
    # Whether players read its name on the cells they explored.
    shown = models.BooleanField(default=False)
    # Travel cost of its cells: null leaves the terrain's, zero cannot be crossed.
    cost = models.FloatField(null=True, blank=True)
    # Its roll table of encounters and the chance of a check, in percent; null leaves what
    # the terrain or the map say. The table is a journal that may have been deleted since.
    table = models.UUIDField(null=True, blank=True)
    chance = models.PositiveSmallIntegerField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["name", "id"]


class HexPlace(models.Model):
    """What the GM wrote about one cell; ``square`` as in HexRegion."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scene = models.ForeignKey(Scene, related_name="hex_places", on_delete=models.CASCADE)
    q = models.IntegerField()
    r = models.IntegerField()
    square = models.BooleanField(default=False)
    name = models.CharField(max_length=120, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    points = models.JSONField(default=list)
    # Whether players read its name; each point of interest has its own answer.
    shown = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["scene", "square", "q", "r"], name="map_unique_cell_place")
        ]


class Exploration(models.Model):
    """What the party knows of one scene's cells (gravewright/maps/exploration.py).

    ``cells`` keeps ``explored`` and ``sighted`` runs for ``hex`` and for ``square`` grids.
    The scene setting ``exploration`` tells whether the scene uses it.
    """
    scene = models.OneToOneField(
        Scene, related_name="+", primary_key=True, on_delete=models.CASCADE
    )
    # Whether the players' characters explore as they move, and how many cells they sight.
    moving = models.BooleanField(default=True)
    sight = models.PositiveSmallIntegerField(default=1)
    cells = models.JSONField(default=dict)


class Travel(models.Model):
    """The party's journey over one scene (gravewright/maps/travel.py).

    The scene setting ``travel`` tells whether the scene uses it.
    """
    scene = models.OneToOneField(
        Scene, related_name="+", primary_key=True, on_delete=models.CASCADE
    )
    # The token that stands for the party; it may have been removed since.
    token = models.UUIDField(null=True, blank=True)
    # Movement in one travel turn: a cell of open ground takes one.
    pace = models.FloatField(default=4)
    # The route waiting for the GM: cells from the party on, and who drew it.
    route = models.JSONField(default=dict, blank=True)
    # Encounters (encounters.py): the table and the chance of cells without their own, what
    # is checked, "cell" or "turn", and whether an encounter interrupts the journey.
    table = models.UUIDField(null=True, blank=True)
    chance = models.PositiveSmallIntegerField(default=20)
    checks = models.CharField(max_length=4, default="cell")
    stops = models.BooleanField(default=True)
    version = models.PositiveIntegerField(default=1)


class TravelClock(models.Model):
    """The time a campaign spent travelling, on all of its maps."""
    campaign = models.OneToOneField(
        "gravewright_campaigns.Campaign", related_name="+", primary_key=True, on_delete=models.CASCADE
    )
    # Days since the journey began, and how many travel turns make a day.
    elapsed = models.FloatField(default=0)
    turns = models.PositiveSmallIntegerField(default=1)
    version = models.PositiveIntegerField(default=1)


class TravelEntry(models.Model):
    """One stretch of a journey, or a rest."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(
        "gravewright_campaigns.Campaign", related_name="+", on_delete=models.CASCADE
    )
    scene = models.ForeignKey(Scene, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # Days since the journey began, and how many this took.
    start = models.FloatField(default=0)
    days = models.FloatField(default=0)
    # The cells crossed, from the first one on; a rest has none. ``square`` as in HexRegion.
    cells = models.JSONField(default=list)
    square = models.BooleanField(default=False)
    cost = models.FloatField(default=0)
    # What the party met, for the GM alone: cell, table, name and result.
    encounters = models.JSONField(default=list)
    # How many cells of each kind of terrain were entered, and what the system's package
    # wrote about it (travel.py): key, text and whether players read it.
    terrains = models.JSONField(default=dict)
    notes = models.JSONField(default=list)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-created_at", "id"]


class MapBuilderProject(models.Model):
    """Editable cell-based source, kept separate from generated scene resources."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(
        "gravewright_campaigns.Campaign", on_delete=models.CASCADE, related_name="+"
    )
    folder = models.ForeignKey(Folder, null=True, blank=True, on_delete=models.SET_NULL)
    scene = models.ForeignKey(Scene, null=True, blank=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=120)
    document = models.JSONField(default=dict)
    generation = models.JSONField(default=dict)
    # The map that receives the scene, and the region or point that opens it, until the
    # scene exists (gravewright/maps/layers.py).
    layer = models.JSONField(default=dict, blank=True)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-updated_at", "id"]


class BuilderObjectPreset(models.Model):
    """Campaign-owned object bundles with artwork and behavior kept together."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey("gravewright_campaigns.Campaign", on_delete=models.CASCADE, related_name="+")
    name = models.CharField(max_length=120)
    document = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "id"]


class BlueprintTemplate(models.Model):
    """Campaign-owned, parameterized behavior snapshots without instance bindings."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    campaign = models.ForeignKey(
        "gravewright_campaigns.Campaign", on_delete=models.CASCADE, related_name="+"
    )
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    definition = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "id"]
