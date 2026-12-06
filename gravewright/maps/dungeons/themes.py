"""Variants (subpresets) of every map type.

A variant changes a map type's palette, lights, liquids and the knobs of its
algorithm: a volcanic cave has lava pools that glow, an ice cave frozen pools
and larger chambers, a fungal cave luminous mushrooms. The first variant of a
type is its default. Colors are the default appearance; a material slot with an
image replaces them.
"""

BASE = {
    "background": None,          # rock or land around the map; None keeps the project's background
    "floor": None,               # floor paint; None keeps the builder's default floor
    "light": "#ffd8a8", "animation": "torch",
    "liquid": "#36607a", "liquidLabel": "water", "liquidOpacity": .9, "liquidGlow": None,
}

VARIANTS = {
    "dungeon": {
        "classic": {},
        "prison": {"floor": "#77716a", "light": "#ffcf9a", "roomScale": .62, "spread": 1, "turn": 1.4,
                   "clutter": 2, "bones": True},
        "sewer": {"floor": "#5f665a", "background": "#1d2420", "light": "#c6e6a4", "animation": "pulse",
                  "liquid": "#56703d", "liquidLabel": "sewage", "liquidOpacity": .85, "channels": True},
    },
    "cave": {
        "natural": {"floor": "#7d7466", "background": "#1e2326", "crystals": .4, "mushrooms": .5},
        "volcanic": {"floor": "#3f3430", "background": "#130e0d", "light": "#ff8a3d", "animation": "fire",
                     "liquid": "#e2561d", "liquidLabel": "lava", "liquidOpacity": 1, "liquidGlow": "#ff7a2e",
                     "pools": .5, "crystals": .3, "mushrooms": 0},
        "ice": {"floor": "#bcd3dc", "background": "#4f6876", "light": "#cfeaff", "animation": "pulse",
                "liquid": "#8cc4dd", "liquidLabel": "ice", "liquidOpacity": .85, "chamberScale": 1.12,
                "crystals": 2.5, "crystalGlow": "#bfeaff", "mushrooms": 0},
        "fungal": {"floor": "#4c4152", "background": "#18141e", "light": "#9dffb0", "animation": "pulse",
                   "liquid": "#3f6a52", "crystals": .2, "mushrooms": 3, "mushroomGlow": "#8dffb0"},
    },
    "hybrid": {
        "lair": {"floor": "#71685b", "background": "#1f2124"},
        "mine": {"floor": "#6e5b45", "background": "#271f19", "light": "#ffc27a", "brush": (.8, 1.05),
                 "wobble": 1.4, "timbers": True},
        "flooded": {"floor": "#5d6a6e", "background": "#1a2226", "light": "#a8d4ff", "animation": "pulse",
                    "flooded": True},
    },
    "castle": {
        "stone": {"ground": "#4f5d3a", "courtyard": "#5c6541", "approach": "#6b6250", "moat": True},
        "winter": {"ground": "#dfe7ea", "courtyard": "#c8d2d6", "approach": "#9aa3a6", "moat": True,
                   "liquid": "#a9cfe0", "liquidLabel": "ice", "liquidOpacity": .95,
                   "floor": "#9aa1a3", "light": "#ffe2bf"},
        "desert": {"ground": "#cdb07a", "courtyard": "#bd9f68", "approach": "#a98d5e", "moat": False, "floor": "#bfa47a", "light": "#ffd27a"},
    },
    "temple": {
        "cathedral": {"floor": "#8e8c88"},
        "sun": {"floor": "#c8a96a", "background": "#5a4630", "light": "#ffe08a", "animation": "pulse",
                "columns": 2},
        "shadow": {"floor": "#3a3540", "background": "#121016", "light": "#b38bff", "animation": "arcane"},
        "jungle": {"floor": "#6d7458", "background": "#22311d", "light": "#efffc0", "moss": "#4f6a34"},
    },
    "catacombs": {
        "ossuary": {"floor": "#8a7f6b", "background": "#1c1a18", "niches": .5, "bones": 1.0},
        "royal": {"floor": "#a8a39b", "background": "#1d1d20", "light": "#ffe7b8", "animation": "candle",
                  "roomScale": 1.3, "niches": .25, "bones": .3, "candles": 4},
        "flooded": {"floor": "#5b625f", "background": "#161c1e", "light": "#a8d4ff", "animation": "pulse",
                    "niches": .4, "bones": .5, "puddles": True},
    },
    "labyrinth": {
        "stone": {},
        "hedge": {"floor": "#4f6b36", "background": "#2a3a22", "light": "#fff2c4", "animation": "none",
                  "wallThickness": .45, "flowers": .05},
        "ice": {"floor": "#c4dbe4", "background": "#6b8693", "light": "#d7f1ff", "animation": "pulse"},
    },
    "ruins": {
        "overgrown": {"ground": "#56603f", "floor": "#8a8172", "rubble": "#6b6357", "patch": "#5d6d40",
                      "patchLabel": "overgrowth", "trees": 1.0},
        "desert": {"ground": "#cdb07a", "floor": "#b29a70", "rubble": "#9d855c", "patch": "#d8bd85",
                   "patchLabel": "sand", "trees": .15, "light": "#ffd27a"},
        "swamp": {"ground": "#4a5638", "floor": "#6f6c5c", "rubble": "#5a574a", "patch": "#3e5245",
                  "patchLabel": "water", "trees": .6, "light": "#c8e6a0"},
    },
    "forest": {
        "temperate": {"ground": "#3d5230", "path": "#7b6a4c", "clearing": "#6f7f46", "thicket": "#22351c",
                      "high": "#46603a", "trees": 1.0, "thickets": .18},
        "autumn": {"ground": "#5a5232", "path": "#7d6545", "clearing": "#8a8150", "thicket": "#5a3a22",
                   "high": "#655c38", "trees": 1.0, "thickets": .22},
        "winter": {"ground": "#dfe8eb", "path": "#b5bfc3", "clearing": "#eef3f5", "thicket": "#3a4d44",
                   "high": "#eef3f5", "trees": .8, "thickets": .3, "liquid": "#a9d0e2", "liquidLabel": "ice",
                   "light": "#ffe2bf"},
        "jungle": {"ground": "#2f4a22", "path": "#6b5a3a", "clearing": "#4f6b34", "thicket": "#183018",
                   "high": "#37552a", "trees": 1.5, "thickets": .05, "rivers": 2, "liquid": "#3f6f6a"},
    },
    "city": {
        "medieval": {"ground": "#55603f", "street": "#6a665e", "plaza": "#857a68",
                     "roofs": ("#6e5a44", "#7a4b3a", "#5d5f66", "#6b5e4a")},
        "desert": {"ground": "#cdb07a", "street": "#b89c6a", "plaza": "#d9c08a",
                   "roofs": ("#c9a46e", "#b58d5a", "#d6b98a", "#a98256"), "light": "#ffd27a"},
        "port": {"ground": "#55603f", "street": "#6a665e", "plaza": "#857a68",
                 "roofs": ("#6e5a44", "#7a4b3a", "#5d5f66", "#6b5e4a"), "harbor": True,
                 "liquid": "#2f5878", "liquidOpacity": 1},
        "winter": {"ground": "#dfe8eb", "street": "#a9b3b7", "plaza": "#c6cfd3",
                   "roofs": ("#d8e0e4", "#c9d3d8", "#e4eaed", "#bfc9ce"), "light": "#ffe2bf"},
    },
    "world": {
        "continent": {"sea": "#2b4c6f", "seaLevel": .45, "falloff": .75, "dry": 0.0, "cold": 0.0},
        "archipelago": {"sea": "#2a5b7d", "seaLevel": .62, "falloff": .35, "dry": 0.0, "cold": 0.0, "roughness": 1.6},
        "frozen": {"sea": "#3a5970", "seaLevel": .45, "falloff": .7, "dry": 0.0, "cold": .3},
        "arid": {"sea": "#2e5470", "seaLevel": .38, "falloff": .8, "dry": .35, "cold": -.1},
    },
    "puzzle": {
        "vault": {},
        "clockwork": {"floor": "#6b5a45", "light": "#ffc76b", "locks": 4},
        "arcane": {"floor": "#3d3550", "background": "#15121d", "light": "#b38bff", "animation": "arcane",
                   "secrets": 1.0},
        "gauntlet": {"floor": "#5f5a55", "light": "#ffb08a", "trapScale": 2.2},
    },
}


def variants(kind):
    return tuple(VARIANTS[kind])


def theme(recipe):
    """The settings of a recipe's variant over the shared defaults."""
    kind = recipe["type"]
    result = dict(BASE)
    result.update(VARIANTS[kind][recipe.get("variant") or variants(kind)[0]])
    return result
