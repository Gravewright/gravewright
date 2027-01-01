// Generated from contracts/frontend.json; run scripts/generate_frontend_api.py.
export const FRONTEND_CONTRACT = {
  "version": "1.0.1",
  "replaces": "1.4.0",
  "presentations": {
    "kinds": [
      "actor",
      "item",
      "clock",
      "clue",
      "mindmap"
    ],
    "requiresExistingAccess": [
      "clock",
      "clue",
      "mindmap"
    ]
  },
  "domains": {
    "levels": {
      "list": "list",
      "create": "create",
      "update": "update",
      "remove": "remove",
      "select": "select",
      "assign": "assign"
    },
    "mindmaps": {
      "create": "create",
      "update": "update",
      "node": "node",
      "delete": "delete",
      "read": "read",
      "resources": "resources",
      "resolve": "resolve"
    },
    "clues": {
      "create": "create",
      "update": "update",
      "advance": "advance",
      "reset": "reset",
      "reveal": "reveal",
      "hide": "hide",
      "delete": "delete"
    },
    "clocks": {
      "create": "create",
      "update": "update",
      "advance": "advance",
      "reset": "reset",
      "delete": "delete"
    },
    "trade": {
      "create": "create",
      "update": "update",
      "delete": "delete",
      "addEntries": "entry-add",
      "updateEntry": "entry-update",
      "removeEntry": "entry-remove",
      "buy": "buy",
      "sell": "sell",
      "take": "take",
      "takeMoney": "take-money",
      "split": "split"
    },
    "actors": {
      "create": "actor.create",
      "update": "actor.update",
      "delete": "actor.delete",
      "setPermissions": "actor.permissions",
      "saveSheet": "sheet.save",
      "createFolder": "folder.create",
      "updateFolder": "folder.update",
      "deleteFolder": "folder.delete",
      "deleteAsset": "asset.delete"
    },
    "tokens": {
      "place": "place",
      "move": "move",
      "remove": "remove",
      "duplicate": "duplicate",
      "setHidden": "hidden",
      "setVision": "vision",
      "configure": "configure",
      "addCondition": "condition-add",
      "removeCondition": "condition-remove",
      "setDeathMarker": "death-marker-set",
      "clearDeathMarker": "death-marker-clear",
      "transfer": "transfer"
    },
    "maps": {
      "update": "update",
      "setFloor": "floor",
      "convertLevels": "convert-levels",
      "createStairs": "stairs-create",
      "move": "move",
      "delete": "delete",
      "activate": "activate",
      "updateObjects": "objects",
      "createFolder": "folder-create",
      "updateFolder": "folder-update",
      "deleteFolder": "folder-delete",
      "navigate": "navigate",
      "updateTravel": "travel",
      "exportUniversalVtt": "export-universal-vtt"
    },
    "journals": {
      "resources": "resources",
      "resolve": "resolve",
      "create": "create",
      "update": "update",
      "delete": "delete",
      "move": "move",
      "setAccess": "access",
      "present": "present",
      "createFolder": "folder-create",
      "updateFolder": "folder-update",
      "moveFolder": "folder-move",
      "deleteFolder": "folder-delete",
      "setStatus": "status",
      "setObjective": "objective",
      "assignCharacters": "assign",
      "createBoardQuest": "board-create",
      "addQuest": "board-add",
      "removeQuest": "board-remove",
      "pinQuest": "board-pin",
      "reorderQuests": "board-reorder",
      "roll": "roll",
      "reset": "reset",
      "setPrerequisites": "prerequisites",
      "restoreRevision": "restore-revision",
      "restoreDeleted": "restore-deleted",
      "purgeDeleted": "trash-purge"
    },
    "items": {
      "create": "create",
      "update": "update",
      "delete": "delete",
      "duplicate": "duplicate",
      "setPermissions": "permissions",
      "createFolder": "folder-create",
      "updateFolder": "folder-update",
      "deleteFolder": "folder-delete"
    },
    "combat": {
      "add": "add",
      "remove": "remove",
      "configure": "configure",
      "setInitiative": "initiative",
      "rollInitiative": "roll",
      "rollInitiativeBatch": "roll-initiative-batch",
      "toggle": "toggle",
      "moveUp": "order-up",
      "moveDown": "order-down",
      "setTurn": "set-turn",
      "nextRound": "next-round",
      "previousRound": "previous-round",
      "start": "start",
      "stop": "stop",
      "nextTurn": "next",
      "previousTurn": "previous"
    },
    "cards": {
      "define": "define",
      "instantiate": "instantiate",
      "create": "create",
      "draw": "draw",
      "shuffle": "shuffle",
      "reset": "reset",
      "deleteDeck": "delete-deck",
      "discard": "discard",
      "return": "return",
      "give": "give",
      "place": "place",
      "take": "take",
      "flip": "flip",
      "move": "move"
    },
    "audio": {
      "updateTrack": "track-update",
      "deleteTrack": "track-delete",
      "createPlaylist": "playlist-create",
      "updatePlaylist": "playlist-update",
      "deletePlaylist": "playlist-delete",
      "createSpatialSound": "spatial-create",
      "updateSpatialSound": "spatial-update",
      "deleteSpatialSound": "spatial-delete",
      "play": "play",
      "pause": "pause",
      "stop": "stop",
      "seek": "seek",
      "setVolume": "volume",
      "startScore": "score-start",
      "pauseScore": "score-pause",
      "resumeScore": "score-resume",
      "stopScore": "score-stop",
      "nextScore": "score-next",
      "previousScore": "score-previous"
    },
    "compendiums": {
      "create": "create",
      "configure": "configure",
      "read": "read",
      "delete": "delete",
      "add": "add",
      "remove": "remove",
      "import": "import",
      "setPermissions": "permissions"
    },
    "mapBuilder": {
      "read": "read",
      "save": "save",
      "generate": "generate",
      "update": "update",
      "sync": "sync",
      "adopt": "adopt",
      "assetPacks": "asset-packs",
      "importAssetPack": "import-asset-pack"
    },
    "blueprints": {
      "save": "save",
      "templates": "templates",
      "readTemplate": "readTemplate",
      "saveTemplate": "saveTemplate",
      "deleteTemplate": "deleteTemplate",
      "test": "test",
      "testDraft": "testDraft",
      "control": "control",
      "capabilities": "capabilities"
    },
    "library": {
      "createFolder": "folder-create",
      "updateFolder": "folder-rename",
      "deleteFolder": "folder-delete",
      "move": "move",
      "delete": "delete"
    },
    "system": {
      "call": "call"
    },
    "ownership": {
      "read": "read",
      "update": "update"
    },
    "visibility": {
      "query": "query"
    }
  },
  "reads": {
    "levels": [
      "list"
    ],
    "mindmaps": [
      "read",
      "resources",
      "resolve"
    ],
    "journals": [
      "resources",
      "resolve"
    ],
    "actors": [
      "sheet"
    ],
    "maps": [
      "layers",
      "travel"
    ],
    "tokens": [
      "deathMarkers"
    ],
    "trade": [
      "goods"
    ],
    "ownership": [
      "read"
    ],
    "visibility": [
      "query"
    ]
  },
  "services": {
    "chat": [
      "history",
      "send",
      "remove",
      "clear"
    ],
    "dice": [
      "roll"
    ],
    "table": [
      "search",
      "lobby",
      "updateLobby",
      "present",
      "presentation"
    ]
  },
  "binary": {
    "maps": {
      "upload": "upload",
      "importUniversalVtt": "upload"
    },
    "library": {
      "upload": "upload",
      "download": "download"
    },
    "actors": {
      "uploadAsset": "upload",
      "uploadImage": "upload",
      "downloadAsset": "download"
    },
    "audio": {
      "upload": "upload"
    },
    "cards": {
      "uploadAsset": "upload"
    },
    "journals": {
      "uploadAsset": "upload",
      "downloadAsset": "download"
    }
  },
  "longRunning": {
    "mapBuilder": [
      "generate",
      "update"
    ],
    "maps": [
      "exportUniversalVtt"
    ],
    "blueprints": [
      "test",
      "testDraft"
    ]
  },
  "global": {
    "accounts": [
      "status",
      "session",
      "login",
      "register",
      "setup",
      "logout",
      "update",
      "home",
      "privacy"
    ],
    "campaigns": [
      "list",
      "create",
      "update",
      "join",
      "remove",
      "invite",
      "removalCode",
      "invitationStatus",
      "revokeInvitation",
      "banMember",
      "onboarding",
      "configureOnboarding",
      "claimCharacter",
      "streamerLink",
      "revokeStreamer",
      "rulesets",
      "management",
      "preparation",
      "prepare",
      "references",
      "viewAs",
      "journalHistory",
      "journalRevision",
      "journalTrash"
    ],
    "administration": [
      "status",
      "diagnostics",
      "settings",
      "updateSettings",
      "snapshots",
      "createSnapshot",
      "snapshotAction",
      "previewSnapshot",
      "restoreSnapshot",
      "deleteSnapshot",
      "clonePreview",
      "clone",
      "exportCampaign",
      "importCampaign",
      "updates"
    ],
    "administration.updates": [
      "check",
      "notification",
      "channel",
      "apply"
    ],
    "modules": [
      "list",
      "catalog",
      "catalogLatest",
      "status",
      "install",
      "state",
      "configure",
      "update",
      "removalPreview",
      "remove",
      "defaultMarketplace",
      "configureDefaultMarketplace",
      "localInstallationInfo",
      "installLocal"
    ]
  },
  "local": {
    "ui": [
      "openModal"
    ],
    "i18n": [
      "locale",
      "t",
      "has",
      "number",
      "register",
      "onChange"
    ]
  },
  "modules": {
    "areas": {
      "toolbar": [
        "onChange",
        "addButton",
        "root",
        "tool",
        "select"
      ],
      "sheet": [
        "onOpen",
        "onClose",
        "onChange",
        "open",
        "addButton",
        "addSection",
        "replace",
        "root"
      ],
      "chat": [
        "onOpen",
        "onClose",
        "onChange",
        "open",
        "addButton",
        "addMenu",
        "addSection",
        "replace",
        "root",
        "onMessage",
        "command",
        "addCard",
        "action"
      ],
      "dice": [
        "addButton",
        "addMenu",
        "addSection",
        "replace",
        "root",
        "onRoll"
      ],
      "combat": [
        "onOpen",
        "onClose",
        "onChange",
        "open",
        "addButton",
        "addSection",
        "replace",
        "root"
      ],
      "map": [
        "onOpen",
        "onClose",
        "onChange",
        "open",
        "addButton",
        "addMenu",
        "addSection",
        "root",
        "pick",
        "attach",
        "focus",
        "scene",
        "toScreen",
        "toMap",
        "level",
        "setLevel"
      ],
      "tokens": [
        "onChange",
        "addButton",
        "addMenu",
        "addSection",
        "attach",
        "selected",
        "onSelect",
        "onMove"
      ],
      "scenes": [
        "onOpen",
        "onClose",
        "onChange",
        "open",
        "addButton",
        "addSection",
        "replace",
        "root",
        "levels"
      ],
      "travel": [
        "onOpen",
        "onClose",
        "onChange",
        "addButton",
        "addSection",
        "root",
        "read",
        "update"
      ],
      "objects": [
        "onChange",
        "list",
        "update"
      ],
      "actors": [
        "onOpen",
        "onClose",
        "onChange",
        "open",
        "addButton",
        "addSection",
        "replace",
        "root"
      ],
      "items": [
        "onOpen",
        "onClose",
        "onChange",
        "open",
        "addButton",
        "addSection",
        "replace",
        "root"
      ],
      "journals": [
        "onOpen",
        "onClose",
        "onChange",
        "open",
        "addButton",
        "addSection",
        "replace",
        "root"
      ],
      "settings": [
        "onOpen",
        "onClose",
        "open",
        "addSection",
        "root"
      ],
      "cards": [
        "onChange"
      ],
      "audio": [
        "onChange"
      ],
      "compendiums": [
        "onOpen",
        "onClose",
        "onChange",
        "open",
        "addButton",
        "addSection",
        "root"
      ],
      "trade": [
        "onChange"
      ],
      "clocks": [
        "onChange"
      ],
      "clues": [
        "onChange"
      ],
      "mindmaps": [
        "onChange"
      ],
      "mapBuilder": [],
      "blueprints": [],
      "library": [],
      "system": [],
      "ownership": []
    },
    "instances": {
      "sheet": [
        "kind",
        "actor",
        "token",
        "item",
        "data",
        "canEdit",
        "save",
        "size",
        "addTab",
        "beforeClose"
      ],
      "chat": [
        "text",
        "author",
        "roll"
      ]
    },
    "domains": {
      "scenes": "maps"
    },
    "moved": {
      "maps.travel": "travel.read",
      "maps.updateTravel": "travel.update",
      "maps.layers": "objects.list",
      "maps.updateObjects": "objects.update"
    },
    "limits": {
      "liveValueBytes": 16384,
      "liveItems": 200,
      "liveTotalBytes": 1048576,
      "liveWritesPerSecond": 10,
      "commands": 40,
      "tools": 12,
      "renderLayers": 8,
      "renderObjects": 500,
      "renderSprites": 256,
      "renderVertices": 256,
      "renderAnimations": 64,
      "renderTotalLayers": 32,
      "renderTotalObjects": 2000,
      "renderTotalAnimations": 256,
      "renderTimelines": 8,
      "renderTotalTimelines": 32,
      "renderTimelineTracks": 32,
      "renderTimelineKeyframes": 128,
      "renderTimelineMarkers": 128,
      "renderMedia": 16,
      "renderTotalMedia": 64,
      "renderMediaBytes": 33554432,
      "renderMediaPixels": 16777216,
      "renderMediaTotalPixels": 67108864,
      "renderVideos": 4,
      "renderTotalVideos": 8,
      "renderAtlasFrames": 512,
      "databaseCollections": 16,
      "databaseRecordBytes": 32768,
      "databaseTotalBytes": 16777216,
      "databaseRecords": 10000,
      "databaseIndexes": 4,
      "databasePage": 50,
      "databasePageMax": 100,
      "databaseWritesPerSecond": 10,
      "pdfDocuments": 8,
      "operationCommands": 32,
      "operationBytes": 1048576,
      "workflowSteps": 64,
      "workflowTypes": 32,
      "workflowRecords": 10000,
      "eventRetentionSeconds": 604800,
      "eventRecords": 10000,
      "eventPage": 100,
      "operationRecords": 10000,
      "operationStoredBytes": 67108864,
      "workflowStoredBytes": 1048576,
      "workflowTotalBytes": 67108864,
      "eventCursors": 128,
      "workflowControls": 256,
      "renderFiltersPerObject": 4,
      "renderFilters": 32,
      "renderTotalFilters": 128,
      "presentationObjects": 64,
      "presentationSounds": 8,
      "presentationBytes": 65536,
      "presentationDurationMs": 600000,
      "presentationPreparationMs": 10000,
      "operationsPreconditions": 64,
      "workflowPublicationRecipients": 32,
      "workflowPublicationReferences": 32,
      "eventsBaselineDocuments": 100,
      "eventsBaselineScan": 256,
      "eventsDocumentProjections": 2048,
      "blueprintSubgraphCalls": 32,
      "blueprintSubgraphDepth": 8,
      "blueprintSubgraphPorts": 16,
      "blueprintSubgraphBytes": 262144,
      "presentationPlanes": 4,
      "presentationObservers": 4,
      "presentationMaskSide": 32,
      "presentationGeometryChecks": 500000
    },
    "screen": [
      "window",
      "modal",
      "stage",
      "form",
      "confirm",
      "aside"
    ],
    "live": [
      "value",
      "list",
      "image",
      "play",
      "presentations",
      "clock"
    ],
    "renderer": [
      "addLayer",
      "getLayer",
      "timeline",
      "load"
    ],
    "database": [
      "insert",
      "get",
      "find",
      "count",
      "update",
      "remove"
    ],
    "support": {
      "i18n": [
        "locale",
        "t",
        "has",
        "number",
        "register",
        "onChange"
      ],
      "storage": [
        "user",
        "table",
        "local"
      ],
      "assets": [
        "url",
        "text",
        "json",
        "bytes",
        "private"
      ],
      "styles": [
        "load"
      ]
    },
    "pdf": [
      "open",
      "show",
      "read"
    ],
    "events": [
      "read",
      "subscribe"
    ],
    "operations": [
      "commit",
      "get",
      "revert"
    ],
    "workflows": [
      "register",
      "start",
      "get",
      "list",
      "subscribe",
      "accept",
      "respond",
      "cancel"
    ],
    "features": {
      "events.committed.v1": true,
      "workflows.v1": true,
      "operations.atomic.v1": true,
      "blueprints.movementGate.v1": true,
      "tokens.transfer.v1": true,
      "renderer.timelines.v1": true,
      "renderer.media.v1": true,
      "scenes.levels.v1": true,
      "renderer.masks.v1": true,
      "renderer.filters.v1": true,
      "visibility.volumes.v1": true,
      "scenes.surfaces.v1": true,
      "operations.preconditions.v1": true,
      "workflows.publications.v1": true,
      "live.presentations.v1": true,
      "notifications.durable.v1": true,
      "events.documents.v1": true,
      "blueprints.subgraphs.v1": true,
      "blueprints.nativeEvents.v1": true,
      "live.spatialPresentations.v1": true
    },
    "visibility": [
      "query"
    ],
    "eventTypes": [
      "combat.changed",
      "doors.changed",
      "items.changed",
      "journals.changed",
      "scenes.changed",
      "sheets.changed",
      "tokens.changed",
      "tokens.created",
      "tokens.moved",
      "tokens.removed",
      "workflows.published"
    ]
  }
};
