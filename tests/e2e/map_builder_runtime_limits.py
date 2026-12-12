"""Verify configured layer limits through real builder controls and persistence.

All settings, projects, media and browser results belong to the disposable fixture.
"""
from __future__ import annotations

import json
import time
from uuid import uuid4

import map_builder_blueprints as harness
from map_builder import builder_sidebar
from map_builder_asset_removal import BuilderReview
from map_builder_reference import wait_ready


def fixture_environment(fixture, port):
    harness_environment(fixture, port)
    set_limit(fixture, 64)


def set_limit(fixture, maximum):
    (fixture / 'configuration.json').write_text(json.dumps({
        'revision': maximum, 'values': {'BUILDER_MAX_LAYERS': maximum},
    }), encoding='utf-8')


def check_browser(base, seed, output, executable):
    from playwright.sync_api import expect, sync_playwright

    records, errors, dialogs = [], [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 900})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('dialog', lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
        review = BuilderReview(page, seed['campaign'])

        def open_layers(count):
            document = page.evaluate("""async count => {
              const {newDocument} = await import('/static/gravewright_maps/builder/model.js');
              const doc = newDocument('Synthetic runtime layer limits');
              doc.layers = Array.from({length:count}, (_, index) => ({id:crypto.randomUUID(),
                name:`Synthetic layer ${index + 1}`, visible:true, locked:false}));
              return doc;
            }""", count)
            project = review.store(str(uuid4()), 0, None, document)
            page.goto(review.builder + '?project=' + project['id'])
            wait_ready(page); builder_sidebar(page, 'layers')
            expect(page.locator('[data-builder-project-layer]')).to_have_count(count)
            return project

        def add_layer(name):
            page.locator('[data-builder-layer-name]').fill(name)
            expect(page.locator('[data-builder-layer-add]')).to_be_enabled()
            page.locator('[data-builder-layer-add]').click()
            return review.save()

        try:
            page.goto(review.builder); wait_ready(page)
            assert page.request.get(review.api).json()['limits']['maxLayers'] == 64
            project = open_layers(32)
            after_add = add_layer('Thirty-third layer')
            assert len(after_add['document']['layers']) == 33
            assert after_add['document']['layers'][:32] == project['document']['layers']
            first = project['document']['layers'][0]['id']
            copy = page.locator(f'[data-builder-project-layer="{first}"] [data-builder-layer-copy]')
            expect(copy).to_be_enabled(); copy.click()
            copied = review.save()
            assert len(copied['document']['layers']) == 34
            assert copied['document']['layers'][0] == project['document']['layers'][0]
            assert copied['document']['layers'][1]['id'] not in {row['id'] for row in after_add['document']['layers']}
            page.reload(); wait_ready(page); builder_sidebar(page, 'layers')
            expect(page.locator('[data-builder-project-layer]')).to_have_count(34)
            assert review.project(copied['id'])['document'] == copied['document']
            page.screenshot(path=str(output / 'layers-above-32.png'))
            records.append({'case': 'configured-64-allows-layer-33-and-layer-duplication-with-reload'})

            for maximum in (64, 8):
                if maximum == 8:
                    set_limit(output / 'fixture', maximum)
                    # The settings service rechecks external file changes every half second.
                    # wait_for_function treats an async predicate's Promise as truthy, even
                    # when its resolved value is false; poll the actual response instead.
                    deadline = time.monotonic() + 5
                    while page.request.get(review.api).json()['limits']['maxLayers'] != maximum:
                        assert time.monotonic() < deadline, 'Fixture settings did not refresh.'
                        time.sleep(.1)
                    page.reload(); wait_ready(page)
                project = open_layers(maximum - 1)
                boundary = add_layer(f'Layer limit {maximum}')
                assert len(boundary['document']['layers']) == maximum
                page.locator('[data-builder-layer-name]').fill('Must not be created')
                expect(page.locator('[data-builder-layer-add]')).to_be_disabled()
                for copy in page.locator('[data-builder-layer-copy]').all():
                    expect(copy).to_be_disabled()
                # Enter follows the real add handler; reaching the cap cannot mutate the draft.
                page.locator('[data-builder-layer-name]').press('Enter')
                expect(page.locator('[data-builder-project-layer]')).to_have_count(maximum)
                assert review.save()['document'] == boundary['document']
                assert review.project(boundary['id'])['version'] == boundary['version']
                page.screenshot(path=str(output / f'layers-boundary-{maximum}.png'))
                page.reload(); wait_ready(page); builder_sidebar(page, 'layers')
                expect(page.locator('[data-builder-project-layer]')).to_have_count(maximum)
                assert review.project(boundary['id'])['document'] == boundary['document']
                records.append({'case': 'layer-limit-disables-add-and-copy-and-preserves-source', 'maximum': maximum})
        except Exception:
            diagnostics = page.evaluate("""async () => ({
              limits:(await import('/static/gravewright_maps/builder/limits.js')).builderLimits,
              layers:document.querySelectorAll('[data-builder-project-layer]').length,
              url:location.href,
            })""")
            (output / 'diagnostics.json').write_text(json.dumps({'browser': diagnostics, 'errors': errors}, indent=2), encoding='utf-8')
            page.screenshot(path=str(output / 'failure.png'), full_page=True)
            raise
        finally:
            context.close(); browser.close()
    assert not errors, errors
    assert not dialogs, dialogs
    return {'passed': True, 'cases': records, 'pageErrors': errors, 'nativeDialogs': dialogs}


if __name__ == '__main__':
    harness_environment = harness.fixture_environment
    harness.fixture_environment = fixture_environment
    harness.check_browser = check_browser
    harness.main()
