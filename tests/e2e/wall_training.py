"""Synthetic acceptance for direct painting, shared controls and reviewed walls."""
from io import BytesIO
from uuid import uuid4
import time
import re
import map_builder as harness
from map_builder import MEASURE, change_locale


def check_browser(base, seed, output, executable, db_snapshot):
    from PIL import Image
    from playwright.sync_api import sync_playwright, expect
    records, errors = [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width':1440,'height':1000})
        context.add_cookies([{**seed['sessions']['gm'], 'url':base}])
        page=context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(f'/game/{seed["campaign"]}')
        page.wait_for_function('window.gravewrightMaps?.current?.id')
        csrf=page.request.get('/__gravewright/csrf').json();headers={csrf['header']:csrf['token']}
        image=Image.new('RGB',(512,512),(230,220,210));image.paste((20,25,30),(0,0,256,512))
        stream=BytesIO();image.save(stream,'PNG');image.close()
        upload=page.request.post(f'/api/containers/{seed["campaign"]}/scene-upload',headers=headers,
            multipart={'map':{'name':'synthetic.png','mimeType':'image/png','buffer':stream.getvalue()},'name':'Synthetic walls','settings':'{}'})
        assert upload.ok,upload.text()
        scene=upload.json()['id'];url=f'/api/maps/{scene}/wall-training'
        def open_tool():
            page.reload();page.wait_for_function('id=>window.gravewrightMaps?.current?.id===id',arg=scene)
            page.keyboard.press('F6');page.locator('[data-dock-tool=wall-training]').click()
            expect(page.locator('[data-training-architecture]')).to_be_enabled()
            panel=page.locator('.wall-training')
            expect(panel.locator('canvas')).to_have_count(0)
            expect(panel).to_have_attribute('role','dialog')
            expect(panel.locator('[data-frame-action]')).to_have_count(4)
            assert panel.locator('[data-frame-action]').evaluate_all('(els)=>els.map(e=>e.dataset.frameAction)')==['reset','detach','minimize','close']
            return panel
        def screen(x,y):
            return page.evaluate('''([x,y])=>{const r=document.querySelector('.game-board__surface').getBoundingClientRect(),v=window.gravewrightMaps.board.viewport();return {x:r.left+v.x+x*v.scale,y:r.top+v.y+y*v.scale}}''',[x,y])
        def saved(): return page.request.get(url).json()
        def walls(): return page.request.get(f'/api/maps/{scene}/state').json()['walls']
        def paint(x,y,end=None):
            page.mouse.move(**screen(x,y))
            with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/wall-training')) as response:
                page.mouse.down()
                if end: page.mouse.move(**screen(*end),steps=12)
                page.mouse.up()
            assert response.value.ok,response.value.text()
            expect(page.locator('[data-training-architecture]')).to_be_enabled()
        def pixel(x,y):
            for sample in saved()['samples']:
                sx,sy,_=sample['bounds']
                if any(sy+dy==y and sx+dx<=x<sx+dx+length for dx,dy,length in sample['mask']):
                    return 3 if sample['label'] is None else 2 if sample['label'] else 1
            return 0
        def history(direction):
            with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/wall-training')) as response:
                panel.locator(f'[data-training-{direction}]').click()
            assert response.value.ok,response.value.text()
            expect(panel.locator('[data-training-architecture]')).to_be_enabled()
        def processing(action, locale='en', fail=False):
            # Hold the real request before dispatch, making busy/error states
            # observable even when the classifier finishes very quickly.
            held = []
            def hold(route):
                if route.request.method == 'POST' and route.request.post_data_json.get('action') == action:
                    held.append(route)
                else:
                    route.continue_()
            pattern = f'**{url}'
            page.route(pattern, hold)
            try:
                with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/wall-training')) as response:
                    panel.locator(f'[data-training-{action}]').click()
                    progress = panel.locator('[data-training-progress]')
                    expect(progress).to_be_visible()
                    label = ({'en':'Training and detecting…','pt-BR':'Treinando e detectando…','es':'Entrenando y detectando…'}
                             if action == 'detect' else {'en':'Refining…','pt-BR':'Refinando…','es':'Refinando…'})[locale]
                    expect(progress.locator('[role=status]')).to_have_text(label)
                    expect(progress.locator('progress')).to_have_attribute('aria-label', label)
                    assert progress.locator('progress').get_attribute('value') is None
                    expect(panel.locator(f'[data-training-{action}]')).to_be_disabled()
                    metrics=panel.evaluate(MEASURE);assert not metrics['tiny'] and not metrics['overflow'],metrics
                    page.screenshot(path=str(output/f'progress-{action}-{locale}-{page.viewport_size["width"]}.png'))
                    assert len(held)==1
                    if fail:
                        held[0].fulfill(status=503,json={'error':'Could not save wall training.'})
                    else:
                        held[0].continue_()
                expect(progress).to_be_hidden()
                return response.value
            finally:
                page.unroute(pattern, hold)
        page.evaluate('''() => {
            const root=document.querySelector('#table-workspace');
            const key=`gravewright.windows.v1.${root.dataset.profileId}.${root.dataset.tableId}`;
            localStorage.setItem(key,JSON.stringify([['wall-training',{x:16,y:72,width:800,height:180,autoHeight:true,sizingVersion:2}]]));
        }''')
        panel=open_tool();canvas=page.locator('.wall-training-overlay')
        expect(panel.locator('[data-training-undo]')).to_be_disabled()
        expect(panel.locator('[data-training-redo]')).to_be_disabled()
        expect(panel.locator('[data-training-detect]')).to_be_disabled()
        expect(panel.locator('[data-training-sample-count]')).to_have_text('Wall samples: 0/15 (minimum)')
        assert saved()['wallRegions'] == 0
        assert panel.bounding_box()['width']<=320
        columns=panel.locator('[data-training-paint-controls]').evaluate('(el)=>getComputedStyle(el).gridTemplateColumns.split(" ").length')
        assert columns==2
        panel.locator('[data-frame-action=reset]').click()
        panel.locator('[data-frame-action=minimize]').click()
        expect(panel.locator('.wall-training__body')).to_be_hidden()
        panel.locator('[data-frame-action=minimize]').click()
        expect(panel.locator('.wall-training__body')).to_be_visible()
        with context.expect_page() as detached:
            panel.locator('[data-frame-action=detach]').click()
        popup=detached.value
        expect(popup.locator('.wall-training')).to_be_visible()
        popup.locator('[data-frame-action=detach]').click()
        expect(panel).to_be_visible()
        canvas.focus()
        scene_reads=[]
        page.on('request',lambda r:scene_reads.append(r.url) if r.method=='GET' and (r.url.endswith('/manifest') or r.url.endswith('/state')) else None)
        page.evaluate('window.testBoard=window.gravewrightMaps.board;window.testCanvas=document.querySelector(".game-board__surface>canvas")')
        page.keyboard.press('d');expect(panel.locator('[data-training-size]')).to_have_value('17')
        page.keyboard.press('a');expect(panel.locator('[data-training-size]')).to_have_value('16')
        page.keyboard.press('w');paint(96,80,(96,240));assert pixel(96,150)==2;assert pixel(112,150)==0
        history('undo');assert pixel(96,150)==0
        expect(panel.locator('[data-training-undo]')).to_be_disabled()
        history('redo');assert pixel(96,150)==2
        expect(panel.locator('[data-training-redo]')).to_be_disabled()
        page.screenshot(path=str(output/'history-painted.png'))
        canvas.focus()
        page.keyboard.press('g');expect(panel.locator('[data-training-label=other]')).to_have_attribute('aria-pressed','true')
        paint(352,80,(352,240));assert pixel(352,150)==1
        page.keyboard.press('e');paint(96,150);assert pixel(96,150)==0;assert pixel(96,100)==2
        history('undo');assert pixel(96,150)==2
        history('redo');assert pixel(96,150)==0
        history('undo');assert pixel(96,150)==2
        paint(96,170);assert pixel(96,170)==0
        expect(panel.locator('[data-training-redo]')).to_be_disabled()
        canvas.focus()
        page.keyboard.press('+');expect(panel.locator('[data-training-size]')).to_have_value('17')
        page.keyboard.press('-');expect(panel.locator('[data-training-size]')).to_have_value('16')
        page.keyboard.press('W');expect(panel.locator('[data-training-label=wall]')).to_have_attribute('aria-pressed','true')
        page.keyboard.press('G');expect(panel.locator('[data-training-label=other]')).to_have_attribute('aria-pressed','true')
        panel.locator('[data-training-shape]').select_option('rectangle')
        paint(340,270,(400,310));assert pixel(370,290)==1;assert pixel(338,290)==0
        page.keyboard.press('w');panel.locator('[data-training-shape]').select_option('polygon')
        for x,y in ((60,270),(120,270),(90,330)): page.mouse.click(**screen(x,y))
        with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/wall-training')) as response:
            page.keyboard.press('Enter')
        assert response.value.ok,response.value.text()
        expect(panel.locator('[data-training-architecture]')).to_be_enabled()
        assert pixel(90,290)==2 and pixel(60,320)==0
        # A cancelled polygon leaves both the window and saved samples intact.
        version=saved()['version']
        page.mouse.click(**screen(180,280));page.mouse.click(**screen(220,280));page.keyboard.press('Escape')
        expect(panel).to_be_visible();assert saved()['version']==version
        for x,y in ((180,280),(220,280)): page.mouse.click(**screen(x,y))
        with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/wall-training')) as response:
            page.mouse.dblclick(**screen(200,320))
        assert response.value.ok,response.value.text()
        expect(panel.locator('[data-training-architecture]')).to_be_enabled()
        assert pixel(200,290)==2
        panel.locator('[data-training-shape]').select_option('line')
        panel.locator('[data-training-size]').fill('3');panel.locator('[data-training-size]').dispatch_event('input')
        expect(panel.locator('[data-training-size-value]')).to_have_text('3 px')
        paint(140,60,(140,180));assert pixel(140,120)==2;assert pixel(145,120)==0
        page.keyboard.press('E');expect(panel.locator('[data-training-label=remove]')).to_have_attribute('aria-pressed','true')
        expect(panel.locator('[data-training-shape]')).to_have_value('brush')
        expect(panel.locator('[data-training-shape]')).to_be_disabled()
        expect(panel.locator('[data-training-size]')).to_have_value('16')
        panel.locator('[data-training-size]').fill('23');panel.locator('[data-training-size]').dispatch_event('input')
        page.keyboard.press('d');expect(panel.locator('[data-training-size]')).to_have_value('24')
        page.keyboard.press('-');expect(panel.locator('[data-training-size]')).to_have_value('23')
        paint(140,120);assert pixel(140,128)==0;assert pixel(140,140)==2
        paint(90,290);assert pixel(90,290)==0;assert pixel(100,280)==2
        for selected_shape in ('line','rectangle','polygon'):
            page.keyboard.press('w')
            expect(panel.locator('[data-training-size]')).to_have_value('3')
            panel.locator('[data-training-shape]').select_option(selected_shape)
            panel.locator('[data-training-label=remove]').click()
            expect(panel.locator('[data-training-shape]')).to_have_value('brush')
            expect(panel.locator('[data-training-shape]')).to_be_disabled()
            expect(panel.locator('[data-training-size]')).to_have_value('23')
            expect(panel.locator('[data-training-thickness]')).to_be_visible()
            expect(panel.locator('[data-training-polygon-hint]')).to_be_hidden()
            page.keyboard.press('i')
            expect(panel.locator('[data-training-shape]')).to_have_value(selected_shape)
            expect(panel.locator('[data-training-shape]')).to_be_enabled()
            expect(panel.locator('[data-training-size]')).to_have_value('3')
        panel.locator('[data-training-shape]').select_option('brush')
        # Delete also uses the independent eraser size without switching tools.
        page.mouse.move(**screen(96,200));canvas.focus()
        with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/wall-training')) as response:
            page.keyboard.press('Delete')
        assert response.value.ok,response.value.text()
        assert response.value.request.post_data_json['diameter']==23
        assert response.value.request.post_data_json['shape']=='brush'
        assert pixel(96,208)==0 and pixel(96,220)==2
        expect(panel.locator('[data-training-size]')).to_have_value('3')
        panel.locator('[data-training-size]').fill('16');panel.locator('[data-training-size]').dispatch_event('input')
        canvas.focus()
        records.append('W/E/G/I and A/D/+/-; shapes retain painting settings; eraser is always a brush with independent slider/shortcut size, including Delete')
        assert not scene_reads,scene_reads
        assert page.evaluate('testBoard===window.gravewrightMaps.board&&testCanvas===document.querySelector(".game-board__surface>canvas")')
        expect(panel.locator('[data-training-error]')).to_be_hidden()
        # Hovering only moves the brush ring; it must not redraw the sample raster.
        page.wait_for_timeout(100)
        page.evaluate('''() => {
            window.overlayDraws=0;
            window.originalDrawImage=CanvasRenderingContext2D.prototype.drawImage;
            CanvasRenderingContext2D.prototype.drawImage=function(...args){
                if(this.canvas.classList.contains('wall-training-overlay'))window.overlayDraws++;
                return window.originalDrawImage.apply(this,args);
            };
        }''')
        for i in range(20): page.mouse.move(**screen(180+i,350))
        page.wait_for_timeout(100)
        assert page.evaluate('overlayDraws')==0
        expect(page.locator('.wall-training-cursor')).to_be_visible()
        # Small moves stay over the header and used to be swallowed by the panel.
        before=panel.bounding_box();header=panel.locator('header').bounding_box()
        page.mouse.move(header['x']+30,header['y']+15);page.mouse.down()
        for i in range(1,21):
            page.mouse.move(header['x']+30+i*4,header['y']+15+i*2)
            moved=panel.bounding_box()
            assert abs(moved['x']-before['x']-i*4)<2,moved
            assert abs(moved['y']-before['y']-i*2)<2,moved
        page.mouse.up()
        expect(panel.locator('header')).not_to_have_class(re.compile('.*gw-move-handle--active.*'))
        released=panel.bounding_box();page.mouse.move(header['x']+115,header['y']+58)
        assert panel.bounding_box()==released
        assert page.evaluate('overlayDraws')==0
        page.evaluate('() => { CanvasRenderingContext2D.prototype.drawImage=originalDrawImage; }')
        panel.locator('[data-frame-action=reset]').click()
        records.append('Saved wide layout clamped; two control columns; all small drag steps follow pointer; hover and drag do not redraw sample raster')
        page.screenshot(path=str(output/'painting.png'))
        records.append('Shared frame; no repeated image; brush shortcuts; no scene reads or canvas replacement after strokes')
        # Separated marks, not storage cells, unlock detection at the exact threshold.
        panel.locator('[data-training-label=wall]').click()
        panel.locator('[data-training-shape]').select_option('brush')
        panel.locator('[data-training-size]').fill('3');panel.locator('[data-training-size]').dispatch_event('input')
        assert saved()['wallRegions'] < 15
        for y in range(350, 500, 10):
            if saved()['wallRegions'] >= 15: break
            expect(panel.locator('[data-training-detect]')).to_be_disabled()
            paint(40,y)
        assert saved()['wallRegions'] == 15
        expect(panel.locator('[data-training-detect]')).to_be_enabled()
        expect(panel.locator('[data-training-sample-count]')).to_have_text('Wall samples: 15/15 (minimum)')
        assert saved()['wallRegions'] == 15
        history('undo')
        expect(panel.locator('[data-training-detect]')).to_be_disabled()
        history('redo')
        expect(panel.locator('[data-training-detect]')).to_be_enabled()
        records.append('15 separate wall regions required; Undo blocks detection and Redo unlocks it')
        start=time.perf_counter()
        expect(panel.locator('[data-training-architecture]')).to_have_value('hybrid')
        panel.locator('[data-training-architecture]').select_option('straight')
        assert processing('detect',fail=True).status==503
        expect(panel.locator('[data-training-error]')).to_be_visible()
        expect(panel.locator('[data-training-detect]')).to_be_enabled()
        response=processing('detect')
        assert response.ok,response.text()
        preview=response.json()['preview'];assert len(preview['segments'])==1
        x1,y1,x2,y2=preview['segments'][0]
        assert abs(x1-128)<2 and abs(x2-128)<2 and abs(y2-y1)>200,preview
        assert preview['architecture']=='straight'
        expect(panel.locator('[data-training-review]')).to_be_visible()
        expect(panel.locator('[data-training-detect]')).to_be_hidden()
        expect(panel.locator('[data-training-paint-controls]')).to_be_hidden()
        assert walls()==[]
        page.screenshot(path=str(output/'preview.png'))
        records.append({'case':'One-button Extra Trees detection; preview has no committed walls','seconds':round(time.perf_counter()-start,3)})
        expect(panel.locator('[data-training-refine]')).to_be_enabled()
        assert processing('refine',fail=True).status==503
        expect(panel.locator('[data-training-refine]')).to_be_enabled()
        response=processing('refine')
        assert response.ok,response.text()
        refined=response.json()['preview']
        assert refined['refined'] and refined['segments']==preview['segments']
        assert refined['token']!=preview['token'] and walls()==[]
        expect(panel.locator('[data-training-refine]')).to_be_disabled()
        expect(panel.locator('[data-training-confirm]')).to_be_enabled()
        records.append('Refine updates the preview without committing walls or eroding it repeatedly')
        panel.locator('[data-training-more]').click()
        expect(panel.locator('[data-training-paint-controls]')).to_be_visible()
        expect(panel.locator('[data-training-architecture]')).to_have_value('straight')
        panel.locator('[data-training-architecture]').select_option('organic')
        page.keyboard.press('w');paint(96,150)
        canvas.focus();page.keyboard.press('i')
        expect(panel.locator('[data-training-label=ignore]')).to_have_attribute('aria-pressed','true')
        panel.locator('[data-training-shape]').select_option('rectangle')
        paint(110,200,(150,230));assert pixel(128,215)==3
        history('undo');assert pixel(128,215)==0
        history('redo');assert pixel(128,215)==3
        with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/wall-training')) as response:
            panel.locator('[data-training-detect]').click()
        preview=response.value.json()['preview']
        assert preview['architecture']=='organic'
        assert len(preview['segments'])==2,preview
        assert sorted(y for s in preview['segments'] for y in s[1::2])[1:3]==[200,231],preview
        with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/wall-training')) as response:
            panel.locator('[data-training-refine]').click()
        assert response.value.ok,response.value.text()
        refined=response.value.json()['preview']
        assert refined['segments']==preview['segments'] and refined['refined']
        preview=refined
        expect(panel.locator('[data-training-confirm]')).to_be_enabled()
        with page.expect_response(lambda r:r.request.method=='POST' and r.url.endswith('/wall-training')) as response:
            panel.locator('[data-training-confirm]').click()
        assert response.value.ok,response.value.text()
        expect(panel).to_have_count(0);expect(canvas).to_have_count(0)
        assert {tuple(w[k] for k in ('x1','y1','x2','y2')) for w in walls()}=={tuple(s) for s in preview['segments']}
        assert saved()['samples']==[] and saved()['wallRegions']==0 and not saved()['trained']
        before=saved()['version'];page.keyboard.press('+');page.keyboard.press('g');page.keyboard.press('i');assert saved()['version']==before
        records.append('More samples returns to painting; Confirm commits exactly the reviewed geometry; shortcuts dispose')
        panel=open_tool()
        expect(panel.locator('[data-training-sample-count]')).to_have_text('Wall samples: 0/15 (minimum)')
        expect(panel.locator('[data-training-detect]')).to_be_disabled()
        expect(panel.locator('[data-training-undo]')).to_be_disabled()
        records.append('Confirmation discards samples and model; reopening starts empty with undo disabled')
        page.mouse.move(**screen(300,300))
        for _ in range(15):page.mouse.wheel(0,-200);page.wait_for_timeout(20)
        page.wait_for_function('window.gravewrightMaps.board.viewport().scale>3.2')
        assert page.evaluate('window.gravewrightMaps.board.viewport().scale')<=12.8
        # Escape closes the shared window and restores the prior tool.
        page.keyboard.press('Escape');expect(panel).to_have_count(0)
        records.append('GM zoom exceeds the previous ceiling; Escape closes the painting tool')
        # A new pending training session supplies the subsequent locale checks.
        annotations = [{'points':[[64,24+28*i]], 'label':2} for i in range(15)]
        annotations.append({'points':[[300,20],[400,490]], 'label':1, 'shape':'rectangle'})
        for annotation in annotations:
            current=saved()
            result=page.request.post(url,headers=headers,data={'request_id':str(uuid4()),
                'version':current['version'],'source':current['source'],'action':'paint',
                'partition':'train','diameter':3,**annotation})
            assert result.ok,result.text()
        for locale,title in [('en','Detect walls'),('pt-BR','Detectar paredes'),('es','Detectar paredes')]:
            change_locale(page,locale,seed['campaign'])
            for width in (1440,390):
                page.set_viewport_size({'width':width,'height':1000});panel=open_tool()
                expect(panel.locator('header strong')).to_have_text(title)
                expected={'en':['Straight','Organic','Hybrid'],'pt-BR':['Reta','Orgânica','Híbrida'],'es':['Recta','Orgánica','Híbrida']}[locale]
                expect(panel.locator('[data-training-architecture] option')).to_have_text(expected)
                expect(panel.locator('[data-training-label=ignore] span')).to_have_text('Ignore' if locale=='en' else 'Ignorar')
                expect(panel.locator('[data-training-label=other] span')).to_have_text({'en':'Not wall','pt-BR':'Não parede','es':'No es pared'}[locale])
                expect(panel.locator('[data-training-undo]')).to_have_attribute('aria-label', {'en':'Undo','pt-BR':'Desfazer','es':'Deshacer'}[locale])
                expect(panel.locator('[data-training-redo]')).to_have_attribute('aria-label', {'en':'Redo','pt-BR':'Refazer','es':'Rehacer'}[locale])
                select_box=panel.locator('[data-training-architecture]').bounding_box()
                undo_box=panel.locator('[data-training-undo]').bounding_box()
                redo_box=panel.locator('[data-training-redo]').bounding_box()
                assert undo_box['x']>=select_box['x']+select_box['width']
                assert redo_box['x']>=undo_box['x']+undo_box['width']
                assert abs(undo_box['y']-select_box['y'])<1 and abs(redo_box['y']-select_box['y'])<1
                metrics=panel.evaluate(MEASURE);assert not metrics['tiny'] and not metrics['overflow'],metrics
                page.screenshot(path=str(output/f'controls-{locale}-{width}.png'))
                response=processing('detect',locale)
                assert response.ok,response.text()
                expect(panel.locator('[data-training-refine]')).to_have_text('Refine' if locale=='en' else 'Refinar')
                expect(panel.locator('[data-training-refine]')).to_be_enabled()
                metrics=panel.evaluate(MEASURE);assert not metrics['tiny'] and not metrics['overflow'],metrics
                boxes=[panel.locator(f'[data-training-{action}]').bounding_box() for action in ('more','refine','confirm')]
                assert max(box['y'] for box in boxes)-min(box['y'] for box in boxes)<1,boxes
                page.screenshot(path=str(output/f'review-{locale}-{width}.png'))
                response=processing('refine',locale)
                assert response.ok,response.text()
                panel.locator('[data-training-close]').click()
        records.append('Undo/redo restore painting, erasing and Ignore; new strokes discard redo; icon buttons sit to the right of Architecture in en/pt-BR/es on desktop/mobile')
        records.append('Training/refinement show indeterminate progress in en/pt-BR/es; completion and failure clear it and restore controls')
        change_locale(page, 'en', seed['campaign'])
        page.set_viewport_size({'width':1440,'height':1000})
        original_scene, original_url, original_samples = scene, url, saved()['samples']
        original_count = saved()['wallRegions']
        panel = open_tool()
        for duplicate in (False, True):
            if duplicate:
                content = stream.getvalue()
            else:
                with Image.new('RGB', (512,512), '#666677') as other_image:
                    other_stream = BytesIO(); other_image.save(other_stream, 'PNG'); content = other_stream.getvalue()
            upload = page.request.post(f'/api/containers/{seed["campaign"]}/scene-upload', headers=headers,
                multipart={'map':{'name':'other.png','mimeType':'image/png','buffer':content},
                           'name':'Independent samples','settings':'{}'})
            assert upload.ok, upload.text()
            scene = upload.json()['id']; url = f'/api/maps/{scene}/wall-training'
            page.wait_for_function('id=>gravewrightMaps.current?.id===id', arg=scene)
            expect(panel).to_have_count(0)
            expect(page.locator('.wall-training-overlay')).to_have_count(0)
            panel = open_tool()
            expect(panel.locator('[data-training-sample-count]')).to_have_text('Wall samples: 0/15 (minimum)')
            assert saved()['wallRegions'] == 0
            expect(panel.locator('[data-training-detect]')).to_be_disabled()
            expect(panel.locator('[data-training-undo]')).to_be_disabled()
            assert saved()['samples'] == [] and not saved()['trained']
            paint(300,300)
            expect(panel.locator('[data-training-sample-count]')).to_have_text('Wall samples: 1/15 (minimum)')
            assert saved()['wallRegions'] == 1
            assert page.request.get(original_url).json()['samples'] == original_samples
            page.screenshot(path=str(output/f'independent-map-{duplicate}.png'))
        page.evaluate("mapId=>gravewrightRealtime.mapCommand('navigate',{mapId})", original_scene)
        scene, url = original_scene, original_url
        page.wait_for_function('id=>gravewrightMaps.current?.id===id', arg=scene)
        expect(panel).to_have_count(0)
        panel = open_tool()
        expect(panel.locator('[data-training-sample-count]')).to_have_text(f'Wall samples: {original_count}/15 (minimum)')
        assert saved()['wallRegions'] == original_count
        assert saved()['samples'] == original_samples
        expect(panel.locator('[data-training-undo]')).to_be_disabled()
        panel.locator('[data-training-close]').click()
        records.append('Switching maps clears the overlay/history; different and identical images start at 0/15; returning restores original marks')
        for role in ('player','streamer'):
            other=browser.new_context(base_url=base);other.add_cookies([{**seed['sessions'][role],'url':base}])
            assert other.request.get(url).status in (400,403)
            assert other.request.post(url,headers=headers,data={'action':'detect'}).status in (400,403)
            other.close()
        records.append('GM-only samples and detection')
        context.close();browser.close()
    assert not errors,errors
    return {'passed':True,'cases':records,'pageErrors':errors,'note':'Synthetic maps validate behavior, not the 70% real-map accuracy target.'}


if __name__=='__main__':
    harness.check_browser=check_browser
    harness.main()
