"""Compact tool palettes and direct measurement manipulation on a disposable map."""
import time
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from playwright.sync_api import sync_playwright, expect
    cases, errors = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(viewport={'width': 1440, 'height': 1000})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(f"{base}/game/{seed['campaign']}")
        page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
        scene = page.evaluate('gravewrightMaps.current.id')

        def rows():
            return page.evaluate('async id => (await (await fetch(`/api/maps/${id}/state`)).json()).markers', scene)

        def wait_rows(predicate):
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                value = rows()
                if predicate(value):
                    return value
                page.wait_for_timeout(50)
            raise AssertionError(f'Unexpected measurements: {value}')

        def drag(a, b, cancel=False):
            page.mouse.move(*a)
            page.mouse.down()
            page.mouse.move(*b, steps=8)
            if cancel:
                page.keyboard.press('Escape')
            page.mouse.up()

        def center(locator):
            box = locator.bounding_box()
            return box['x'] + box['width'] / 2, box['y'] + box['height'] / 2

        panel = page.locator('.measure-panel')
        try:
            page.locator('.game-dock [data-dock-tool=measure]:visible').click()
            expect(panel.locator('.measure-panel__hint,.measure-panel__scope')).to_have_count(0)
            expect(panel.get_by_role('button', name='New', exact=True)).to_have_count(0)
            expect(panel.get_by_role('button', name='Delete', exact=True)).to_have_count(0)
            expect(panel.locator('.measure-panel__actions')).to_have_count(0)
            for label, kind in [('Line', 'line'), ('Circle', 'circle'), ('Cube / rectangle', 'rect'), ('Triangular cone', 'cone'), ('Wide cone', 'wide-cone')]:
                panel.get_by_role('button', name=label, exact=True).click()
                drag((300, 250), (450, 330))
                initial = wait_rows(lambda r: len(r) == 1 and r[0]['kind'] == kind)[0]
                expect(panel.locator('input[type=number]:visible')).to_have_count(0)
                endpoint = page.locator('[data-measure-handle=end]')
                x, y = center(endpoint)
                drag((x, y), (x + 60, y + 30))
                resized = wait_rows(lambda r: r and r[0]['length'] > initial['length'] + 1)[0]
                assert resized['id'] == initial['id'] and resized['origin'] == initial['origin']
                assert len(rows()) == 1
                if kind in ('cone', 'wide-cone'):
                    side = page.locator('[data-measure-handle=spread]' if kind == 'cone' else '[data-measure-handle=width]')
                    field = 'angle' if kind == 'cone' else 'width'
                    x, y = center(side)
                    drag((x, y), (x - 10, y + 20))
                    resized = wait_rows(lambda r: r and abs(r[0][field] - resized[field]) > .1)[0]
                origin = page.locator('.measurement-workspace__handle').first
                x, y = center(origin)
                scale = page.evaluate('gravewrightMaps.board.viewport().scale')
                page.mouse.move(x, y)
                page.mouse.wheel(0, 100)
                rotated = wait_rows(lambda r: r and abs((r[0]['direction'] - resized['direction']) % 360 - 5) < .01)[0]
                assert page.evaluate('gravewrightMaps.board.viewport().scale') == scale
                x, y = center(endpoint)
                drag((x, y), (x + 30, y + 30), cancel=True)
                assert rows()[0] == rotated
                expect(panel).to_be_visible()
                endpoint.focus()
                endpoint.press('ArrowRight')
                wait_rows(lambda r: r and r[0] != rotated)
                endpoint.press('Delete')
                wait_rows(lambda r: not r)
                cases.append(f'{kind}: drag to create/resize, rotation without zoom, cancel, keyboard and persistence')

            panel.get_by_role('button', name='Wide cone', exact=True).click()
            drag((300, 250), (480, 370))
            initial = wait_rows(lambda r: len(r) == 1)[0]
            color = panel.get_by_label('Measurement color', exact=True)
            color.fill('#42a5f5'); color.dispatch_event('change')
            colored = wait_rows(lambda r: r and r[0]['color'] == '#42a5f5')[0]
            assert colored['length'] == initial['length'] and colored['direction'] == initial['direction']
            panel.get_by_label('Title', exact=True).check()
            title = page.get_by_role('textbox', name='Measurement title', exact=True)
            title.fill('Synthetic area with a long measurement title')
            title.press('Enter')
            page.screenshot(path=str(output / 'measurement-compact.png'))
            compact_height = panel.bounding_box()['height']
            expect(panel.locator('.measure-panel__actions button')).to_have_count(1)
            panel.locator('summary').click()
            assert panel.bounding_box()['height'] > compact_height + 80
            direction = panel.get_by_label('Direction (°)', exact=True)
            assert len(direction.input_value().split('.')[-1]) <= 1
            direction.fill('45')
            panel.get_by_role('button', name='Apply dimensions', exact=True).click()
            wait_rows(lambda r: r and r[0]['direction'] == 45)
            page.screenshot(path=str(output / 'measurement-precision.png'))
            panel.locator('summary').click()
            assert abs(panel.bounding_box()['height'] - compact_height) < 2
            panel.locator('[data-frame-action=close]').click()
            page.reload()
            page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
            assert rows()[0]['direction'] == 45
            cases.append('Exact dimensions are optional; color preserves geometry, titles and precision survive reload')

            page.locator('.game-dock [data-dock-tool=draw]:visible').click()
            paint = page.locator('.drawing-paint')
            expect(paint.locator('input[type=range]:visible')).to_have_count(1)
            paint.get_by_role('button', name='Rectangle', exact=True).click()
            expect(paint.get_by_label('Fill shapes', exact=True)).to_be_hidden()
            paint.locator('summary').click()
            paint.get_by_label('Fill shapes', exact=True).check()
            paint.get_by_label('Opacity', exact=False).fill('0.5')
            paint.get_by_label('Opacity', exact=False).dispatch_event('change')
            drag((200, 200), (350, 300))
            page.wait_for_function('''async id => {
                const s = await (await fetch(`/api/maps/${id}/state`)).json();
                return s.drawings.rows.some(r => r.kind === 'rect' && r.fill !== 'none' && r.opacity === .5);
            }''', arg=scene)
            paint.locator('summary').click()
            page.screenshot(path=str(output / 'drawing-compact.png'))
            paint.get_by_role('button', name='Text', exact=True).click()
            expect(paint.locator('details')).to_have_count(0)
            page.mouse.click(550, 200)
            expect(page.locator('.drawing-text-editor')).to_be_visible()
            page.get_by_role('textbox', name='Text on map', exact=True).press('Escape')
            paint.locator('[data-frame-action=close]').click()
            cases.append('Drawing keeps color and stroke visible; contextual opacity/fill work and text stays on the map')

            for locale in ('en', 'pt-BR', 'es'):
                harness.change_locale(page, locale, seed['campaign'])
                page.reload()
                page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
                page.set_viewport_size({'width': 390, 'height': 844})
                for tool, selector in [('measure', '.measure-panel'), ('draw', '.drawing-paint')]:
                    page.locator(f'.game-dock [data-dock-tool={tool}]:visible').click()
                    root = page.locator(selector)
                    assert root.evaluate('n=>n.scrollWidth <= n.clientWidth+1')
                    page.screenshot(path=str(output / f'{locale}-{tool}-390.png'))
                    root.locator('[data-frame-action=close]').click()
                cases.append(f'{locale}: compact palettes fit a 390px viewport')
            assert not errors, errors
        finally:
            page.screenshot(path=str(output / 'last-state.png'))
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
