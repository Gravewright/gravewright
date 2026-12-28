"""Automatic terrain in a real browser: shapes filled with the biomes of a world on the three
grids, its settings and images, and the scene whose travel knows each terrain.

The common browser harness owns its campaign, sessions, database, media, server
and artifacts. Every image is synthetic.
"""
from __future__ import annotations

import map_builder_blueprints as harness
from map_builder import builder_options, builder_sidebar, builder_workspace
from map_builder_asset_removal import BuilderReview
from map_builder_free_paint import artwork
from map_builder_reference import close_panel, set_name, upload_asset, wait_ready

COLUMNS, ROWS = 24, 16
# Each cell of the project with the floor on top of it, read with the editor's own geometry.
CELLS = """async document=>{
  const {createHexTiles}=await import('/static/gravewright_maps/builder/hex-tiles.js'), {floorContainsPoint}=await import('/static/gravewright_maps/builder/model.js');
  const hexes=createHexTiles(document), cells=hexes?hexes.all():Array.from({length:document.columns*document.rows},(_,i)=>({x:i%document.columns,y:Math.floor(i/document.columns)}));
  return cells.map(cell=>{const at=hexes?hexes.sample(cell):{x:cell.x+.5,y:cell.y+.5}, floor=document.floors.findLast(item=>floorContainsPoint(item,at));
    return {cell:[cell.x,cell.y],at:[at.x,at.y],color:floor?.paint?.color||null,asset:floor?.assetId||null};});
}"""


