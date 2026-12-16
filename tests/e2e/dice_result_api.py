"""Exercise result renderers on authorized live and historical chat cards."""
import json
import os
import subprocess
import sys
from zipfile import ZipFile
import map_builder as harness

REGISTER = '''() => {
  window.rollMounts = []; window.rollDisposals = [];
  window.releaseRollRenderer = gravewright.ui.register('dice.result', {
    mode: 'replace',
    mount({root, context, signal, onDispose}) {
      if (!Object.isFrozen(context.roll.result.value)) throw Error('Mutable roll');
      rollMounts.push(context);
      const card = root.ownerDocument.createElement('div');
      card.className = 'fixture-roll-renderer';
      card.textContent = context.roll.expression + ' = ' + context.roll.result.value.value;
      root.append(card);
      onDispose(() => {
        if (!signal.aborted) throw Error('Cleanup before abort');
        rollDisposals.push(context.messageId);
      });
    }
  });
}'''


def check_browser(base, seed, output, executable, db_snapshot):
    from scripts.runtime_storage import configure_runtime_storage
    configure_runtime_storage(harness.ROOT, output / 't')
    from playwright.sync_api import sync_playwright, expect
    package = output / 'renderer.zip'
    with ZipFile(package, 'w') as archive:
        archive.writestr('manifest.json', json.dumps({
            'id':'fixture.roll-design', 'version':'1.0.0', 'name':'Roll design fixture',
            'description':'Disposable renderer', 'author':'Gravewright tests', 'license':'MIT',
            'entry':'main.js', 'sdk':{'requires':'>=1.0.0 <2.0.0','tested':'1.0.0'},
        }))
        archive.writestr('main.js', """export default {
          start(){window.signedRolls=[];window.signedDisposals=[];}, stop(){},
          register({register}) { register('dice.result', {mode:'replace', mount({root,context,onDispose,signal,api}) {
            if (api.context.tableId!==context.tableId) throw Error('Wrong table binding');
            signedRolls.push(context);
            const card=document.createElement('div');card.className='fixture-signed-roll';
            card.textContent=context.roll.expression+' = '+context.roll.result.value.value;root.append(card);
            onDispose(()=>{if(!signal.aborted)throw Error('Live disposal');signedDisposals.push(context.messageId);});
          }}); }
        };""")
    subprocess.run([sys.executable, '-c', """
import os,sys
os.environ['DJANGO_SETTINGS_MODULE']='config.settings'
import django;django.setup()
from pathlib import Path
from gravewright.modules.packages import host
host().install_local(Path(sys.argv[1]).read_bytes(), expected_type='module')
""", str(package)], cwd=harness.ROOT, env=os.environ.copy(), check=True, capture_output=True)
    errors, cases = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=str(executable)) if executable else pw.chromium.launch()
        try:
            pages = {}
            for role in ('gm', 'player'):
                context = browser.new_context(viewport={'width':1440,'height':1000})
                context.add_cookies([{**seed['sessions'][role], 'url':base}])
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f"{base}/game/{seed['campaign']}")
                page.wait_for_function('!!window.gravewrightRealtime && !!window.gravewrightMaps?.board')
                page.locator('.game-menubar__logo').click()
                menu = page.locator('.house-menu')
                menu.locator('[data-house-section=interface]').click()
                menu.locator('[data-interface-mode-choice]').select_option('classic')
                menu.locator('[data-frame-action=close]').click()
                page.locator('[data-classic-panel=chat]').click()
                assert page.evaluate("gravewright.capabilities().surfaces.includes('dice.result')")
                pages[role] = page
            gm, player = pages['gm'], pages['player']
            gm.evaluate('id=>gravewright.maps.navigate({mapId:id})',seed['broadcastScene'])
            gm.wait_for_function('id=>gravewrightMaps.current?.id===id',arg=seed['broadcastScene'])
            gm.evaluate("gravewrightRealtime.roll({expression:'1d4',label:'Attack',visibility:'public'})")
            for page in pages.values():
                expect(page.locator('#chat-log article')).to_have_count(1)
                page.evaluate(REGISTER)
                expect(page.locator('.fixture-roll-renderer')).to_have_count(1)
                expect(page.locator('#chat-log .dice-result')).to_be_hidden()
                expect(page.locator('#chat-log article > b')).to_be_visible()
            expect(gm.locator('.chat-message-delete')).to_be_visible()
            expect(player.locator('.chat-message-delete')).to_have_count(0)
            gm.screenshot(path=str(output/'replaced-roll.png'))
            cases.append('Late registration replaces existing cards in both clients while author and moderation stay native')
            gm.evaluate("gravewrightRealtime.roll({expression:'2d6',repeat:3,visibility:'public'})")
            for page in pages.values():
                expect(page.locator('.fixture-roll-renderer')).to_have_count(2)
                assert page.evaluate('rollMounts.at(-1).roll.batch.length') == 3
            gm.evaluate("gravewrightRealtime.roll({expression:'1d20',visibility:'gm'})")
            expect(gm.locator('.fixture-roll-renderer')).to_have_count(3)
            player.wait_for_timeout(300)
            expect(player.locator('.fixture-roll-renderer')).to_have_count(2)
            assert player.evaluate("rollMounts.every(c=>c.visibility==='public' && !('audience' in c) && !('html' in c))")
            cases.append('New batches expose all confirmed results; private rolls never mount on an unauthorized player')
            identifier = gm.locator('#chat-log article').first.get_attribute('data-message-id')
            gm.evaluate('id=>gravewright.chat.remove(id)',identifier)
            for page in pages.values():
                page.wait_for_function('id=>rollDisposals.includes(id)',arg=identifier)
                page.evaluate('releaseRollRenderer()')
                expect(page.locator('.fixture-roll-renderer')).to_have_count(0)
                expect(page.locator('#chat-log article').first.locator('.dice-result').first).to_be_visible()
            cases.append('Message deletion disposes its mount; unregister restores native cards')
            gm.evaluate('''() => {
              window.releaseFailed = gravewright.ui.register('dice.result', {
                mode:'replace', mount(){throw Error('Intentional renderer failure');}
              });
            }''')
            expect(gm.locator('#chat-log article').first.locator('.dice-result').first).to_be_visible()
            gm.evaluate('releaseFailed()')
            cases.append('A failed renderer restores the native result')
            gm.reload()
            gm.wait_for_function('!!window.gravewrightRealtime && !!window.gravewrightMaps?.board')
            expect(gm.locator('#chat-log article')).to_have_count(2)
            gm.evaluate(REGISTER)
            expect(gm.locator('.fixture-roll-renderer')).to_have_count(2)
            gm.locator('.game-menubar__logo').click()
            menu = gm.locator('.house-menu')
            menu.locator('[data-house-section=interface]').click()
            menu.locator('[data-interface-mode-choice]').select_option('gravewright')
            menu.locator('[data-frame-action=close]').click()
            if not gm.locator('#chat-log').is_visible(): gm.evaluate('gravewrightRealtime.toggleChat()')
            expect(gm.locator('.fixture-roll-renderer').first).to_be_visible()
            assert gm.evaluate('rollMounts.length') == 2
            gm.evaluate('releaseRollRenderer()')
            def activate(enabled):
                gm.evaluate('''async ({id,enabled})=>{
                  const state=await gravewright.modules.state(id);
                  const modules=Object.fromEntries(state.modules.map(p=>[p.id,p.version]));
                  if(enabled) modules['fixture.roll-design']='1.0.0';else delete modules['fixture.roll-design'];
                  await gravewright.modules.configure(id,{modules,replacements:enabled?{'dice.result':'fixture.roll-design'}:{},expectedRevision:state.moduleSetRevision});
                }''',{'id':seed['campaign'],'enabled':enabled})
            activate(True)
            expect(gm.locator('.fixture-signed-roll')).to_have_count(2)
            expect(player.locator('.fixture-signed-roll')).to_have_count(1)
            gm.evaluate("gravewrightRealtime.roll({expression:'1d8',visibility:'public'})")
            expect(gm.locator('.fixture-signed-roll')).to_have_count(3)
            expect(player.locator('.fixture-signed-roll')).to_have_count(2)
            assert player.evaluate("signedRolls.every(c=>c.visibility==='public')")
            gm.evaluate(REGISTER)
            expect(gm.locator('.fixture-roll-renderer')).to_have_count(3)
            activate(False)
            expect(gm.locator('.fixture-signed-roll')).to_have_count(0)
            expect(player.locator('.fixture-signed-roll')).to_have_count(0)
            gm.wait_for_function('signedDisposals.length===3')
            expect(gm.locator('#chat-log article').last.locator('.dice-result')).to_be_hidden()
            gm.evaluate('releaseRollRenderer()')
            expect(gm.locator('#chat-log article').last.locator('.dice-result')).to_be_visible()
            cases.append('Installed and host renderers coexist; deactivation restores the default only after the last replacement leaves')
            gm.evaluate(REGISTER)
            expect(gm.locator('.fixture-roll-renderer')).to_have_count(3)
            gm.evaluate("window.dispatchEvent(new CustomEvent('gravewright:access-revoked'))")
            gm.wait_for_function('rollDisposals.length===3')
            expect(gm.locator('.fixture-roll-renderer')).to_have_count(0)
            cases.append('History and mode changes reuse renderers; access revocation disposes every mount')
            assert not errors, errors
        finally:
            browser.close()
    return {'passed':True,'cases':cases,'pageErrors':errors}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
