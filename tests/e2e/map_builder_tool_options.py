"""Persistent tool panel, responsive drawer and image library in a disposable VTT."""
from copy import deepcopy
from pathlib import Path
from random import Random
from uuid import uuid4
from playwright.sync_api import expect, sync_playwright
import map_builder_blueprints as harness
from map_builder import builder_tool, builder_options, builder_workspace, builder_manage_assets, change_locale
from map_builder_reference import wait_ready, upload_asset, synthetic_texture
from map_builder_asset_removal import BuilderReview


def check_browser(base, seed, output, executable):
    errors, dialogs, cases = [], [], []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width':1440,'height':900})
        context.add_cookies([{**seed['sessions']['gm'], 'url':base}])
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('dialog', lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
        page.goto(f'{base}/game/{seed["campaign"]}/map-builder'); wait_ready(page)
        panel = page.locator('[data-builder-options-panel]')
        toggle = page.locator('[data-builder-options-toggle]')
        review = BuilderReview(page, seed['campaign'])
        try:
            builder_tool(page,'light'); builder_workspace(page)
            expect(panel).to_be_visible(); expect(toggle).to_be_hidden()
            page.screenshot(path=str(output/'empty-light-panel.png'))
            # Real campaign images and a populated synthetic forest for visual review.
            upload_asset(page,'floor','Moss ground.png',synthetic_texture('floor'))
            asset_root = Path(__file__).resolve().parents[2]/'gravewright/maps/static/gravewright_maps/builder/bundled-assets'
            for index in range(8):
                upload_asset(page,'decoration',f'Overhead tree {index+1}.png',
                    (asset_root/f'prime8-trees/tree-{index:02}.png').read_bytes())
            builder_manage_assets(page)
            page.locator('[data-builder-import]').click()
            modal=page.locator('[data-builder-import-modal]')
            modal.locator('[data-builder-import-role]').select_option('decoration')
            modal.locator('[data-builder-upload]').set_input_files([str(path) for path in sorted((asset_root/'warlock-foliage').glob('*.png'))])
            modal.locator('[data-builder-import-submit]').click()
            expect(modal).to_have_count(0); wait_ready(page)
            project = review.save(); document = deepcopy(project['document'])
            ground = next(row['assetId'] for row in document['assets'] if row['role']=='floor')
            trees = [row['assetId'] for row in document['assets'] if row['role']=='decoration'][:8]
            layer = document['layers'][0]['id']; document['name']='Forest crossing — synthetic workspace review'
            document['floors']=[{'id':str(uuid4()),'layerId':layer,'assetId':ground,
                'x':0,'y':0,'width':40,'height':30,'rotation':0}]
            rng = Random(41)
            for i in range(130):
                x,y=rng.uniform(2,35),rng.uniform(2,25)
                if abs(x-18-y*.12)<4: continue
                document['decorations'].append({'id':str(uuid4()),'layerId':layer,'assetId':rng.choice(trees),
                    'x':x,'y':y,'width':rng.uniform(1.5,3),'height':2.5,'rotation':rng.randrange(360)})
            project=review.store(project['id'],project['version'],project['folderId'],document)
            page.goto(f'{base}/game/{seed["campaign"]}/map-builder?project={project["id"]}'); wait_ready(page)
            for locale,label in [('en','Tool settings'),('pt-BR','Opções da ferramenta'),('es','Opciones de la herramienta')]:
                change_locale(page,locale,seed['campaign']); page.reload(); wait_ready(page)
                builder_tool(page,'decoration'); page.locator('[data-builder-assets] [data-asset-id]').first.click()
                manager=page.locator('[data-builder-manage-assets]')
                if manager.evaluate('el=>el.open'): manager.locator('summary').click()
                for width in (1920,1440,1101,1100,1024,768,390,320):
                    page.set_viewport_size({'width':width,'height':900})
                    builder_workspace(page)
                    if width>1100:
                        expect(panel).to_be_visible(); expect(toggle).to_be_hidden()
                    else:
                        expect(toggle).to_be_visible()
                        if not panel.is_visible(): toggle.click()
                    expect(panel).to_have_attribute('aria-label',label)
                    number=builder_options(page,'[data-builder-object-size]')
                    number.fill('3'); number.press('Tab')
                    slider=page.locator('[data-builder-range=objectSize]')
                    expect(slider).to_have_value('3')
                    slider.focus(); slider.press('ArrowRight')
                    expect(number).to_have_value('3.05')
                    assert panel.evaluate('el=>el.scrollWidth<=el.clientWidth'), (locale,width)
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), (locale,width)
                    assert page.locator('[data-builder-tool-options]').evaluate('el=>el.scrollWidth<=el.clientWidth'), (locale,width)
                    assert number.count()==1
                    if width in (1920,1440,320):
                        page.locator('[data-builder-options-body]').evaluate('el=>el.scrollTop=0')
                        page.screenshot(path=str(output/f'workspace-{locale}-{width}.png'))
                    if width<=1100:
                        page.keyboard.press('Escape'); expect(panel).to_be_hidden(); expect(toggle).to_be_focused()
                    cases.append(f'{locale}-{width}')
                page.set_viewport_size({'width':1440,'height':900})
            builder_tool(page,'floor'); builder_workspace(page)
            page.locator('[data-builder-editing-mode]').select_option('paint')
            builder_options(page,'[data-builder-terrain-hardness]').fill('30')
            page.locator('[data-builder-terrain-hardness]').press('Tab')
            expect(page.locator('[data-builder-range=hardness]')).to_have_value('30')
            expect(page.locator('[data-builder-brush=lightRadius]')).to_be_hidden()
            page.screenshot(path=str(output/'terrain-panel.png'))
            # Choosing a category twice keeps its gallery open, and navigation remains fixed.
            builder_tool(page,'decoration')
            category=page.locator('[data-builder-role=decoration]')
            category.click(); expect(category).to_have_attribute('aria-expanded','true')
            gallery=page.locator('#builder-library-content')
            before=page.locator('[data-builder-search]').bounding_box()
            assert gallery.evaluate('el=>el.scrollHeight>el.clientHeight')
            gallery.evaluate('el=>el.scrollTop=el.scrollHeight')
            assert gallery.evaluate('el=>el.scrollTop>0')
            assert page.locator('[data-builder-search]').bounding_box()==before
            cases.append('persistent-gallery-navigation')
            before_count=len(review.save()['document']['decorations'])
            size=page.locator('[data-builder-object-size]')
            size.fill('2'); size.press('Tab')
            page.locator('[data-builder-object-adjust="1"]').click()
            expect(page.locator('[data-builder-range=objectSize]')).to_have_value('3')
            slider=page.locator('[data-builder-range=objectSize]')
            slider.focus(); slider.press('ArrowRight')
            expected=float(size.input_value())
            coords=page.locator('[data-builder-canvas]').evaluate('(svg)=>{const p=new DOMPoint(20,15).matrixTransform(svg.getScreenCTM());return [p.x,p.y]}')
            page.mouse.click(*coords)
            saved=review.save()['document']['decorations']
            assert len(saved)==before_count+1
            assert abs(max(saved[-1]['width'],saved[-1]['height'])-expected)<.01
            cases.append('slider-places-object-and-stepper-sync')
            # A pointer click on the canvas leaves desktop settings visible.
            page.locator('[data-builder-quick-tool=pan]').click()
            box=page.locator('[data-builder-viewport]').bounding_box()
            page.mouse.click(box['x']+box['width']/2,box['y']+box['height']/2)
            expect(panel).to_be_visible()
            cases.append('persistent-controls-and-range-sync')
            builder_manage_assets(page)
            expect(page.locator('[data-builder-import]')).to_be_visible()
            expect(page.locator('[data-builder-included-packs]')).to_be_visible()
            expect(page.locator('[data-builder-module-packs]')).to_be_visible()
            cases.append('library-management-actions')
            assert not errors,errors
            assert not dialogs,dialogs
        except Exception:
            page.screenshot(path=str(output/'failure.png'),full_page=True)
            raise
        finally:
            browser.close()
    return {'cases':cases,'pageErrors':errors,'nativeDialogs':dialogs}


if __name__=='__main__':
    harness.check_browser=check_browser
    harness.main()
