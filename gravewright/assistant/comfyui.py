"""Operator-approved ComfyUI workflows, durable jobs and native image imports."""
import base64
from copy import deepcopy
from datetime import timedelta
import hashlib
from http.client import HTTPException
import json
from pathlib import Path, PurePosixPath
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
import uuid

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from gravewright.campaigns.models import Campaign
from gravewright.journals.services import identifier
from gravewright.maps import builder_services, image_import
from . import image_tools
from .models import AssistantImageUpload, ComfyImageJob

JSON_LIMIT = 2 * 1024 * 1024
PARAMETERS = {'prompt', 'negativePrompt', 'width', 'height', 'seed'}


def fail(message, code='invalid_data'):
    from .tools import ToolError
    raise ToolError(code, message)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def server():
    value = settings.GRAVEWRIGHT_COMFYUI_URL
    if not value:
        fail('ComfyUI is disabled. Set GRAVEWRIGHT_COMFYUI_URL and install a workflow profile.', 'unavailable')
    try:
        parts = urlsplit(value)
        valid = (parts.scheme in ('http', 'https') and parts.hostname and parts.port != 0
                 and not parts.username and not parts.password and not parts.query and not parts.fragment
                 and not any(character.isspace() for character in value) and len(value) <= 500)
    except ValueError:
        valid = False
    if not valid:
        fail('Invalid GRAVEWRIGHT_COMFYUI_URL. Use an HTTP(S) server address without credentials or query parameters.')
    return value.rstrip('/')


def request(url, path, payload=None, *, binary=False):
    """Only callers build paths; no proxy inheritance, redirects or arbitrary URLs."""
    data = json.dumps(payload).encode() if payload is not None else None
    req = Request(url + path, data=data, headers={'Content-Type': 'application/json',
                  'Accept': 'image/*' if binary else 'application/json'})
    limit = image_import.MAX_BYTES if binary else JSON_LIMIT
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(req, timeout=10) as response:
            declared = response.headers.get('Content-Length', '')
            if declared.isdecimal() and int(declared) > limit:
                fail('ComfyUI response exceeds the allowed size.')
            raw = response.read(limit + 1)
    except HTTPError as error:
        code = error.code
        error.close()
        fail(f'ComfyUI returned HTTP {code}. Check the workflow, installed models and nodes.',
             'workflow_rejected' if code == 400 else 'unavailable')
    except (URLError, OSError, TimeoutError, HTTPException):
        fail('Could not reach ComfyUI within 10 seconds. Check its address and whether it is running.', 'unavailable')
    if len(raw) > limit:
        fail('ComfyUI response exceeds the allowed size.')
    if binary:
        return raw
    try:
        result = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        fail('ComfyUI returned invalid JSON.')
    if not isinstance(result, dict):
        fail('ComfyUI returned an unexpected response.')
    return result


def profile(key):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', key):
        fail('Invalid ComfyUI workflow ID.')
    root = Path(settings.GRAVEWRIGHT_COMFYUI_WORKFLOWS).resolve()
    path = (root / (key + '.json')).resolve()
    if path.parent != root:
        fail('Workflow must be inside GRAVEWRIGHT_COMFYUI_WORKFLOWS.')
    try:
        with path.open('rb') as stream:
            raw = stream.read(JSON_LIMIT + 1)
        if len(raw) > JSON_LIMIT:
            fail('Workflow profile exceeds 2 MiB.')
        value = json.loads(raw)
    except (OSError, ValueError, UnicodeDecodeError):
        fail(f'Cannot read workflow profile {key}. Check its JSON file and permissions.')
    if not isinstance(value, dict):
        fail('Workflow profile must be a JSON object.')
    graph, inputs, outputs = value.get('workflow'), value.get('inputs'), value.get('outputNodes')
    if (not isinstance(graph, dict) or not 1 <= len(graph) <= 256 or not isinstance(inputs, dict)
            or 'prompt' not in inputs or set(inputs) - PARAMETERS or not isinstance(outputs, list)
            or not 1 <= len(outputs) <= 16 or any(not isinstance(node, str) or node not in graph for node in outputs)):
        fail('Workflow needs an API-format graph, mapped prompt input and outputNodes from that graph.')
    for node in graph.values():
        if (not isinstance(node, dict) or not isinstance(node.get('class_type'), str)
                or not isinstance(node.get('inputs'), dict)):
            fail('Export the workflow in ComfyUI API format, not the visual editor format.')
    for binding in inputs.values():
        if (not isinstance(binding, list) or len(binding) != 2 or not all(isinstance(part, str) for part in binding)
                or binding[0] not in graph or binding[1] not in graph[binding[0]]['inputs']):
            fail('Workflow input mappings must be [node ID, existing input name].')
    if len({tuple(binding) for binding in inputs.values()}) != len(inputs):
        fail('Each workflow parameter must map to a different node input.')
    if not isinstance(value.get('name', key), str) or not isinstance(value.get('description', ''), str):
        fail('Workflow name and description must be text.')
    return value


