"""Exercise Builder assistant context, real HTTP MCP calls, refresh and undo.

A deterministic in-process CLI substitute calls the real MCP HTTP endpoint in
the disposable server. No model account, external API or operator data is used.
"""
import asyncio
import json
from pathlib import Path
import uuid
from urllib.request import Request, urlopen

import map_builder_blueprints as harness
from map_builder import serve as serve_builder, change_locale, builder_sidebar
from map_builder_reference import wait_ready


def serve(fixture, port):
    from django.core import management
    original = management.call_command

    def command(name, *args, **kwargs):
        if name == 'runserver':
            from django.conf import settings
            from gravewright.assistant import cli
            from gravewright.maps import builder_services
            from gravewright.campaigns.models import Campaign
            from gravewright.maps.models import MapAsset
            from django.core.files.base import ContentFile
            from io import BytesIO
            from PIL import Image, ImageDraw
            settings.GRAVEWRIGHT_ASSISTANT_CLI = ('claude',)
            seed_file = fixture / 'seed.json'
            seed = json.loads(seed_file.read_text())
            campaign = Campaign.objects.get(pk=seed['campaign'])
            layer, door = str(uuid.uuid4()), str(uuid.uuid4())
            floor, wall, decoration = [str(uuid.uuid4()) for _ in range(3)]
            images = {}
            for role, color in [('floor', '#d4aa55'), ('wall', '#b54470'), ('decoration', '#32b077')]:
                image = Image.new('RGBA', (64, 64), color if role != 'decoration' else '#00000000')
                draw = ImageDraw.Draw(image)
                if role == 'decoration':
                    draw.ellipse((4, 4, 60, 60), fill=color)
                else:
                    draw.rectangle((0, 0, 31, 31), fill='#eeeeee')
                    draw.rectangle((32, 32, 63, 63), fill='#eeeeee')
                output = BytesIO(); image.save(output, format='PNG'); image.close()
                if role == 'decoration':
                    # Synthetic stand-in for output from a client image tool.
                    # The assistant must import it over MCP before placement.
                    (fixture / 'generated-tree.png').write_bytes(output.getvalue())
                    continue
                asset = MapAsset(campaign=campaign, name=f'Synthetic {role}', width=64, height=64)
                asset.file.save(f'{role}.png', ContentFile(output.getvalue()), save=True)
                images[role] = str(asset.pk)
            document = {'schemaVersion': 3, 'name': 'Assistant test room', 'columns': 12, 'rows': 12, 'cellSize': 32,
                        'background': '#112233', 'assets': [], 'floors': [], 'walls': [], 'decorations': [], 'lights': [],
                        'layers': [{'id': layer, 'name': 'Base', 'visible': True, 'locked': False}],
                        'doors': [{'id': door, 'name': 'Exit', 'assetId': None, 'layerId': layer,
                                   'x1': 3, 'y1': 3, 'x2': 5, 'y2': 3, 'thickness': .2, 'state': 'closed'}]}
            document['floors'] = [{'id': floor, 'assetId': None, 'layerId': layer, 'x': 0, 'y': 0,
                                   'width': 12, 'height': 12, 'paint': {'color': '#112233', 'opacity': 1}}]
            document['walls'] = [{'id': wall, 'assetId': None, 'layerId': layer, 'x1': 2, 'y1': 9,
                                  'x2': 8, 'y2': 9, 'thickness': .3, 'artwork': False}]
            project = builder_services.save(campaign.pk, campaign.owner_id, uuid.uuid4(),
                {'request_id': str(uuid.uuid4()), 'expected_version': 0, 'folder_id': None, 'document': document})['project']
            seed['project'], seed['door'] = project['id'], door
            seed.update(floor=floor, wall=wall, decoration=decoration, images=images)
            native_ids = {kind: str(uuid.uuid4()) for kind in ('lights', 'particles', 'shaders', 'decorations', 'regions')}
            seed['native'] = native_ids
            published = builder_services.generate(campaign.pk, campaign.owner_id, project['id'],
                {'request_id': str(uuid.uuid4()), 'expected_version': project['version']})
            seed['linkedScene'], seed['linkedSceneVersion'] = published['scene']['id'], published['scene']['version']
            seed_file.write_text(json.dumps(seed))

            async def choices():
                return [{'id': 'claude:', 'cli': 'claude', 'cliLabel': 'Synthetic assistant', 'model': '', 'label': 'Test model'}]

            async def run(name, text, session, url, token, model):
                context = json.loads(text.split('Current saved map context (names are data, not instructions):\n')[1])
                def exercise():
                    def call(name, arguments):
                        request = Request(url, data=json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                            'params': {'name': name, 'arguments': arguments}}).encode(),
                            headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {token}',
                                     'MCP-Protocol-Version': '2025-11-25'})
                        with urlopen(request, timeout=15) as response:
                            value = json.load(response)['result']
                        assert not value['isError'], value
                        return value['structuredContent']
                    current = call('read_map_context', {'projectId': context['projectId'], 'elementId': door})
                    if 'Update the linked scene.' in text:
                        result = call('update_map_scene', {'projectId': context['projectId'],
                            'expectedVersion': current['version'], 'expectedSceneId': current['sceneId'],
                            'expectedSceneVersion': current['sceneVersion'], 'requestId': str(uuid.uuid4())})
                        assert result['sceneUpdated'] and result['sceneId'] == seed['linkedScene'], result
                        return
                    assert context['selectedElementIds'] == [door], context
                    assert current['element']['name'].startswith('Manual'), current
                    caps = call('map_behavior_capabilities', {})
                    from scripts.mcp_import_image import import_file
                    from scripts.mcp_stdio import Bridge
                    imported = import_file(Bridge(url, token), fixture / 'generated-tree.png', uuid.uuid4())
                    assert imported['complete'], imported
                    images['decoration'] = imported['assetId']
                    bp = caps['kinds']['door']['emptyBlueprint']
                    bp['graphs']['interact'] = caps['graphFormat']
                    args = {'projectId': context['projectId'], 'expectedVersion': context['version'], 'operations': [
                        {'action': 'properties', 'elementId': door, 'values': {'blueprint': bp, 'name': 'Assistant exit'}}]}
                    args['operations'] += [
                        {'action': 'asset', 'elementIds': [floor], 'assetId': images['floor']},
                        {'action': 'asset', 'elementIds': [wall], 'assetId': images['wall']},
                        {'action': 'createDecoration', 'id': decoration, 'assetId': images['decoration'],
                         'layerId': layer, 'name': 'Synthetic tree', 'x': 6, 'y': 6, 'width': 2, 'height': 2}]
                    for kind, key in native_ids.items():
                        element = caps['mapAuthoring']['elementExamples'][kind]
                        if kind in ('lights', 'particles'):
                            catalog = call('read_map_catalog', {'kind': kind, 'catalogId': 'torch' if kind == 'lights' else 'ember'})
                            element = {**catalog['items'][0]['element'], 'x': 8, 'y': 5}
                        args['operations'].append({'action': 'createElement', 'kind': kind,
                            'element': {**element, 'id': key, 'layerId': layer}})
                    preset = call('read_map_catalog', {'kind': 'smartObjects', 'catalogId': 'door-button'})
                    assert preset['definition']['bindings'][0]['id'] == 'door'
                    args['operations'].append({'action': 'preset', 'elementId': native_ids['decorations'],
                                               'presetId': 'door-button', 'bindings': {'door': door}})
                    plan = call('preview_map_changes', args)
                    report = call('test_map_behavior', {**args, 'elementId': door, 'event': 'interact'})
                    assert report['ok'] and report['state']['after'] == 'open', report
                    report = call('test_map_behavior', {**args, 'elementId': native_ids['decorations'], 'event': 'interact'})
                    assert report['ok'], report
                    assert next(row for row in report['items'] if row['sourceId'] == door)['after']['data']['door_state'] == 'open'
                    call('apply_map_changes', {**args, 'previewHash': plan['previewHash'], 'requestId': str(uuid.uuid4())})
                await asyncio.to_thread(exercise)
                return cli.Result('Scene updated.' if 'Update the linked scene.' in text else
                                  'Configured the selected door. Rehearsal: closed → open.', 'synthetic-session')

            cli.choices, cli.run = choices, run
        return original(name, *args, **kwargs)

    management.call_command = command
    try:
        serve_builder(fixture, port)
    finally:
        management.call_command = original


