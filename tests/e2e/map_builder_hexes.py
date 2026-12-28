"""Hexagonal Map Builder projects in a real browser: grid settings, painting, walls, objects,
scene generation and update, and the hexagonal world map.

The common browser harness owns its campaign, sessions, database, media, server
and artifacts. Every image is synthetic.
"""
from __future__ import annotations

import math
from uuid import uuid4

import map_builder_blueprints as harness
from map_builder import builder_category, builder_options, builder_sidebar, builder_tool, builder_workspace
from map_builder_asset_removal import BuilderReview
from map_builder_free_paint import artwork
from map_builder_reference import close_panel, set_name, upload_asset, wait_ready

ROW, CORNER = 3**.5 / 2, 3**-.5


def hexagon_tile(kind):
    """A tile image as map packs ship them: a drawn hexagon with empty corners."""
    from io import BytesIO
    from PIL import Image, ImageDraw

    size = (512, 456) if kind == 'hex-horizontal' else (456, 512)
    image = Image.new('RGBA', size, (0, 0, 0, 0))
    points = [(0, .5), (.25, .01), (.75, .01), (1, .5), (.75, .99), (.25, .99)]
    draw = ImageDraw.Draw(image)
    draw.polygon([((x, y) if kind == 'hex-horizontal' else (y, x))[axis] * size[axis] for x, y in points for axis in (0, 1)], fill=(140, 180, 80))
    draw.ellipse([size[0] * .3, size[1] * .2, size[0] * .7, size[1] * .6], fill=(40, 90, 30))
    draw.rectangle([size[0] * .47, size[1] * .6, size[0] * .53, size[1] * .8], fill=(90, 60, 30))
    data = BytesIO()
    image.resize((size[0] // 4, size[1] // 4), Image.Resampling.LANCZOS).save(data, 'PNG')
    return data.getvalue()


def middle(kind, column, row):
    """Center of a hexagon by its place in a line and its line, in cells."""
    along, across = column + .5 + row % 2 / 2, CORNER + row * ROW
    return (along, across) if kind == 'hex-vertical' else (across, along)


def corner(kind, column, row):
    """The corner of that hexagon with the smallest coordinate across the lines."""
    along, across = column + .5 + row % 2 / 2, row * ROW
    return (along, across) if kind == 'hex-vertical' else (across, along)


def near(first, second, room=.02):
    return math.dist(first, second) < room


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
        root = page.locator('[data-map-builder]')

        def control(selector, value):
            node = builder_options(page, selector)
            node.scroll_into_view_if_needed()
            if node.evaluate('node=>node.tagName') == 'SELECT':
                node.select_option(str(value))
            else:
                node.fill(str(value)); node.dispatch_event('change')

        def screen(point):
            return page.locator('[data-builder-canvas]').evaluate("""(svg, point)=>{
              const p=new DOMPoint(...point).matrixTransform(svg.getScreenCTM()); return [p.x,p.y];
            }""", list(point))

        def click(point):
            page.mouse.click(*screen(point))

        def stroke(*points):
            page.mouse.move(*screen(points[0])); page.mouse.down()
            for point in points[1:]:
                page.mouse.move(*screen(point), steps=6)
            page.mouse.up()

        def settings(**values):
            builder_sidebar(page, 'settings')
            for name, value in values.items():
                control(f'[data-builder-form] [name={name}]', value)

        def paint(mode, material=None, operation='paint', size=None):
            builder_tool(page, 'floor')
            control('[data-builder-paint-mode]', mode)
            control('[data-builder-paint-operation]', operation)
            if material:
                control('[data-builder-brush-material]', material)
            if size is not None:
                control('[data-builder-brush=floorSize]', size)
            builder_workspace(page)

        def middles(document):
            return [(floor['x'] + floor['width'] / 2, floor['y'] + floor['height'] / 2) for floor in document['floors']]

        def holds(document, points, exact=True):
            found = middles(document)
            missing = [point for point in points if not any(near(point, other) for other in found)]
            assert not missing, {'missing': missing, 'found': found}
            if exact:
                assert len(found) == len(points), {'expected': len(points), 'found': found}

        def shows(kind):
            """The table opened the generated scene with this grid."""
            page.wait_for_function('kind=>window.gravewrightMaps?.current?.gridType===kind&&!!gravewrightMaps.board?.viewport()', arg=kind)

        def generate(update=False):
            close_panel(page)
            with page.expect_response(lambda response: response.request.method == 'POST'
                                      and response.url.endswith('/update' if update else '/generate')) as reply:
                page.locator('[data-builder-generate]').click()
            assert reply.value.ok, reply.value.text()
            page.wait_for_url(f'{base}/game/{campaign}*')

        try:
            page.goto(review.builder); wait_ready(page)
            set_name(page, 'Synthetic hexagons')
            red = upload_asset(page, 'floor', 'Synthetic red.png', artwork((218, 68, 34)))['id']
            blue = upload_asset(page, 'floor', 'Synthetic blue.png', artwork((35, 90, 202)))['id']
            wall = upload_asset(page, 'wall', 'Synthetic wall.png', artwork((200, 200, 200)))['id']
            tree = upload_asset(page, 'decoration', 'Synthetic tree.png', artwork((34, 153, 51)))['id']
            tiles = {kind: upload_asset(page, 'floor', f'Synthetic tile {kind}.png', hexagon_tile(kind))['id']
                     for kind in ('hex-vertical', 'hex-horizontal')}
            square = review.save()
            assert 'gridType' not in square['document'], 'a square project keeps its earlier document'

            for kind in ('hex-vertical', 'hex-horizontal'):
                # The images are classified in the project, so each grid starts from a copy of it.
                copied = review.store(str(uuid4()), 0, square['folderId'], {**square['document'], 'name': f'Synthetic {kind}'})
                page.goto(review.builder + '?project=' + copied['id']); wait_ready(page)
                settings(columns=16, rows=12, cellSize=64, gridType=kind)
                page.screenshot(path=str(output / f'{kind}-settings.png'))
                expect(root).to_have_attribute('data-grid-type', kind)
                assert page.locator('#builder-grid path').get_attribute('d').count('L') > 3, 'the grid must draw hexagons'
                builder_workspace(page)

                # A click paints the whole hexagon under the pointer, not the square there.
                def at(column, row):
                    return middle(kind, column, row)
                paint('brush', red, size=1)
                x, y = at(3, 3)
                page.mouse.move(*screen((x + .2, y - .2)))
                page.screenshot(path=str(output / f'{kind}-cursor.png'))
                click((x + .2, y - .2))
                document = review.save()['document']
                assert document['gridType'] == kind
                holds(document, [at(3, 3)])
                assert len(document['floors'][0]['shape']['contours'][0]) == 6
                # A stroke along one line paints each hexagon it crosses; three across paints seven.
                stroke(at(5, 3), at(8, 3))
                document = review.save()['document']
                holds(document, [at(column, 3) for column in (3, 5, 6, 7, 8)])
                paint('brush', blue, size=3); click(at(6, 7))
                document = review.save()['document']
                assert sum(floor['assetId'] == blue for floor in document['floors']) == 7, document['floors']
                page.screenshot(path=str(output / f'{kind}-painted.png'))
                # The bucket recolours the connected patch only; the eraser removes one hexagon.
                paint('fill', red); click(at(6, 7))
                document = review.save()['document']
                assert all(floor['assetId'] == red for floor in document['floors'])
                paint('brush', operation='erase', size=1); click(at(6, 7))
                erased = review.save()['document']
                assert len(erased['floors']) == len(document['floors']) - 1
                assert not any(near(at(6, 7), other) for other in middles(erased))
                page.locator('[data-builder-undo]').click()
                assert review.save()['document'] == document
                page.locator('[data-builder-redo]').click()
                assert review.save()['document'] == erased
                records.append({'case': f'{kind}: click, stroke, wide brush, fill, erase, undo and redo by whole hexagons'})

                # A tile image shows whole on every hexagon, also under one large shape.
                paint('brush', tiles[kind], size=3); click(at(3, 7))
                paint('brush', size=1); stroke(at(9, 6), at(9, 8))
                page.wait_for_function("id=>!document.querySelector(`[data-texture^='${id}']`)?.matches('[data-texture-form=square]')", arg=tiles[kind])
                page.mouse.move(5, 5)
                page.screenshot(path=str(output / f'{kind}-tiles.png'))

                # Walls rest on corners, objects on hexagon centers.
                builder_category(page, 'wall')
                page.locator(f'[data-builder-assets] [data-asset-id="{wall}"]').first.click()
                builder_workspace(page)
                start, end = corner(kind, 10, 2), corner(kind, 10, 4)
                stroke((start[0] + .08, start[1] + .06), (end[0] - .07, end[1] + .05))
                document = review.save()['document']
                assert len(document['walls']) == 1, document['walls']
                drawn = document['walls'][0]
                ends = [(drawn['x1'], drawn['y1']), (drawn['x2'], drawn['y2'])]
                assert (near(ends[0], start) and near(ends[1], end)) or (near(ends[1], start) and near(ends[0], end)), (ends, start, end)
                builder_category(page, 'decoration')
                page.locator(f'[data-builder-assets] [data-asset-id="{tree}"]').first.click()
                builder_workspace(page)
                x, y = at(9, 11); click((x - .2, y + .15))
                document = review.save()['document']
                placed = document['decorations'][0]
                assert near((placed['x'] + placed['width'] / 2, placed['y'] + placed['height'] / 2), (x, y)), (placed, (x, y))
                records.append({'case': f'{kind}: walls on corners and an object on the center'})

                # The scene gets the project's grid, and an update keeps it.
                saved = review.save()
                generate()
                linked = review.project(saved['id'])
                shows(kind)
                assert page.evaluate('gravewrightMaps.current.gridSize') == 64
                page.wait_for_timeout(1500)
                page.screenshot(path=str(output / f'{kind}-scene.png'))
                page.goto(review.builder + '?project=' + linked['id']); wait_ready(page)
                expect(root).to_have_attribute('data-grid-type', kind)
                paint('brush', blue, size=1); click(at(1, 9)); review.save()
                generate(update=True)
                updated = review.project(linked['id'])
                assert updated['sceneId'] == linked['sceneId'] and updated['sceneVersion'] > linked['sceneVersion']
                shows(kind)
                records.append({'case': f'{kind}: generated and updated scene keep the grid'})

            # A world map follows the hexagons of the grid chosen in its settings.
            for kind in ('hex-vertical', 'hex-horizontal'):
                page.goto(review.builder); wait_ready(page)
                set_name(page, f'Synthetic world {kind}')
                page.locator('[data-builder-dungeons]').click()
                modal = page.locator('[data-builder-dungeon-modal]')
                expect(modal).to_be_visible()
                field = modal.locator('[data-builder-dungeon-grid]')
                expect(field).to_be_hidden()
                modal.locator('[name=type]').select_option('world')
                expect(field).to_be_visible()
                modal.locator('[name=gridType]').select_option(kind)
                for name, value in (('columns', 30), ('rows', 20), ('seed', 'Synthetic hexagonal world')):
                    modal.locator(f'[name={name}]').fill(str(value))
                expect(modal.locator('[data-builder-dungeon-capacity]')).to_have_attribute('data-state', 'ready', timeout=30_000)
                page.screenshot(path=str(output / f'world-{kind}-settings.png'))
                with page.expect_response(lambda response: response.url.endswith('/dungeons/preview')) as preview:
                    modal.locator('[data-builder-dungeon-submit]').click()
                assert preview.value.ok, preview.value.text()
                bar = page.locator('[data-builder-dungeon-bar]')
                expect(bar).to_be_visible()
                page.wait_for_timeout(800)
                page.screenshot(path=str(output / f'world-{kind}-preview.png'))
                bar.locator('[data-builder-dungeon-apply]').click()
                expect(root).to_have_attribute('data-grid-type', kind)
                document = review.save()['document']
                assert document['gridType'] == kind and document['floors']
                page.goto(review.builder + '?project=' + review.save()['id']); wait_ready(page)
                expect(root).to_have_attribute('data-grid-type', kind)
                records.append({'case': f'world: {kind} settings, preview, apply and reopen'})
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