def workflows(who, args):
    from .tools import ToolError
    if not settings.GRAVEWRIGHT_COMFYUI_URL:
        return {'configured': False, 'reachable': False, 'workflows': [],
                'message': 'Set GRAVEWRIGHT_COMFYUI_URL and install workflow profiles. See docs/en/mcp.md.'}
    url = server()
    result = {'configured': True, 'reachable': False, 'workflows': [], 'issues': []}
    try:
        request(url, '/system_stats')
        result['reachable'] = True
    except ToolError as error:
        result['issues'].append(str(error))
    try:
        paths = sorted(Path(settings.GRAVEWRIGHT_COMFYUI_WORKFLOWS).glob('*.json'))
    except OSError:
        fail('Cannot list GRAVEWRIGHT_COMFYUI_WORKFLOWS. Check directory permissions.')
    if len(paths) > 64:
        fail('At most 64 ComfyUI workflow profiles are supported.')
    if not paths:
        result['issues'].append('No workflow profiles found. Add an API workflow profile to GRAVEWRIGHT_COMFYUI_WORKFLOWS.')
    for path in paths:
        try:
            value = profile(path.stem)
            result['workflows'].append({'id': path.stem, 'name': value.get('name', path.stem)[:120],
                'description': value.get('description', '')[:1000], 'parameters': sorted(value['inputs'])})
        except ToolError as error:
            result['issues'].append(f'{path.stem}: {error}')
    return result


def summary(job):
    return {'jobId': str(job.pk), 'name': job.arguments['name'], 'workflowId': job.arguments['workflowId'],
            'status': job.status, 'error': job.error, 'imageCount': len(job.outputs),
            'createdAt': job.created_at.isoformat(),
            'next': ('import_comfyui_image' if job.status == 'completed' else
                     'get_comfyui_job' if job.status in ('queued', 'running') else None)}


def owned(who, key):
    job = ComfyImageJob.objects.filter(pk=identifier(key), campaign_id=who.campaign_id, user_id=who.user_id).first()
    if job is None:
        fail('Image generation not found.', 'not_found')
    return job


def jobs(who, args):
    rows = ComfyImageJob.objects.filter(campaign_id=who.campaign_id, user_id=who.user_id).order_by('-created_at', '-id')
    offset, limit = args.get('offset', 0), args.get('limit', 20)
    values = list(rows[offset:offset + limit + 1])
    return {'jobs': [summary(row) for row in values[:limit]],
            'nextOffset': offset + limit if len(values) > limit else None}


def start(who, args):
    from .tools import ToolError, record
    key = identifier(args['requestId'])
    if not args['name'].strip() or '\0' in args['name'] or not args['prompt'].strip():
        fail('Give the image a name and describe what to generate.')
    # Retry receipts remain usable even if the operator later removes a profile.
    existing = ComfyImageJob.objects.filter(pk=key).first()
    if existing:
        existing = owned(who, key)
        if existing.arguments != args:
            fail('Use a new requestId for different generation parameters.', 'conflict')
        return summary(existing)
    url, value = server(), profile(args['workflowId'])
    graph = deepcopy(value['workflow'])
    supplied = {name: args[name] for name in PARAMETERS if name in args}
    if set(supplied) - set(value['inputs']):
        fail('This workflow does not expose one of the supplied parameters. Read list_comfyui_workflows.')
    for name, content in supplied.items():
        if name in ('width', 'height') and content % 8:
            fail('Image dimensions must be multiples of 8.')
        node, field = value['inputs'][name]
        graph[node]['inputs'][field] = content
    if len(json.dumps(graph).encode()) > JSON_LIMIT:
        fail('Expanded workflow exceeds 2 MiB.')
    with transaction.atomic():
        Campaign.objects.select_for_update().get(pk=who.campaign_id)
        builder_services.authority(who.campaign_id, who.user_id)
        existing = ComfyImageJob.objects.filter(pk=key).first()
        if existing:
            existing = owned(who, key)
            if existing.arguments != args:
                fail('Use a new requestId for different generation parameters.', 'conflict')
            return summary(existing)
        active = ComfyImageJob.objects.filter(campaign_id=who.campaign_id,
            status__in=['submitting', 'queued', 'running', 'unknown'], created_at__gte=timezone.now() - timedelta(days=1))
        if active.count() >= 8:
            fail('At most eight recent unfinished generations per campaign. Check existing jobs first.', 'limit_exceeded')
        job = ComfyImageJob.objects.create(id=key, campaign_id=who.campaign_id, user_id=who.user_id,
            server_url=url, arguments=args, output_nodes=value['outputNodes'])
        record('image_job', job.pk, args['name'], 'created', undoable=False)
    try:
        result = request(url, '/prompt', {'prompt': graph, 'client_id': str(key)})
        prompt_id = result.get('prompt_id')
        if not isinstance(prompt_id, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,100}', prompt_id):
            fail('ComfyUI did not return a valid generation identifier.', 'unavailable')
        job.prompt_id, job.status = prompt_id, 'queued'
    except ToolError as error:
        # A lost response may follow acceptance. Never submit the same receipt
        # again; doing so would silently spend more generation resources.
        job.status = 'failed' if error.code == 'workflow_rejected' else 'unknown'
        job.error = str(error)[:600]
    job.save(update_fields=['prompt_id', 'status', 'error'])
    return summary(job)


