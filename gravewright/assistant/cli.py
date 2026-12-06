"""Run the operator's own `claude` or `codex` CLI as the table assistant.

The CLI brings the model and its login (subscription or API key). Gravewright
gives it only its own MCP tools, through a short-lived campaign token passed in
the ``GRAVEWRIGHT_MCP_TOKEN`` environment variable, never on the command line or
on disk. The run is asynchronous so the server keeps serving the table, including
the MCP calls the CLI makes back to it.
"""

import asyncio
import json
import os
import shutil
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from gravewright.administration.configuration import runtime

INSTRUCTIONS = (
    "You are the game master's assistant inside Gravewright, a virtual tabletop. Do what the GM "
    "asks only through the gravewright MCP tools, which act on one campaign with the GM's "
    "permissions. Call campaign_overview before writing new content and write it in the GM's "
    "language. For images, check the Gravewright ComfyUI tools and use approved workflows when available. "
    "Resume existing jobs after a timeout; do not start duplicate generations. If an image-generation tool is available and the GM requests images, you may use it and transfer "
    "its real output bytes with import_map_image. Binary/file utilities may only read those generated output files "
    "for this transfer. Do not inspect unrelated files, credentials or the host environment, or use other tools "
    "to modify the VTT. If generation is unavailable, say so. When you finish, reply briefly "
    "in the GM's language, naming what you created or changed."
)
MAX_OUTPUT = 4 * 1024 * 1024
NAMES = {'claude': 'Claude', 'codex': 'Codex'}
# Claude Code accepts these aliases for the current model of each family.
CLAUDE_MODELS = [('opus', 'Opus'), ('sonnet', 'Sonnet'), ('haiku', 'Haiku'), ('fable', 'Fable')]
CATALOG_SECONDS = 600
_catalog = {}


class AssistantError(Exception):
    """A failure to show the GM; never includes the token."""


@dataclass
class Result:
    reply: str
    session_id: str


def workdir():
    """Installation-local scratch folder used as the CLI's working directory."""
    root = os.environ.get('GRAVEWRIGHT_RUNNER_ROOT') or settings.BASE_DIR / 'data' / 'runner'
    path = Path(root) / 'assistant'
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise AssistantError(f'Cannot create the assistant folder {path}: {error.strerror}.') from None
    return path


def program(cli):
    """The CLI to run: from PATH, then ~/.local/bin."""
    found = shutil.which(cli) or next((str(path) for path in [Path.home() / '.local' / 'bin' / cli]
                                       if path.is_file() and os.access(path, os.X_OK)), None)
    if not found:
        raise AssistantError('The assistant command was not found. Install it on PATH or in ~/.local/bin, '
                             'then sign in once in a terminal.')
    return [found]


async def codex_models():
    """Models Codex lists for this login, newest first; cached for ten minutes."""
    cached = _catalog.get('codex')
    if cached and time.monotonic() - cached[0] < CATALOG_SECONDS:
        return cached[1]
    models = []
    try:
        process = await asyncio.create_subprocess_exec(
            *program('codex'), 'debug', 'models', cwd=workdir(), stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=MAX_OUTPUT)
        stdout, _ = await asyncio.wait_for(process.communicate(), 30)
        rows = json.loads(stdout).get('models', [])
        rows = sorted((row for row in rows if isinstance(row, dict) and row.get('visibility') == 'list'
                       and isinstance(row.get('slug'), str)), key=lambda row: row.get('priority') or 0)
        models = [(row['slug'], str(row.get('display_name') or row['slug'])) for row in rows]
    except (AssistantError, OSError, ValueError, AttributeError, asyncio.TimeoutError):
        # Without a catalog the GM can still use the CLI's default model.
        pass
    _catalog['codex'] = (time.monotonic(), models)
    return models


async def choices():
    """Every CLI and model the GM can pick; an empty model means the CLI's own default."""
    result = []
    for cli in settings.GRAVEWRIGHT_ASSISTANT_CLI:
        models = CLAUDE_MODELS if cli == 'claude' else await codex_models()
        result.append({'id': f'{cli}:', 'cli': cli, 'cliLabel': NAMES[cli], 'model': '', 'label': ''})
        result += [{'id': f'{cli}:{slug}', 'cli': cli, 'cliLabel': NAMES[cli], 'model': slug, 'label': label}
                   for slug, label in models]
    return result


def mcp_config(folder, url):
    """Claude Code config that reads the token from the environment."""
    path = folder / 'claude-mcp.json'
    path.write_text(json.dumps({'mcpServers': {'gravewright': {
        'type': 'http', 'url': url, 'headers': {'Authorization': 'Bearer ${GRAVEWRIGHT_MCP_TOKEN}'}}}}),
        encoding='utf-8')
    return path


