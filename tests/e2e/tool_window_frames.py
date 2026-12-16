"""Native tool windows retain shared chrome across redraw, minimize and detach."""
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from playwright.sync_api import sync_playwright, expect
    from playwright._impl._errors import TargetClosedError

    errors, cases = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(viewport={'width': 1440, 'height': 1000})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(f"{base}/game/{seed['campaign']}")
        page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
        # Reproduce pre-existing manual heights; the tool palettes must ignore
        # these heights without clearing the user's saved position or width.
        page.evaluate('''() => {
            const table = document.querySelector('#table-workspace');
            const key = `gravewright.windows.v1.${table.dataset.profileId}.${table.dataset.tableId}`;
            localStorage.setItem(key, JSON.stringify(['measurement-tool', 'drawing-tool'].map(id =>
                [id, {x:100,y:100,width:520,height:600,autoHeight:false,sizingVersion:2}])));
        }''')
        page.reload()
        page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')

        def compact(root):
            assert root.evaluate('''n => {
                const last = [...n.children].filter(c => c.getClientRects().length).at(-1);
                return n.getBoundingClientRect().bottom - last.getBoundingClientRect().bottom <= 2;
            }'''), 'Tool window contains unused height below its content'

        def controls(root):
            expect(root.locator('.gw-frame__controls')).to_have_count(1)
            buttons = root.locator('.gw-frame__controls > button')
            expect(buttons).to_have_count(4)
            assert buttons.evaluate_all("nodes=>nodes.map(n=>n.dataset.frameAction).join(',')") == 'reset,detach,minimize,close'
            assert root.locator('header').first.evaluate("n=>getComputedStyle(n).fontSize") == '13px'
            assert root.locator('header').first.bounding_box()['height'] == 34

        def popup_action(popup, action):
            try:
                popup.locator(f'[data-frame-action={action}]').click()
            except TargetClosedError:
                assert popup.is_closed()

        try:
            for mode in ('gravewright', 'classic'):
                page.locator('.game-menubar__logo').click()
                house = page.locator('.house-menu')
                house.locator('[data-house-section=interface]').click()
                house.locator('[data-interface-mode-choice]').select_option(mode)
                house.locator('[data-frame-action=close]').click()
                for tool, selector in (('draw', '.drawing-paint'), ('measure', '.measure-panel')):
                    page.locator(f'.game-dock [data-dock-tool={tool}]:visible').click()
                    root = page.locator(selector)
                    controls(root)
                    compact(root)
                    if mode == 'gravewright':
                        assert abs(root.bounding_box()['width'] - 520) < 2
                        assert abs(root.bounding_box()['x'] - 100) < 2
                        assert root.bounding_box()['height'] < 350
                    root.evaluate("n=>n.reviewButtons=[...n.querySelectorAll('[data-frame-action]')]")
                    # Choosing tools changes the native template repeatedly.
                    for index in (1, 2, 0, 1):
                        root.locator(f'{selector}__tools button').nth(index).click()
                        controls(root)
                        assert root.evaluate("n=>n.reviewButtons.every((b,i)=>b===n.querySelectorAll('[data-frame-action]')[i])")
                    height = root.bounding_box()['height']
                    root.locator('[data-frame-action=minimize]').click()
                    expect(root).to_have_attribute('data-window-minimized', '')
                    page.evaluate("window.dispatchEvent(new CustomEvent('gravewright:map-viewport'))")
                    expect(root.locator(f'{selector}__body')).to_be_hidden()
                    controls(root)
                    root.locator('[data-frame-action=minimize]').click()
                    expect(root.locator(f'{selector}__body')).to_be_visible()
                    assert abs(root.bounding_box()['height'] - height) < 2
                    compact(root)
                    root.evaluate("n=>{n.style.width='440px';n.style.height='600px'}")
                    root.locator('[data-frame-action=reset]').click()
                    assert root.evaluate("n=>n.style.height==='' && n.style.width===''")
                    controls(root)
                    compact(root)
                    page.screenshot(path=str(output / f'{mode}-{tool}.png'))
                    with page.expect_popup() as event:
                        root.locator('[data-frame-action=detach]').click()
                    popup = event.value
                    popup.on('pageerror', lambda error: errors.append(str(error)))
                    detached = popup.locator(selector)
                    controls(detached)
                    detached.locator(f'{selector}__tools button').nth(2).click()
                    expect(detached.locator(f'{selector}__tools button').nth(2)).to_have_attribute('aria-pressed', 'true')
                    page.evaluate("window.dispatchEvent(new CustomEvent('gravewright:map-viewport'))")
                    controls(detached)
                    expect(root).to_have_count(0)
                    popup_action(popup, 'detach')
                    expect(root).to_be_visible()
                    controls(root)
                    expect(root.locator(f'{selector}__tools button').nth(2)).to_have_attribute('aria-pressed', 'true')
                    with page.expect_popup() as event:
                        root.locator('[data-frame-action=detach]').click()
                    popup_action(event.value, 'close')
                    expect(root).to_have_count(0)
                    cases.append(f'{mode} {tool}: shared frame survives native redraws, minimize, reset, detach/return and close')
            # Headerless native dialogs also retain generated chrome and live titles.
            page.evaluate('''async () => {
                const {widget} = await import('/static/gravewright_maps/runtime/native/widget.js');
                const {registerEscapeClose} = await import('/static/gravewright_web/escape.js');
                const host = document.createElement('div'); document.body.append(host);
                const make = (tag, attrs, children) => ({tag, attrs, bind:{}, events:[], children});
                const template = [make('section', {id:'native-frame-review', role:'dialog', class:'table-modal-window',
                    style:'position:fixed;top:100px;left:100px;width:400px;z-index:1000'}, [
                    make('h2', {}, [{value:'title'}]), make('p', {}, [{value:'count'}])
                ])];
                const instance = widget(template, () => ({}))(host, {props:{title:'Synthetic native title', count:0}});
                const root = host.firstElementChild;
                const stop = registerEscapeClose(root, () => {stop(); instance.destroy(); host.remove();});
                window.nativeFrameReview = instance;
            }''')
            generated = page.locator('#native-frame-review')
            controls(generated)
            page.evaluate("nativeFrameReview.update({title:'Updated native title',count:1})")
            expect(generated.locator('h2')).to_have_count(1)
            expect(generated.locator('header')).to_contain_text('Updated native title')
            controls(generated)
            generated.locator('[data-frame-action=close]').click()
            expect(generated).to_have_count(0)
            cases.append('Headerless native dialogs keep one shared header and update their titles without losing close handlers')
            for locale in ('en', 'pt-BR', 'es'):
                harness.change_locale(page, locale, seed['campaign'])
                page.reload()
                page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
                page.set_viewport_size({'width': 390, 'height': 844})
                if page.locator('[data-classic-minimize]').is_visible():
                    page.locator('[data-classic-minimize]').click()
                for tool, selector in (('draw', '.drawing-paint'), ('measure', '.measure-panel')):
                    page.locator(f'.game-dock [data-dock-tool={tool}]:visible').click()
                    root = page.locator(selector)
                    controls(root)
                    assert root.evaluate('n=>n.scrollWidth<=n.clientWidth+1')
                    page.screenshot(path=str(output / f'{locale}-{tool}-390.png'))
                    root.locator('[data-frame-action=close]').click()
                cases.append(f'{locale}: standard headers and controls fit at 390px')
            assert not errors, errors
        finally:
            try:
                page.screenshot(path=str(output / 'last-state.png'), timeout=2000)
            except Exception:
                pass
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
