"""Exercise per-player clock, clue and mind-map grants on an isolated review server."""
import argparse
import json
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from dnd_host_surfaces import api, open_page


def open_tool(page, kind):
    button = page.locator(f'[data-{kind}-open]')
    if not button.is_visible():
        page.locator('[data-dock-menu-toggle]').click()
    button.click()


def language(page, locale):
    page.evaluate('''async locale=>{
      const csrf=await (await fetch('/__gravewright/csrf')).json();
      const response=await fetch('/inside/language',{method:'POST',headers:{Accept:'application/json',[csrf.header]:csrf.token,'Content-Type':'application/x-www-form-urlencoded'},body:new URLSearchParams({locale,next:location.pathname})});
      if(!response.ok)throw Error('Language selection failed');
    }''', locale)
    page.reload()
    page.wait_for_function('locale=>window.gravewright?.i18n.locale===locale', arg=locale)
    page.wait_for_selector('[data-onboarding-ready=true]')
    preference = page.locator('.entry-preferences-modal')
    if preference.count():
        preference.locator('[data-close]').click()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--seed', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    seed = json.loads(args.seed.read_text())
    assert seed['kind'] == 'dnd-isolated-review' and seed['base'].startswith('http://127.0.0.1:')
    args.output.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=['--no-sandbox'])
        errors = []
        gc, gm = open_page(browser, seed, 'gm', errors)
        fixtures = api(gm, '''
          for(const kind of ['clocks','clues','mindmaps']) {
            for(const row of (await api[kind].state({}))[kind].filter(row=>row.name.startsWith('Authorized '))) {
              const state=await api.ownership.read({kind,id:row.id});
              await api.ownership.update({kind,id:row.id,version:state.version,permissions:{default:'none'}});
            }
          }
          const clock=(await api.clocks.create({name:'Authorized expedition clock',description:'Synthetic clock content',visibility:'players',pinned:true})).clock;
          const clue=(await api.clues.create({name:'Authorized discovered clue',content:'Synthetic clue content',gmNotes:'NEVER_SEND_GM_NOTES',segments:4,value:4,visibility:'players',pinned:true})).clue;
          const mindmap=(await api.mindmaps.create({name:'Authorized investigation map',visibility:'players',document:{nodes:[{id:crypto.randomUUID(),label:'Synthetic central idea'}],edges:[]}})).mindmap;
          const rows={clocks:clock.id,clues:clue.id,mindmaps:mindmap.id};
          for(const [kind,id] of Object.entries(rows)){
            const state=await api.ownership.read({kind,id});
            await api.ownership.update({kind,id,version:state.version,permissions:{default:'none'}});
          }
          return rows;
        ''')
        pc, player = open_page(browser, seed, 'player', errors)
        oc, other = open_page(browser, seed, 'reader', errors)
        for kind, singular in [('clocks','clock'),('clues','clue'),('mindmaps','mindmap')]:
            for page in (player, other):
                expect(page.locator(f'[data-{kind}-open]')).to_have_js_property('hidden', True)
                assert api(page, 'return (await api[args].state({}))[args];', kind) == []
            open_tool(gm, kind)
            panel = gm.locator('[data-mindmap-directory]' if kind == 'mindmaps' else f'[data-{singular}-panel]')
            row = panel.locator(f'[data-{singular}-id="{fixtures[kind]}"]')
            row.get_by_role('button', name='Permissions', exact=True).click()
            dialog = gm.locator('.ownership-dialog')
            expect(dialog).to_be_visible()
            dialog.locator(f'select[name="{seed["users"]["player"]}"]').select_option('read')
            dialog.screenshot(path=str(args.output / f'{kind}-permissions.png'))
            dialog.locator('[type=submit]').click()
            expect(dialog).to_have_count(0)
            expect(panel).to_be_visible()
            expect(player.locator(f'[data-{kind}-open]')).to_have_js_property('hidden', False, timeout=20000)
            expect(other.locator(f'[data-{kind}-open]')).to_have_js_property('hidden', True)
            projected = api(player, 'return (await api[args].state({}))[args];', kind)
            assert len(projected) == 1 and not projected[0]['canEdit'] and not projected[0]['canConfigure']
            assert 'NEVER_SEND_GM_NOTES' not in json.dumps(projected)
            open_tool(player, kind)
            player_panel = player.locator('[data-mindmap-directory]' if kind == 'mindmaps' else f'[data-{singular}-panel]')
            player_row = player_panel.locator(f'[data-{singular}-id="{fixtures[kind]}"]')
            expect(player_row).to_be_visible()
            expect(player_row.get_by_role('button', name='Permissions', exact=True)).to_have_count(0)
            if kind == 'mindmaps':
                player_row.locator('.mindmaps__open').click()
                detail = player.locator('.mindmap-editor')
            else:
                player_row.locator('[data-progress-details-trigger]').dblclick()
                detail = player.locator(f'[data-progress-details={singular}]')
            expect(detail).to_be_visible()
            detail.screenshot(path=str(args.output / f'{kind}-player.png'))
            # Revocation uses the actual GM editor while the reader keeps the document open.
            row.get_by_role('button', name='Permissions', exact=True).click()
            dialog = gm.locator('.ownership-dialog')
            dialog.locator(f'select[name="{seed["users"]["player"]}"]').select_option('none')
            dialog.locator('[type=submit]').click()
            expect(dialog).to_have_count(0)
            expect(detail).to_have_count(0, timeout=20000)
            expect(player.locator(f'[data-{kind}-open]')).to_have_js_property('hidden', True)
            assert api(player, 'return (await api[args].state({}))[args];', kind) == []
            if player_panel.count():
                player_panel.locator('[data-frame-action=close]').click()
            panel.locator('[data-frame-action=close]').click()
        gm.set_viewport_size({'width': 390, 'height': 844})
        for locale, label in [('en', 'Permissions'), ('pt-BR', 'Permissões'), ('es', 'Permisos')]:
            language(gm, locale)
            open_tool(gm, 'clocks')
            panel = gm.locator('[data-clock-panel]')
            row = panel.locator(f'[data-clock-id="{fixtures["clocks"]}"]')
            row.get_by_role('button', name=label, exact=True).click()
            dialog = gm.locator('.ownership-dialog')
            expect(dialog).to_be_visible()
            expect(dialog.locator('#ownership-title')).to_contain_text(label)
            box = dialog.bounding_box()
            assert box['x'] >= 0 and box['x'] + box['width'] <= 391, box
            dialog.screenshot(path=str(args.output / f'permissions-narrow-{locale}.png'))
            dialog.locator('[data-frame-action=close]').click()
            panel.locator('[data-frame-action=close]').click()
        language(gm, 'en')
        assert not errors, errors
        (args.output/'result.json').write_text(json.dumps({'perPlayerAccess':True,'revocationClosesDocuments':True,'privateNotesFiltered':True,'pageErrors':errors},indent=2))
        browser.close()


if __name__ == '__main__':
    main()
