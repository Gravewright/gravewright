"""Scene loading must use content-versioned modules even when legacy URLs serve stale code."""
from urllib.parse import urlsplit
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from scripts.runtime_storage import configure_runtime_storage
    configure_runtime_storage(harness.ROOT, output / 't')
    from playwright.sync_api import sync_playwright
    cases, errors, legacy_requests, requests = [], [], [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        try:
            context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 1000})
            context.add_cookies([{**seed['sessions']['gm'], 'url': base}])

            def stale(route):
                legacy_requests.append(route.request.url)
                # The previously cached controller predates the named camera export.
                route.fulfill(content_type='text/javascript', body='export const tokenController = () => {};')

            for query in ('token-saving-1', 'ingame-perf-1', 'scene-preparation-1'):
                context.route('**/*.js?v=' + query, stale)
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('request', lambda request: requests.append(request.url))
            page.goto(f"{base}/game/{seed['campaign']}")

            def loaded(scene):
                page.wait_for_function('id=>gravewrightMaps.current?.id===id && !!gravewrightMaps.board?.viewport()', arg=scene)
                page.locator('.game-board canvas').first.wait_for(state='visible')
                assert not legacy_requests, legacy_requests
                assert not errors, errors

            loaded(seed['selectedScene'])
            imports = page.locator('script[type=importmap]').evaluate('el=>JSON.parse(el.textContent).imports')
            paths = ['/static/gravewright_tokens/controller.js', '/static/gravewright_tokens/workspace.js',
                     '/static/gravewright_maps/vendor/board.js']
            seen = {urlsplit(url).path + '?' + urlsplit(url).query for url in requests}
            for path in paths:
                assert imports[path] in seen, (path, imports[path], sorted(seen))
            camera = page.evaluate("""async () => {
                const module = await import('/static/gravewright_tokens/controller.js');
                return typeof module.TokenCamera;
            }""")
            assert camera == 'function', camera
            cases.append('Scene loads with current content hashes despite stale legacy module responses')

            page.evaluate("id=>dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", seed['broadcastScene'])
            loaded(seed['broadcastScene'])
            cases.append('Changing scene reuses compatible board and token modules')
            page.reload()
            loaded(seed['broadcastScene'])
            page.screenshot(path=str(output / 'scene-loaded.png'))
            cases.append('Normal reload keeps scene loading without missing-export errors')
        finally:
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors, 'legacyRequests': legacy_requests}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
