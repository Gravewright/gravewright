# GM MCP endpoint

[Documentation](../README.md) · [Português](../pt-BR/mcp.md) · [Configuration](configuration.md)

Gravewright can expose campaign tools to AI applications through the
[Model Context Protocol](https://modelcontextprotocol.io/) (MCP). A campaign GM
connects an application such as Claude Code or Codex with a personal token and
asks it, in plain language, to prepare content: for example, "create a quest
called The Drowned Bell, given by the mayor, with 300 gold as a reward". The
application calls Gravewright's tools, and the result appears on the table for
everyone connected, as if the GM had made the change.

Gravewright does not include or call an AI model. The application you connect
brings the model and its billing, whether through a subscription to that
application or an API key configured in it. The endpoint is off by default.

## Assistant in the table

The simplest way to use these tools needs no terminal and no token. On the computer
that runs Gravewright, install the [Claude Code](https://code.claude.com/docs) or
[Codex](https://developers.openai.com/codex) command-line tool and sign in to it
once with your own subscription or API key. Then set in `.env` and restart:

```ini
GRAVEWRIGHT_ASSISTANT_CLI=claude,codex   # or only one of them
```

The campaign GM gets a **GM assistant** button in the dock (shortcut `Ctrl+I`,
which can be changed in the shortcut settings). It opens a chat where the GM types
a request. Gravewright runs the CLI on the server computer with a temporary token
for that campaign, passed in an environment variable, and the CLI changes the
campaign only through the tools below. The token is revoked as soon as the request
ends. The conversation continues across requests until the GM chooses **New
conversation**. Players never see the button, and the route refuses anyone who is
not the campaign's GM.

A list under the composer picks the CLI and model: each CLI's own default, Claude's
`opus`, `sonnet`, `haiku` and `fable` aliases, and the models Codex lists for your
login (read from `codex debug models` and refreshed every ten minutes). Changing
the model keeps the conversation; changing the CLI starts a new one, because one
CLI cannot resume the other's session. The choice is remembered per GM and
campaign.

Each reply lists what that request created or changed, with **Open** for journals,
quests and NPCs. **Undo this request** (click twice to confirm) reverses them,
newest first: created journals and quests go to the journal trash, where they can
be restored; created folders, clocks, clues and NPCs are deleted; quests added to a
board are removed from it; edited journals and quests return to the version saved
before the edit, unless someone changed them afterwards, in which case that item
is skipped and named in the result.

- The CLI uses its own login and settings from your user account, as it does in a
  terminal. Install it on the server's PATH or in `~/.local/bin`, where the
  server looks for it.
- Claude Code runs with its built-in tools turned off and only this server's MCP
  tools loaded. Codex runs with a read-only sandbox and no approval prompts; it is
  told to use only these tools. Each run, including resumed conversations, sets
  `mcp_servers.gravewright.default_tools_approval_mode="approve"` for the
  campaign-scoped connection. This authorizes requested edits without granting
  shell write access or changing the user's global Codex configuration. Without
  this separate MCP policy, write tools require a prompt that non-interactive
  runs cannot display. See the [Codex MCP configuration](https://learn.chatgpt.com/docs/extend/mcp).
- The CLI's working folder is `data/runner/assistant/` inside the installation.
- One request runs at a time per GM and campaign. The owner sets **Time per
  assistant request** in **Settings → Assistant** (600 seconds by default,
  10–3600 allowed). Reaching that limit stops the request and keeps completed
  changes. The former `.env` setting `GRAVEWRIGHT_ASSISTANT_TIMEOUT_SECONDS`
  migrates to the saved settings; use the interface for later adjustments.
- The GM must run Gravewright on a computer where the CLI is installed, normally
  the native application on their own machine.

Configuring the assistant also turns on the endpoint below for clients on the same
computer; `GRAVEWRIGHT_MCP_ENABLED` is only needed to connect other applications.

## Enable the endpoint

Set these values in the installation's `.env` and restart Gravewright:

```ini
GRAVEWRIGHT_MCP_ENABLED=true
GRAVEWRIGHT_MCP_ALLOW_REMOTE=false
```

The endpoint is `http://127.0.0.1:<GRAVEWRIGHT_PORT>/mcp` (port 3000 unless you
changed it); `localhost` works too. With `GRAVEWRIGHT_MCP_ALLOW_REMOTE=false`,
only applications on the same computer can connect, which is the normal setup
when the GM runs the native application.

## Create a token

This is an optional technical integration for external MCP clients, separate
from graphical installation and normal VTT operation.

Tokens are created from a terminal in the installation folder. Configure
[local tool storage](upgrading.md#local-tool-storage) in that terminal first. If
`uv` is not on your PATH, use the copy the installer placed under `data/runner/uv/`.

```bash
uv run --locked --no-dev python manage.py mcp_token create --campaign "Campaign name" --name "Claude Code"
```

`--campaign` accepts the campaign's exact name or its ID, the UUID in the game
address `/game/<id>`. The command prints the token once; copy it immediately.
Other options:

| Command | Effect |
| --- | --- |
| `mcp_token create ... --days 30` | Expiry from 1 to 365 days (default 90) |
| `mcp_token create ... --user gm@example.com` | Chooses the GM when the campaign has several |
| `mcp_token list [--campaign ...]` | Shows prefix, state, campaign, GM, expiry and last use, never the token |
| `mcp_token revoke <prefix or id>` | Stops a token immediately |

A token is bound to one GM and one campaign. Every request checks that the user
is still an active GM of that campaign, so removing or demoting the GM disables
the token at once. Treat it like a password: anyone holding it can change that
campaign as its GM. Only a keyed digest is stored, so changing
`DJANGO_SECRET_KEY` invalidates every token, as it does streamer links. Tokens are
not included in campaign exports, snapshots or clones.

## Connect an application

Claude Code:

```bash
claude mcp add --transport http gravewright http://127.0.0.1:3000/mcp \
  --header "Authorization: Bearer <token>"
```

Codex (`~/.codex/config.toml`), with the token in the `GRAVEWRIGHT_MCP_TOKEN`
environment variable of the terminal or application that starts Codex:

```toml
[mcp_servers.gravewright]
url = "http://127.0.0.1:3000/mcp"
bearer_token_env_var = "GRAVEWRIGHT_MCP_TOKEN"
```

Check your client's MCP documentation if these keys differ in your version.

Clients that only start local programs (stdio servers) can use the bridge in
[`scripts/mcp_stdio.py`](../../scripts/mcp_stdio.py). It needs any Python 3.10 or
newer and no extra packages, forwards each message to the running server and
writes no files:

```json
{
  "mcpServers": {
    "gravewright": {
      "command": "python3",
      "args": ["/path/to/gravewright/scripts/mcp_stdio.py", "--url", "http://127.0.0.1:3000/mcp"],
      "env": {"GRAVEWRIGHT_MCP_TOKEN": "<token>"}
    }
  }
}
```

On Windows, use `py` as the command and a Windows path to the script. Gravewright
must be running: the bridge never runs tools itself, which is what lets connected
players see the changes immediately.

## Tools

| Tool | What it does |
| --- | --- |
| `campaign_overview` | Campaign name, description and system, the GM's interface language, journal folders and up to 100 quests |
| `search_documents` | Searches actors, items, journals, quests, boards, scenes and compendiums the GM can see |
| `read_quest` | One quest with its GM notes and secrets, objectives, rewards and version |
| `create_quest` | Creates a complete quest in one step: summary, description, location, quest giver, status, tags, objectives, rewards, GM notes and secrets |
| `update_quest` | Changes only the given fields of a quest, after checking the version the application read |
| `read_journal` | One journal (diary): cover text, text pages with their IDs, GM notes, secrets and version |
| `create_journal` | Creates a journal with cover text, text pages (each public or GM-only), GM notes and secrets |
| `update_journal` | Changes a journal's title, cover text, notes or secrets, edits text pages by ID and appends pages; it never deletes pages |
| `create_folder` | Creates a journal folder, optionally inside another |
| `create_clock` | Creates a progress clock visible only to the GM |
| `create_clue` | Creates an undiscovered clue; players see it only after the GM advances or reveals it |
| `create_npc` | Creates an actor with the campaign system's default sheet and no player access; `campaign_overview` lists the actor types |
| `add_quest_to_board` | Adds a quest to a quest board; if players can see the board it refuses until the GM confirms in the conversation |

Everything these tools create starts private to the GM. New quests and journals
stay private until the GM shares them in Gravewright.
Objectives and rewards default to visible for players once the quest is shared;
the application can mark any of them as GM-only. The server asks applications to
write content in the GM's interface language unless told otherwise.

Descriptions, GM notes and secrets are written as plain text. A blank line starts a
paragraph; `#`, `##` and `###` start headings; `- ` and `1. ` start list items;
`**bold**` and `*italic*` are kept. Replacing one of these fields from text drops
images and document links in that field; `read_quest` lists the fields that
contain them.

Journal writes go through the same journal commands as the browser. Before
`update_quest` changes a quest, the version it replaces is saved in the journal
history, where the GM can restore it from campaign management. A change based on
an outdated version is refused with a conflict; the application must read the
quest again. Each write accepts an optional `requestId`: repeating a write with the
same ID after a lost response returns the original result instead of applying it
twice. A quest is created and filled in one transaction, so a rejected request
does not leave an empty quest behind.

## Map authoring and Smart Objects

The same MCP connection can edit saved Map Builder projects. In the Builder,
open **Builder menu → GM assistant** when the assistant CLI is configured. Each
request first saves the current draft and attaches the project revision and
selected element IDs. The server resolves those IDs; an old selection from a
previous conversation is not treated as the current selection. Editing is paused
in that tab during the request, then the project refreshes using the normal
conflict-aware synchronization. **Open** in a map change selects its affected
elements. **Undo this request** reverses its map edits newest first.

External MCP clients can discover projects with `list_map_resources` and supply
the project ID explicitly. They do not automatically know a browser's selection.
An open Builder refreshes external edits on return/focus; a conflicting draft is
preserved and must be reconciled before saving.

| Tool | Purpose |
| --- | --- |
| `import_map_image` | Receive real image bytes from a capable client in bounded, retryable chunks and create a library asset |
| `cancel_map_image_import` | Discard an unfinished image transfer owned by this GM |
| `list_map_resources` | Paginated projects, images, templates, saved object bundles, actors, sounds, handouts, users, clocks, clues and mindmaps |
| `read_map_context` | Project revision, dimensions, layers, procedural rooms and element summaries; `elementId` reads one full element |
| `map_behavior_capabilities` | Native events, states, node fields, typed ports, limits, editable properties and a valid graph example |
| `read_map_catalog` | Native light, particle and shader presets; GLSL contract; built-in Smart Objects with bindings and parameters; saved object bundles |
| `read_behavior_template` | A campaign template with its bindings and parameters |
| `preview_map_asset` | A thumbnail up to 384 × 384 pixels as MCP image content; vision requires support in the connected client |
| `preview_map_changes` | Validate a proposed batch and return affected elements and a `previewHash`, without saving |
| `test_map_behavior` | Rehearse saved or proposed behavior using the real engine in a temporary scene that is rolled back |
| `apply_map_changes` | Save the exact preview using its version, hash and unique request ID |
| `update_map_scene` | Explicitly update the project's linked scene using both project and scene revisions; preserve manual content and reject conflicts |
| `undo_map_change` | Undo one edit by its `editId`; later manual changes are preserved by refusing a conflicting undo |

A batch contains up to 100 `properties`, `template`, `preset`, `asset`, `createElement` or `createDecoration` operations.
Properties merge into the selected element; a supplied blueprint replaces that
element's definition, so the assistant must read and retain unrelated events.
Ordinary decorations can receive a lever configuration before their behavior.
Templates resolve native typed bindings. Assets can be replaced by exact ID or
by a project family, retaining geometry, element IDs and behavior references.
Choosing an image clears a floor's solid color while retaining opacity, and turns
on artwork for a collision-only wall or door. Context summaries include solid
paint and artwork visibility so clients can distinguish terrain from invisible
boundaries. A no-op application is rejected instead of recorded as an edit.

`createDecoration` places an existing campaign image on a visible, unlocked
layer, including in projects with no objects yet. Supply a new `id`, `assetId`,
`layerId`, `x`, `y`, `width` and `height` in grid cells; `name` and `rotation` are
optional. The native validator checks image roles, ownership, geometry and limits.
Preview, retry and undo cover new objects together with other edits in the batch.
These tools accept library images and images imported from capable clients.
State-specific images are configured in the blueprint. An image already assigned
another role in that project is rejected. Locked layers must be unlocked in the
Builder first. Moving an element out of a locked layer is also refused.

`createElement` takes `kind` (floors, walls, doors, decorations, lights, particles,
shaders or regions) and an `element` payload. Read `map_behavior_capabilities`
for editable fields and minimal examples; add a new UUID `id` and an existing
visible, unlocked `layerId`. Coordinates use grid cells. Properties also support
native geometry, materials, lighting, effect settings and shader source.

For a catalog Smart Object, create a decoration then apply `preset` with its
`elementId`, `presetId`, `bindings` and optional `parameters` in the same batch.
`read_map_catalog` with `kind: smartObjects` lists the 14 built-in models;
`catalogId` returns their definitions. Read required bindings before applying.
Switches with an optional door expose `withoutDoor`; omit the door binding to use
that definition and its parameters.
For custom nodes, provide `lever: {state: "off"}` and a connected `blueprint`;
an invisible controller uses `empty: true` and no image. Native torch components
and region behaviors are also supported. Newly created nodes can reference other
elements in the same batch, including lights and shaders. Rehearse before saving;
reports include changes to effect parameters. Saved object bundles are read with
`kind: objectPresets`; copies need new element IDs and remapped internal references.

Shaders accept native preset URIs or new raw GLSL following the returned contract.
Shader source authoring does not require image generation. The browser performs
GPU compilation; server preview validates native payloads, not shader compilation.
The catalog is generated from the existing browser implementations with
`node scripts/generate_assistant_catalog.mjs`; use `--check` to verify parity.

### Images produced by the connected client

When the client has an image-generation tool and the GM asks for new artwork,
it may generate that image and import the actual output through `import_map_image`.
The MCP server can also delegate to configured ComfyUI (below), but does not bundle models or configure a paid provider. The
CLI adapters do not add image-generation tools to clients that lack them.
If generation or file transfer is unavailable, the assistant must say so.

`map_behavior_capabilities.mapAuthoring.imageGuidelines` describes artwork for
each surface. Native doors fit the entire image to opening length × thickness,
then rotate it along the door segment. Generate an orthographic overhead strip,
horizontal from hinge to latch, with a matching width/height ratio (a 1-cell
opening and 0.2-cell thickness need 5:1 artwork). A frontal door illustration
will be flattened; resizing or rotating it cannot fix its perspective. Preview
the actual asset before applying it and replace unsuitable art without changing
the opening, collision geometry or behavior. These are assistant instructions,
not automatic visual validation or conversion of existing images.

Uploads accept PNG, JPEG, WebP and TIFF up to 25 MiB and 40 million pixels. The
shared native decoder normalizes them to PNG, preserving transparency. Each
transfer uses a new `uploadId`, image `name`, `totalBytes` and lowercase `sha256`
of the entire original file. Send base64 in exactly 147456-byte decoded chunks,
except the shorter final chunk, using byte `offset` zero and then `nextOffset`.
Metadata is unchanged throughout; retrying identical chunks never duplicates an
asset. Only `complete: true` returns a usable `assetId`. Apply that ID through
the usual material or object preview/apply operations. The 256 KiB MCP message
limit is unchanged. No server file path or remote image URL is accepted.

For clients with local execution, `scripts/mcp_import_image.py` streams the file
without putting its base64 into the model conversation. It reads only the named
output file and uses `GRAVEWRIGHT_MCP_TOKEN`; `GRAVEWRIGHT_MCP_URL` or `--url`
selects the endpoint. Example, with credentials already in the environment:

```sh
python scripts/mcp_import_image.py --upload-id <new-UUID> /path/to/generated-tree.png
```

Reuse the UUID only to retry the same transfer. The CLI adapter supplies this
helper's absolute command to Codex and Claude; execution still depends on the
client's available tools. Do not expose credentials or read unrelated files.

Staged chunks are private database rows scoped to the campaign and GM. At most
four unfinished transfers may exist per campaign; the next transfer removes
unfinished rows older than 24 hours. `cancel_map_image_import` discards an
unfinished transfer immediately. Successful imports remove the staged binary
chunks and retain a retry receipt. Imported images remain in the library when
map placements are undone; remove unused images through the library controls.
Migration `0004_image_uploads` creates these private staging tables.

### Generate through ComfyUI

The existing Gravewright MCP connection exposes ComfyUI to both CLI adapters and
external clients; no second connector is required. ComfyUI must be running with
the models and nodes required by an operator-approved workflow. Gravewright uses
its [HTTP API](https://docs.comfy.org/development/comfyui-server/comms_routes).

1. Set `GRAVEWRIGHT_COMFYUI_URL=http://127.0.0.1:8188` in `.env`, using the address
   reachable **from the VTT server**. Empty disables generation. This adapter
   uses the ComfyUI server API without authentication, redirects or inherited
   HTTP proxies; it is not a Comfy Cloud API adapter.
2. Create `data/comfyui/workflows/` inside the installation. Copy
   [`comfyui-basic.json.example`](../examples/comfyui-basic.json.example) there as
   `basic.json`, replacing the checkpoint filename with a model compatible with
   the example's native nodes. It does not install models, remove backgrounds
   or guarantee seamless textures.
3. For a custom workflow, use ComfyUI's **Export (API)**. Put that graph in the
   profile's `workflow` field. Map `inputs` as `["node ID", "input name"]`:
   `prompt` is required; `negativePrompt`, `width`, `height` and `seed` are optional.
   List nodes whose image outputs can be imported in `outputNodes`. Profile
   filenames allow letters, digits, underscores and hyphens. The assistant can
   only use these operator-managed profiles, not arbitrary graphs, paths or URLs.
4. Use Verify installation and restart the VTT through the native launcher to load the URL and apply migration `0005_comfy_image_jobs`.
   Profiles are reread per submission. `GRAVEWRIGHT_COMFYUI_WORKFLOWS` overrides
   their directory; relative paths resolve against the installation root.
5. Ask the assistant to check workflows, generate one suitable image, inspect
   and apply it. For doors, use the overhead artwork contract above. Transparent
   objects need a workflow producing real alpha; seamless surfaces need a
   workflow designed for tiling.

| Tool | Result |
| --- | --- |
| `list_comfyui_workflows` | Connection readiness, approved profiles, parameters and configuration issues |
| `start_comfyui_image` | Submit once with a new `requestId`; return a durable `jobId` immediately |
| `get_comfyui_job` | Refresh queue/history status; completed jobs report `imageCount` |
| `list_comfyui_jobs` | Recover this GM's campaign jobs after a timeout or new conversation |
| `import_comfyui_image` | Download one output into the native library and return `assetId`; retries reuse the asset |

Jobs belong to one campaign and GM. Only mapped parameters are exposed. Dimensions
are 64–2048 pixels in multiples of eight; seed is a 32-bit unsigned integer.
Limits are eight recent unfinished jobs per campaign, sixteen images per job,
25 MiB and 40 million pixels per imported image. The server checks file references
and decodes images before importing them.

Generation runs in ComfyUI independently of the chat timeout. The assistant checks
at most once every five seconds and may report a pending job for a later turn.
There is no percentage stream or automatic background import: ask it to continue
to check saved jobs. Closing the chat, undoing map edits or restarting Gravewright
does not cancel ComfyUI. Manage cancellation in ComfyUI; the integration never
interrupts other users' jobs. A lost submission response returns `unknown`; a
crash can leave `submitting`. ComfyUI may already have accepted either request,
so the same ID is never resubmitted. Inspect ComfyUI before explicitly starting
a replacement. Clearing its history/output files prevents retrieval of results
not yet imported.

Import does not place artwork or publish a scene. Placement uses the existing
preview/apply tools; `update_map_scene` still requires a request from the GM.
Imported images remain in the library after undo.

For example: “Connect this lever to the exit door and test it”, “Use the stone
family for these walls”, or “Use these two images for the chest's off/on states”.
The tools enforce campaign ownership and native document validation. A rejected
batch leaves no partial edit. Retrying with the same request ID returns the
original result; a changed version or preview requires a new read and preview.
Map undo records belong to the issuing GM and campaign, including external MCP
requests, and are separate from the browser's local undo history.

Rehearsals deliver no sounds, messages, token movement or realtime effects to
players. Reports include predicted changes and trace pages; each call is a new
rehearsal. Delays and timers do not advance time, and tests run with GM authority,
not a player's permissions. RPG damage and conditions remain system-package work.
**Applying changes saves the project; it does not update the live scene.** When
the GM asks to update the scene, the assistant can call `update_map_scene` with
`projectId`, `expectedVersion`, `expectedSceneId`, `expectedSceneVersion` and a new
`requestId`. Read `sceneId`, `sceneVersion` and `canUpdateScene` from fresh map
context first. Publication uses the native **Update scene** service, preserves
manual content and refuses stale revisions or conflicting native geometry.
Retry the exact request ID after a lost response; never replace expected versions
to force a write. The tool does not generate a replacement scene or switch scenes.
For a project without a linked scene, use **Generate scene** in the Builder.
Scene updates appear in the chat history but are not reversed by chat/project undo.
Restore the project and explicitly update the scene again to publish that restoration.

Implementation: `assistant/map_tools.py` exposes the tools;
`maps/assistant_editing.py` prepares bounded native changes. Existing Builder
services own validation, transactions and receipts. No new AI provider,
credentials or separate automation engine is introduced.

## Recover an unfinished request

| What happened | Next action |
| --- | --- |
| The assistant timed out after creating images or changing objects | Review the recorded changes and current project. Ask it to continue from those results; repeating the whole creation request can make duplicates. The owner can increase **Settings → Assistant → Time per assistant request** for future requests. |
| A generated image exists but nothing changed on the map | Importing adds an image to the library. Ask the assistant to place it or assign it to an existing surface, then inspect the project. |
| The project changed but the game scene did not | Use **Update scene**, or ask the assistant to update the linked scene explicitly. First-time scene generation remains a Builder action. |
| ComfyUI is still generating after the chat stops | Ask the assistant to list existing jobs, check their status and import completed output. Starting another generation is unnecessary. |
| A door image looks flattened | Replace the frontal illustration with overhead artwork matching opening length ÷ thickness. The manual asset editor and selected-door properties show a fitted preview. |
| Saving or updating reports a version conflict | Reload the current context and reconcile the changes before preparing a new preview. Do not force stale edits over another editor's work. |

## Security

- Only bearer tokens are accepted. The browser session cookie never authorizes
  this endpoint, and it is exempt from CSRF only for that reason.
- Requests with an `Origin` header are refused unless the origin is a loopback page
  or the VTT page at the same address and scheme as the request, which prevents
  DNS rebinding from web pages.
- By default, both the client address and the requested host must be loopback.
  Clients behind a proxy or a tunnel count as remote.
  `GRAVEWRIGHT_MCP_ALLOW_REMOTE=true` admits them, and only over HTTPS. The
  endpoint has no OAuth support, so applications that require OAuth, such as web
  connectors, cannot use it.
- Tool results include text written by players, such as quest titles or notes.
  The server instructs applications to treat it as data, but an application can
  still be misled by it. Keep your application's confirmation prompts on for tools
  marked as changing data.
- The server logs each tool call's name, campaign and outcome code at INFO level
  under `gravewright.assistant.tools`, never its arguments or content.

## Protocol

The endpoint implements the Streamable HTTP transport with single JSON responses.
It serves clients that open with `initialize` (protocol revisions 2025-03-26 to
2025-11-25) and clients of revision 2026-07-28, which call `server/discover` and
send their version in every request. It has no sessions, event streams,
resources, prompts or notifications, and it limits each message to 256 KiB. The
implementation lives in [`gravewright/assistant/`](../../gravewright/assistant):
`tools.py` defines the tools, `protocol.py` the messages and `views.py` the HTTP
checks.