def output_images(job, history):
    outputs = history.get('outputs', {})
    if not isinstance(outputs, dict):
        fail('ComfyUI returned invalid outputs.')
    images = []
    for node in job.output_nodes:
        output = outputs.get(node, {})
        if not isinstance(output, dict) or not isinstance(output.get('images', []), list):
            fail('ComfyUI returned invalid image outputs.')
        for entry in output.get('images', []):
            if not isinstance(entry, dict):
                fail('ComfyUI returned an invalid image reference.')
            filename, subfolder, kind = entry.get('filename'), entry.get('subfolder', ''), entry.get('type', 'output')
            if (not isinstance(filename, str) or not filename or len(filename) > 255
                    or filename in ('.', '..') or any(c in filename for c in '/\\\0:')
                    or not isinstance(subfolder, str) or len(subfolder) > 500 or '\\' in subfolder or '\0' in subfolder
                    or ':' in subfolder or PurePosixPath(subfolder).is_absolute() or '..' in PurePosixPath(subfolder).parts
                    or kind not in ('output', 'temp')):
                fail('ComfyUI returned an unsafe image reference.')
            images.append({'filename': filename, 'subfolder': subfolder, 'type': kind})
            if len(images) > 16:
                fail('Workflow produced more than 16 images. Reduce its batch size.')
    return images


def status(who, args):
    job = owned(who, args['jobId'])
    if job.status not in ('queued', 'running'):
        return summary(job)
    if server() != job.server_url:
        fail('This job belongs to a different ComfyUI server. Restore its configured address to retrieve it.', 'conflict')
    response = request(job.server_url, '/history/' + quote(job.prompt_id, safe=''))
    history = response.get(job.prompt_id)
    if history is not None:
        if not isinstance(history, dict) or not isinstance(history.get('status'), dict):
            fail('ComfyUI returned invalid job history.')
        if history['status'].get('status_str') == 'error':
            job.status, job.error = 'failed', 'ComfyUI could not execute this workflow. Check its node errors in ComfyUI.'
        elif history['status'].get('completed') is True:
            job.outputs = output_images(job, history)
            job.status = 'completed' if job.outputs else 'failed'
            job.error = '' if job.outputs else 'The configured output nodes did not produce images.'
    else:
        queue = request(job.server_url, '/queue')
        def contains(key):
            rows = queue.get(key)
            if not isinstance(rows, list):
                fail('ComfyUI returned an invalid queue.')
            return any(isinstance(row, list) and len(row) > 1 and row[1] == job.prompt_id for row in rows)
        if contains('queue_running'):
            job.status = 'running'
        elif contains('queue_pending'):
            job.status = 'queued'
        else:
            # History and queue are separate snapshots; completion may race
            # these reads. Keep the job queryable instead of marking it lost.
            return {**summary(job), 'message': 'Not in the queue snapshot. Query history again; it may be finishing or have been cleared.'}
    # A slower polling request must not overwrite a completed result.
    ComfyImageJob.objects.filter(pk=job.pk, status__in=['queued', 'running']).update(
        status=job.status, outputs=job.outputs, error=job.error)
    job.refresh_from_db()
    return summary(job)


def import_image(who, args):
    from .tools import record
    job = owned(who, args['jobId'])
    index = args.get('imageIndex', 0)
    upload_id = uuid.uuid5(job.pk, f'image:{index}')
    upload = AssistantImageUpload.objects.filter(pk=upload_id, campaign_id=who.campaign_id, user_id=who.user_id).first()
    if upload and upload.result:
        result = image_tools.completed(who, upload)
        record('map_image', upload_id, upload.name, 'created', assetId=result['assetId'], undoable=False)
        return result
    if job.status != 'completed':
        fail('Query get_comfyui_job and wait for completed before importing.', 'conflict')
    if index >= len(job.outputs):
        fail('Image index is outside this job output list.')
    if server() != job.server_url:
        fail('This job belongs to a different ComfyUI server.', 'conflict')
    raw = request(job.server_url, '/view?' + urlencode(job.outputs[index]), binary=True)
    if not raw:
        fail('ComfyUI returned an empty image.')
    # Reject non-images before creating staged rows, then use the same bounded,
    # permission-checked native importer and receipt as client-generated images.
    from django.core.files.base import ContentFile
    image_import.decode(ContentFile(raw))
    digest = hashlib.sha256(raw).hexdigest()
    for offset in range(0, len(raw), image_tools.CHUNK_BYTES):
        result = image_tools.receive(who, {'uploadId': str(upload_id), 'name': f'{job.arguments["name"]} {index + 1}.png',
            'totalBytes': len(raw), 'sha256': digest, 'offset': offset,
            'data': base64.b64encode(raw[offset:offset + image_tools.CHUNK_BYTES]).decode()})
    return result
