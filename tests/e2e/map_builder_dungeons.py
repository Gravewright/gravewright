"""Generate procedural maps in the Map Builder of a disposable VTT.

The common browser harness owns its campaign, sessions, database, media, server
and artifacts. Images are synthetic fixtures or credited artwork bundled with the VTT.
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import json
import re

import map_builder_blueprints as harness
from map_builder import MEASURE, builder_category, builder_tool, builder_workspace, change_locale
from map_builder_asset_removal import BuilderReview
from map_builder_reference import close_panel, wait_ready


def texture():
    from PIL import Image, ImageDraw

    image = Image.new('RGB', (128, 128), '#5f6d4e')
    draw = ImageDraw.Draw(image)
    for offset in range(0, 128, 32):
        draw.line((offset, 0, offset, 128), fill='#3f4a33', width=3)
        draw.line((0, offset, 128, offset), fill='#3f4a33', width=3)
    data = BytesIO()
    image.save(data, 'PNG')
    return data.getvalue()


def tree():
    """A transparent, taller-than-wide synthetic tree for the object slots."""
    from PIL import Image, ImageDraw

    image = Image.new('RGBA', (64, 96), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rectangle((28, 60, 36, 95), fill='#5a3d22')
    draw.ellipse((4, 2, 60, 70), fill='#2f6b2a')
    data = BytesIO()
    image.save(data, 'PNG')
    return data.getvalue()


def check_browser(base, seed, output, executable):
    from playwright.sync_api import expect, sync_playwright

    campaign = seed['campaign']
    records, errors, dialogs = [], [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 900})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('dialog', lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
        review = BuilderReview(page, campaign)
        root = page.locator('[data-map-builder]')
        modal = page.locator('[data-builder-dungeon-modal]')
        bar = page.locator('[data-builder-dungeon-bar]')

        def open_modal():
            page.locator('[data-builder-dungeons]').click()
            expect(modal).to_be_visible()
            capacity_ready()
            return modal

        def capacity_ready():
            expect(modal.locator('[data-builder-dungeon-capacity]')).to_have_attribute('data-state', 'ready', timeout=30000)

        def quantity_options(name='rooms'):
            return modal.locator(f'[name={name}] option').evaluate_all('(options) => options.map(option => Number(option.value))')

        def settings(kind='dungeon', columns=36, rows=26, rooms=7, loops=1, seed_text='Synthetic crypt', doors=True,
                     variant=None):
            modal.locator('[name=type]').select_option(kind)
            modal.locator('[name=variant]').select_option(variant or modal.locator('[name=variant] option').first.get_attribute('value'))
            for name, value in (('columns', columns), ('rows', rows), ('seed', seed_text)):
                if modal.locator(f'[name={name}]').is_enabled():  # types disable the settings they ignore
                    modal.locator(f'[name={name}]').fill(str(value))
            capacity_ready()
            for name, value in (('rooms', rooms), ('loops', loops)):
                if modal.locator(f'[name={name}]').is_enabled():
                    modal.locator(f'[name={name}]').select_option(str(value))
                    capacity_ready()
            if modal.locator('[name=doors]').is_enabled() and modal.locator('[name=doors]').is_checked() != doors:
                modal.locator('[name=doors]').click()

        def generate():
            def observe_generation(route):
                expect(modal.locator('[data-builder-dungeon-status]')).to_be_visible()
                expect(modal.locator('[data-builder-dungeon-submit]')).to_be_disabled()
                expect(modal.locator('form')).to_have_attribute('aria-busy', 'true')
                route.fallback()
            page.route('**/dungeons/preview', observe_generation)
            with page.expect_response(lambda response: response.url.endswith('/dungeons/preview')) as preview:
                modal.locator('[data-builder-dungeon-submit]').click()
            page.unroute('**/dungeons/preview', observe_generation)
            return preview.value

        def objects(kind):
            return page.locator(f'[data-builder-{kind}] [data-object-id]').count()

        try:
            page.goto(review.builder); wait_ready(page)
            page.locator('[data-builder-quick-name]').fill('Synthetic procedural crypt')
            page.locator('[data-builder-quick-name]').press('Enter')
            empty = review.save()
            assert not empty['document']['floors'], empty['document']

            # Defaults, keyboard focus and the cave rule are visible before generating.
            open_modal()
            expect(modal.locator('[name=type]')).to_have_value('dungeon')
            expect(modal.locator('[name=variant]')).to_have_value('classic')
            expect(modal.locator('[name=seed]')).to_be_focused()
            seed_before = modal.locator('[name=seed]').input_value()
            modal.locator('[data-builder-dungeon-seed]').click()
            assert modal.locator('[name=seed]').input_value() != seed_before
            kind_select = modal.locator('[name=type]')
            kind_select.select_option('cave')
            expect(modal.locator('[name=doors]')).to_be_disabled()
            expect(modal.locator('[data-builder-dungeon-cave-doors]')).to_have_count(0)
            # Variants rename the slots they change: a volcanic cave's liquid is lava.
            expect(modal.locator('[name=variant] option')).to_have_count(4)
            modal.locator('[name=variant]').select_option('volcanic')
            expect(modal.locator('[data-builder-dungeon-about]')).to_have_count(0)
            expect(modal.locator('[data-builder-dungeon-slot-name]', has_text='Lava')).to_have_count(1)
            kind_select.select_option('dungeon')
            expect(modal.locator('[name=doors]')).to_be_enabled()
            # Every type is offered; each one enables only the settings it uses.
            expect(modal.locator('[name=type] option')).to_have_count(12)
            expect(modal.locator('[data-builder-dungeon-algorithm]')).to_be_hidden()
            kind_select.select_option('labyrinth')
            expect(modal.locator('[data-builder-dungeon-algorithm]')).to_be_visible()
            expect(modal.locator('[data-builder-dungeon-type-hint]')).to_have_count(0)
            kind_select.select_option('forest')
            expect(modal.locator('[name=doors]')).to_be_disabled()
            expect(modal.locator('[name=traps]')).to_be_disabled()
            # A forest offers its own object slots: trees, bushes, rocks, slopes, logs, flowers...
            for slot in ('ground', 'path', 'water', 'tree', 'bush', 'rock', 'slope', 'log', 'stump', 'flower', 'reed'):
                expect(modal.locator(f'[data-builder-dungeon-material={slot}]')).to_have_count(1)
            expect(modal.locator('[data-builder-dungeon-material=door]')).to_have_count(0)
            # Objects start unchecked; optional surfaces start checked; structural ones have no checkbox.
            expect(modal.locator('[data-builder-dungeon-include=tree]')).not_to_be_checked()
            expect(modal.locator('[data-builder-dungeon-material=tree]')).to_be_disabled()
            expect(modal.locator('[data-builder-dungeon-include=thicket]')).to_be_checked()
            expect(modal.locator('[data-builder-dungeon-include=ground]')).to_have_count(0)
            # A checked object needs art before the form generates.
            modal.locator('[data-builder-dungeon-include=rock]').check()
            expect(modal.locator('[data-builder-dungeon-material=rock]')).to_be_enabled()
            modal.locator('[data-builder-dungeon-submit]').click()
            expect(modal.locator('[role=alert]')).to_have_text('Choose an image or a family for Rocks, or uncheck it.')
            modal.locator('[data-builder-dungeon-include=rock]').uncheck()
            modal.locator('.map-builder-dungeon__materials').scroll_into_view_if_needed()
            page.screenshot(path=str(output / 'dungeon-modal-forest-slots-1440.png'))
            kind_select.select_option('world')
            for name in ('rooms', 'loops', 'doors', 'traps', 'lighting', 'entrance', 'dryRoutes', 'waterCrossings'):
                expect(modal.locator(f'[name={name}]')).to_be_disabled()
                expect(modal.locator(f'[name={name}]')).to_be_hidden()
            expect(modal.locator('[data-builder-dungeon-cave-doors]')).to_have_count(0)
            expect(modal.locator('[data-builder-dungeon-type-hint]')).to_have_count(0)
            expect(modal.locator('[data-builder-dungeon-crossings-hint]')).to_be_hidden()
            expect(modal.locator('[name=loops]')).to_be_disabled()
            kind_select.select_option('puzzle')
            expect(modal.locator('[name=doors]')).to_be_checked()
            expect(modal.locator('[name=traps]')).not_to_be_checked()
            for name in ('doors', 'traps'):
                expect(modal.locator(f'[name={name}]')).to_be_enabled()
            kind_select.select_option('castle')
            capacity_ready()
            expect(modal.locator('[name=rooms] option').first).to_have_attribute('value', '1')
            expect(modal.locator('[name=traps]')).not_to_be_checked()
            kind_select.select_option('dungeon')
            expect(modal.locator('[name=rooms]')).to_be_visible()
            expect(modal.locator('[name=doors]')).to_be_checked()
            # Invalid dimensions cannot submit a stale quantity from the previous map size.
            modal.locator('[name=columns]').fill('3')
            expect(modal.locator('[data-builder-dungeon-capacity]')).to_have_attribute('data-state', 'invalid')
            expect(modal.locator('[data-builder-dungeon-submit]')).to_be_disabled()
            modal.locator('[name=columns]').fill('36')
            capacity_ready()
            expect(modal.locator('[data-builder-dungeon-submit]')).to_be_enabled()
            expect(modal.locator('[name=backgroundColor]')).to_be_disabled()
            modal.locator('[name=themeBackground]').uncheck()
            modal.locator('[name=backgroundColor]').fill('#24314a')
            expect(modal.locator('[name=backgroundColor]')).to_be_enabled()
            # Only the sewer variant uses the dungeon's liquid slot.
            expect(modal.locator('[data-builder-dungeon-material=water]')).to_have_count(0)
            for slot in ('floor', 'wall', 'door', 'column', 'barrel', 'chest', 'brazier', 'web'):
                expect(modal.locator(f'[data-builder-dungeon-material={slot}]')).to_have_value('')
            metrics = modal.evaluate(MEASURE)
            assert not metrics['tiny'] and not metrics['overflow'], metrics
            page.screenshot(path=str(output / 'dungeon-modal-en-1440.png'))
            page.keyboard.press('Escape'); expect(modal).to_have_count(0)
            records.append({'case': 'modal-defaults-random-seed-and-cave-doors'})

            # Quantity selectors offer the supported range, clamp on resize and refresh for type/variant.
            open_modal(); settings(kind='dungeon', variant='prison', columns=36, rows=26, rooms=5, loops=0)
            expect(modal.locator('select[name=rooms]')).to_be_visible()
            delayed = []
            def delay_old_capacity(route):
                if route.request.post_data_json.get('columns') == 35:
                    delayed.append(route)
                else:
                    route.continue_()
            page.route('**/dungeons/capacity', delay_old_capacity)
            with page.expect_request(lambda request: request.url.endswith('/dungeons/capacity')
                                     and request.post_data_json.get('columns') == 35):
                modal.locator('[name=columns]').fill('35')
            expect(modal.locator('[data-builder-dungeon-capacity]')).to_have_attribute('data-state', 'loading')
            expect(modal.locator('[data-builder-dungeon-submit]')).to_be_disabled()
            modal.locator('[name=columns]').fill('15')
            modal.locator('[name=rows]').fill('15')
            capacity_ready()
            small_options = quantity_options()
            assert small_options == list(range(1, max(small_options) + 1)), small_options
            assert max(small_options) < 5, small_options
            assert len(delayed) == 1
            # Even if an old response arrives late, it cannot restore the larger map's range.
            delayed[0].fulfill(status=200, content_type='application/json', body=json.dumps({
                'rooms': {'min': 1, 'max': 32}, 'loops': {'min': 0, 'max': 8}}))
            page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
            assert quantity_options() == small_options
            page.unroute('**/dungeons/capacity', delay_old_capacity)
            expect(modal.locator('[name=rooms]')).to_have_value(str(max(small_options)))
            expect(modal.locator('[name=rooms] option[value="5"]')).to_have_count(0)
            modal.locator('[name=rooms]').select_option(str(max(small_options)))
            page.screenshot(path=str(output / 'prison-15x15-quantity-options.png'))
            response = generate()
            assert response.ok, response.text()
            assert response.json()['report']['rooms'] == max(small_options)
            page.locator('[data-builder-dungeon-discard]').click()
            open_modal(); settings(kind='dungeon', variant='prison', columns=15, rows=15, rooms=1, loops=0)
            assert quantity_options('loops') == [0]
            response = generate()
            assert response.ok, response.text()
            assert response.json()['report']['rooms'] == 1
            page.locator('[data-builder-dungeon-discard]').click()
            open_modal()
            with page.expect_response(lambda response: response.url.endswith('/dungeons/capacity')
                                      and response.request.post_data_json.get('variant') == 'classic') as classic_capacity:
                modal.locator('[name=variant]').select_option('classic')
            assert classic_capacity.value.ok, classic_capacity.value.text()
            capacity_ready()
            expected_max = classic_capacity.value.json()['rooms']['max']
            assert quantity_options() == list(range(1, expected_max + 1))
            with page.expect_response(lambda response: response.url.endswith('/dungeons/capacity')
                                      and response.request.post_data_json.get('type') == 'cave') as cave_capacity:
                modal.locator('[name=type]').select_option('cave')
            assert cave_capacity.value.ok, cave_capacity.value.text()
            capacity_ready()
            assert max(quantity_options()) == cave_capacity.value.json()['rooms']['max']
            # A failed capacity lookup must never leave a stale usable Generate button.
            failures = []
            def fail_capacity_once(route):
                failures.append(route.request.url)
                if len(failures) == 1:
                    route.fulfill(status=503, content_type='application/json', body=json.dumps({'error': 'Synthetic capacity unavailable'}))
                else:
                    route.continue_()
            page.route('**/dungeons/capacity', fail_capacity_once)
            modal.locator('[name=columns]').fill('16')
            expect(modal.locator('[data-builder-dungeon-capacity]')).to_have_attribute('data-state', 'error')
            expect(modal.locator('[data-builder-dungeon-submit]')).to_be_disabled()
            expect(modal.locator('[name=rooms]')).to_be_disabled()
            expect(modal.locator('[data-builder-dungeon-capacity-retry]')).to_be_visible()
            modal.locator('[data-builder-dungeon-capacity-retry]').click()
            capacity_ready()
            expect(modal.locator('[data-builder-dungeon-submit]')).to_be_enabled()
            expect(modal.locator('[data-builder-dungeon-capacity-retry]')).to_be_hidden()
            assert len(failures) == 2
            page.unroute('**/dungeons/capacity', fail_capacity_once)
            modal.locator('[name=type]').select_option('world')
            for name in ('rooms', 'loops'):
                expect(modal.locator(f'[name={name}]')).to_be_hidden()
                expect(modal.locator(f'[name={name}]')).to_be_disabled()
            modal.locator('[data-builder-dungeon-cancel]').click()
            records.append({'case': 'quantity-options-clamp-and-refresh-prison-15x15-max-and-single-room',
                            'prisonOptions': small_options, 'classicMax': expected_max})

            # A preview shows the generated map with editing paused and writes nothing.
            open_modal(); settings()
            modal.locator('[name=traps]').check()
            response = generate()
            assert response.ok, response.text()
            report = response.json()['report']
            expect(modal).to_have_count(0)
            expect(bar).to_be_visible()
            expect(page.locator('[data-builder-dungeon-summary]')).to_contain_text(f"{report['rooms']} rooms")
            expect(root).to_have_class(re.compile('is-preview'))
            assert objects('walls') > 20 and objects('doors') == report['doors'] > 0
            expect(page.locator('[data-builder-quick-tool=paint]')).to_be_disabled()
            assert review.save()['document'] == empty['document'], 'A preview must not change the project.'
            page.screenshot(path=str(output / 'dungeon-preview-1440.png'))
            page.locator('[data-builder-dungeon-discard]').click()
            expect(bar).to_be_hidden()
            expect(root).not_to_have_class(re.compile('is-preview'))
            assert objects('walls') == 0
            records.append({'case': 'preview-pauses-editing-and-discard-restores-the-project', 'report': report})

            # Generate another changes the seed; Settings reopens the same values; Apply is one undo step.
            open_modal(); settings(kind='hybrid', seed_text='Synthetic passages')
            modal.locator('[name=themeBackground]').uncheck()
            modal.locator('[name=backgroundColor]').fill('#24314a')
            colored = generate()
            assert colored.ok, colored.text()
            assert colored.json()['document']['background'] == '#24314a'
            first = page.locator('[data-builder-dungeon-summary]').text_content()
            with page.expect_response(lambda response: response.url.endswith('/dungeons/preview')) as again:
                page.locator('[data-builder-dungeon-reroll]').click()
            assert again.value.ok
            assert again.value.json()['document']['background'] == '#24314a'
            assert again.value.json()['report']['seed'] != 'Synthetic passages'
            page.locator('[data-builder-dungeon-settings]').click()
            expect(modal).to_be_visible()
            expect(modal.locator('[name=type]')).to_have_value('hybrid')
            expect(modal.locator('[name=backgroundColor]')).to_have_value('#24314a')
            expect(modal.locator('[name=themeBackground]')).not_to_be_checked()
            expect(modal.locator('[name=seed]')).to_have_value(again.value.json()['report']['seed'])
            modal.locator('[data-builder-dungeon-cancel]').click()
            expect(bar).to_be_visible()
            page.locator('[data-builder-dungeon-apply]').click()
            expect(bar).to_be_hidden()
            applied = review.save()['document']
            assert applied['procedural']['recipe']['type'] == 'hybrid' and len(applied['procedural']['rooms']) == 7
            assert applied['name'] == 'Synthetic procedural crypt'
            assert applied['background'] == applied['procedural']['recipe']['backgroundColor'] == '#24314a'
            assert [layer['name'] for layer in applied['layers']][:2] == ['Floors', 'Walls and doors']
            page.locator('[data-builder-undo]').click()
            assert review.save()['document'] == empty['document']
            page.locator('[data-builder-redo]').click()
            assert review.save()['document'] == applied
            assert first
            records.append({'case': 'reroll-settings-apply-and-undo-redo', 'rooms': len(applied['procedural']['rooms'])})

            # Option B: an image uploaded inside the modal becomes the floor material.
            open_modal()
            with page.expect_response(lambda response: '/library/upload' in response.url) as uploaded:
                modal.locator('[data-builder-dungeon-upload=floor]').set_input_files({
                    'name': 'Synthetic crypt floor.png', 'mimeType': 'image/png', 'buffer': texture()})
            assert uploaded.value.status == 201, uploaded.value.text()
            asset = uploaded.value.json()['id']
            expect(modal.locator('[data-builder-dungeon-material=floor]')).to_have_value(asset)
            expect(modal.locator('[data-builder-dungeon-replace]')).to_be_visible()
            settings(kind='cave', rooms=6, seed_text='Synthetic grotto')
            assert generate().ok
            page.locator('[data-builder-dungeon-apply]').click()
            cave = review.save()['document']
            # The cave floor takes the image; pools and rocks keep their own default paint.
            assert {row['assetId'] for row in cave['floors'] if row.get('name') == 'Cave'} == {asset}, cave['floors']
            assert {row['assetId'] for row in cave['walls']} == {None} and not cave['doors']
            assert any(entry['assetId'] == asset and entry['role'] == 'floor' for entry in cave['assets'])
            page.screenshot(path=str(output / 'dungeon-cave-applied-1440.png'))
            records.append({'case': 'uploaded-floor-image-is-used-and-other-slots-keep-the-default'})

            # An object slot: a tree uploaded in the forest's Trees slot is placed as decorations.
            open_modal(); settings(kind='forest', columns=48, rows=36, rooms=6, seed_text='Synthetic grove', variant='autumn')
            with page.expect_response(lambda response: '/library/upload' in response.url) as uploaded:
                modal.locator('[data-builder-dungeon-upload=tree]').set_input_files({
                    'name': 'Synthetic oak.png', 'mimeType': 'image/png', 'buffer': tree()})
            assert uploaded.value.status == 201, uploaded.value.text()
            oak = uploaded.value.json()['id']
            expect(modal.locator('[data-builder-dungeon-material=tree]')).to_have_value(oak)
            expect(modal.locator('[data-builder-dungeon-include=tree]')).to_be_checked()
            response = generate()
            assert response.ok, response.text()
            grove = response.json()['document']
            oaks = [row for row in grove['decorations'] if row['assetId'] == oak]
            assert oaks and all(abs(row['width'] / row['height'] - 64 / 96) < 1e-3 for row in oaks), grove['decorations'][:3]
            assert grove['procedural']['recipe']['variant'] == 'autumn'
            expect(page.locator('[data-builder-decorations] [data-object-id]')).to_have_count(len(grove['decorations']))
            page.screenshot(path=str(output / 'dungeon-forest-objects-1440.png'))
            page.locator('[data-builder-dungeon-apply]').click()
            applied_grove = review.save()['document']
            assert any(entry['assetId'] == oak and entry['role'] == 'decoration' for entry in applied_grove['assets'])
            assert 'Objects' in [layer['name'] for layer in applied_grove['layers']]
            records.append({'case': 'uploaded-tree-fills-the-forest-object-slot', 'trees': len(oaks)})

            # A puzzle lists its solution; its plates, traps and locked doors are applied with the map.
            open_modal(); settings(kind='puzzle', columns=40, rows=30, rooms=9, loops=2, seed_text='Synthetic vault')
            modal.locator('[name=traps]').check()
            response = generate()
            assert response.ok, response.text()
            report = response.json()['report']
            assert report['locks'] and report['traps'] and report['walkthrough'], report
            expect(page.locator('[data-builder-dungeon-summary]')).to_contain_text('Step 1: the pressure plate in')
            page.screenshot(path=str(output / 'dungeon-puzzle-preview-1440.png'))
            page.locator('[data-builder-dungeon-apply]').click()
            puzzle = review.save()['document']
            locked = [door for door in puzzle['doors'] if door['state'] == 'locked']
            assert locked and all(door['interactionEnabled'] is False for door in locked), puzzle['doors']
            assert len(puzzle['regions']) == len(report['walkthrough']) + report['traps'] + sum(
                region['name'].startswith('Shortcut') for region in puzzle['regions']), puzzle['regions']
            assert 'Mechanisms' in [layer['name'] for layer in puzzle['layers']]
            records.append({'case': 'puzzle-solution-mechanisms-and-locked-doors', 'report': report})

            # Open maps: a city, a forest and a world map preview with their own painted areas.
            for kind, columns, rows in (('city', 50, 40), ('forest', 48, 36), ('castle', 40, 32), ('world', 60, 45)):
                open_modal(); settings(kind=kind, columns=columns, rows=rows, rooms=6, seed_text=f'Synthetic {kind}')
                # Default materials let each type paint its own areas; objects stay out without art.
                objects = modal.locator('[data-builder-dungeon-slots=objects] [data-builder-dungeon-include]:checked')
                while objects.count():
                    objects.first.uncheck()
                materials = modal.locator('[data-builder-dungeon-material]:enabled')
                for index in range(materials.count()):
                    materials.nth(index).select_option('')
                response = generate()
                assert response.ok, (kind, response.text())
                generated = response.json()['document']
                assert any((row.get('paint') or {}).get('color') for row in generated['floors']), kind
                page.screenshot(path=str(output / f'dungeon-{kind}-preview-1440.png'))
                page.locator('[data-builder-dungeon-discard]').click()
                expect(bar).to_be_hidden()
                records.append({'case': f'{kind}-preview', 'rooms': response.json()['report']['rooms']})

            # A forest has a real ground surface even with no artwork; choosing
            # bundled overhead trees spreads them across that complete terrain.
            for textured in (False, True):
                open_modal(); settings(kind='forest', variant='temperate', columns=48, rows=36,
                                       rooms=6, loops=1, seed_text='forest-audit-0')
                modal.locator('[name=themeBackground]').check()
                modal.locator('[name=lighting]').select_option('none')
                modal.locator('[data-builder-dungeon-include=water]').check()
                modal.locator('[name=waterPercent]').fill('15')
                materials = modal.locator('[data-builder-dungeon-material]:enabled')
                for index in range(materials.count()):
                    materials.nth(index).select_option('')
                selected = {}
                if textured:
                    artwork = Path(__file__).resolve().parents[2] / 'gravewright/maps/static/gravewright_maps/builder/bundled-assets'
                    for slot, filename in (('ground', 'polyhaven-textures/forrest-ground-01.jpg'),
                                           ('tree', 'prime8-trees/tree-00.png')):
                        with page.expect_response(lambda response: '/library/upload' in response.url) as uploaded:
                            modal.locator(f'[data-builder-dungeon-upload={slot}]').set_input_files(str(artwork / filename))
                        assert uploaded.value.status == 201, uploaded.value.text()
                        selected[slot] = uploaded.value.json()['id']
                        expect(modal.locator(f'[data-builder-dungeon-material={slot}]')).to_have_value(selected[slot])
                response = generate()
                assert response.ok, response.text()
                generated = response.json()['document']
                assert abs(response.json()['report']['waterPercent'] - 15) < .5
                ground = [row for row in generated['floors'] if row.get('name') == 'Forest']
                assert any(row['x'] == row['y'] == 0 and row['width'] == 48 and row['height'] == 36
                           and not row.get('shape') for row in ground), ground
                if textured:
                    assert all(row['assetId'] == selected['ground'] for row in ground)
                    trees = [row for row in generated['decorations'] if row['assetId'] == selected['tree']]
                    assert {(int(row['x'] + row['width'] / 2 >= 24), int(row['y'] + row['height'] / 2 >= 18))
                            for row in trees} == {(0, 0), (0, 1), (1, 0), (1, 1)}
                else:
                    assert all(row['paint']['color'] == '#3d5230' for row in ground)
                page.screenshot(path=str(output / f'forest-full-grid-{"textured" if textured else "painted"}-1440.png'))
                page.locator('[data-builder-dungeon-apply]').click()
                saved_forest = review.save()['document']
                page.reload(); wait_ready(page)
                reopened = review.save()['document']
                assert reopened['floors'] == saved_forest['floors']
                assert reopened['decorations'] == saved_forest['decorations']
                records.append({'case': f'forest-full-grid-{"textured" if textured else "painted"}-save-reopen'})

            # City previews retain connected approaches and detailed overhead
            # roofs when saved, including the harbor's raised piers.
            for variant in ('medieval', 'desert', 'port', 'winter'):
                columns, rows, count = (50, 40, 8) if variant == 'port' else (30, 30, 9)
                open_modal(); settings(kind='city', variant=variant, columns=columns, rows=rows,
                                       rooms=count, loops=0, seed_text='city-audit-0')
                modal.locator('[name=themeBackground]').check()
                modal.locator('[name=lighting]').select_option('sparse')
                objects = modal.locator('[data-builder-dungeon-slots=objects] [data-builder-dungeon-include]:checked')
                while objects.count():
                    objects.first.uncheck()
                if variant == 'port':
                    modal.locator('[data-builder-dungeon-include=water]').check()
                    modal.locator('[name=waterPercent]').fill('')
                materials = modal.locator('[data-builder-dungeon-material]:enabled')
                for index in range(materials.count()):
                    materials.nth(index).select_option('')
                response = generate()
                assert response.ok, (variant, response.text())
                generated = response.json()['document']
                assert response.json()['report']['rooms'] == count
                assert len({row.get('paint', {}).get('color') for row in generated['floors']}) > 4
                if variant == 'port':
                    assert any(row.get('name') == 'Docks' for row in generated['floors'])
                page.screenshot(path=str(output / f'city-{variant}-streets-roofs-1440.png'))
                page.locator('[data-builder-dungeon-apply]').click()
                saved_city = review.save()['document']
                page.reload(); wait_ready(page)
                reopened = review.save()['document']
                assert reopened['floors'] == saved_city['floors']
                assert reopened['walls'] == saved_city['walls']
                records.append({'case': f'city-{variant}-preview-apply-save-reopen'})

            # Dense volcanic caves use one curved boundary for floor, lava and
            # walls even when the requested liquid covers every available cell.
            open_modal(); settings(kind='cave', variant='volcanic', columns=30, rows=30,
                                   rooms=9, loops=2, seed_text='cave-review')
            modal.locator('[name=themeBackground]').uncheck()
            modal.locator('[name=backgroundColor]').fill('#24314a')
            modal.locator('[data-builder-dungeon-include=water]').check()
            modal.locator('[name=waterPercent]').fill('100')
            modal.locator('[name=waterBanks]').check()
            modal.locator('[name=waterDepth]').check()
            modal.locator('[name=dryRoutes]').uncheck()
            materials = modal.locator('[data-builder-dungeon-material]:enabled')
            for index in range(materials.count()):
                materials.nth(index).select_option('')
            response = generate()
            assert response.ok, response.text()
            assert response.json()['report']['rooms'] == 9
            assert 0 < response.json()['report']['waterPercent'] < 100
            capacity_warning = next(warning for warning in response.json()['report']['warnings']
                                    if 'Water is limited' in warning['template'])
            assert capacity_warning['params']['percent'] == response.json()['report']['waterPercent']
            page.screenshot(path=str(output / 'cave-volcanic-contours-1440.png'))
            page.locator('[data-builder-dungeon-apply]').click()
            volcanic = review.save()['document']
            page.reload(); wait_ready(page)
            assert review.save()['document']['floors'] == volcanic['floors']
            records.append({'case': 'dense-volcanic-cave-curved-liquid-preview-apply-save-and-reload'})

            # Curved room approaches remain closed at their wall joins after
            # the public preview, application and project serialization.
            open_modal(); settings(kind='dungeon', variant='classic', columns=30, rows=30,
                                   rooms=5, loops=1, doors=False, seed_text='round rooms')
            modal.locator('[name=entrance]').select_option('none')
            response = generate()
            assert response.ok, response.text()
            generated = response.json()['document']
            assert any(len(contour) > 20 for row in generated['floors']
                       for contour in row.get('shape', {}).get('contours', []))
            assert not generated['doors']
            for wall in generated['walls']:
                for x, y in ((wall['x1'], wall['y1']), (wall['x2'], wall['y2'])):
                    def touches(other):
                        dx, dy = other['x2'] - other['x1'], other['y2'] - other['y1']
                        t = ((x - other['x1']) * dx + (y - other['y1']) * dy) / (dx * dx + dy * dy)
                        return (-1e-5 <= t <= 1 + 1e-5 and
                                abs(other['x1'] + t * dx - x) < 1e-4 and
                                abs(other['y1'] + t * dy - y) < 1e-4)
                    assert any(other['id'] != wall['id'] and touches(other) for other in generated['walls']), wall
            page.screenshot(path=str(output / 'circular-room-corridor-joins-1440.png'))
            page.locator('[data-builder-dungeon-apply]').click()
            curved = review.save()['document']
            page.reload(); wait_ready(page)
            reopened = review.save()['document']
            assert reopened['walls'] == curved['walls']
            assert reopened['floors'] == curved['floors']
            records.append({'case': 'curved-room-continuous-walls-preview-apply-save-reopen'})

            # Optional surfaces, water target, exterior opening and disabling every extra.
            open_modal(); settings(kind='forest', columns=48, rows=36, rooms=6)
            expect(modal.locator('[data-builder-dungeon-entrance]')).to_be_hidden()
            modal.locator('[name=waterPercent]').fill('35')
            response = generate()
            assert response.ok, response.text()
            assert abs(response.json()['report']['waterPercent'] - 35) < .1
            expect(page.locator('[data-builder-dungeon-summary]')).to_contain_text('Water coverage:')
            page.locator('[data-builder-dungeon-settings]').click()
            expect(modal.locator('[name=waterPercent]')).to_have_value('35')
            expect(modal.locator('[name=waterBanks]')).to_be_checked()
            expect(modal.locator('[name=waterDepth]')).to_be_checked()
            modal.locator('[name=waterCrossings]').select_option('bridge')
            modal.locator('[name=waterPercent]').fill('70')
            response = generate()
            assert response.ok, response.text()
            assert response.json()['report']['crossings'] > 0
            assert any(floor.get('name', '').startswith('Bridge ') for floor in response.json()['document']['floors'])
            page.screenshot(path=str(output / 'water-bridges-natural.png'))
            page.locator('[data-builder-dungeon-apply]').click()
            bridge_map = review.save()['document']
            assert bridge_map['procedural']['recipe']['waterCrossings'] == 'bridge'
            page.reload(); wait_ready(page)
            assert review.save()['document'] == bridge_map
            open_modal(); settings(kind='forest', columns=48, rows=36, rooms=6)
            modal.locator('[name=waterPercent]').fill('100')
            modal.locator('[name=dryRoutes]').check()
            response = generate()
            assert response.ok, response.text()
            assert response.json()['report']['waterPercent'] < 100
            assert response.json()['report']['dryRouteCells'] > 0
            page.screenshot(path=str(output / 'water-dry-routes.png'))
            page.locator('[data-builder-dungeon-settings]').click()
            modal.locator('[data-builder-dungeon-include=water]').uncheck()
            expect(modal.locator('[name=waterPercent]')).to_be_disabled()
            response = generate()
            assert response.ok and response.json()['report']['waterPercent'] == 0
            page.locator('[data-builder-dungeon-discard]').click()
            open_modal(); settings(kind='dungeon', columns=40, rows=30, rooms=7)
            modal.locator('[name=entrance]').select_option('north')
            expect(modal.locator('[name=entranceStyle]')).to_be_enabled()
            modal.locator('[name=entranceStyle]').select_option('stairs')
            response = generate()
            assert response.ok, response.text()
            assert response.json()['report']['entrance']['side'] == 'north'
            assert response.json()['report']['entrance']['style'] == 'stairs'
            assert response.json()['report']['entrance']['path'][-1][1] == 0
            assert any(floor.get('name') == 'Entrance approach' for floor in response.json()['document']['floors'])
            page.screenshot(path=str(output / 'dungeon-entrance-north.png'))
            page.locator('[data-builder-dungeon-settings]').click()
            modal.locator('[data-builder-dungeon-basic]').click()
            expect(modal.locator('[name=lighting]')).to_have_value('none')
            expect(modal.locator('[name=entrance]')).to_be_disabled()
            response = generate()
            assert response.ok, response.text()
            bare = response.json()['document']
            assert bare['floors']
            assert all(not bare[key] for key in ('walls', 'doors', 'lights', 'regions', 'decorations'))
            page.locator('[data-builder-dungeon-apply]').click()
            saved = review.save()['document']
            page.reload(); wait_ready(page)
            assert review.save()['document'] == saved
            open_modal()
            expect(modal.locator('[name=backgroundColor]')).to_have_value('#24314a')
            expect(modal.locator('[name=themeBackground]')).not_to_be_checked()
            expect(modal.locator('[data-builder-dungeon-include=wall]')).not_to_be_checked()
            modal.locator('[data-builder-dungeon-cancel]').click()
            records.append({'case': 'optional-surfaces-water-entrance-base-only-save-reload'})

            # Diagnostics are translated with their numbers and keep the modal open.
            change_locale(page, 'pt-BR', campaign)
            page.reload(); wait_ready(page)
            open_modal(); settings(columns=20, rows=20, rooms=1, loops=0)
            # Server diagnostics remain useful if a request still fails after choosing a supported quantity.
            def reject_preview(route):
                route.fulfill(status=400, content_type='application/json', body=json.dumps({
                    'template': '{rooms} rooms do not fit in a {columns} × {rows} map. Use fewer rooms or a larger map.',
                    'params': {'rooms': 8, 'columns': 20, 'rows': 20}}))
            page.route('**/dungeons/preview', reject_preview)
            response = generate()
            page.unroute('**/dungeons/preview', reject_preview)
            assert response.status == 400
            expect(modal.locator('[role=alert]')).to_have_text('Não foi possível gerar o mapa: 8 salas não cabem num mapa de 20 × 20. Use menos salas ou um mapa maior.')
            expect(modal).to_be_visible()
            page.screenshot(path=str(output / 'dungeon-diagnostic-pt-BR.png'))
            modal.locator('[data-builder-dungeon-cancel]').click()
            records.append({'case': 'translated-diagnostic-with-numbers'})

            for locale in ('en', 'pt-BR', 'es'):
                change_locale(page, locale, campaign)
                for width, height in ((1440, 900), (390, 844), (320, 700)):
                    page.set_viewport_size({'width': width, 'height': height})
                    page.reload(); wait_ready(page)
                    expect(page.locator('[data-builder-dungeons]')).to_be_visible()
                    open_modal()
                    expect(modal.locator('#builder-dungeon-title')).to_have_text({
                        'en': 'Procedural maps', 'pt-BR': 'Mapas Procedurais', 'es': 'Mapas procedurales'}[locale])
                    metrics = modal.evaluate(MEASURE)
                    assert not metrics['tiny'] and not metrics['overflow'], (locale, width, metrics)
                    page.screenshot(path=str(output / f'dungeon-modal-{locale}-{width}.png'))
                    modal.locator('[name=entrance]').scroll_into_view_if_needed()
                    page.screenshot(path=str(output / f'dungeon-options-{locale}-{width}.png'))
                    modal.locator('[name=type]').select_option('forest')
                    modal.locator('[name=waterPercent]').scroll_into_view_if_needed()
                    expect(modal.locator('[data-builder-dungeon-water]')).to_contain_text({
                        'en': 'Water coverage (%)', 'pt-BR': 'Cobertura de água (%)', 'es': 'Cobertura de agua (%)'}[locale])
                    water_metrics = modal.evaluate(MEASURE)
                    assert not water_metrics['tiny'] and not water_metrics['overflow'], (locale, width, water_metrics)
                    modal.locator('[name=waterCrossings]').scroll_into_view_if_needed()
                    page.screenshot(path=str(output / f'dungeon-water-options-{locale}-{width}.png'))
                    modal.locator('[name=type]').select_option('world')
                    expect(modal.locator('[name=rooms]')).to_be_hidden()
                    expect(modal.locator('[name=loops]')).to_be_hidden()
                    modal.locator('[name=backgroundColor]').scroll_into_view_if_needed()
                    world_metrics = modal.evaluate(MEASURE)
                    assert not world_metrics['tiny'] and not world_metrics['overflow'], (locale, width, world_metrics)
                    page.screenshot(path=str(output / f'world-options-{locale}-{width}.png'))
                    settings(columns=30, rows=24, rooms=5, seed_text='Synthetic layout check')
                    assert generate().ok
                    expect(bar).to_be_visible()
                    page_metrics = root.evaluate(MEASURE)
                    assert not page_metrics['tiny'] and not page_metrics['overflow'], (locale, width, page_metrics)
                    page.screenshot(path=str(output / f'dungeon-preview-{locale}-{width}.png'))
                    page.locator('[data-builder-dungeon-discard]').click()
                    records.append({'case': 'localized-responsive-modal-and-preview', 'locale': locale, 'width': width})
            change_locale(page, 'en', campaign)
            page.set_viewport_size({'width': 1440, 'height': 900})
            page.reload(); wait_ready(page)
            open_modal(); settings(kind='dungeon', columns=30, rows=24, rooms=3, loops=0,
                                   seed_text='Synthetic complete map lifecycle')
            assert generate().ok
            page.locator('[data-builder-dungeon-apply]').click()
            generated = review.save()['document']

            # Edit the generated map through ordinary tools, then persist its scene twice.
            builder_tool(page, 'wall')
            review.stroke((1, 1), (5, 1))
            with_wall = review.save()['document']
            added_wall, = [wall for wall in with_wall['walls']
                           if wall['id'] not in {old['id'] for old in generated['walls']}]
            builder_tool(page, 'select')
            review.stroke((2, 1), (2, 1))
            endpoint = page.locator('[data-builder-wall-handle][data-wall-endpoint=end]')
            expect(endpoint).to_be_visible()
            endpoint.focus(); page.keyboard.press('ArrowRight')
            edited_wall = review.save()['document']
            assert next(w for w in edited_wall['walls'] if w['id'] == added_wall['id'])['x2'] == 6
            builder_category(page, 'decoration')
            page.locator('[data-builder-empty-object]:visible').click()
            review.stroke((2, 3), (3, 4))
            edited = review.save()
            assert len(edited['document']['decorations']) == len(edited_wall['decorations']) + 1
            page.locator('[data-builder-undo]').click()
            assert review.save()['document'] == edited_wall
            page.locator('[data-builder-redo]').click()
            assert review.save()['document'] == edited['document']
            page.reload(); wait_ready(page)
            assert review.save()['document'] == edited['document']
            close_panel(page)
            with page.expect_response(lambda response: response.request.method == 'POST'
                                      and response.url.endswith('/generate')) as scene_response:
                page.locator('[data-builder-generate]').click()
            assert scene_response.value.ok, scene_response.value.text()
            page.wait_for_url(f'{base}/game/{campaign}')
            linked = review.project(edited['id'])
            assert linked['sceneId'] and linked['canUpdate']
            page.goto(review.builder + '?project=' + linked['id']); wait_ready(page)
            assert review.save()['document'] == edited['document']
            page.locator('[data-builder-quick-name]').fill('Synthetic updated procedural scene')
            page.locator('[data-builder-quick-name]').press('Enter')
            review.save(); close_panel(page)
            with page.expect_response(lambda response: response.request.method == 'POST'
                                      and response.url.endswith('/update')) as updated_response:
                page.locator('[data-builder-generate]').click()
            assert updated_response.value.ok, updated_response.value.text()
            page.wait_for_url(f'{base}/game/{campaign}')
            updated = review.project(linked['id'])
            assert updated['sceneId'] == linked['sceneId']
            assert updated['sceneVersion'] > linked['sceneVersion']
            page.goto(review.builder + '?project=' + linked['id']); wait_ready(page)
            final = review.save()['document']
            assert final['name'] == 'Synthetic updated procedural scene'
            assert final['walls'] == edited['document']['walls']
            assert final['decorations'] == edited['document']['decorations']
            page.screenshot(path=str(output / 'procedural-edited-linked-scene.png'))
            records.append({'case': 'generate-edit-wall-add-object-undo-redo-save-reopen-generate-scene-update-reopen',
                            'sceneId': linked['sceneId']})
        except Exception:
            page.screenshot(path=str(output / 'failure.png'), full_page=True)
            raise
        finally:
            context.close(); browser.close()
    assert not errors, errors
    assert not dialogs, dialogs
    return {'passed': True, 'cases': records, 'pageErrors': errors, 'nativeDialogs': dialogs,
            'assets': 'Synthetic fixtures and bundled Poly Haven ground / Prime8 overhead tree artwork in a disposable campaign.'}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
