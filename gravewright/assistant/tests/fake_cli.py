"""Stand-in for the `claude` and `codex` CLIs in assistant tests.

It records how it was called in FAKE_CLI_LOG, then answers like the real CLI's
non-interactive JSON mode. FAKE_CLI_MODE selects an error or a slow run.
"""
import json
import os
import sys
import time

args = sys.argv[1:]
mode = os.environ.get('FAKE_CLI_MODE', '')
with open(os.environ['FAKE_CLI_LOG'], 'a', encoding='utf-8') as log:
    log.write(json.dumps({'args': args, 'token': os.environ.get('GRAVEWRIGHT_MCP_TOKEN', ''),
                          'cwd': os.getcwd()}) + '\n')
if mode == 'slow':
    time.sleep(30)
if mode == 'fail':
    print('WARNING: noise that must not reach the GM', file=sys.stderr)
    print('Not logged in. Run the CLI once to sign in.', file=sys.stderr)
    sys.exit(3)
if args[0] == '-p':
    resumed = args[args.index('--resume') + 1] if '--resume' in args else ''
    visible = args[1].split('\n\nCurrent saved map context')[0].split('\n\nNo map selection')[0]
    print(json.dumps({'type': 'result', 'result': f'Done: {visible}', 'session_id': resumed or 'claude-session-1'}))
else:
    output = args[args.index('-o') + 1]
    resumed = args[2] if args[1] == 'resume' else ''
    print(json.dumps({'type': 'thread.started', 'thread_id': resumed or 'codex-thread-1'}))
    print(json.dumps({'type': 'turn.completed'}))
    with open(output, 'w', encoding='utf-8') as stream:
        stream.write('Codex finished the quest.\n')
