"""Generate the browser method registry from the server's public contract."""
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1] / 'gravewright/modules'
contract = json.loads((root / 'contracts/frontend.json').read_text(encoding='utf-8'))
registry = json.loads((root / 'contracts/registry.json').read_text(encoding='utf-8'))
assert contract['surfaces'] == list(registry['domains']), 'Frontend surfaces must match the SDK registry'
(root / 'static/gravewright_modules/frontend-contract.js').write_text(
    '// Generated from contracts/frontend.json; run scripts/generate_frontend_api.py.\n'
    + 'export const FRONTEND_CONTRACT = ' + json.dumps(contract, indent=2) + ';\n',
    encoding='utf-8',
)
(root / 'static/gravewright_modules/generated.js').write_text(
    '// Generated from contracts/registry.json; run scripts/generate_frontend_api.py.\n'
    + 'const DOMAIN_NAMES = ' + json.dumps(list(registry['domains'])) + ';\n'
    + 'const OPERATION_TRANSPORTS = ' + json.dumps({
        name: operation.get('transport', 'json') for name, operation in registry['operations'].items()
    }) + ';\n'
    + 'export { DOMAIN_NAMES, OPERATION_TRANSPORTS };\n',
    encoding='utf-8',
)
