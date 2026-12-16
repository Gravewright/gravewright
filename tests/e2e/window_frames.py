"""Shared window chrome, resizing and modal lifecycle in disposable fixtures."""
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from playwright.sync_api import sync_playwright, expect
    from playwright._impl._errors import TargetClosedError
    errors, cases = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path':str(executable)} if executable else {}))
        context = browser.new_context(viewport={'width':1440,'height':1000})
        context.add_cookies([{**seed['sessions']['gm'], 'url':base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(f"{base}/game/{seed['campaign']}")
        page.wait_for_function('!!window.gravewrightDice && !!window.gravewrightItems')
        # Reproduce the collapsed dimensions persisted by the previous fit-content rule.
        page.evaluate('''()=>{
            const table=document.querySelector('#table-workspace');
            const key=`gravewright.windows.v1.${table.dataset.profileId}.${table.dataset.tableId}`;
            localStorage.setItem(key,JSON.stringify([
                ['actors-panel',{x:130,y:238,width:377,height:200,autoHeight:true}],
                ['combat-panel',{x:127,y:585,width:377,height:238,autoHeight:false}]
            ]));
        }''')
        page.reload()
        page.wait_for_function('!!window.gravewrightDice && !!window.gravewrightItems')

        def popup_action(popup, selector):
            try: popup.locator(selector).click()
            except TargetClosedError:
                assert popup.is_closed()

        def controls(root):
            expect(root.locator('.gw-frame__controls').first.locator('[data-frame-action]')).to_have_count(4)
            assert root.locator('.gw-frame__controls').first.evaluate('''node => {
                const buttons=[...node.querySelectorAll('[data-frame-action]')];
                return buttons.map(b=>b.dataset.frameAction).join(',')==='reset,detach,minimize,close'
                  && buttons.every((b,i)=>!i || b.getBoundingClientRect().x>buttons[i-1].getBoundingClientRect().x);
            }''')

        try:
            page.evaluate('window.gravewrightDice.toggle()')
            tray = page.locator('#dice-tray')
            controls(tray)
            tray.evaluate("n=>{n.style.height='850px';n.style.width='400px'}")
            assert tray.evaluate("n=>Math.abs(n.getBoundingClientRect().bottom-n.querySelector('footer').getBoundingClientRect().bottom)<3")
            assert abs(tray.bounding_box()['height']-850)<2, 'The chosen tray height must be respected'
            assert tray.evaluate("n=>getComputedStyle(n).resize==='both'")
            page.screenshot(path=str(output/'tray-resizable.png'))
            tray.locator('[data-frame-action=reset]').click()
            assert tray.evaluate("n=>n.style.height===''"), 'Reset must recover intrinsic height'
            tray.locator('[data-frame-action=close]').click()
            cases.append('Dice respects chosen dimensions and keeps the action footer at the bottom')

            for panel in ('chat','scenes','actors','combat','journals','items','content'):
                button = page.locator(f'button[data-panel="{panel}"]').first
                if button.count():
                    button.evaluate("n=>n.click()")
                    root = page.locator('.game-panel:visible').filter(has=page.locator('[data-frame-action]')).last
                    controls(root)
                    assert root.evaluate("n=>getComputedStyle(n).resize==='both'"), panel
                    original = root.bounding_box()
                    if panel in ('chat','actors','combat','items'):
                        assert original['height'] > 700, (panel, 'Panel still opens collapsed')
                    handle = root.locator('header').first.bounding_box()
                    page.mouse.move(handle['x']+60, handle['y']+15)
                    page.mouse.down()
                    page.mouse.move(handle['x']+70, handle['y']+25, steps=3)
                    page.mouse.up()
                    assert abs(root.bounding_box()['height']-original['height'])<2, (panel, 'Dragging collapsed the panel')
                    # Exercise the native resize handle, not just an inline style.
                    box = root.bounding_box()
                    page.mouse.move(box['x']+box['width']-3, box['y']+box['height']-3)
                    page.mouse.down()
                    page.mouse.move(box['x']+box['width']-23, box['y']+box['height']-143, steps=5)
                    page.mouse.up()
                    resized = root.bounding_box()
                    assert resized['height'] < box['height']-100, (panel, 'Vertical resizing is blocked')
                    root.locator('[data-frame-action=minimize]').click()
                    assert root.bounding_box()['height'] < 100, (panel, root.get_attribute('class'), root.evaluate('n=>n.outerHTML.slice(0,1800)'))
                    root.locator('[data-frame-action=minimize]').click()
                    assert abs(root.bounding_box()['height']-resized['height'])<2, (panel, 'Restore lost the chosen height')
                    if panel in ('chat','actors','combat'):
                        page.screenshot(path=str(output/f'{panel}-resizable.png'))
                    root.locator('[data-frame-action=close]').click()
                    button.evaluate('n=>n.click()')
                    assert abs(root.bounding_box()['height']-resized['height'])<2, (panel, 'Reopening lost the chosen height')
                    root.locator('[data-frame-action=close]').click()
            cases.append('Native panels retain height when dragged, resize on both axes, and preserve size after minimize/reopen')

            for index, panel in enumerate(('actors','combat','chat')):
                page.locator(f'button[data-panel="{panel}"]').first.evaluate('n=>n.click()')
                root=page.locator(f'#{panel}-panel')
                root.locator('[data-frame-action=reset]').click()
                root.evaluate('(n,x)=>{n.style.left=x+"px";n.style.right="auto"}', 20+index*440)
                assert root.bounding_box()['height']>700
            page.screenshot(path=str(output/'panels-restored.png'))
            for panel in ('actors','combat','chat'):
                page.locator(f'#{panel}-panel [data-frame-action=close]').click()
            cases.append('Collapsed saved Actors and Combat layouts recover normal height alongside Chat')

            page.evaluate('''async()=>{
                const {openFormModal}=await import('/static/gravewright_table/form-modal.js');
                window.frameModal=openFormModal('Synthetic long window title to check compact headers',
                    [{name:'name',label:'Synthetic name',value:'Preserved draft'}],
                    ()=>new Promise((resolve,reject)=>{window.rejectFrame=reject}));
            }''')
            modal = page.locator('.table-form-modal')
            controls(modal)
            modal.evaluate("n=>n.style.height='700px'")
            assert modal.evaluate("n=>Math.abs(n.getBoundingClientRect().bottom-n.querySelector('footer').getBoundingClientRect().bottom)<3")
            assert abs(modal.bounding_box()['height']-700)<2
            assert modal.evaluate("n=>getComputedStyle(n).resize==='both'")
            modal.locator('[data-frame-action=minimize]').click()
            assert modal.bounding_box()['height'] < 100
            assert not page.locator('#app').evaluate('n=>n.inert')
            modal.locator('[data-frame-action=minimize]').click()
            expect(modal.locator('[name=name]')).to_have_value('Preserved draft')
            assert page.locator('#app').evaluate('n=>n.inert')
            modal.locator('[type=submit]').click()
            page.keyboard.press('Escape')
            expect(modal).to_be_visible()
            expect(modal.locator('[data-frame-action=close]')).to_be_disabled()
            page.evaluate("window.rejectFrame(Error('Synthetic failure'))")
            expect(modal.locator('[role=alert]')).to_have_text('Synthetic failure')
            with page.expect_popup() as popup_event:
                modal.locator('[data-frame-action=detach]').click()
            popup = popup_event.value
            popup.on('pageerror', lambda error: errors.append(str(error)))
            detached = popup.locator('.table-form-modal')
            controls(detached)
            expect(detached.locator('[name=name]')).to_have_value('Preserved draft')
            assert not page.locator('#app').evaluate('n=>n.inert')
            detached.locator('[name=name]').fill('Detached draft')
            popup_action(popup, '[data-frame-action=detach]')
            expect(modal.locator('[name=name]')).to_have_value('Detached draft')
            assert page.locator('#app').evaluate('n=>n.inert')
            page.set_viewport_size({'width':320,'height':844})
            controls(modal)
            page.screenshot(path=str(output/'form-small.png'))
            page.keyboard.press('Escape')
            expect(modal).to_have_count(0)
            assert not page.locator('#app').evaluate('n=>n.inert')
            cases.append('Forms: footer, minimize/inert, save guard, detach/return drafts, 320px and Escape')

            page.set_viewport_size({'width':1440,'height':1000})
            # No titlebar or close button: module content still closes through its registered guard.
            page.evaluate('''async()=>{
                const {mountModal}=await import('/static/gravewright_table/modal.js');
                const section=document.createElement('section'); section.className='table-modal-window';
                section.innerHTML='<h2>Synthetic module</h2><p>Empty state</p>';
                window.allowFrameClose=false;
                window.moduleFrame=mountModal(section,{canClose:()=>window.allowFrameClose});
            }''')
            module = page.locator('.table-modal-window')
            controls(module)
            module.locator('[data-frame-action=close]').click()
            expect(module).to_be_visible()
            page.evaluate('window.allowFrameClose=true')
            with page.expect_popup() as popup_event:
                module.locator('[data-frame-action=detach]').click()
            popup = popup_event.value
            popup_action(popup, '[data-frame-action=close]')
            expect(module).to_have_count(0)
            page.wait_for_function('!document.querySelector(".ownership-modal-overlay")')
            cases.append('Headerless module modal: generated close respects guard and closes detached lifecycle')

            for template in ('map-create','map-settings','map-light-editor','map-wall-editor',
                             'token-editor','actor-form','journal-create','journal-folder-form'):
                page.evaluate('''async id=>{
                    const {mountModal}=await import('/static/gravewright_table/modal.js');
                    const fragment=document.getElementById(id).content.cloneNode(true);
                    const root=fragment.querySelector('[role=dialog],.directory-dialog') || fragment.firstElementChild;
                    root.dataset.frameSample=id;
                    window.sampleFrame=mountModal(root);
                }''', template)
                sample=page.locator('[data-frame-sample]')
                controls(sample)
                natural=sample.bounding_box()['height']
                sample.evaluate("n=>n.style.height='650px'")
                assert abs(sample.bounding_box()['height']-650)<2, template
                page.screenshot(path=str(output/f'{template}-resizable.png'))
                page.evaluate('window.sampleFrame.close(true)')
            cases.append('Scene, light, wall, token, actor and journal forms respect chosen heights')

            page.locator('.game-menubar__logo').click()
            house=page.locator('.house-menu')
            controls(house)
            with page.expect_popup() as popup_event:
                house.locator('[data-frame-action=detach]').click()
            popup=popup_event.value
            popup.on('pageerror', lambda error: errors.append(str(error)))
            popup.locator('.house-menu__section').nth(2).click(timeout=5000)
            expect(popup.locator('[data-dice-settings]')).to_be_visible()
            popup_action(popup, '[data-frame-action=detach]')
            expect(house.locator('[data-dice-settings]')).to_be_visible()
            house.locator('[data-frame-action=close]').click()
            expect(house).to_be_hidden()
            cases.append('Reactive preferences remain usable when detached and retain selected tab after return')
            assert not errors, errors
        finally:
            try: page.screenshot(path=str(output/'last-state.png'), timeout=2000)
            except Exception: pass
            browser.close()
    return {'passed':True,'cases':cases,'pageErrors':errors}


if __name__ == '__main__':
    harness.check_browser=check_browser
    harness.main()
