"""Translator coverage for the wall tool, including asynchronous states."""
from io import BytesIO
import json
import time

import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from scripts.runtime_storage import configure_runtime_storage
    configure_runtime_storage(harness.ROOT, output / 't')
    from PIL import Image
    from playwright.sync_api import sync_playwright, expect

    catalogs = {'en': {}}
    for locale in ('pt-BR', 'es'):
        path = harness.ROOT / 'gravewright/modules/locale_overrides' / f'{locale}.json'
        catalogs[locale] = json.loads(path.read_text(encoding='utf-8'))
    records, errors = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 900})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(f'/game/{seed["campaign"]}')
        page.wait_for_function('window.gravewrightMaps?.current?.id')
        csrf = page.request.get('/__gravewright/csrf').json()
        image = BytesIO()
        with Image.new('RGB', (512, 512), '#404040') as raster:
            raster.save(image, 'PNG')
        upload = page.request.post(f'/api/containers/{seed["campaign"]}/scene-upload',
            headers={csrf['header']: csrf['token']}, multipart={
                'map': {'name': 'translations.png', 'mimeType': 'image/png', 'buffer': image.getvalue()},
                'name': 'Synthetic translation map', 'settings': '{}',
            })
        assert upload.ok, upload.text()
        scene = upload.json()['id']
        url = f'**/api/maps/{scene}/wall-training'
        pending, states = [], []

        def intercept(route):
            # Exercise UI states without training a model or changing samples.
            if route.request.method == 'GET':
                response = route.fetch()
                state = response.json()
                state['wallRegions'] = 15
                states[:] = [state]
                route.fulfill(response=response, json=state)
            else:
                pending.append(route)

        page.route(url, intercept)

        def next_request():
            deadline = time.monotonic() + 5
            while not pending and time.monotonic() < deadline:
                page.wait_for_timeout(25)
            assert len(pending) == 1
            return pending.pop()

        for locale in ('en', 'pt-BR', 'es'):
            harness.change_locale(page, locale, seed['campaign'])
            text = lambda key: catalogs[locale].get(key, key)
            for width in (1440, 320):
                page.set_viewport_size({'width': width, 'height': 900})
                page.reload()
                page.wait_for_function('id=>window.gravewrightMaps?.current?.id===id', arg=scene)
                page.wait_for_function('window.gravewrightMaps?.board?.viewport()')
                page.keyboard.press('F6')
                page.wait_for_function("document.querySelector('#table-workspace').dataset.tableLayer === 'walls'")
                page.locator('[data-dock-tool=wall-training]').click()
                panel = page.locator('.wall-training')
                try:
                    expect(panel.locator('[data-training-detect]')).to_be_enabled()
                except AssertionError:
                    (output / 'page-errors.json').write_text(json.dumps(errors))
                    raise
                for element in panel.locator('[data-copy]').all():
                    expect(element).to_have_text(text(element.get_attribute('data-copy')))
                for element in panel.locator('[data-tip]').all():
                    expect(element).to_have_attribute('title', text(element.get_attribute('data-tip')))
                expect(panel.locator('[data-training-sample-count]')).to_have_text(text('Wall samples: {0}/{1} (minimum)').replace('{0}', '15').replace('{1}', '15'))
                expect(panel.locator('[data-training-size-value]')).to_have_text('16 px')
                metrics = panel.evaluate(harness.MEASURE)
                assert not metrics['tiny'] and not metrics['overflow'], metrics
                page.screenshot(path=str(output / f'{locale}-{width}.png'))

                panel.locator('[data-training-detect]').click()
                expect(panel.locator('[data-training-progress-label]')).to_have_text(text('Training and detecting…'))
                expect(panel.locator('progress')).to_have_attribute('aria-label', text('Training and detecting…'))
                next_request().fulfill(json={**states[0], 'preview': {
                    'segments': [[50, 50, 100, 50]], 'token': 'synthetic-preview', 'refined': False,
                }})
                expect(panel.locator('[data-training-review]')).to_be_visible()
                expect(panel.locator('[data-training-progress]')).to_be_hidden()
                panel.locator('[data-training-refine]').click()
                expect(panel.locator('[data-training-progress-label]')).to_have_text(text('Refining…'))
                message = 'Detection is too complex. Add more samples.'
                next_request().fulfill(status=400, json={'error': message, 'code': 'invalid_data'})
                expect(panel.locator('[role=alert]')).to_have_text(text(message))
                expect(panel.locator('[data-training-progress]')).to_be_hidden()

                # An open server error must change language too, without a reload.
                next_locale = 'es' if locale != 'es' else 'pt-BR'
                page.evaluate('''value => {
                    window.gravewrightLocale = value;
                    window.dispatchEvent(new CustomEvent('gravewright:locale'));
                }''', {'id': next_locale, 'messages': catalogs[next_locale]})
                expect(panel.locator('[role=alert]')).to_have_text(catalogs[next_locale][message])
                expect(panel.locator('[data-training-more]')).to_have_text(catalogs[next_locale]['More samples'])
                records.append(f'{locale}, {width}px: controls, guide, progress, errors and locale changes')
        browser.close()
    assert not errors, errors
    return {'passed': True, 'cases': records, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