def check_browser(base, seed, output, executable):
    from playwright.sync_api import expect, sync_playwright

    records, errors, dialogs = [], [], []
    campaign = seed['campaign']
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**({'executable_path': str(executable)} if executable else {}))
        context = browser.new_context(base_url=base, viewport={'width': 1440, 'height': 900})
        context.add_cookies([{**seed['sessions']['gm'], 'url': base}])
        page = context.new_page()
        page.set_default_timeout(8_000)
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('dialog', lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
        review = BuilderReview(page, campaign)

        def control(selector, value):
            node = builder_options(page, selector)
            node.scroll_into_view_if_needed()
            if node.evaluate('node=>node.tagName') == 'SELECT':
                node.select_option(str(value))
            else:
                node.fill(str(value)); node.press('Tab')

        def screen(point):
            return page.locator('[data-builder-canvas]').evaluate("""(svg, point)=>{
              const p=new DOMPoint(...point).matrixTransform(svg.getScreenCTM()); return [p.x,p.y];
            }""", list(point))

        def drag(start, end):
            page.mouse.move(*screen(start)); page.mouse.down()
            page.mouse.move(*screen(end), steps=5); page.mouse.up()

        def answered(action):
            """The terrain of new settings has arrived."""
            with page.expect_response(lambda response: response.url.endswith('/dungeons/terrain')) as reply:
                action()
            assert reply.value.ok, reply.value.text()
            page.wait_for_timeout(150)
            body = reply.value.json()
            return body['colors'], {(q, r): kind for kind, runs in body['terrain'].items()
                                    for r, first, last in runs for q in range(first, last + 1)}

        def cells(document):
            return page.evaluate(CELLS, document)

        def matches(rows, colors, world):
            wrong = [row for row in rows if row['color'] != colors[world[tuple(row['cell'])]]]
            assert not wrong, wrong[:5]

        try:
            for kind in ('square', 'hex-vertical', 'hex-horizontal'):
                page.goto(review.builder); wait_ready(page)
                set_name(page, f'Synthetic terrain {kind}')
                builder_sidebar(page, 'settings')
                for name, value in (('columns', COLUMNS), ('rows', ROWS), ('cellSize', 40), ('gridType', kind)):
                    control(f'[data-builder-form] [name={name}]', value)
                builder_workspace(page)
                tool = page.locator('[data-builder-quick-tool=terrain]')
                colors, world = answered(tool.click)
                expect(tool).to_have_attribute('aria-pressed', 'true')
                expect(page.locator('[data-builder-quick-tool=paint]')).to_have_attribute('aria-pressed', 'false')
                expect(page.locator('[data-builder-brush-material-context]')).to_be_hidden()
                colors, world = answered(lambda: control('[data-builder-terrain-field=seed]', 'synthetic wilds'))
                assert len(set(world.values())) > 4, set(world.values())

                # A rectangle, then its neighbor: both belong to the same world.
                drag((2.3, 2.3), (11.6, 12.6))
                document = review.save()['document']
                painted = [row for row in cells(document) if row['color']]
                assert 60 < len(painted) < 160, len(painted)
                assert all(1.4 < row['at'][0] < 12.6 and 1.4 < row['at'][1] < 13.6 for row in painted), painted
                matches(painted, colors, world)
                assert document['terrain'] == {'seed': 'synthetic wilds', 'variant': 'continent', 'waterPercent': None, 'theme': {}}
                page.screenshot(path=str(output / f'terrain-{kind}-part.png'))
                control('[data-builder-paint-mode]', 'fill'); builder_workspace(page)
                page.mouse.click(*screen((18.5, 8.5)))
                document = review.save()['document']
                rows = cells(document)
                matches(rows, colors, world)
                assert len(document['floors']) < 200, len(document['floors'])
                page.locator('[data-builder-undo]').click()
                assert sum(bool(row['color']) for row in cells(review.save()['document'])) == len(painted)
                page.locator('[data-builder-redo]').click()
                page.mouse.move(5, 5)
                page.screenshot(path=str(output / f'terrain-{kind}-all.png'))
                records.append({'case': f'{kind}: a rectangle and a fill follow one world', 'floors': len(document['floors'])})

                # An image for one terrain, then a world without water, by brush.
                image = upload_asset(page, 'floor', f'Synthetic {kind}.png', artwork((63, 122, 69)))['id']
                tool.click()
                builder_options(page, '[data-builder-terrain-materials]')
                page.locator('.map-builder__terrain-materials > summary').click()
                control('[data-builder-terrain-material=plains]', image)
                page.screenshot(path=str(output / f'terrain-{kind}-options.png'))
                control('[data-builder-paint-mode]', 'brush')
                control('[data-builder-brush=floorSize]', 5)
                builder_workspace(page)
                spot = next(row for row in rows if world[tuple(row['cell'])] == 'plains' and 4 < row['at'][0] < 20 and 4 < row['at'][1] < 12)
                page.mouse.click(*screen(spot['at']))
                document = review.save()['document']
                assert any(row['asset'] == image for row in cells(document)), 'the image paints its terrain'
                assert all(world[tuple(row['cell'])] == 'plains' for row in cells(document) if row['asset'])
                assert document['terrain']['theme'] == {'plains': {'assetId': image}}
                colors, dry = answered(lambda: control('[data-builder-terrain-field=waterPercent]', 0))
                assert 'water' not in dry.values()
                control('[data-builder-paint-mode]', 'fill')
                # Choosing a material goes back to painting with it.
                page.locator('[data-builder-quick-tool=paint]').click()
                expect(page.locator('[data-builder-auto-terrain]')).to_be_hidden()
                expect(tool).to_have_attribute('aria-pressed', 'false')
                records.append({'case': f'{kind}: an image for a terrain, no water and back to the brush'})

                # The settings return with the project; its scene knows every terrain.
                saved = review.save()
                page.goto(review.builder + '?project=' + saved['id']); wait_ready(page)
                answered(tool.click)
                expect(builder_options(page, '[data-builder-terrain-field=seed]')).to_have_value('synthetic wilds')
                close_panel(page)
                with page.expect_response(lambda response: response.request.method == 'POST' and response.url.endswith('/generate')) as reply:
                    page.locator('[data-builder-generate]').click()
                assert reply.value.ok, reply.value.text()
                page.wait_for_url(f'{base}/game/{campaign}*')
                page.wait_for_function('kind=>(window.gravewrightMaps?.current?.gridType||"square")===kind&&!!gravewrightMaps.board?.viewport()', arg=kind)
                page.locator('[data-hex-tool=travel]').click()
                panel = page.locator('.game-panel--hexes')
                panel.locator('[name=enabled]').check()
                expect(panel.locator('[data-date]')).to_have_text('Day 1')
                costs = page.evaluate("async()=>(await fetch(`/api/maps/${gravewrightMaps.current.id}/travel`)).json()")
                kinds = {row['kind'] for row in costs['terrains']}
                assert kinds == {world[tuple(row['cell'])] for row in cells(document)}, kinds
                panel.locator('summary').first.click()
                page.wait_for_timeout(800)
                page.screenshot(path=str(output / f'terrain-{kind}-scene.png'))
                records.append({'case': f'{kind}: the scene knows its terrains', 'kinds': sorted(kinds)})
        except Exception:
            page.screenshot(path=str(output / 'failure.png'), full_page=True)
            raise
        finally:
            context.close(); browser.close()
    assert not errors, errors
    assert not dialogs, dialogs
    return {'passed': True, 'cases': records, 'pageErrors': errors, 'nativeDialogs': dialogs}


if __name__ == '__main__':
    harness.check_browser = check_browser
    harness.main()
