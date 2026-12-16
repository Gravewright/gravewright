"""Participant entry settings, opt-out, existing controls and localized small screens."""
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from scripts.runtime_storage import configure_runtime_storage
    configure_runtime_storage(harness.ROOT, output / 't')
    from playwright.sync_api import sync_playwright, expect

    errors, cases = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        try:
            def page_for(role):
                context = browser.new_context(viewport={'width':1440,'height':1000})
                context.add_cookies([{**seed['sessions'][role], 'url':base}])
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f"{base}/game/{seed['campaign']}")
                page.wait_for_function('!!window.gravewrightRealtime')
                return page

            page = page_for('player')
            path = f"/api/containers/{seed['campaign']}/entry-preferences"
            def set_dismissed(value):
                page.evaluate('''async ({path,value})=>{
                    const {HttpClient}=await import('/static/gravewright_modules/http-client.js');
                    return new HttpClient().post(path,{dismissed:value});
                }''', {'path':path,'value':value})

            def reload_prompt():
                page.reload()
                expect(page.locator('.entry-preferences-modal')).to_be_visible()
                return page.locator('.entry-preferences-modal')

            # General fixtures opt out; this scenario explicitly opts its player in.
            page.wait_for_function("document.querySelector('#table-workspace').dataset.onboardingReady==='true'")
            set_dismissed(False)
            modal = reload_prompt()
            expect(modal.locator('select')).to_have_count(3)
            expect(modal.locator('[name=dismissed]')).not_to_be_checked()
            expect(modal.locator('[name=interfaceMode]')).to_be_focused()
            page.wait_for_function("document.querySelectorAll('.entry-preferences-modal [data-frame-action]').length===4")
            assert modal.locator('[data-frame-action]').evaluate_all('nodes=>nodes.map(n=>n.dataset.frameAction)') == ['reset','detach','minimize','close']
            def stored_mode():
                return page.evaluate('''() => {
                    const table=document.querySelector('#table-workspace');
                    return localStorage.getItem(`gravewright.interface.v1.${encodeURIComponent(table.dataset.profileId)}.${encodeURIComponent(table.dataset.tableId)}`);
                }''')
            original = stored_mode()
            modal.locator('[name=interfaceMode]').select_option('classic')
            expect(page.locator('body')).to_have_attribute('data-interface-mode','classic')
            expect(page.locator('[data-classic-sidebar]')).to_be_visible()
            assert stored_mode() == original
            modal.locator('[name=interfaceMode]').select_option('gravewright')
            expect(page.locator('body')).to_have_attribute('data-interface-mode','gravewright')
            expect(page.locator('[data-classic-sidebar]')).to_be_hidden()
            assert stored_mode() == original
            modal.locator('[name=interfaceMode]').select_option('classic')
            modal.locator('[name=conditions]').select_option('gravewright')
            modal.locator('[name=quality]').select_option('balanced')
            modal.locator('[type=submit]').click()
            expect(modal).to_have_count(0)
            expect(page.locator('body')).to_have_attribute('data-interface-mode','classic')
            expect(page.locator('html')).to_have_attribute('data-render-profile','balanced')
            expect(page.locator('[data-condition-choice=gravewright]')).to_have_attribute('aria-pressed','true')
            modal = reload_prompt()
            expect(modal.locator('[name=interfaceMode]')).to_have_value('classic')
            expect(modal.locator('[name=conditions]')).to_have_value('gravewright')
            expect(modal.locator('[name=quality]')).to_have_value('balanced')
            modal.locator('[name=dismissed]').check()
            modal.locator('[type=submit]').click()
            expect(modal).to_have_count(0)
            page.reload()
            page.wait_for_function("document.querySelector('#table-workspace').dataset.onboardingReady==='true'")
            expect(page.locator('.entry-preferences-modal')).to_have_count(0)
            fresh = page_for('player')
            fresh.wait_for_function("document.querySelector('#table-workspace').dataset.onboardingReady==='true'")
            expect(fresh.locator('.entry-preferences-modal')).to_have_count(0)
            fresh.context.close()
            cases.append('Three native preferences apply and persist; opt-out is remembered for the player on another browser context')

            page.locator('.game-menubar__logo').click()
            house = page.locator('.house-menu')
            house.locator('[data-house-section=interface]').click()
            house.locator('[data-entry-preferences-open]').click()
            modal = page.locator('.entry-preferences-modal')
            expect(modal).to_be_visible()
            expect(modal.locator('[name=dismissed]')).to_be_checked()
            modal.locator('[name=dismissed]').uncheck()
            modal.locator('[type=submit]').click()
            modal = reload_prompt()
            modal.locator('[name=interfaceMode]').select_option('gravewright')
            expect(page.locator('body')).to_have_attribute('data-interface-mode','gravewright')
            page.keyboard.press('Escape')
            expect(modal).to_have_count(0)
            expect(page.locator('body')).to_have_attribute('data-interface-mode','classic')
            modal = reload_prompt()
            modal.locator('[name=interfaceMode]').select_option('gravewright')
            modal.locator('[data-cancel]').click()
            expect(modal).to_have_count(0)
            expect(page.locator('body')).to_have_attribute('data-interface-mode','classic')
            modal = reload_prompt()
            original = stored_mode()
            modal.locator('[name=interfaceMode]').select_option('gravewright')
            modal.locator('[data-frame-action=close]').click()
            expect(modal).to_have_count(0)
            expect(page.locator('body')).to_have_attribute('data-interface-mode','classic')
            assert stored_mode() == original
            cases.append('Both interface modes preview immediately without storage writes; Escape, Cancel and Close restore the previous mode')
            cases.append('Interface settings reopen the prompt; opt-in, Escape and Cancel retain the expected choices')

            modal = reload_prompt()
            def reject_save(route):
                if route.request.method == 'POST': route.fulfill(status=503, content_type='application/json', body='{"error":"unavailable"}')
                else: route.continue_()
            page.route('**/entry-preferences', reject_save)
            modal.locator('[name=dismissed]').check()
            modal.locator('[type=submit]').click()
            expect(modal.locator('[role=alert]')).to_have_text('Could not save entry settings. Please try again.')
            expect(modal.locator('[type=submit]')).to_be_enabled()
            assert page.evaluate('path=>fetch(path).then(r=>r.json())',path) == {'dismissed':False}
            original = stored_mode()
            modal.locator('[name=interfaceMode]').select_option('gravewright')
            modal.locator('[type=submit]').click()
            expect(modal.locator('[role=alert]')).to_have_text('Could not save entry settings. Please try again.')
            modal.locator('[data-cancel]').click()
            expect(modal).to_have_count(0)
            expect(page.locator('body')).to_have_attribute('data-interface-mode','classic')
            assert stored_mode() == original
            page.unroute('**/entry-preferences', reject_save)
            modal = reload_prompt()
            modal.locator('[name=dismissed]').check()
            page.evaluate("() => {window.originalSetItem=Storage.prototype.setItem;Storage.prototype.setItem=function(){throw Error('Blocked storage')}}")
            modal.locator('[name=interfaceMode]').select_option('gravewright')
            modal.locator('[type=submit]').click()
            expect(modal.locator('[role=alert]')).to_have_text('Could not load or save interface preferences on this device.')
            expect(page.locator('body')).to_have_attribute('data-interface-mode','gravewright')
            page.evaluate('() => {Storage.prototype.setItem=originalSetItem}')
            modal.locator('[type=submit]').click()
            expect(modal).to_have_count(0)
            cases.append('Network and local-storage failures keep the prompt open with an error and allow retry')

            for locale, labels in (
                ('en', ['Entry settings','Condition style','Quality','Do not show again when entering this table']),
                ('pt-BR', ['Ajustes de entrada','Estilo de condições','Qualidade','Não mostrar novamente ao entrar na mesa']),
                ('es', ['Ajustes de entrada','Estilo de condiciones','Calidad','No volver a mostrar al entrar en esta mesa']),
            ):
                set_dismissed(False)
                harness.change_locale(page,locale,seed['campaign'])
                modal = reload_prompt()
                expect(modal.locator('header strong')).to_have_text(labels[0])
                expect(modal.locator('[name=quality] option:checked')).to_have_text('Balanced' if locale=='en' else 'Equilibrada')
                for name, text in zip(('conditions','quality','dismissed'), labels[1:]):
                    expect(modal.locator(f'[name={name}]').locator('..').locator('span')).to_have_text(text)
                for width in (1440,390,320):
                    page.set_viewport_size({'width':width,'height':844})
                    page.wait_for_timeout(100)
                    box = modal.bounding_box()
                    assert box['x']>=0 and box['x']+box['width']<=width+1, box
                    assert modal.evaluate('e=>e.scrollWidth<=e.clientWidth'), (locale,width)
                    page.screenshot(path=str(output/f'entry-{locale}-{width}.png'))
                page.set_viewport_size({'width':1440,'height':1000})
            cases.append('Shared modal frame, keyboard focus and localized content fit desktop, 390 px and 320 px')
            page.evaluate("window.dispatchEvent(new CustomEvent('gravewright:access-revoked'))")
            expect(page.locator('.entry-preferences-modal')).to_have_count(0)
            cases.append('Revoked access disposes the open modal')

            page = page_for('gm')
            page.wait_for_function("document.querySelector('#table-workspace').dataset.onboardingReady==='true'")
            set_dismissed(False)
            modal = reload_prompt()
            expect(modal.locator('[name=dismissed]')).not_to_be_checked()
            modal.locator('[name=interfaceMode]').select_option('classic')
            expect(page.locator('body')).to_have_attribute('data-interface-mode','classic')
            page.screenshot(path=str(output/'entry-gm-preview-classic.png'))
            modal.locator('[name=interfaceMode]').select_option('gravewright')
            expect(page.locator('body')).to_have_attribute('data-interface-mode','gravewright')
            page.screenshot(path=str(output/'entry-gm-preview-gravewright.png'))
            modal.locator('[name=interfaceMode]').select_option('classic')
            modal.locator('[type=submit]').click()
            expect(modal).to_have_count(0)
            expect(page.locator('body')).to_have_attribute('data-interface-mode','classic')
            modal = reload_prompt()
            modal.locator('[name=dismissed]').check()
            modal.locator('[type=submit]').click()
            expect(modal).to_have_count(0)
            page.reload()
            page.wait_for_function("document.querySelector('#table-workspace').dataset.onboardingReady==='true'")
            expect(page.locator('.entry-preferences-modal')).to_have_count(0)
            page.locator('.game-menubar__logo').click()
            house = page.locator('.house-menu')
            house.locator('[data-house-section=interface]').click()
            house.locator('[data-entry-preferences-open]').click()
            expect(page.locator('.entry-preferences-modal')).to_be_visible()
            page.screenshot(path=str(output/'entry-gm.png'))
            cases.append('GM receives entry settings despite dismissed legacy onboarding, can apply, opt out and reopen')
            other = page_for('streamer')
            other.wait_for_function("document.querySelector('#table-workspace').dataset.readOnly==='true'")
            expect(other.locator('.entry-preferences-modal')).to_have_count(0)
            expect(other.locator('[data-entry-preferences-open]')).to_have_count(0)
            other.context.close()
            cases.append('Streamer remains excluded')
            assert not errors, errors
        finally:
            browser.close()
    return {'passed':True,'cases':cases,'pageErrors':errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
