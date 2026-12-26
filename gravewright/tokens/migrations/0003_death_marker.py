import django.db.models.deletion
from django.db import migrations, models

DEFAULTS = {"icon": None, "scale": 0.6, "grayscale": True, "label": None}


def adopt(apps, schema_editor):
    """Combat's "defeated" flag becomes the token's death marker, its only record."""
    Token = apps.get_model("gravewright_tokens", "Token")
    for encounter in apps.get_model("gravewright_combat", "Encounter").objects.iterator():
        entries = encounter.combatants
        if not isinstance(entries, list) or not any(
                isinstance(row, dict) and row.get("tokenId") and "defeated" in row for row in entries):
            continue
        Token.objects.filter(pk__in=[row["tokenId"] for row in entries if row.get("tokenId") and row.get("defeated")]
                             ).update(death_marker=DEFAULTS)
        encounter.combatants = [
            {key: value for key, value in row.items() if key != "defeated"} if row.get("tokenId") else row
            for row in entries]
        encounter.save(update_fields=["combatants"])


def restore(apps, schema_editor):
    Token = apps.get_model("gravewright_tokens", "Token")
    marked = {str(pk) for pk in Token.objects.filter(death_marker__isnull=False).values_list("pk", flat=True)}
    for encounter in apps.get_model("gravewright_combat", "Encounter").objects.iterator():
        for row in encounter.combatants:
            if row.get("tokenId"):
                row["defeated"] = row["tokenId"] in marked
        encounter.save(update_fields=["combatants"])


class Migration(migrations.Migration):
    dependencies = [
        ("gravewright_campaigns", "0006_onboarding_entry_settings_dismissed"),
        ("gravewright_combat", "0002_initiativebatchreceipt"),
        ("gravewright_tokens", "0002_token_appearance"),
    ]

    operations = [
        migrations.AddField(
            model_name="token", name="death_marker",
            field=models.JSONField(blank=True, default=None, null=True),
        ),
        migrations.CreateModel(
            name="DeathMarkerPreference",
            fields=[
                ("campaign", models.OneToOneField(
                    on_delete=django.db.models.deletion.CASCADE, primary_key=True, related_name="+",
                    serialize=False, to="gravewright_campaigns.campaign")),
                ("icon", models.CharField(max_length=120)),
            ],
        ),
        migrations.RunPython(adopt, restore),
    ]
