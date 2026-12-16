"""Shared chrome for source pickers and native editors, including builder drafts."""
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

        def chrome(root):
            expect(root.locator('.gw-frame__controls')).to_have_count(1)
            header = root.locator('header').first
            assert abs(header.bounding_box()['y'] - root.bounding_box()['y'] - 1) < 2
            assert header.bounding_box()['height'] == 34
            assert header.evaluate('n=>getComputedStyle(n).fontSize') == '13px'
            assert root.locator('[data-frame-action]').evaluate_all("ns=>ns.map(n=>n.dataset.frameAction).join(',')") == 'reset,detach,minimize,close'
            assert root.evaluate('n=>getComputedStyle(n).borderRadius') == '4px'
            assert root.evaluate('n=>n.scrollWidth <= n.clientWidth + 1')

        def detach(root, selector):
            with page.expect_popup() as event:
                root.locator('[data-frame-action=detach]').click()
            popup = event.value
            popup.on('pageerror', lambda error: errors.append(str(error)))
            detached = popup.locator(selector)
            expect(detached).to_be_visible()
            expect(detached.locator('.gw-frame__controls > button')).to_have_count(4)
            try:
                detached.locator('[data-frame-action=detach]').click()
            except TargetClosedError:
                assert popup.is_closed()
            expect(root).to_be_visible()
            chrome(root)

        def exercise(root, selector, name):
            chrome(root)
            original = root.bounding_box()
            header = root.locator('header').first.bounding_box()
            page.mouse.move(header['x'] + 70, header['y'] + 15)
            page.mouse.down()
            page.mouse.move(header['x'] + 100, header['y'] + 35, steps=5)
            page.mouse.up()
            moved = root.bounding_box()
            assert abs(moved['x'] - original['x'] - 30) < 2
            root.locator('[data-frame-action=minimize]').click()
            expect(root).to_have_attribute('data-window-minimized', '')
            assert root.bounding_box()['height'] <= 36
            page.mouse.click(1000, 16)
            expect(root).to_be_visible()
            root.locator('[data-frame-action=minimize]').click()
            chrome(root)
            page.screenshot(path=str(output / f'{name}.png'))
            detach(root, selector)
            root.locator('[data-frame-action=close]').click()
            expect(root).to_have_count(0)

        async_mount = '''async ({kind, builder}) => {
            const {defaults} = await import('/static/gravewright_maps/runtime/features/effects/model/effects.js');
            const draft = {...defaults(), id:crypto.randomUUID(), brightRadius:2, dimRadius:4};
            if (builder) {
                const {openBuilderNativeEditor} = await import('/static/gravewright_maps/builder-editors.js');
                window.reviewEditor = openBuilderNativeEditor({kind,item:draft,onSave:()=>{},onClose:()=>{}});
                return;
            }
            const host = document.createElement('div'); document.body.append(host);
            if (kind === 'walls') {
                const {createWallEditor} = await import('/static/gravewright_maps/wall-editor.js');
                const editor = createWallEditor({id:draft.id,kind:'wall',x1:0,y1:0,x2:70,y2:0}, {
                    onClose:()=>{editor.dispose();host.remove()}, onSave:()=>{}
                });
                host.append(editor); return;
            }
            const path = kind === 'lights' ? 'lighting/ui/LightEditor' : 'effects/ui/EffectEditor';
            const {default:make} = await import(`/static/gravewright_maps/runtime/features/${path}.native.js`);
            let instance;
            instance = make(host, {props:{modelValue:draft,kind:kind.slice(0,-1),existing:true,busy:false,error:'',transactional:false},
                emit(type,value) {
                    if(type === 'update:modelValue') instance.update({modelValue:value});
                    if(type === 'close') {instance.destroy();host.remove()}
                }});
        }'''
        try:
            for mode in ('gravewright', 'classic'):
                page.locator('.game-menubar__logo').click()
                house = page.locator('.house-menu')
                house.locator('[data-house-section=interface]').click()
                house.locator('[data-interface-mode-choice]').select_option(mode)
                house.locator('[data-frame-action=close]').click()
                for layer, tool, selector in [('Walls','wall','.wall-picker'), ('Lighting','light','.light-picker'), ('Effects','particle','.effect-picker'), ('Effects','shader','.effect-picker')]:
                    page.get_by_role('group', name='Layers', exact=True).get_by_role('button', name=layer, exact=True).click()
                    attr = 'wall' if tool == 'wall' else 'effect'
                    page.locator(f'[data-{attr}-tool={tool}]:visible').click()
                    root = page.locator(selector)
                    expect(root).to_be_visible()
                    chrome(root)
                    # Preview updates must retain the shared titlebar and chosen position.
                    root.locator('button:not([data-frame-action])').first.hover()
                    chrome(root)
                    exercise(root, selector, f'{mode}-{tool}-picker')
                    cases.append(f'{mode} {tool}: header first, preview, movement, minimize, detach and close')
                for kind, selector in [('walls','.wall-editor'), ('lights','.light-editor'), ('particles','.effect-editor'), ('shaders','.effect-editor')]:
                    page.evaluate(async_mount, {'kind':kind,'builder':False})
                    root=page.locator(selector)
                    expect(root).to_be_visible()
                    field=root.locator('input[type=range]').first
                    if field.count(): field.fill('0.5')
                    exercise(root,selector,f'{mode}-{kind}-editor')
                    cases.append(f'{mode} {kind}: native editor retains standard chrome across edits and window actions')
                page.get_by_role('group', name='Layers', exact=True).get_by_role('button', name='Lighting', exact=True).click()
                page.locator('[data-effect-tool=light]:visible').click()
                page.locator('.light-picker__options button').first.click()
                page.mouse.click(300, 250)
                page.locator('[data-effect-kind=light]').last.dblclick()
                exercise(page.locator('.light-editor'), '.light-editor', f'{mode}-table-light-editor')
                cases.append(f'{mode}: table light creation and its static editor use the same frame')
                page.locator('.game-menubar__library').click()
                exercise(page.locator('.upload-library'), '.upload-library', f'{mode}-library')
                cases.append(f'{mode}: asset library uses shared movement and window controls')
            # Builder embeds the same content inside one application modal.
            page.add_style_tag(url=f'{base}/static/gravewright_maps/builder/workspace.css')
            for kind in ('lights','particles','shaders'):
                page.evaluate(async_mount, {'kind':kind,'builder':True})
                root=page.locator('.map-builder-native-editor')
                expect(root).to_be_visible()
                chrome(root)
                page.screenshot(path=str(output / f'builder-{kind}.png'))
                root.locator('[data-frame-action=close]').click()
                expect(root).to_have_count(0)
                cases.append(f'Builder {kind}: one shared window and close lifecycle')
            assert not errors, errors
        finally:
            page.screenshot(path=str(output / 'last-state.png'))
            browser.close()
    return {'passed':True,'cases':cases,'pageErrors':errors}


if __name__ == '__main__':
    harness.check_browser=check_browser
    harness.main()
