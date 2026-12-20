"""Native tool presentations and Translator controls in a disposable table.

Optional GRAVEWRIGHT_REVIEW_PACKAGES is a JSON list of local ZIP paths. Packages
are installed only in the fixture; authored package content is never captured.
"""
import json
import os
from pathlib import Path
import subprocess
import sys

from playwright.sync_api import expect, sync_playwright
import map_builder as harness
from dnd_host_surfaces import api, open_page
from tool_permissions import open_tool, language


def check_browser(base, seed, output, executable, db_snapshot):
    archives = json.loads(os.environ.get('GRAVEWRIGHT_REVIEW_PACKAGES', '[]'))
    if archives:
        subprocess.run([sys.executable, '-c', '''
import django; django.setup()
import json, sys
from pathlib import Path
from gravewright.modules.packages import host
from gravewright.campaigns.models import Campaign
from zipfile import ZipFile
service = host(); table = Campaign.objects.get(pk=sys.argv[1])
state = service.state(table.pk)
modules = {p['id']:p['version'] for p in state['modules']}
for name in json.loads(sys.argv[2]):
    with ZipFile(name) as archive: manifest=json.loads(archive.read('manifest.json'))
    service.install_local(Path(name).read_bytes())
    modules[manifest['id']] = manifest['version']
    if 'system' in manifest:
        table.system = manifest['id']; table.save(update_fields=['system'])
service.configure(table.pk, modules, state['replacements'], state['moduleSetRevision'])
''', seed['campaign'], json.dumps(archives)], check=True, env=os.environ.copy(), cwd=harness.ROOT)
    errors, cases = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        seed = {**seed, 'base': base}
        gc, gm = open_page(browser, seed, 'gm', errors)
        pc, player = open_page(browser, seed, 'player', errors)
        sc = browser.new_context(viewport={'width':1440,'height':1000})
        sc.add_cookies([{**seed['sessions']['streamer'], 'url':base}])
        streamer = sc.new_page(); streamer.on('pageerror', lambda error: errors.append(str(error)))
        streamer.goto(base + '/game/' + seed['campaign'])
        streamer.wait_for_function('!!window.gravewright')
        fixtures = api(gm, '''
          const clock=(await api.clocks.create({name:'Presented clock',description:'Synthetic clock content',visibility:'players',scopeSceneId:null})).clock;
          const clue=(await api.clues.create({name:'Presented clue',content:'Synthetic clue content',gmNotes:'PRIVATE_GM_NOTES',segments:4,value:4,visibility:'players',scopeSceneId:null})).clue;
          const mindmap=(await api.mindmaps.create({name:'Presented mind map',visibility:'players',scopeSceneId:null,document:{nodes:[{id:crypto.randomUUID(),label:'Synthetic idea'}],edges:[]}})).mindmap;
          return {clock:clock.id,clue:clue.id,mindmap:mindmap.id};
        ''')
        for kind in ('clock', 'clue', 'mindmap'):
            if kind == 'mindmap':
                gm.evaluate('id=>window.gravewrightMindMaps.open(id)', fixtures[kind])
                window = gm.locator('[data-mindmap-editor]')
                window.locator('.mindmap-editor__name').fill('Presented mind map saved')
            else:
                open_tool(gm, kind + 's')
                panel = gm.locator(f'[data-{kind}-panel]')
                panel.locator(f'[data-{kind}-id="{fixtures[kind]}"] [data-{kind}-action=edit]').click()
                window = gm.locator(f'[data-{kind}-editor]')
                window.locator('[name=name]').fill(f'Presented {kind} saved')
            expect(window.locator('[data-show-players]')).to_have_text('Show Players')
            window.locator('[data-show-players]').click()
            dialog = gm.locator('.journal-presentation-modal')
            expect(dialog).to_be_visible()
            dialog.locator('[type=submit]').click()
            expect(dialog).to_have_count(0)
            for label, page in [('player', player), ('streamer', streamer)]:
                shown = page.locator('.document-presentation')
                expect(shown).to_be_visible(timeout=20000)
                expect(shown.locator('[data-show-players]')).to_have_count(0)
                assert 'PRIVATE_GM_NOTES' not in shown.inner_text()
                assert not shown.locator('input:not([disabled]):not([readonly]),textarea:not([disabled]):not([readonly])').count()
                page.set_viewport_size({'width':390,'height':844})
                shown.screenshot(path=str(output / f'{kind}-{label}.png'))
                box = shown.bounding_box(); assert box and box['x'] >= 0 and box['x']+box['width'] <= 391, box
                page.set_viewport_size({'width':1440,'height':1000})
            # Revoking access closes an already displayed projection.
            api(gm, '''const state=await api.ownership.read({kind:args.kind+'s',id:args.id});
              await api.ownership.update({kind:args.kind+'s',id:args.id,version:state.version,permissions:{default:'none'}});''', {'kind':kind,'id':fixtures[kind]})
            expect(player.locator('.document-presentation')).to_have_count(0, timeout=20000)
            expect(streamer.locator('.document-presentation')).to_have_count(0, timeout=20000)
            window.locator('[data-frame-action=close]').click()
            if kind != 'mindmap': panel.locator('[data-frame-action=close]').click()
            cases.append(kind + ': save, present, read-only, narrow viewport and revoke')
        for locale in ('en','pt-BR','es'):
            language(gm, locale)
            result = gm.evaluate('''async () => {
              const {conditionTooltip,conditionDurationFields}=await import('/static/gravewright_tokens/quick-controls.js');
              const t=key=>window.gravewright.i18n.t(key), form=document.createElement('form');
              conditionDurationFields(form);
              const tooltip=conditionTooltip({label:'Synthetic condition',duration:{type:'rounds',remaining:2,expires:'end'}});
              return {tooltip,expected:`Synthetic condition\\n2 ${t('rounds remaining')} · ${t('End of round')}`,
                duration:form.querySelector('label').firstChild.textContent,expectedDuration:t('Duration')};
            }''')
            assert result['tooltip']==result['expected'], result
            assert result['duration']==result['expectedDuration'], result
            # The real combat renderer must resolve source text through Translator.
            result = gm.evaluate('''() => {
              const root=document.createElement('div');root.dataset.isGm='true';root.innerHTML='<div data-combat-state></div>';document.body.append(root);
              window.GravewrightCombatPanel.renderPanel(root,{active:false,combatants:[],config:{}},{gm:true});
              const result={text:root.textContent,expected:window.gravewright.i18n.t('No combat is active in this table.')};
              root.remove();return result;
            }''')
            assert result['expected'] in result['text'], result
            cases.append(locale + ': token duration and combat Translator integration')
        assert not errors, errors
        gc.close(); pc.close(); sc.close(); browser.close()
    return {'cases':cases,'pageErrors':errors,'packagesInstalled':len(archives)}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
