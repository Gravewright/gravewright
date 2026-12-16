"""Settings toggle, Translator and 99d100 diagnostics on an isolated server."""

import json
import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from unittest.mock import patch
from urllib.request import urlopen
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

import map_builder_blueprints as harness
from map_builder import change_locale, fixture_environment, ROOT


base_serve = harness.serve


def serve(fixture, port):
    from django.core import management
    original = management.call_command

    def command(name, *args, **kwargs):
        if name == 'runserver':
            import logging.config
            from django.conf import settings
            from config.server_log import configuration
            settings.LOGGING = configuration(fixture / 'logs/server.log')
            logging.config.dictConfig(settings.LOGGING)
        return original(name, *args, **kwargs)

    with patch.object(management, 'call_command', command):
        base_serve(fixture, port)


def check_browser(base, seed, output, executable):
    records, errors = [], []
    log = output / 'fixture/logs/server.log'

    def actions():
        return [json.loads(line.split('Action ', 1)[1]) for line in log.read_text().splitlines()
                if ' INFO gravewright.actions: Action ' in line]

    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width': 1280, 'height': 900})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(base + '/inside?section=settings')
        page.locator('[data-settings-tab="diagnostics"]').click()
        flag = page.locator('[name="GRAVEWRIGHT_ACTION_LOG_ENABLED"]')
        expect(flag).not_to_be_checked()
        assert actions() == []

        # Keep one socket open across both changes to the setting.
        page.evaluate('''campaign => new Promise((resolve, reject) => {
          window.actionProbe = new WebSocket(location.origin.replace('http', 'ws') + '/ws/tables/' + campaign + '/');
          window.actionProbe.onmessage = event => {
            const frame = JSON.parse(event.data);
            if (frame.type === 'chat.history') resolve();
            if (frame.type === 'session.ping') window.actionProbe.send(JSON.stringify({type:'session.pong',payload:{}}));
          };
          window.actionProbe.onerror = reject;
        })''', seed['campaign'])

        def roll():
            request_id = str(uuid4())
            page.evaluate('''requestId => new Promise((resolve, reject) => {
              const timer = setTimeout(() => reject(new Error('Dice acknowledgement timed out')), 10000);
              const listener = event => {
                const frame = JSON.parse(event.data);
                if (frame.payload?.requestId !== requestId) return;
                if (!['dice.ack','dice.error'].includes(frame.type)) return;
                clearTimeout(timer); actionProbe.removeEventListener('message', listener);
                if (frame.type === 'dice.error') reject(new Error('Dice request rejected'));
                else resolve();
              };
              actionProbe.addEventListener('message', listener);
              actionProbe.send(JSON.stringify({type:'dice.roll',payload:{requestId,expression:'99d100',label:'PRIVATE-LABEL',visibility:'gm'}}));
            })''', request_id)
            return request_id

        roll()
        assert actions() == []
        flag.check()
        with page.expect_response(lambda response: response.url.endswith('/api/admin/configuration')
                                  and response.request.method == 'POST') as saved:
            page.locator('[data-installation-form] button[type="submit"]').click()
        assert saved.value.ok
        request_id = roll()
        # Reading via HTTP also verifies resolved endpoint diagnostics.
        assert page.request.get(base + '/api/admin/configuration').ok
        rows = actions()
        rolled = next(row for row in rows if row.get('request_id') == request_id)
        assert rolled['name'] == 'dice.roll' and rolled['dice'] == {'100': 99}
        assert all(key in rolled for key in ('claim_ms', 'evaluate_ms', 'persist_ms', 'connection_id'))
        assert any(row['kind'] == 'http' and row['status'] == 200 for row in rows)
        assert 'PRIVATE-LABEL' not in log.read_text()
        records.append({'case': 'default-off-live-enable-99d100-and-http-in-production-log'})
        flag.uncheck()
        with page.expect_response(lambda response: response.url.endswith('/api/admin/configuration')
                                  and response.request.method == 'POST') as saved:
            page.locator('[data-installation-form] button[type="submit"]').click()
        assert saved.value.ok
        before = len(actions())
        roll()
        page.request.get(base + '/api/admin/configuration')
        assert len(actions()) == before
        page.evaluate('actionProbe.close()')
        records.append({'case': 'live-disable-on-same-socket'})

        labels = {'en': 'Detailed action logging', 'pt-BR': 'Registro detalhado de ações',
                  'es': 'Registro detallado de acciones'}
        for locale, label in labels.items():
            change_locale(page, locale, seed['campaign'])
            page.reload()
            page.locator('[data-settings-tab="diagnostics"]').click()
            expect(page.get_by_label(label, exact=True)).not_to_be_checked()
            for width in (1280, 320):
                page.set_viewport_size({'width': width, 'height': 900})
                expect(page.get_by_label(label, exact=True)).to_be_visible()
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.screenshot(path=str(output / f'diagnostics-{locale}-{width}.png'), full_page=True)
            records.append({'case': f'{locale}-translated-desktop-mobile'})
        assert not errors, errors
        browser.close()
    return {'cases': records, 'errors': errors}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--browser-executable', type=Path)
    parser.add_argument('--serve', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--port', type=int, default=0, help=argparse.SUPPRESS)
    args = parser.parse_args()
    output = args.output.resolve()
    fixture = output / 'fixture'
    if args.serve:
        serve(fixture, args.port)
    else:
        if output.exists():
            raise RuntimeError('Use a fresh output directory.')
        fixture.mkdir(parents=True)
        with socket.socket() as connection:
            connection.bind(('127.0.0.1', 0))
            port = connection.getsockname()[1]
        fixture_environment(fixture, port)
        base = f'http://127.0.0.1:{port}'
        with (output / 'console.log').open('w') as console:
            server = subprocess.Popen([sys.executable, '-B', str(Path(__file__).resolve()),
                                       '--serve', '--output', str(output), '--port', str(port)],
                                      cwd=ROOT, env=os.environ.copy(), stdout=console, stderr=console)
            try:
                for _ in range(300):
                    if server.poll() is not None:
                        raise RuntimeError(f'Fixture exited; inspect {output / "console.log"}')
                    try:
                        with urlopen(base, timeout=1):
                            break
                    except OSError:
                        time.sleep(.1)
                else:
                    raise RuntimeError('Fixture did not become ready.')
                seed = json.loads((fixture / 'seed.json').read_text())
                report = check_browser(base, seed, output, args.browser_executable)
                (output / 'report.json').write_text(json.dumps(report, indent=2))
                print(json.dumps({'passed': True, 'cases': len(report['cases']), 'output': str(output)}))
            finally:
                server.terminate()
                try:
                    server.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
