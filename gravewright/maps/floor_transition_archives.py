"""Validate stored stair metadata without requiring live destination references."""

from uuid import UUID

from .services import MapError


def validate_archive(records):
    def identifier(value):
        if not isinstance(value, str):
            raise ValueError()
        UUID(value)

    try:
        for record in records:
            if record.get("model") != "gravewright_maps.sceneobject":
                continue
            fields = record["fields"]
            data = fields.get("data", {})
            region = data.get("region") if isinstance(data, dict) else None
            if not isinstance(region, dict):
                continue
            if "transition" in region:
                value = region["transition"]
                if (fields.get("kind") != "zones" or fields.get("level") is not None
                        or data.get("geometry", {}).get("shape") != "rect"
                        or not isinstance(value, dict)
                        or set(value) - {"destinationSceneId", "destinationRegionId", "followController"}
                        or type(value.get("followController", True)) is not bool):
                    raise ValueError()
                identifier(value["destinationSceneId"])
                identifier(value["destinationRegionId"])
            if "arrivalGates" in region:
                gates = region["arrivalGates"]
                if not isinstance(gates, list) or len(gates) > 5000:
                    raise ValueError()
                for value in gates:
                    identifier(value)
    except (ValueError, TypeError, KeyError, AttributeError):
        raise MapError("Invalid floor transition.") from None
