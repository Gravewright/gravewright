"""Object size and spray through real controls, using a disposable campaign."""
from io import BytesIO
import math
from PIL import Image
from playwright.sync_api import expect, sync_playwright
import map_builder_blueprints as harness
from map_builder import builder_options, builder_category, builder_workspace, builder_menu, change_locale
from map_builder_asset_removal import BuilderReview
from map_builder_reference import upload_asset, wait_ready


def check_browser(base, seed, output, executable):
    errors, dialogs = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 900})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('dialog', lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
        page.goto(f'{base}/game/{seed["campaign"]}/map-builder')
        wait_ready(page)
        review = BuilderReview(page, seed['campaign'])
        artwork = BytesIO()
        Image.new('RGBA', (80, 40), '#648d39').save(artwork, 'PNG')
        upload_asset(page, 'decoration', 'Synthetic overhead shrub.png', artwork.getvalue())
        builder_category(page, 'decoration')
        page.locator('[data-builder-assets] [data-asset-id]').first.click()
        builder_workspace(page)
        objects = page.locator('[data-builder-decorations] [data-object-id]')
        def number(selector, value):
            field = builder_options(page, selector)
            field.fill(str(value))
            field.press('Tab')
        def point(x, y):
            return page.locator('[data-builder-canvas]').evaluate('''(svg, p) => {
                const q = new DOMPoint(...p).matrixTransform(svg.getScreenCTM()); return [q.x, q.y];
            }''', [x, y])
        def click(x, y):
            builder_workspace(page)
            page.mouse.click(*point(x, y))
        number('[data-builder-brush=width]', 2)
        number('[data-builder-brush=height]', 1)
        number('[data-builder-object-size]', 4)
        expect(page.locator('[data-builder-brush=width]')).to_have_value('4')
        expect(page.locator('[data-builder-brush=height]')).to_have_value('2')
        page.locator('[data-builder-object-adjust="1"]').click()
        expect(page.locator('[data-builder-object-size]')).to_have_value('5')
        page.locator('[data-builder-object-adjust="-1"]').click()
        expect(page.locator('[data-builder-object-size]')).to_have_value('4')
        start = point(12, 10)
        page.keyboard.down('Shift'); page.mouse.move(*start); page.mouse.down()
        page.mouse.move(start[0] + 80, start[1], steps=5); page.mouse.up(); page.keyboard.up('Shift')
        expect(page.locator('[data-builder-object-size]')).to_have_value('6')
        expect(objects).to_have_count(0)
        page.keyboard.down('Shift'); page.mouse.move(*start); page.mouse.down()
        page.mouse.move(start[0] - 40, start[1], steps=5); page.keyboard.press('Escape')
        page.mouse.up(); page.keyboard.up('Shift')
        expect(page.locator('[data-builder-object-size]')).to_have_value('6')
        click(8, 8)
        expect(objects).to_have_count(1)
        saved = review.save()
        single = saved['document']['decorations'][0]
        assert (single['width'], single['height']) == (6, 3), single
        page.locator('[data-builder-undo]').click()
        expect(objects).to_have_count(0)
        number('[data-builder-object-size]', 1)
        builder_options(page, '[data-builder-object-mode]').select_option('spray')
        number('[data-builder-object-quantity]', 7)
        number('[data-builder-object-spacing]', 1.5)
        for selector, expected in [('[data-builder-object-quantity]', '7'), ('[data-builder-object-spacing]', '1.5')]:
            number(selector, '')
            expect(page.locator(selector)).to_have_value(expected)
        page.mouse.move(*point(15, 12))
        expect(page.locator('[data-builder-spray-cursor]')).to_have_count(1)
        click(15, 12)
        expect(objects).to_have_count(7)
        saved = review.save()
        items = saved['document']['decorations']
        for i, a in enumerate(items):
            assert abs(a['width'] / a['height'] - 2) < .01, a
            for b in items[i + 1:]:
                assert math.hypot(a['x'] + a['width']/2 - b['x'] - b['width']/2,
                                  a['y'] + a['height']/2 - b['y'] - b['height']/2) >= 1.5 - .002
        page.locator('[data-builder-undo]').click(); expect(objects).to_have_count(0)
        page.locator('[data-builder-redo]').click(); expect(objects).to_have_count(7)
        # A stationary pointer does not keep producing objects.
        start = point(27, 20)
        page.mouse.move(*start); page.mouse.down(); page.wait_for_timeout(250)
        expect(objects).to_have_count(14)
        page.mouse.move(*start); page.wait_for_timeout(250); expect(objects).to_have_count(14)
        page.keyboard.press('Escape'); page.mouse.up(); expect(objects).to_have_count(7)
        review.stroke((24, 6), (32, 6))
        placed = objects.count()
        assert placed > 14, placed
        page.locator('[data-builder-undo]').click(); expect(objects).to_have_count(7)
        page.locator('[data-builder-redo]').click(); expect(objects).to_have_count(placed)
        # Edge dabs never leave a rotated corner outside the map.
        click(.25, .25)
        edge_saved = review.save()
        edge_items = edge_saved['document']['decorations'][placed:]
        assert edge_items, edge_items
        for item in edge_items:
            cx, cy = item['x'] + item['width']/2, item['y'] + item['height']/2
            angle = math.radians(item['rotation'])
            for x in (-item['width']/2, item['width']/2):
                for y in (-item['height']/2, item['height']/2):
                    px, py = cx+x*math.cos(angle)-y*math.sin(angle), cy+x*math.sin(angle)+y*math.cos(angle)
                    assert 0 <= px <= 40 and 0 <= py <= 30, item
        page.locator('[data-builder-undo]').click(); expect(objects).to_have_count(placed)
        # Oversized artwork gives useful feedback without creating invalid objects.
        number('[data-builder-object-size]', 100)
        click(20, 15)
        expect(objects).to_have_count(placed)
        expect(page.locator('[data-builder-notice]')).to_contain_text('Placed 0 of 7 objects')
        number('[data-builder-object-size]', 1)
        saved = review.save()
        page.reload(); wait_ready(page); expect(objects).to_have_count(placed)
        persisted = review.save()
        assert persisted['document']['decorations'] == saved['document']['decorations']
        # Legacy tools and the toolbar share settings.
        builder_menu(page, '[data-builder-productivity-open]')
        modal = page.locator('[data-builder-productivity]')
        modal.locator('[data-builder-object-brush]').check()
        number('[data-builder-scatter-option=quantity]', 3)
        number('[data-builder-scatter-option=spacing]', 2)
        modal.get_by_role('button', name='Close', exact=True).click()
        expect(page.locator('[data-builder-object-mode]')).to_have_value('spray')
        expect(page.locator('[data-builder-object-quantity]')).to_have_value('3')
        expect(page.locator('[data-builder-object-spacing]')).to_have_value('2')
        # The shared resize gesture still works for the floor brush.
        page.locator('[data-builder-quick-tool=paint]').click()
        number('[data-builder-brush=floorSize]', 2)
        start = point(15, 18)
        page.keyboard.down('Shift'); page.mouse.move(*start); page.mouse.down()
        page.mouse.move(start[0] + 40, start[1], steps=5); page.mouse.up(); page.keyboard.up('Shift')
        expect(page.locator('[data-builder-brush=floorSize]')).to_have_value('3')
        expect(page.locator('[data-builder-floors] [data-object-id]')).to_have_count(0)
        builder_category(page, 'decoration')
        page.locator('[data-builder-assets] [data-asset-id]').first.click()
        page.mouse.move(*point(15, 18))
        page.screenshot(path=str(output/'object-spray-1440.png'))
        # Localized tool settings remain reachable without horizontal scrolling.
        for locale, mode in [('en', 'Object spray'), ('pt-BR', 'Spray de objetos'), ('es', 'Spray de objetos')]:
            change_locale(page, locale, seed['campaign']); page.reload(); wait_ready(page)
            builder_category(page, 'decoration')
            page.locator('[data-builder-assets] [data-asset-id]').first.click()
            builder_options(page, '[data-builder-object-mode]').select_option('spray')
            expect(page.locator('[data-builder-object-mode] option:checked')).to_have_text(mode)
            for width in (390, 320):
                page.set_viewport_size({'width': width, 'height': 900})
                number('[data-builder-object-quantity]', 4)
                number('[data-builder-object-spacing]', 1.2)
                page.screenshot(path=str(output/f'object-spray-{locale}-{width}.png'))
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), locale
            page.set_viewport_size({'width': 1440, 'height': 900})
        assert not errors, errors
        assert not dialogs, dialogs
        browser.close()
        return {'cases': ['size', 'shift-resize-cancel', 'spray-click', 'spacing', 'stationary-cancel',
            'stroke-undo-redo', 'edge-bounds', 'no-space', 'invalid-input', 'save-reopen', 'legacy-controls', 'floor-resize-regression', 'locales-mobile'],
            'objects': placed, 'pageErrors': errors, 'nativeDialogs': dialogs}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
