"""Manual rooms through real controls, isolated storage and campaign APIs.

Check closed geometry, materials, preview cancellation, history and persistence.
The shared fixture installs synthetic Translator catalogs and no operator data.
"""
from __future__ import annotations

from collections import Counter
import math
import os
import tempfile

from playwright.sync_api import expect, sync_playwright

import map_builder_blueprints as harness
from map_builder import MEASURE, builder_category, builder_options, builder_workspace, change_locale
from map_builder_asset_removal import BuilderReview
from map_builder_reference import synthetic_texture, upload_asset, wait_ready


def room_geometry(document, floor, walls, shape):
    """Independently check a closed wall cycle aligned with the polygon floor."""
    assert floor.get('shape') and len(floor['shape']['contours']) == 1, floor
    assert not floor['shape']['cuts'], floor
    contour = floor['shape']['contours'][0]
    assert len(walls) == len(contour), (shape, len(walls), len(contour))
    expected = {'rectangle': 4, 'triangle': 3, 'hexagon': 6, 'octagon': 8}
    if shape in expected:
        assert len(contour) == expected[shape], (shape, contour)
    else:
        assert len(contour) >= 16, (shape, len(contour))
    def rounded(x, y):
        return round(x, 3), round(y, 3)
    vertices = {rounded(floor['x'] + x * floor['width'], floor['y'] + y * floor['height']) for x, y in contour}
    endpoints = Counter()
    for wall in walls:
        a, b = rounded(wall['x1'], wall['y1']), rounded(wall['x2'], wall['y2'])
        assert a != b, wall
        endpoints.update((a, b))
        assert wall['layerId'] == floor['layerId'], wall
        assert wall['thickness'] > 0, wall
    assert set(endpoints) == vertices, (shape, vertices, endpoints)
    assert set(endpoints.values()) == {2}, (shape, endpoints)
    for x, y in vertices:
        assert 0 <= x <= document['columns'] and 0 <= y <= document['rows'], (shape, x, y)
    assert floor['width'] > 0 and floor['height'] > 0
    assert floor['x'] >= 0 and floor['y'] >= 0
    assert floor['x'] + floor['width'] <= document['columns'] + .001
    assert floor['y'] + floor['height'] <= document['rows'] + .001
    for kind in ('doors', 'decorations', 'lights', 'particles', 'shaders'):
        assert not document[kind], (shape, kind, document[kind])


