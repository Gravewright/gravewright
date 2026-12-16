"""Sound range editing and proximity volume with an actual controlled token."""
import json
import subprocess
import sys
import map_builder as harness


def check_browser(base, seed, output, executable, db_snapshot):
    from scripts.runtime_storage import configure_runtime_storage
    configure_runtime_storage(harness.ROOT, output / 't')
    from playwright.sync_api import sync_playwright, expect
    fixture = json.loads(subprocess.check_output([sys.executable, '-c', '''
import django,json,sys,wave
from io import BytesIO
django.setup()
from django.core.files.base import ContentFile
from gravewright.audio.models import Track
from gravewright.campaigns.models import Membership
from gravewright.actors.models import Actor
from gravewright.tokens.models import Token
member=Membership.objects.get(campaign_id=sys.argv[1],role='player')
actor=Actor.objects.create(campaign_id=member.campaign_id,name='Sound listener',permissions={str(member.user_id):'owner'})
token=Token.objects.create(scene_id=sys.argv[2],actor=actor,grid_x=3,grid_y=3)
buffer=BytesIO()
with wave.open(buffer,'wb') as stream:
 stream.setnchannels(1);stream.setsampwidth(1);stream.setframerate(8000);stream.writeframes(bytes([128])*16000)
track=Track.objects.create(campaign_id=member.campaign_id,name='Synthetic ambience',kind='ambience',duration=2,loop=True,file=ContentFile(buffer.getvalue(),name='sound.wav'))
print(json.dumps({'token':str(token.pk),'track':str(track.pk)}))
''', seed['campaign'], seed['broadcastScene']], text=True))
    errors, cases = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        try:
            pages = {}
            scene = seed['broadcastScene']
            for role in ('gm', 'player'):
                context = browser.new_context(viewport={'width': 1440, 'height': 1000})
                context.add_cookies([{**seed['sessions'][role], 'url': base}])
                page = context.new_page()
                page.add_init_script('''window.audioSeen={};window.addEventListener('gravewright:resources',e=>{if(e.detail.module==='audio')audioSeen[e.detail.sceneId]=e.detail.state});window.observedAudio=[];const NativeAudio=window.Audio;window.Audio=function(...args){const audio=new NativeAudio(...args);observedAudio.push(audio);return audio}''')
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f"{base}/game/{seed['campaign']}")
                page.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
                if role == 'gm':
                    page.evaluate("id=>dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))", scene)
                page.wait_for_function('id=>gravewrightMaps.current?.id===id', arg=scene)
                pages[role] = page
            gm, player = pages['gm'], pages['player']

            def audio_state(page=gm):
                return page.evaluate("a=>fetch(`/api/containers/${a.campaign}/modules-native/audio?sceneId=${a.scene}`).then(r=>r.json())", {'campaign': seed['campaign'], 'scene': scene})

            def source():
                return audio_state()['spatialSounds'][0]

            gm.evaluate("p=>gravewrightRealtime.moduleCommand('audio','spatial-create',p)", {'sceneId': scene, 'trackId': fixture['track'], 'x': 200, 'y': 245, 'radius': 1.5, 'gain': .8, 'falloff': 'smooth', 'occlusion': False})
            gm.get_by_role('group', name='Layers', exact=True).get_by_role('button', name='Sound', exact=True).click()

            def world(x, y):
                return gm.evaluate("p=>{const b=document.querySelector('.selection-workspace').getBoundingClientRect(),v=gravewrightMaps.board.viewport();return {x:b.x+v.x+p.x*v.scale,y:b.y+v.y+p.y*v.scale}}", {'x': x, 'y': y})

            handle = gm.locator('[data-sound-resize][role=slider]')
            ring = gm.locator('[data-sound-range]')
            def select():
                p=world(200,245)
                gm.mouse.click(p['x'],p['y'])
                expect(handle).to_be_visible()

            # Closing the audio panel keeps the origin selectable in the Sound layer.
            panel=gm.locator('.audio-panel')
            if panel.is_visible():
                panel.get_by_role('button',name='Close audio',exact=True).click()
            for mode in ('gravewright','classic'):
                gm.locator('.game-menubar__logo').click()
                menu=gm.locator('.house-menu')
                menu.locator('[data-house-section=interface]').click()
                menu.locator('[data-interface-mode-choice]').select_option(mode)
                menu.locator('[data-frame-action=close]').click()
                select()
                old=source()['radius']
                box=handle.bounding_box()
                gm.mouse.move(box['x']+box['width']/2,box['y']+box['height']/2)
                gm.mouse.down()
                p=world(200+210,245)
                gm.mouse.move(p['x'],p['y'],steps=8)
                expect(ring).to_have_attribute('r','210')
                assert source()['radius']==old
                gm.mouse.up()
                expect(handle).to_have_attribute('aria-valuenow','3')
                gm.wait_for_function("async a=>(await(await fetch(`/api/containers/${a.campaign}/modules-native/audio?sceneId=${a.scene}`)).json()).spatialSounds[0].radius===3",arg={'campaign':seed['campaign'],'scene':scene})
                assert source()['radius']==3
                gm.screenshot(path=str(output/f'{mode}-sound-radius.png'))
                box=handle.bounding_box()
                gm.mouse.move(box['x']+box['width']/2,box['y']+box['height']/2)
                gm.mouse.down()
                p=world(200+70,245)
                gm.mouse.move(p['x'],p['y'],steps=8)
                gm.keyboard.press('Escape')
                gm.mouse.up()
                assert source()['radius']==3
                expect(player.locator('[data-sound-resize],[data-sound-range]')).to_have_count(0)
                cases.append(f'{mode}: GM radius drag, local preview, persistence and Escape')
            select()
            handle.focus()
            gm.keyboard.press('ArrowLeft')
            expect(handle).to_have_attribute('aria-valuenow','2.9')
            gm.evaluate("object=>dispatchEvent(new CustomEvent('gravewright:selection-edit',{detail:{object:{kind:'sound',id:object.id,data:object}}}))", source())
            checkbox=panel.locator('[data-sound-proximity]')
            expect(checkbox).to_be_checked()
            checkbox.uncheck()
            expect(panel.get_by_label('Volume falloff',exact=True)).to_have_count(0)
            panel.get_by_role('button',name='Save source',exact=True).click()
            gm.wait_for_timeout(250)
            assert source()['falloff']=='constant'

            def move(x):
                gm.evaluate('''async a=>{const state=await(await fetch(`/api/containers/${a.campaign}/maps/${a.scene}/tokens`)).json();const token=state.tokens.find(t=>t.id===a.token);return gravewrightRealtime.resourceCommand('tokens','move',{mapId:a.scene,id:a.token,gridX:a.x,gridY:3,expectedVersion:token.version})}''',{'campaign':seed['campaign'],'scene':scene,'token':fixture['token'],'x':x})

            move(3)
            assert abs(audio_state(player)['spatialSounds'][0]['effectiveGain']-.8)<.0001
            move(4)
            assert abs(audio_state(player)['spatialSounds'][0]['effectiveGain']-.8)<.0001
            move(6)
            assert audio_state(player)['spatialSounds'][0]['effectiveGain']==0
            gm.evaluate("object=>dispatchEvent(new CustomEvent('gravewright:selection-edit',{detail:{object:{kind:'sound',id:object.id,data:object}}}))", source())
            expect(checkbox).not_to_be_checked()
            checkbox.check()
            panel.get_by_role('button',name='Save source',exact=True).click()
            gm.wait_for_timeout(250)
            assert source()['falloff']=='smooth'
            move(4)
            far=audio_state(player)['spatialSounds'][0]['effectiveGain']
            move(3)
            near=audio_state(player)['spatialSounds'][0]['effectiveGain']
            assert 0<far<near<.8,(far,near)
            player.wait_for_function('gain=>observedAudio.some(a=>Math.abs(a.volume-gain)<.001)',arg=near)
            cases.append('Checkbox persists: constant inside/silent outside; proximity grows nearer and reaches HTMLAudio volume')
            gm.evaluate("object=>dispatchEvent(new CustomEvent('gravewright:selection-edit',{detail:{object:{kind:'sound',id:object.id,data:object}}}))", source())
            gm.screenshot(path=str(output/'sound-proximity.png'))
            # Radius edits outside an open form must not be overwritten by Save.
            row=source()
            gm.evaluate("p=>gravewrightRealtime.moduleCommand('audio','spatial-update',p)", {'sceneId':scene,'id':row['id'],'version':row['version'],'radius':4})
            expect(panel.locator('input[type=number]')).to_have_value('4')
            panel.get_by_role('button',name='Save source',exact=True).click()
            gm.wait_for_timeout(250)
            assert source()['radius']==4
            for locale,label in [('pt-BR','Aumentar volume ao se aproximar da origem'),('es','Aumentar el volumen al acercarse al origen')]:
                harness.change_locale(gm,locale,seed['campaign'])
                gm.reload()
                gm.wait_for_function('!!window.gravewrightMaps?.board?.viewport()')
                gm.evaluate("id=>dispatchEvent(new CustomEvent('gravewright:open-scene',{detail:{id}}))",scene)
                gm.wait_for_function('id=>gravewrightMaps.current?.id===id',arg=scene)
                gm.wait_for_function('id=>audioSeen[id]?.spatialSounds?.length>0',arg=scene)
                gm.evaluate("object=>dispatchEvent(new CustomEvent('gravewright:selection-edit',{detail:{object:{kind:'sound',id:object.id,data:object}}}))",source())
                expect(panel.get_by_label(label,exact=True)).to_be_checked()
                gm.screenshot(path=str(output/f'sound-{locale}.png'))
            cases.append('Open editor tracks radius changes; proximity setting survives reload in Portuguese and Spanish')
            assert not errors,errors
        finally:
            browser.close()
    return {'passed':True,'cases':cases,'pageErrors':errors}


if __name__=='__main__':
    harness.check_browser=check_browser
    harness.main()
