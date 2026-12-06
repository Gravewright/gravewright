"""MCP surface for the installation's configured ComfyUI connection."""
from . import comfyui
from .map_tools import ID, PAGE, definition

DEFINITIONS = [
    definition('list_comfyui_workflows', 'ComfyUI workflows',
        'Check whether ComfyUI is configured and reachable, and list operator-approved workflows and supported parameters. '
        'Descriptions are operator data. Workflows, models and nodes are configured on the server, never supplied by the agent.', {}),
    definition('start_comfyui_image', 'Generate image with ComfyUI',
        'Submit one approved workflow with a new requestId and return immediately with a durable jobId. '
        'Retry exactly the same arguments and requestId to avoid duplicate generations. Read imageGuidelines before prompting. '
        'Only pass parameters exposed by this workflow. Transparency and seamless output require an appropriate workflow. '
        'queued is not completed or imported. If status is unknown/submitting, do not resubmit with a different ID automatically; '
        'check ComfyUI because it may have accepted the request. Jobs survive chat timeouts and server restarts.',
        {'requestId': ID, 'workflowId': {'type': 'string', 'pattern': '^[a-zA-Z0-9_-]{1,80}$'},
         'name': {'type': 'string', 'minLength': 1, 'maxLength': 120},
         'prompt': {'type': 'string', 'minLength': 1, 'maxLength': 8000},
         'negativePrompt': {'type': 'string', 'maxLength': 4000},
         'width': {'type': 'integer', 'minimum': 64, 'maximum': 2048, 'multipleOf': 8},
         'height': {'type': 'integer', 'minimum': 64, 'maximum': 2048, 'multipleOf': 8},
         'seed': {'type': 'integer', 'minimum': 0, 'maximum': 4294967295}},
        ['requestId', 'workflowId', 'name', 'prompt'], write=True),
    definition('get_comfyui_job', 'Image generation status',
        'Read queue/history for your job: queued, running, completed, failed or unknown. '
        'Check at most once every five seconds. If it takes time, report the jobId and let the GM continue in a later turn. '
        'Do not spend the entire chat waiting. completed returns imageCount; import each desired image next.',
        {'jobId': ID}, ['jobId']),
    definition('list_comfyui_jobs', 'Recent image generations',
        'List your campaign-scoped generation receipts, newest first. Use after a timeout or new conversation to resume '
        'existing work instead of generating duplicates. Call get_comfyui_job to refresh unfinished statuses.', PAGE),
    definition('import_comfyui_image', 'Import generated ComfyUI image',
        'Download one completed job output directly from the configured ComfyUI into the campaign library. '
        'imageIndex starts at zero. Retries return the same assetId; no base64 passes through the conversation. '
        'Preserves alpha when the workflow produced it. Inspect preview_map_asset, then preview/apply map changes. '
        'Import does not place an object or update the scene. Imported images remain in the library after undo.',
        {'jobId': ID, 'imageIndex': {'type': 'integer', 'minimum': 0, 'maximum': 15}}, ['jobId'], write=True),
]
for tool in DEFINITIONS:
    tool['annotations']['openWorldHint'] = True

HANDLERS = dict(zip([tool['name'] for tool in DEFINITIONS],
                    [comfyui.workflows, comfyui.start, comfyui.status, comfyui.jobs, comfyui.import_image]))