def check_browser(base, seed, output, executable):
    # Chromium's Unix socket names need a short local temporary directory.
    temporary = output / 'tmp'
    temporary.mkdir(exist_ok=True)
    for name in ('TEMP', 'TMP', 'TMPDIR'):
        os.environ[name] = str(temporary)
    tempfile.tempdir = str(temporary)
    errors, dialogs, records = [], [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 900})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('dialog', lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
        review = BuilderReview(page, seed['campaign'])
        root = page.locator('[data-map-builder]')
        floors = page.locator('[data-builder-floors] [data-object-id]')
        walls = page.locator('[data-builder-walls] [data-object-id]')
        preview = page.locator('[data-builder-room-preview]')

        def point(x, y):
            return page.locator('[data-builder-canvas]').evaluate('''(svg, point) => {
                const value = new DOMPoint(...point).matrixTransform(svg.getScreenCTM());
                return [value.x, value.y];
            }''', [x, y])

        def room(shape):
            builder_workspace(page)
            page.locator('[data-builder-quick-tool=room]').click()
            expect(root).to_have_attribute('data-tool', 'room')
            builder_options(page, '[data-builder-room-shape]').select_option(shape)

        def drag(start, end, cancel=False):
            builder_workspace(page)
            page.mouse.move(*point(*start)); page.mouse.down()
            page.mouse.move(*point(*end), steps=8)
            expect(preview).to_be_visible()
            if cancel:
                page.keyboard.press('Escape')
            page.mouse.up()
            expect(preview).to_have_count(0)

        try:
            page.goto(review.builder); wait_ready(page)
            baseline = review.save()['document']
            # Default materials need no uploads. Every drag is one history item.
            for shape in ('rectangle', 'circle', 'ellipse', 'triangle', 'hexagon', 'octagon'):
                room(shape)
                expect(builder_options(page, '[data-builder-room-material=floor]')).to_have_value('')
                expect(builder_options(page, '[data-builder-room-material=wall]')).to_have_value('')
                thickness = builder_options(page, '[data-builder-brush=thickness]')
                expect(thickness).to_be_enabled()
                thickness.fill('0.3'); thickness.press('Tab')
                drag((4, 4), (14, 10))
                expect(floors).to_have_count(1)
                saved = review.save()['document']
                floor = saved['floors'][0]
                room_geometry(saved, floor, saved['walls'], shape)
                assert floor['assetId'] is None
                assert all(wall['assetId'] is None and math.isclose(wall['thickness'], .3) for wall in saved['walls'])
                if shape == 'circle':
                    assert math.isclose(floor['width'], floor['height'], abs_tol=.01), floor
                    assert floor['width'] <= 6.001, floor
                elif shape == 'ellipse':
                    assert floor['width'] > floor['height'] * 1.3, floor
                count = len(saved['walls'])
                expect(walls).to_have_count(count)
                page.locator('[data-builder-undo]').click()
                expect(floors).to_have_count(0); expect(walls).to_have_count(0)
                assert review.save()['document'] == baseline
                page.locator('[data-builder-redo]').click()
                expect(floors).to_have_count(1); expect(walls).to_have_count(count)
                assert review.save()['document'] == saved
                page.locator('[data-builder-undo]').click(); expect(floors).to_have_count(0)
                records.append({'case': 'default-material-shape-atomic-history', 'shape': shape, 'walls': count})

            room('ellipse')
            drag((6, 6), (16, 12), cancel=True)
            expect(floors).to_have_count(0); expect(walls).to_have_count(0)
            assert review.save()['document'] == baseline
            records.append({'case': 'escape-cancels-preview-without-persisted-geometry'})

            floor_id = upload_asset(page, 'floor', 'Synthetic room floor.png', synthetic_texture('floor'))['id']
            wall_id = upload_asset(page, 'wall', 'Synthetic room wall.png', synthetic_texture('wall'))['id']
            room('hexagon')
            for role, asset_id in (('floor', floor_id), ('wall', wall_id)):
                builder_category(page, role)
                expect(root).to_have_attribute('data-tool', 'room')
                page.locator(f'[data-builder-assets] [data-asset-id="{asset_id}"]').click()
                expect(root).to_have_attribute('data-tool', 'room')
                expect(builder_options(page, f'[data-builder-room-material={role}]')).to_have_value(asset_id)
            # Separate selectors keep both materials when switching library type.
            expect(builder_options(page, '[data-builder-room-material=floor]')).to_have_value(floor_id)
            expect(builder_options(page, '[data-builder-room-material=wall]')).to_have_value(wall_id)
            drag((18, 8), (30, 18))
            expect(floors).to_have_count(1)
            textured = review.save()
            document = textured['document']
            room_geometry(document, document['floors'][0], document['walls'], 'hexagon')
            assert document['floors'][0]['assetId'] == floor_id
            assert all(wall['assetId'] == wall_id for wall in document['walls'])
            page.reload(); wait_ready(page)
            assert review.save()['document'] == document
            expect(floors).to_have_count(1); expect(walls).to_have_count(6)
            records.append({'case': 'independent-library-materials-keep-room-tool-and-survive-reload'})

            # Reverse drags near the edge still produce bounded geometry.
            room('octagon'); drag((6, 6), (1.25, 1.25))
            edge = review.save()['document']
            assert len(edge['floors']) == 2 and len(edge['walls']) == 14
            room_geometry(edge, edge['floors'][-1], edge['walls'][-8:], 'octagon')
            records.append({'case': 'reverse-edge-drag-remains-bounded'})
            page.locator('[data-builder-undo]').click(); expect(floors).to_have_count(1)
            saved = review.save()

            # Reject an out-of-bounds room atomically, including its wall artwork.
            room('rectangle'); drag((0, 0), (6, 6))
            expect(floors).to_have_count(1); expect(walls).to_have_count(6)
            expect(page.locator('[data-builder-notice]')).to_contain_text('The room and its walls must fit inside the map.')
            assert review.save()['document'] == saved['document']
            records.append({'case': 'out-of-bounds-room-rejected-without-partial-floor-or-walls'})

            # Rooms remain structural geometry when the terrain editing mode changes.
            page.locator('[data-builder-editing-mode]').select_option('paint')
            room('triangle'); drag((3, 18), (11, 26))
            painted = review.save()['document']
            assert len(painted['floors']) == 2 and len(painted['walls']) == 9
            assert not painted['floors'][-1].get('brush')
            room_geometry(painted, painted['floors'][-1], painted['walls'][-3:], 'triangle')
            page.locator('[data-builder-undo]').click(); expect(floors).to_have_count(1)
            page.locator('[data-builder-editing-mode]').select_option('tiles')
            records.append({'case': 'room-tool-in-painting-mode-keeps-editable-floor-and-walls'})

            # A populated visual check with every template, drawn through the UI.
            for shape, start, end in (
                ('rectangle', (2, 2), (11, 10)), ('circle', (2, 17), (11, 26)),
                ('ellipse', (14, 21), (27, 27)), ('triangle', (30, 20), (37, 28)),
                ('octagon', (31, 3), (38, 10)),
            ):
                room(shape); drag(start, end)
            expect(floors).to_have_count(6)
            saved = review.save()

            # Real Translator fixture, both desktop and narrow tool settings.
            for locale in ('en', 'pt-BR', 'es'):
                change_locale(page, locale, seed['campaign'])
                page.reload(); wait_ready(page)
                expect(page.locator('html')).to_have_attribute('lang', locale)
                for width, height in ((1440, 900), (390, 844), (320, 700)):
                    page.set_viewport_size({'width': width, 'height': height})
                    page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
                    room('circle')
                    settings = builder_options(page, '[data-builder-room-shape]')
                    expect(settings).to_be_visible()
                    expect(builder_options(page, '[data-builder-room-material=floor]')).to_be_visible()
                    expect(builder_options(page, '[data-builder-room-material=wall]')).to_be_visible()
                    metrics = root.evaluate(MEASURE)
                    assert not metrics['tiny'] and not metrics['overflow'], (locale, width, metrics)
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (locale, width)
                    page.screenshot(path=str(output / f'rooms-{locale}-{width}.png'))
                    records.append({'case': 'localized-responsive-room-settings', 'locale': locale, 'width': width,
                                    'shapeText': settings.locator('option:checked').inner_text(), 'metrics': metrics})
                page.set_viewport_size({'width': 1440, 'height': 900})
            assert review.project(saved['id'])['document'] == saved['document']
            assert not errors, errors
            assert not dialogs, dialogs
            return {'cases': records, 'pageErrors': errors, 'nativeDialogs': dialogs, 'projectId': saved['id']}
        except Exception:
            page.screenshot(path=str(output / 'failure.png'))
            raise
        finally:
            browser.close()


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
