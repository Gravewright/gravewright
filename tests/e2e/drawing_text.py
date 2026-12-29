"""Mini Paint text, tools and history using a disposable tabletop and native UI."""
from __future__ import annotations

import time
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from playwright.sync_api import expect, sync_playwright
    from removals import confirm_removal
    errors, cases = [], []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(viewport={'width': 1440, 'height': 1000})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.goto(f"{base}/game/{seed['campaign']}")
            page.wait_for_function('!!window.gravewrightMaps?.board?.viewport() && !!window.gravewrightDice')
            scene = page.evaluate('gravewrightMaps.current.id')
            def rows():
                return page.evaluate('async id => (await (await fetch(`/api/maps/${id}/state`)).json()).drawings.rows', scene)
            def wait_rows(predicate):
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    current = rows()
                    if predicate(current): return current
                    page.wait_for_timeout(50)
                raise AssertionError(f'Unexpected drawings: {current}')
            def drag(a, b):
                page.mouse.move(*a); page.mouse.down(); page.mouse.move(*b, steps=8); page.mouse.up()
            def open_paint():
                page.locator('.game-dock [data-dock-tool=draw]:visible').click()
                expect(page.locator('.drawing-paint')).to_be_visible()
            def mode(value):
                page.locator('.game-menubar__logo').click()
                menu = page.locator('.house-menu')
                menu.locator('[data-house-section=interface]').click()
                menu.locator('[data-interface-mode-choice]').select_option(value)
                menu.locator('.house-menu__close').click()
            def world_to_screen(row):
                return page.evaluate('''row => {const v=gravewrightMaps.board.viewport(),b=document.querySelector('.drawing-workspace').getBoundingClientRect();return [b.left+v.x+row.points[0].x*v.scale+5,b.top+v.y+row.points[0].y*v.scale+8]}''', row)
            open_paint()
            paint = page.locator('.drawing-paint')
            expect(paint.get_by_role('button', name='Delete selection', exact=True)).to_have_count(0)
            paint.get_by_role('button', name='Text', exact=True).click()
            expect(paint.locator('input[type=range]')).to_have_count(0)
            page.mouse.click(330, 245)
            editor = page.locator('.drawing-text-editor')
            expect(editor).to_be_visible()
            text = editor.get_by_role('textbox', name='Text on map', exact=True)
            text.fill('Gate of dawn\nSecond line')
            page.screenshot(path=str(output / 'text-editing.png'))
            text.press('Control+Enter')
            first = wait_rows(lambda r: len(r) == 1)[0]
            assert first['text'] == 'Gate of dawn\nSecond line'
            assert first['kind'] == 'text'
            expect(editor).to_have_count(0)
            expect(paint.get_by_role('button', name='Delete selection', exact=True)).to_be_visible()
            cases.append('Text is authored directly on the map, multiline, and saved with Ctrl+Enter')

            x, y = world_to_screen(first)
            page.mouse.dblclick(x, y)
            expect(editor).to_be_visible()
            text.fill('Cancelled edit')
            text.press('Escape')
            assert rows()[0]['text'] == first['text']
            expect(paint).to_be_visible()
            cases.append('Double-click edits existing text; Escape cancels without closing Mini Paint')

            paint.get_by_role('button', name='Edit text on map', exact=True).click()
            expect(editor).to_be_visible()
            # Controls are queried by their translated accessible names in English.
            editor.get_by_label('Font', exact=True).select_option('serif')
            editor.get_by_label('Size', exact=True).fill('32')
            editor.get_by_label('Size', exact=True).dispatch_event('change')
            editor.get_by_role('button', name='Bold', exact=True).click()
            editor.get_by_role('button', name='Italic', exact=True).click()
            editor.get_by_label('Alignment', exact=True).select_option('center')
            editor.locator('summary').click()
            editor.get_by_label('Outline width', exact=True).fill('2')
            editor.get_by_label('Text background', exact=True).check()
            editor.get_by_label('Rotation', exact=True).fill('15')
            editor.get_by_label('Text width', exact=True).fill('300')
            editor.get_by_label('Text opacity', exact=True).fill('0.6')
            text.fill('Formatted text\nAnother line')
            text.press('Control+Enter')
            formatted = wait_rows(lambda r: r and r[0]['fontFamily'] == 'serif' and r[0]['fontSize'] == 32)[0]
            assert formatted['fontWeight'] == 'bold'
            assert formatted['fontStyle'] == 'italic' and formatted['textAlign'] == 'center'
            assert formatted['textOutlineWidth'] == 2 and formatted['textBackground'] != 'none'
            assert formatted['rotation'] == 15 and formatted['textWidth'] == 300
            assert formatted['opacity'] == .6
            cases.append('Font, size, bold, italic, alignment, outline, background, rotation and width persist')

            paint.get_by_role('button', name='Undo', exact=True).click()
            wait_rows(lambda r: r and r[0]['text'] == first['text'])
            paint.get_by_role('button', name='Redo', exact=True).click()
            wait_rows(lambda r: r and r[0]['text'] == formatted['text'])
            paint.get_by_role('button', name='Brush', exact=True).click()
            drag((190, 390), (360, 425))
            wait_rows(lambda r: len(r) == 2)
            paint.get_by_role('button', name='Rectangle', exact=True).click()
            drag((450, 330), (540, 390))
            wait_rows(lambda r: len(r) == 3)
            paint.get_by_role('button', name='Stroke eraser', exact=True).click()
            expect(paint.locator('input[type=range]')).to_have_count(0)
            page.mouse.click(230, 398)
            wait_rows(lambda r: len(r) == 2)
            paint.get_by_role('button', name='Undo', exact=True).click()
            wait_rows(lambda r: len(r) == 3)
            cases.append('Undo/redo, brush, shape and stroke eraser use the real persisted drawing history')

            for label, kind in (('Line', 'line'), ('Arrow', 'arrow'), ('Ellipse', 'ellipse')):
                paint.get_by_role('button', name=label, exact=True).click()
                drag((620, 260), (750, 340))
                wait_rows(lambda r: len(r) == 4 and any(item['kind'] == kind for item in r))
                paint.get_by_role('button', name='Undo', exact=True).click()
                wait_rows(lambda r: len(r) == 3)
            paint.get_by_role('button', name='Select and move', exact=True).click()
            rectangle = next(row for row in rows() if row['kind'] == 'rect')
            x, y = world_to_screen(rectangle)
            drag((x - 5, y + 12), (x + 20, y + 37))
            moved = wait_rows(lambda r: any(item['id'] == rectangle['id'] and item['points'] != rectangle['points'] for item in r))
            paint.get_by_role('button', name='Copy selection', exact=True).click()
            paint.get_by_role('button', name='Paste copy', exact=True).click()
            wait_rows(lambda r: len(r) == 4)
            paint.get_by_role('button', name='Delete selection', exact=True).click()
            confirm_removal(page)
            wait_rows(lambda r: len(r) == 3)
            cases.append('Line, arrow, ellipse, selection movement, copy, paste and selection deletion persist')

            paint.get_by_role('button', name='Clear drawings', exact=True).click()
            dialog = page.locator('.removal-modal')
            expect(dialog).to_be_visible()
            expect(dialog).to_contain_text('3 drawings')
            dialog.get_by_role('button', name='Cancel', exact=True).click()
            assert len(rows()) == 3
            paint.get_by_role('button', name='Clear drawings', exact=True).click()
            dialog.get_by_role('button', name='Clear drawings', exact=True).click()
            wait_rows(lambda r: len(r) == 0)
            paint.get_by_role('button', name='Undo', exact=True).click()
            wait_rows(lambda r: len(r) == 3)
            cases.append('Clear drawings confirms the count, cancels safely and is fully undoable')

            paint.locator('[data-frame-action=close]').click()
            page.reload()
            page.wait_for_function('!!window.gravewrightMaps?.board?.viewport() && !!window.gravewrightDice')
            assert len(rows()) == 3
            mode('classic')
            open_paint()
            paint.get_by_role('button', name='Text', exact=True).click()
            page.mouse.click(220, 220)
            expect(editor).to_be_visible()
            text.fill('Classic mode')
            text.press('Control+Enter')
            wait_rows(lambda r: len(r) == 4)
            cases.append('Drawings survive reload and the same direct editor works in Classic mode')
            paint.locator('[data-frame-action=close]').click()
            for locale in ('pt-BR', 'es', 'en'):
                harness.change_locale(page, locale, seed['campaign'])
                page.reload()
                page.wait_for_function('!!window.gravewrightMaps?.board?.viewport() && !!window.gravewrightDice')
                page.set_viewport_size({'width': 390, 'height': 844})
                if page.locator('[data-classic-minimize]').is_visible():
                    page.locator('[data-classic-minimize]').click()
                open_paint()
                paint.locator('.drawing-paint__tools button').nth(6).click()
                page.mouse.click(150, 180)
                expect(editor).to_be_visible()
                box = editor.locator('[role=toolbar]').bounding_box()
                assert box and box['x'] >= 0 and box['x'] + box['width'] <= 391, box
                for handle in editor.locator('.drawing-text-editor__handle').all():
                    h = handle.bounding_box()
                    assert h and h['x'] >= 0 and h['x'] + h['width'] <= 391, h
                page.screenshot(path=str(output / f'mini-paint-{locale}-390.png'))
                editor.locator('textarea').press('Escape')
                paint.locator('[data-frame-action=close]').click()
            cases.append('Text controls stay inside a 390px viewport in English, Portuguese and Spanish')
            assert not errors, errors
            return {'passed': True, 'cases': cases, 'pageErrors': errors}
        except Exception:
            page.screenshot(path=str(output / 'failure.png'))
            (output / 'browser-errors.txt').write_text('\n'.join(errors))
            raise
        finally:
            context.close(); browser.close()


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
