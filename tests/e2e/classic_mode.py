"""Classic and Gravewright layouts share real controls in a disposable campaign."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import map_builder as harness


def install_fixture_system(campaign, output):
    """Enable item documents only in the database owned by this browser fixture."""
    assert Path(os.environ['GRAVEWRIGHT_DATABASE']).resolve() == output / 'fixture' / 'review.sqlite3'
    source = '''
from io import BytesIO
import json, os
from zipfile import ZipFile
from gravewright.campaigns.models import Campaign
from gravewright.modules.models import ModuleSet
from gravewright.modules.packages import host
manifest = {'id':'example.classic-review','version':'0.1.0','name':'Synthetic Classic review',
    'description':'Disposable browser fixture','author':'Gravewright tests','license':'MIT','entry':'main.js',
    'sdk':{'requires':'>=1.0.0 <2.0.0','tested':'1.0.0'},
    'system':{'actorTypes':[{'id':'character','label':'Character'}],
              'itemTypes':[{'id':'gear','label':'Gear'}]}}
archive = BytesIO()
with ZipFile(archive,'w') as package:
    package.writestr('manifest.json',json.dumps(manifest))
    package.writestr('main.js','export default {start(){},stop(){}};')
host().install_local(archive.getvalue(), expected_type='system')
campaign = Campaign.objects.get(pk=os.environ['CLASSIC_REVIEW_CAMPAIGN'])
campaign.system = manifest['id']
campaign.save(update_fields=['system'])
modules = ModuleSet.objects.get(campaign=campaign)
modules.modules = {**modules.modules, manifest['id']:manifest['version']}
modules.save(update_fields=['modules'])
'''
    subprocess.run([sys.executable, '-B', 'manage.py', 'shell', '-c', source],
                   cwd=harness.ROOT, env={**os.environ, 'CLASSIC_REVIEW_CAMPAIGN': campaign},
                   check=True, capture_output=True, text=True)


def check_browser(base, seed, output, executable, db_snapshot):
    from scripts.runtime_storage import configure_runtime_storage
    configure_runtime_storage(harness.ROOT, output / 't')
    from playwright.sync_api import expect, sync_playwright

    errors, cases, contexts = [], [], []
    campaign = seed['campaign']
    install_fixture_system(campaign, output)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            **({'executable_path': str(executable)} if executable else {}))

        def client(role):
            context = browser.new_context(viewport={'width': 1440, 'height': 1000})
            contexts.append(context)
            context.add_cookies([{**seed['sessions'][role], 'url': base}])
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(f'{role}: {error}'))
            page.goto(f'{base}/game/{campaign}')
            ready(page)
            return page

        def ready(page):
            page.wait_for_function('!!window.gravewrightMaps?.board?.viewport() && !!window.gravewrightDice')

        def house(page):
            menu = page.locator('.house-menu')
            if not menu.is_visible():
                page.locator('.game-menubar__logo').click()
            expect(menu).to_be_visible()
            return menu

        def mode(page, value):
            menu = house(page)
            menu.locator('[data-house-section=interface]').click()
            menu.locator('[data-interface-mode-choice]').select_option(value)
            expect(page.locator('#table-workspace')).to_have_attribute('data-interface-mode', value)
            menu.locator('.house-menu__close').click()

        def open_entry(page, name):
            tab = page.locator(f'[data-classic-tab="{name}"]')
            if tab.is_visible():
                tab.click()
            else:
                panels_menu(page).locator(f'[data-classic-menu-entry="panel:{name}"]').click()

        def directory(page, name):
            open_entry(page, name)
            panel = page.locator(f'[data-classic-panel="{name}"]')
            expect(panel).to_be_visible()
            assert not page.locator('#table-workspace').evaluate('el => !!el.closest("[inert]")')
            return panel

        def modal_directory(page, name):
            selectors = {'mindmaps': '[data-mindmap-directory]', 'clues': '[data-clue-panel]',
                         'clocks': '[data-clock-panel]'}
            open_entry(page, name)
            modal = page.locator(selectors[name])
            expect(modal).to_be_visible()
            expect(modal).to_have_attribute('role', 'dialog')
            expect(modal).to_have_attribute('aria-modal', 'true')
            assert modal.get_attribute('data-classic-panel') is None
            assert modal.get_attribute('data-classic-docked') is None
            expect(modal.locator('header').first).to_be_visible()
            expect(modal.locator('header [data-frame-action]')).to_have_count(4)
            page.keyboard.press('Tab')
            assert modal.evaluate('el => el.contains(document.activeElement)')
            return modal

        def panels_menu(page):
            menu = page.locator('.classic-panel-menu')
            if not menu.is_visible():
                page.locator('[data-classic-more]').click()
            expect(menu).to_be_visible()
            return menu

        def visible_tabs(page):
            return page.locator('[data-classic-tab]:visible').evaluate_all(
                'nodes => nodes.map(node => node.dataset.classicTab)')

        def single_row(page):
            page.mouse.move(2, 2)
            geometry = page.locator('[data-classic-sidebar]').evaluate('''sidebar => {
                const bar=sidebar.querySelector('.classic-sidebar__bar'), bounds=bar.getBoundingClientRect();
                const style=getComputedStyle(bar), strip=sidebar.querySelector('[data-classic-tabs]');
                const tabs=[...strip.querySelectorAll('button')].filter(tab=>tab.getClientRects().length);
                const more=sidebar.querySelector('[data-classic-more]'), minimize=sidebar.querySelector('[data-classic-minimize]');
                const controls=[...tabs,more,minimize], boxes=controls.map(node=>node.getBoundingClientRect());
                const left=bounds.left+parseFloat(style.borderLeftWidth)+parseFloat(style.paddingLeft);
                const right=bounds.right-parseFloat(style.borderRightWidth)-parseFloat(style.paddingRight);
                const center=boxes[0].y+boxes[0].height/2;
                return {row:boxes.every(box=>Math.abs(box.y+box.height/2-center)<1),
                    fits:strip.scrollWidth<=strip.clientWidth+1 && boxes.every((box,index)=>
                        box.left>=left-1 && box.right<=right+1 &&
                        box.top>=bounds.top-1 && box.bottom<=bounds.bottom+1 &&
                        box.width>=36 && box.height>=(index===boxes.length-1?28:36)),
                    reachable:controls.every((control,index)=>control.contains(document.elementFromPoint(
                        boxes[index].x+boxes[index].width/2,boxes[index].y+boxes[index].height/2))),
                    equalSlots:boxes.every(box=>Math.abs(box.width-boxes[0].width)<1),
                    contiguous:boxes.every((box,index)=>!index||Math.abs(box.left-boxes[index-1].right)<1),
                    fullWidth:Math.abs(boxes[0].left-left)<1&&Math.abs(boxes.at(-1).right-right)<1,
                    compactMinimize:Math.abs(boxes.at(-1).height-28)<1,
                    transparentMinimize:getComputedStyle(minimize).backgroundColor==='rgba(0, 0, 0, 0)'};
            }''')
            assert all(geometry.values()), geometry

        def fit_viewport(page, element):
            box = element.bounding_box()
            assert box, 'Expected a visible element'
            width, height = page.viewport_size['width'], page.viewport_size['height']
            assert box['x'] >= -1 and box['y'] >= -1, box
            assert box['x'] + box['width'] <= width + 1, box
            assert box['y'] + box['height'] <= height + 1, box

        gm = None
        try:
            gm = client('gm')
            # Preserve the runtime node and draft, not a second implementation of Chat.
            gm.evaluate('window.__classicBoardBefore=document.querySelector(".game-board")')
            mode(gm, 'classic')
            assert gm.evaluate('window.__classicBoardBefore===document.querySelector(".game-board")')
            expect(gm.locator('.game-menubar')).to_be_visible()
            expect(gm.locator('.game-dock [data-dock-tool=select]:visible')).to_be_visible()
            rail = gm.locator('.game-dock')
            rail_box = rail.bounding_box()
            stage_box = gm.locator('.game-table__stage').bounding_box()
            assert abs(rail_box['y'] + rail_box['height'] / 2 - (stage_box['y'] + stage_box['height'] / 2)) < 2
            assert rail.evaluate('el => getComputedStyle(el).backgroundColor') == 'rgba(0, 0, 0, 0)'
            assert stage_box['x'] == 0
            assert visible_tabs(gm) == ['chat', 'scenes', 'actors', 'journals', 'combat'], visible_tabs(gm)
            single_row(gm)

            for name in ('chat', 'actors', 'scenes', 'journals', 'items', 'combat', 'content'):
                panel = directory(gm, name)
                fit_viewport(gm, panel)
                assert panel.bounding_box()['height'] > 500, (name, panel.bounding_box())
            cases.append('The seven original sidebar directories retain their real components')

            for name in ('mindmaps', 'clues', 'clocks'):
                modal = modal_directory(gm, name)
                gm.screenshot(path=str(output / f'classic-{name}-modal.png'))
                gm.keyboard.press('Escape')
                expect(modal).to_have_count(0)
                assert not gm.locator('#table-workspace').evaluate('el => !!el.closest("[inert]")')
                expect(gm.locator('[data-classic-more]')).to_be_focused()
            cases.append('Mind maps, clues and progress clocks retain original modal headers, focus and Escape behavior')

            # Mind-map creation and editing retain the original modal lifecycle.
            mindmaps = modal_directory(gm, 'mindmaps')
            mindmaps.get_by_role('button', name='New mind map', exact=True).click()
            form = gm.locator('[data-mindmap-settings-id=""]')
            expect(form).to_be_visible()
            form.locator('[name=name]').fill('Synthetic private Classic mind map')
            form.locator('[type=submit]').click()
            expect(form).to_have_count(0)
            editor = gm.locator('[data-mindmap-editor]')
            expect(editor).to_be_visible()
            gm.keyboard.press('Escape')
            expect(editor).to_have_count(0)
            expect(mindmaps).to_be_visible()
            gm.keyboard.press('Escape')
            expect(mindmaps).to_have_count(0)
            mindmaps = modal_directory(gm, 'mindmaps')
            mindmaps.locator('.mindmaps__open').filter(has_text='Synthetic private Classic mind map').click()
            editor = gm.locator('[data-mindmap-editor]')
            expect(editor).to_be_visible()
            assert editor.get_attribute('data-classic-panel') is None
            expect(editor.locator('[data-mindmap-canvas]')).to_be_visible()
            gm.keyboard.press('Escape')
            expect(editor).to_have_count(0)
            expect(mindmaps).to_be_visible()
            gm.keyboard.press('Escape')
            expect(mindmaps).to_have_count(0)
            directory(gm, 'chat')
            cases.append('Mind-map creation and editor restore usable sidebar controls after the modal closes')

            menu = house(gm)
            expect(menu.locator('[data-house-section]')).to_have_count(8)
            menu.locator('[data-house-section=system]').click()
            expect(menu.locator('#house-system')).to_be_visible()
            expect(menu.locator('#house-system input, #house-system select')).to_have_count(0)
            menu.locator('.house-menu__close').click()
            cases.append('The logo opens the original eight-section settings modal with a read-only system')

            directory(gm, 'chat')
            clear = gm.locator('#chat-form [data-chat-compose-actions] [data-chat-clear]')
            expect(clear).to_be_visible()
            gm.evaluate('window.__classicClearBefore=document.querySelector("[data-chat-clear]")')
            send = gm.locator('#chat-form [type=submit]')
            clear_box, send_box = clear.bounding_box(), send.bounding_box()
            assert abs(clear_box['y'] - send_box['y']) < 2, (clear_box, send_box)
            gm.locator('#chat-form textarea').fill('Synthetic message to verify the original clear action')
            send.click()
            expect(gm.locator('#chat-log article')).to_have_count(1)
            clear.click()
            confirmation = gm.locator('.chat-moderation-modal')
            expect(confirmation).to_be_visible()
            expect(confirmation).to_have_attribute('role', 'dialog')
            confirmation.locator('[data-chat-cancel]').click()
            expect(confirmation).to_have_count(0)
            expect(gm.locator('#chat-log article')).to_have_count(1)
            clear.click()
            expect(confirmation).to_be_visible()
            confirmation.locator('[data-chat-confirm]').click()
            expect(confirmation).to_have_count(0)
            expect(gm.locator('#chat-log article')).to_have_count(0)
            gm.locator('[data-classic-more]').click()
            more = gm.locator('.classic-panel-menu')
            expect(more).to_be_visible()
            clear_label = gm.locator('[data-chat-clear]').get_attribute('aria-label')
            expect(more.get_by_role('menuitem', name=clear_label, exact=True)).to_have_count(0)
            # Only dock entries belong to Panels; window header actions stay local.
            expect(more.locator('[role=menuitem]:not([data-classic-menu-entry])')).to_have_count(0)
            more.get_by_role('menuitem', name='Settings', exact=True).click()
            expect(gm.locator('.house-menu')).to_be_visible()
            gm.locator('.house-menu__close').click()
            cases.append('The original GM clear button works beside Send; Panels contains no window header commands')

            # Mini Paint must execute the real drawing command and persist it.
            gm.locator('.game-dock [data-dock-tool=draw]:visible').click()
            paint = gm.locator('.drawing-paint')
            expect(paint).to_be_visible()
            fit_viewport(gm, paint)
            paint.get_by_role('button', name='Brush', exact=True).click()
            gm.mouse.move(180, 260)
            gm.mouse.down()
            gm.mouse.move(370, 315, steps=8)
            gm.mouse.up()
            gm.wait_for_function('''async scene=>{
                const response=await fetch(`/api/maps/${scene}/state`);
                return (await response.json()).drawings.rows.length>0;
            }''', arg=seed['selectedScene'])
            paint.locator('[data-frame-action=close]').click()
            gm.locator('.game-dock [data-dock-tool=measure]:visible').click()
            expect(gm.locator('.measure-panel')).to_be_visible()
            gm.locator('.measure-panel').locator('[data-frame-action=close]').click()
            cases.append('Mini Paint persists real scene drawing commands and the original measurement palette opens')

            chat = directory(gm, 'chat')
            draft = chat.locator('textarea').first
            draft.fill('Synthetic draft retained across layouts')
            gm.evaluate('window.__classicChatBefore=document.getElementById("chat-panel")')
            initial_width = chat.bounding_box()['width']
            resize = gm.locator('[data-classic-resize]')
            handle = resize.bounding_box()
            assert handle
            hit = gm.evaluate('''point=>{
                const node=document.elementFromPoint(point.x+point.width/2,point.y+point.height/2);
                return {tag:node?.tagName,id:node?.id,classes:node?.className,
                    resizer:!!node?.closest('[data-classic-resize]')};
            }''', handle)
            assert hit['resizer'], ('Sidebar resize handle is covered', hit)
            gm.mouse.move(handle['x'] + handle['width'] / 2, handle['y'] + handle['height'] / 2)
            gm.mouse.down()
            gm.mouse.move(handle['x'] - 75, handle['y'] + handle['height'] / 2, steps=5)
            gm.mouse.up()
            expect(chat).to_be_visible()
            chosen_width = chat.bounding_box()['width']
            assert chosen_width > initial_width + 40, (initial_width, chosen_width)
            gm.locator('[data-classic-minimize]').click()
            expect(chat).to_be_hidden()
            gm.locator('[data-classic-restore]').click()
            expect(chat).to_be_visible()
            expect(draft).to_have_value('Synthetic draft retained across layouts')
            assert abs(chat.bounding_box()['width'] - chosen_width) < 2
            tools_toggle = gm.locator('[data-classic-tools-toggle]')
            tools_toggle.focus()
            gm.keyboard.press('Enter')
            expect(tools_toggle).to_have_attribute('aria-expanded', 'false')
            expect(gm.locator('[data-dock-entry="tool:game:select"]')).to_be_hidden()
            gm.screenshot(path=str(output / 'classic-tools-collapsed.png'))
            mode(gm, 'gravewright')
            expect(gm.locator('#chat-panel > header [data-chat-clear]')).to_be_visible()
            assert gm.evaluate('window.__classicClearBefore===document.querySelector("[data-chat-clear]")')
            expect(tools_toggle).to_be_hidden()
            expect(gm.locator('[data-dock-entry="tool:game:select"]')).to_be_visible()
            assert gm.evaluate('window.__classicChatBefore===document.getElementById("chat-panel")')
            expect(draft).to_have_value('Synthetic draft retained across layouts')
            mode(gm, 'classic')
            directory(gm, 'chat')
            expect(gm.locator('#chat-form [data-chat-compose-actions] [data-chat-clear]')).to_be_visible()
            assert gm.evaluate('window.__classicClearBefore===document.querySelector("[data-chat-clear]")')
            expect(draft).to_have_value('Synthetic draft retained across layouts')
            gm.reload()
            ready(gm)
            expect(gm.locator('#table-workspace')).to_have_attribute('data-interface-mode', 'classic')
            expect(tools_toggle).to_have_attribute('aria-expanded', 'false')
            expect(gm.locator('[data-dock-entry="tool:game:select"]')).to_be_hidden()
            tools_toggle.click()
            expect(gm.locator('[data-dock-entry="tool:game:select"]')).to_be_visible()
            chat = directory(gm, 'chat')
            assert abs(chat.bounding_box()['width'] - chosen_width) < 2
            gm.screenshot(path=str(output / 'classic-desktop.png'))
            cases.append('Resizing, minimization and switching preserve runtime nodes and drafts; layout and width survive reload')
            cases.append('Transparent tools stay vertically centered; keyboard collapse survives layout switching and reload')

            # The bar must follow the same preferences as the original dock.
            menu = house(gm)
            menu.locator('[data-house-section=interface]').click()
            menu.locator('[data-dock-placement="panel:actors"]').select_option('hidden')
            for name in ('scenes', 'journals', 'items', 'content', 'mindmaps', 'clues', 'clocks', 'settings'):
                menu.locator(f'[data-dock-placement="panel:{name}"]').select_option('dock')
            up = menu.locator('[data-dock-preference-row="panel:combat"] [data-dock-move=up]')
            for _ in range(10):
                if not up.is_enabled():
                    break
                up.click()
            menu.locator('.house-menu__close').click()
            expected_pinned = gm.locator('[data-dock-primary] [data-dock-entry]').evaluate_all('''nodes=>nodes
                .filter(node=>!node.hidden&&!node.hasAttribute('data-dock-user-hidden'))
                .map(node=>node.dataset.dockEntry.slice(6))''')
            assert expected_pinned[0] == 'combat' and 'actors' not in expected_pinned, expected_pinned

            resize = gm.locator('[data-classic-resize]')
            resize.focus()
            for _ in range(20):
                gm.keyboard.press('ArrowRight')
            expect(resize).to_have_attribute('aria-valuenow', '280')
            single_row(gm)
            narrow = visible_tabs(gm)
            assert narrow == expected_pinned[:len(narrow)], (narrow, expected_pinned)
            assert len(narrow) < len(expected_pinned), (narrow, expected_pinned)
            more = panels_menu(gm)
            entries = more.locator('[data-classic-menu-entry]').evaluate_all(
                'nodes=>nodes.map(node=>node.dataset.classicMenuEntry)')
            for name in expected_pinned:
                assert ('panel:' + name in entries) is (name not in narrow), (name, entries, narrow)
            assert 'panel:actors' not in entries, entries
            gm.screenshot(path=str(output / 'classic-single-row-overflow.png'))
            gm.keyboard.press('Escape')

            resize.focus()
            for _ in range(20):
                gm.keyboard.press('ArrowLeft')
            expect(resize).to_have_attribute('aria-valuenow', '520')
            single_row(gm)
            wide = visible_tabs(gm)
            assert wide == expected_pinned[:len(wide)] and len(wide) > len(narrow), (narrow, wide)
            for name in ('mindmaps', 'clues', 'clocks'):
                expect(gm.locator(f'[data-classic-tab="{name}"]')).to_be_visible()
                modal = modal_directory(gm, name)
                gm.keyboard.press('Escape')
                expect(modal).to_have_count(0)
                expect(gm.locator('[data-classic-panel=chat]')).to_be_visible()
            expect(gm.locator('[data-classic-tab=settings]')).to_be_visible()
            gm.locator('[data-classic-tab=settings]').click()
            expect(gm.locator('.house-menu')).to_be_visible()
            gm.locator('.house-menu .house-menu__close').click()
            gm.reload()
            ready(gm)
            directory(gm, 'chat')
            assert visible_tabs(gm) == wide, (visible_tabs(gm), wide)
            menu = house(gm)
            menu.locator('[data-house-section=interface]').click()
            menu.locator('[data-dock-reset]').click()
            menu.locator('.house-menu__close').click()
            assert visible_tabs(gm) == ['chat', 'scenes', 'actors', 'journals', 'combat'], visible_tabs(gm)
            resize.focus()
            gm.keyboard.press('Home')
            single_row(gm)
            cases.append('Equal-width slots fill one row in dock order; Panels follows the tabs, minimize stays last and overflow responds to resizing')

            player = client('player')
            mode(player, 'classic')
            expect(player.locator('[data-classic-tab=search]')).to_be_visible()
            assert visible_tabs(player) == ['chat', 'actors', 'combat', 'journals', 'items', 'search'], visible_tabs(player)
            single_row(player)
            for name in ('journals', 'items'):
                directory(player, name)
            player.locator('[data-classic-tab=search]').click()
            expect(player.locator('[data-command-palette]')).to_be_visible()
            player.keyboard.press('Escape')
            player.screenshot(path=str(output / 'classic-player-tabs.png'))
            mode(player, 'gravewright')
            assert player.locator('[data-dock-primary] [data-dock-entry]').evaluate_all(
                'nodes=>nodes.map(node=>node.dataset.dockEntry)') == ['panel:chat', 'panel:actors', 'panel:combat']
            mode(player, 'classic')
            expect(player.locator('[data-classic-tab=search]')).to_be_visible()
            for name in ('mindmaps', 'clues', 'clocks', 'content'):
                expect(player.locator(f'[data-classic-tab="{name}"]')).to_be_hidden()
                expect(panels_menu(player).locator(f'[data-classic-menu-entry="panel:{name}"]')).to_have_count(0)
                player.keyboard.press('Escape')
            expect(player.get_by_text('Synthetic private Classic mind map', exact=True)).to_have_count(0)
            directory(player, 'chat')
            expect(player.locator('[data-chat-clear]')).to_have_count(0)
            player.locator('.game-dock [data-dock-tool=draw]:visible').click()
            expect(player.locator('.drawing-paint')).to_be_visible()
            player.locator('.drawing-paint').locator('[data-frame-action=close]').click()
            cases.append('Classic respects player visibility and preserves participant drawing access')

            for locale in ('pt-BR', 'es', 'en'):
                harness.change_locale(gm, locale, campaign)
                gm.reload()
                ready(gm)
                expect(gm.locator('#table-workspace')).to_have_attribute('data-interface-mode', 'classic')
                directory(gm, 'chat')
                for width, height in ((1024, 768), (390, 844), (320, 720)):
                    gm.set_viewport_size({'width': width, 'height': height})
                    panel = directory(gm, 'chat')
                    fit_viewport(gm, panel)
                    gm.locator('[data-classic-minimize]').click()
                    expect(gm.locator('[data-classic-restore]')).to_be_visible()
                    gm.locator('[data-classic-restore]').click()
                    single_row(gm)
                    gm.screenshot(path=str(output / f'classic-{locale}-{width}.png'))
                gm.set_viewport_size({'width': 1440, 'height': 1000})
            cases.append('English, Portuguese and Spanish retain usable sidebar and collapse controls at desktop and mobile widths')
            assert not errors, errors
        finally:
            if gm and not gm.is_closed():
                try:
                    gm.screenshot(path=str(output / 'last-state.png'), timeout=2000)
                except Exception:
                    pass
            for context in contexts:
                context.close()
            browser.close()
    return {'passed': True, 'cases': cases, 'pageErrors': errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