def arguments(cli, prompt, session_id, url, folder, last_message, model=''):
    importer = [sys.executable, str(Path(__file__).resolve().parents[2] / 'scripts' / 'mcp_import_image.py'), '--url', url]
    image_transfer = (' For a generated image file, use this binary transfer helper if your client permits local execution: '
                      + json.dumps(importer) + ' (argv array; append --upload-id NEW_UUID and the generated file path). '
                      'It uses the scoped token from the environment and returns an assetId. Do not print or inspect the token. '
                      'The helper imports files; it does not generate images. Do not substitute an invented image or arbitrary existing file.')
    if cli == 'claude':
        args = ['-p', prompt, '--output-format', 'json', '--mcp-config', str(mcp_config(folder, url)),
                '--strict-mcp-config', '--tools', '', '--allowedTools', 'mcp__gravewright',
                '--append-system-prompt', INSTRUCTIONS + image_transfer]
        if session_id:
            args += ['--resume', session_id]
        return args + (['--model', model] if model else [])
    args = ['exec']
    if session_id:
        args += ['resume', session_id]
    args += ['--json', '--skip-git-repo-check', '-o', str(last_message),
             '-c', f'mcp_servers.gravewright.url={json.dumps(url)}',
             '-c', 'mcp_servers.gravewright.bearer_token_env_var="GRAVEWRIGHT_MCP_TOKEN"',
             # The GM authorizes campaign edits through this chat. Without an
             # MCP-specific policy, Codex rejects write tools when it cannot ask.
             '-c', 'mcp_servers.gravewright.default_tools_approval_mode="approve"',
             '-c', 'approval_policy="never"', '-c', 'sandbox_mode="read-only"']
    if model:
        args += ['-m', model]
    # Refresh the host contract on resumed sessions too: tools and permissions
    # can change while the CLI keeps an older conversation transcript.
    from .tools import INSTRUCTIONS as tool_instructions
    return args + [f'{INSTRUCTIONS}{image_transfer}\n\n{tool_instructions}\n\nGM request:\n{prompt}']


def find_session(lines):
    """First session/thread identifier in Codex JSONL events."""
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue
        for item in (event, event.get('msg') if isinstance(event, dict) else None):
            if isinstance(item, dict):
                for key in ('thread_id', 'session_id'):
                    if isinstance(item.get(key), str) and item[key]:
                        return item[key]
    return ''


def parse(cli, code, stdout, stderr, last_message, previous):
    if cli == 'claude':
        try:
            data = json.loads(stdout)
        except ValueError:
            data = {}
        reply = data.get('result') if isinstance(data.get('result'), str) else ''
        if code != 0 or data.get('is_error') or not data:
            raise AssistantError(reply or tail(stderr) or f'claude exited with code {code}.')
        return Result(reply.strip(), data.get('session_id') or previous)
    reply = last_message.read_text(encoding='utf-8').strip() if last_message.is_file() else ''
    if code != 0:
        raise AssistantError(tail(stderr) or reply or f'codex exited with code {code}.')
    return Result(reply, find_session(stdout.splitlines()) or previous)


def tail(text, limit=600):
    lines = [line for line in text.strip().splitlines() if line.strip() and not line.startswith('WARNING:')]
    return '\n'.join(lines[-6:])[-limit:]


async def run(cli, prompt, session_id, url, token, model=''):
    """Run one GM request and return the reply and the CLI session to resume next time."""
    folder = workdir()
    last_message = folder / f'codex-{uuid.uuid4().hex}.txt'
    command = program(cli) + arguments(cli, prompt, session_id, url, folder, last_message, model)
    environment = {**os.environ, 'GRAVEWRIGHT_MCP_TOKEN': token, 'NO_COLOR': '1'}
    try:
        process = await asyncio.create_subprocess_exec(
            *command, cwd=folder, env=environment, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, limit=MAX_OUTPUT)
    except OSError as error:
        raise AssistantError(f'Could not start {command[0]}: {error.strerror}.') from None
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(),
                                                runtime.GRAVEWRIGHT_ASSISTANT_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        process.kill()
        await process.wait()
        raise AssistantError('The assistant took too long and was stopped. '
                             'Changes it already made are kept.') from None
    except asyncio.CancelledError:
        # The browser went away: stop the CLI before its token is revoked.
        process.kill()
        raise
    try:
        return parse(cli, process.returncode, stdout.decode('utf-8', 'replace'),
                     stderr.decode('utf-8', 'replace'), last_message, session_id)
    finally:
        last_message.unlink(missing_ok=True)