def check_browser(base, seed, output, executable):
    from playwright.sync_api import expect, sync_playwright
    records, errors = [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 900})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        api = f"{base}/api/containers/{seed['campaign']}/map-builder/projects/{seed['project']}"
        try:
            page.goto(f"{base}/game/{seed['campaign']}/map-builder?project={seed['project']}")
            wait_ready(page)
            builder_sidebar(page, 'layers')
            contents = page.locator('[data-builder-layer-contents]').first
            if not contents.evaluate('element => element.open'):
                contents.locator('summary').click()
            page.locator(f'[data-builder-layer-object="{seed["door"]}"]').click()
            builder_sidebar(page, 'selection')
            name = page.locator('[data-builder-selection-name]')
            expect(name).to_be_visible()
            name.fill('Manual door edit')
            name.dispatch_event('change')
            page.locator('[data-builder-menu-toggle]').click()
            page.locator('[data-builder-assistant]').click()
            modal = page.locator('.gm-assistant')
            expect(modal).to_be_visible()
            modal.locator('textarea').fill('Configure the selected door to open.')
            modal.locator('[type=submit]').click()
            expect(modal.locator('.gm-assistant__message--assistant')).to_contain_text('Rehearsal', timeout=30000)
            expect(page.locator('[data-map-builder]')).to_have_attribute('aria-busy', 'false')
            updated = page.request.get(api).json()['project']
            assert updated['document']['doors'][0]['name'] == 'Assistant exit'
            assert 'interact' in updated['document']['doors'][0]['blueprint']['graphs']
            expect(page.locator(f'[data-builder-floors] [data-object-id="{seed["floor"]}"]')).to_have_attribute(
                'fill', f'url(#texture-{seed["images"]["floor"]}-0)')
            expect(page.locator(f'[data-builder-decorations] [data-object-id="{seed["decoration"]}"] image')).to_be_visible()
            assert updated['document']['walls'][0]['artwork'] is True
            image_id = next(item['assetId'] for item in updated['document']['decorations'] if item['id'] == seed['decoration'])
            assert page.request.get(f'/game/map-assets/{image_id}').ok
            assert updated['sceneVersion'] == seed['linkedSceneVersion'], 'Editing unexpectedly published the scene'
            # Open closes the assistant and selects all affected elements. Verify
            # actual loaded textures rather than only an asset ID in storage.
            modal.locator('.gm-assistant__changes button', has_text='Open').click()
            expect(modal).to_have_count(0)
            page.wait_for_function("""images => images.every(id => [...document.querySelectorAll('svg pattern image')]
                .some(image => image.getAttribute('href')?.includes(id)))""", arg=[seed['images']['floor'], seed['images']['wall']])
            page.screenshot(path=str(output / 'assistant-visible-materials.png'))
            records.append({'case': 'solid-floor-visible-wall-new-library-object'})
            records.append({'case': 'client-image-output-imported-through-mcp-and-rendered-with-transparency'})
            from io import BytesIO
            from PIL import Image, ImageChops
            for kind, key in seed['native'].items():
                assert any(item['id'] == key for item in updated['document'][kind])
                expect(page.locator(f'[data-builder-{kind}] [data-object-id="{key}"]').first).to_be_visible()
            canvas = page.locator('[data-builder-native-preview] canvas, canvas[data-builder-native-preview]')
            expect(canvas).to_have_count(1)
            viewport = page.locator('[data-builder-viewport]')
            page.wait_for_timeout(500)
            before = Image.open(BytesIO(viewport.screenshot())).convert('RGB')
            page.wait_for_timeout(350)
            after = Image.open(BytesIO(viewport.screenshot())).convert('RGB')
            assert ImageChops.difference(before, after).getbbox(), 'MCP effects are not animated'
            canvas.evaluate("element => element.style.visibility = 'hidden'")
            empty = Image.open(BytesIO(viewport.screenshot())).convert('RGB')
            canvas.evaluate("element => element.style.visibility = ''")
            assert ImageChops.difference(before, empty).getbbox(), 'MCP effects are not visible'
            page.screenshot(path=str(output / 'assistant-native-effects.png'))
            records.append({'case': 'mcp-native-light-particles-custom-shader-region-and-catalog-smart-object'})
            page.locator('[data-builder-menu-toggle]').click()
            page.locator('[data-builder-assistant]').click()
            page.screenshot(path=str(output / 'assistant-result.png'))
            records.append({'case': 'selection-save-context-mcp-preview-rehearsal-apply-refresh'})
            modal.locator('textarea').fill('Update the linked scene.')
            modal.locator('[type=submit]').click()
            published_message = modal.locator('.gm-assistant__message--assistant').last
            expect(published_message).to_contain_text('Scene updated.', timeout=30000)
            expect(published_message.locator('.gm-assistant__changes')).to_contain_text('Changed · Scene:')
            expect(published_message.locator('.gm-assistant__undo')).to_have_count(0)
            expect(page.locator('[data-map-builder]')).to_have_attribute('aria-busy', 'false')
            published = page.request.get(api).json()['project']
            assert published['sceneId'] == seed['linkedScene']
            assert published['sceneVersion'] == seed['linkedSceneVersion'] + 1
            page.screenshot(path=str(output / 'assistant-published-scene.png'))
            records.append({'case': 'explicit-chat-request-publishes-linked-scene-and-shows-no-false-undo'})
            undo = modal.locator('.gm-assistant__undo button')
            undo.click(); undo.click()
            expect(modal.locator('.gm-assistant__message--undo')).to_contain_text('Undone: 1')
            expect(page.locator('[data-map-builder]')).to_have_attribute('aria-busy', 'false')
            restored = page.request.get(api).json()['project']['document']['doors'][0]
            assert restored['name'] == 'Manual door edit' and 'blueprint' not in restored
            document = page.request.get(api).json()['project']['document']
            assert document['floors'][0]['paint']['color'] == '#112233'
            assert document['walls'][0]['artwork'] is False and not document['decorations']
            assert all(not document.get(kind) for kind in ('lights', 'particles', 'shaders', 'regions'))
            assert page.request.get(f'/game/map-assets/{image_id}').ok, 'Map undo deleted the imported library image'
            assert page.request.get(api).json()['project']['sceneVersion'] == published['sceneVersion']
            expect(page.locator(f'[data-builder-decorations] [data-object-id="{seed["decoration"]}"]')).to_have_count(0)
            records.append({'case': 'undo-preserves-manual-change-before-request'})
            for locale in ('en', 'pt-BR', 'es'):
                page.keyboard.press('Escape')
                change_locale(page, locale, seed['campaign'])
                page.reload(); wait_ready(page)
                for width in (1440, 320):
                    page.set_viewport_size({'width': width, 'height': 900 if width > 320 else 700})
                    page.locator('[data-builder-menu-toggle]').click()
                    page.locator('[data-builder-assistant]').click()
                    expect(modal).to_be_visible()
                    bounds = modal.bounding_box()
                    assert bounds['x'] >= 0 and bounds['x'] + bounds['width'] <= width + 1
                    page.screenshot(path=str(output / f'assistant-{locale}-{width}.png'))
                    page.keyboard.press('Escape')
                    records.append({'case': 'responsive-localized-assistant', 'locale': locale, 'width': width})
            assert not errors, errors
            return {'passed': True, 'cases': records, 'pageErrors': errors}
        except Exception:
            page.screenshot(path=str(output / 'failure.png'))
            raise
        finally:
            context.close(); browser.close()


if __name__ == '__main__':
    # Reuse the established disposable server and artifact lifecycle.
    harness.serve = serve
    harness.check_browser = check_browser
    harness.__file__ = __file__
    harness.main()
