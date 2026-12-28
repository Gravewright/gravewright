"""Hexagon contents and map layers in two real browsers: regions, places and navigation."""

import base64
import json
import sys
from io import BytesIO

from migration_closure import main
from PIL import Image
from playwright.sync_api import expect

CELL, ROW, LEFT, TOP = 80, 3**.5 / 2, 40, 20
KIND = "hex-horizontal" if "--horizontal" in sys.argv else "hex-vertical"
SPOT = (7, 1) if KIND == "hex-horizontal" else (3, 3)  # Beside the panel, not under it.
SEED = f"""
s.name='World';s.settings={{**s.settings,'gridType':'{KIND}','gridSize':80,'gridOffsetX':40,'gridOffsetY':20,'measureValue':6,'measureUnit':'mi',
 'gridColor':'#ffffff','gridOpacity':.5}}
s.save()
"""


def center(q, r):
    """Center of a hexagon in cells."""
    if KIND == "hex-vertical":
        return q + r / 2 + .5, 3**-.5 + r * ROW
    return 3**-.5 + q * ROW, r + q / 2 + .5


def check(gm, player, data, output):
    for page in (gm, player):
        page.set_default_timeout(5_000)
    frames = []
    player.on("websocket", lambda socket: socket.on("framereceived", lambda frame: frames.append(str(frame))))
    player.reload()
    player.wait_for_function("window.gravewrightMaps?.board?.viewport()?.scale > 0")

    def hexes(scene=None):
        return gm.evaluate("async id=>(await fetch(`/api/maps/${id}/hexes`)).json()", scene or data["map"])

    def until(ready, message):
        for _ in range(60):
            value = hexes()
            if ready(value):
                return value
            gm.wait_for_timeout(100)
        gm.screenshot(path=str(output / f"hexcrawl-{KIND[4:]}-failed.png"))
        raise AssertionError((message, json.dumps(value)[:1500]))

    def screen(q, r):
        x, y = center(q, r)
        view, box = gm.evaluate("gravewrightMaps.board.viewport()"), gm.locator(".game-board canvas").first.bounding_box()
        return (box["x"] + view["x"] + (LEFT + x * CELL) * view["scale"], box["y"] + view["y"] + (TOP + y * CELL) * view["scale"])

    def drag(start, end):
        gm.mouse.move(*screen(*start))
        gm.mouse.down()
        gm.mouse.move(*screen(*end), steps=8)
        gm.mouse.up()

    def cells(runs):
        return {(q, r) for r, first, last in runs for q in range(first, last + 1)}

    def tool(name):
        gm.locator(f"[data-hex-tool={name}]").click()
        expect(gm.locator(f"[data-hex-tool={name}]")).to_have_attribute("aria-pressed", "true")

    column, panel = gm.locator("[data-hex-tools]"), gm.locator(".game-panel--hexes")
    expect(column).to_be_visible()
    expect(player.locator("[data-hex-tools]")).to_have_count(0)
    gm.screenshot(path=str(output / f"hexcrawl-{KIND[4:]}-start.png"))

    # The second column stands beside the classic rail.
    gm.locator(".game-menubar__logo").click()
    menu = gm.locator(".house-menu")
    menu.locator("[data-house-section=interface]").click()
    menu.locator("[data-interface-mode-choice]").select_option("classic")
    menu.locator("[data-frame-action=close]").click()
    gm.wait_for_function("document.body.dataset.interfaceMode==='classic'")
    gm.wait_for_timeout(400)
    gm.screenshot(path=str(output / f"hexcrawl-{KIND[4:]}-classic.png"))
    print("Second column: shown to the GM in both interfaces", flush=True)

    tool("region")
    drag((6, 5), (9, 5))
    form = gm.locator(".table-form-modal")
    form.locator("[name=name]").fill("Northern Continent")
    gm.screenshot(path=str(output / f"hexcrawl-{KIND[4:]}-region-form.png"))
    form.locator("button[type=submit]").click()
    value = until(lambda v: v["regions"], "region")
    assert cells(value["regions"][0]["cells"]) >= {(q, 5) for q in range(6, 10)}
    panel.locator("[name=region-notes]").fill("Ruled by a hidden lich")
    drag((7, 6), (9, 6))
    value = until(lambda v: {(8, 6)} <= cells(v["regions"][0]["cells"]) and v["regions"][0]["notes"], "region growth and notes")
    print("Region: drawn, extended and described", flush=True)

    panel.locator("[data-add-map]").click()
    if gm.locator(".table-form-modal [data-create-map]").count():
        gm.locator(".table-form-modal [data-create-map]").click()
    gm.locator('[data-map-create="empty"]').click()
    form = gm.locator("form:has([name=gridType]):visible").last
    expect(form.locator("[name=name]")).to_have_value("Northern Continent")
    expect(form.locator("[name=gridType]")).to_have_value(KIND)
    form.locator("button[type=submit]").click()
    trail = gm.locator("[data-map-trail]")
    expect(trail.locator("[data-trail-map]")).to_have_text(["World", "Northern Continent"])
    gm.wait_for_function("gravewrightMaps.board?.viewport()?.scale > 0")
    gm.wait_for_timeout(500)
    gm.screenshot(path=str(output / f"hexcrawl-{KIND[4:]}-layer.png"))
    land = gm.evaluate("gravewrightMaps.scenes.find(m=>m.name==='Northern Continent')")
    assert land["parentId"] == data["map"]
    # Whatever is on the screen must never be an empty table while the map changes.
    gm.evaluate("""()=>{window.gaps=[];window.stills=0;const look=()=>{const f=document.querySelector('.game-table__scene-frame');
        if(f.querySelector('.map-still'))window.stills++;
        if(!f.querySelector('.map-still')&&!f.querySelector('.game-board__surface canvas'))window.gaps.push(performance.now());
        requestAnimationFrame(look);};look();}""")
    crumbs, here = trail.locator("[data-trail-map]"), trail.locator("[aria-current=page]")
    crumbs.first.click()
    expect(here).to_have_text("World")
    # The way back down stays in the trail.
    expect(crumbs).to_have_text(["World", "Northern Continent"])
    until(lambda v: v["regions"][0]["layerId"] == land["id"], "link")
    gm.wait_for_function("id=>gravewrightMaps.current.id===id&&gravewrightMaps.board?.viewport()&&!document.querySelector('.map-still')", arg=data["map"])
    gm.locator("[data-region-label]").click()
    expect(here).to_have_text("Northern Continent")
    gm.wait_for_function("document.querySelector('.map-still')?.getAnimations().length")
    gm.screenshot(path=str(output / f"hexcrawl-{KIND[4:]}-moving.png"))
    trail.locator(f"[data-trail-layers='{data['map']}']").click()
    gm.locator(".directory-context-menu button", has_text="Northern Continent").click()
    for place in ("World", "Northern Continent", "World"):
        crumbs.filter(has_text=place).click()
        expect(here).to_have_text(place)
    gm.wait_for_function("id=>gravewrightMaps.current.id===id&&gravewrightMaps.board?.viewport()&&!document.querySelector('.map-still')", arg=data["map"])
    assert gm.evaluate("stills") and not gm.evaluate("gaps"), gm.evaluate("[stills,gaps]")
    print("Layers: a region opens its map and the trail leads back", flush=True)

    tool("point")
    gm.mouse.click(*screen(*SPOT))
    panel.locator("[data-point]").fill("Sunken temple")
    panel.locator("[data-point]").press("Tab")
    until(lambda v: v["places"] and v["places"][0]["points"][0]["name"] == "Sunken temple", "point")
    panel.locator("[name=hex-notes]").fill("The door is a mimic")
    panel.locator("[name=hex-notes]").press("Tab")
    until(lambda v: v["places"][0]["notes"], "notes")
    expect(gm.locator(f"[data-place='{SPOT[0]},{SPOT[1]}']")).to_have_count(1)
    panel.locator("[data-add-journal]").click()
    picker = gm.locator("[data-window-key=reference-picker]")
    picker.locator("input").fill("handout")
    picker.locator("button", has_text="Temporary handout").click()
    picker.locator("button[type=submit]").click()
    until(lambda v: v["places"][0]["points"][0]["journalLabel"] == "Temporary handout", "journal")
    panel.locator("[data-add-map]").first.click()
    form = gm.locator("[data-window-key=hex-map]")
    form.locator("[name=scene]").select_option(land["id"])
    form.locator("button[type=submit]").click()
    until(lambda v: v["places"][0]["points"][0]["sceneId"] == land["id"], "map of the point")
    expect(panel.locator(f"[data-open-map='{land['id']}']")).to_be_visible()
    gm.screenshot(path=str(output / f"hexcrawl-{KIND[4:]}-point.png"))
    # A second click opens what is written, without a new point.
    gm.mouse.click(*screen(6, 5))
    expect(panel.locator("[name=region]")).to_have_value(hexes()["regions"][0]["id"])
    gm.mouse.click(*screen(*SPOT))
    expect(panel.locator("[name=hex-notes]")).to_have_value("The door is a mimic")
    expect(panel.locator("[data-point]")).to_have_count(1)
    panel.locator("[name=region]").select_option(label="Northern Continent")
    until(lambda v: SPOT in cells(v["regions"][0]["cells"]), "region of the cell")
    print("Point: written, linked and opened again", flush=True)

    # The choice survives a new visit and Escape leaves the tool.
    gm.keyboard.press("Escape")
    expect(panel).to_have_count(0)
    gm.reload()
    expect(gm.locator("[data-region-label]")).to_have_count(1)
    gm.locator("[data-hex-action=overlay]").click()
    expect(gm.locator("[data-region-label]")).to_have_count(0)
    gm.locator("[data-hex-action=overlay]").click()

    listed = gm.locator(f"[data-scene-id='{land['id']}']")
    if not listed.count():
        gm.locator("[data-classic-tab=scenes]").click()
        toggle = gm.locator(f"[data-map-layers='{data['map']}']")
        if toggle.get_attribute("aria-expanded") == "false":
            toggle.click()
    expect(listed.first).to_be_visible()
    gm.screenshot(path=str(output / f"hexcrawl-{KIND[4:]}-list.png"))
    print("Scene list: the layer is inside its map", flush=True)

    listed.first.click(button="right")
    gm.get_by_role("menuitem", name="Separate from the larger map").click()
    expect(gm.locator(f"[data-map-layers='{data['map']}']")).to_have_count(0)
    listed.first.click(button="right")
    gm.get_by_role("menuitem", name="Move into another map").click()
    form = gm.locator("[data-window-key=map-layer]")
    form.locator("[name=parent]").select_option(data["map"])
    form.locator("button[type=submit]").click()
    expect(gm.locator(f"[data-map-layers='{data['map']}']")).to_have_count(1)
    print("Scene list: a map leaves the larger one and returns", flush=True)

    # Every kind of map can be made inside another one.
    def inside(kind):
        gm.locator(f".game-directory__scene[data-scene-id='{data['map']}']").click(button="right")
        gm.get_by_role("menuitem", name="Create map inside").click()
        expect(gm.locator("[data-map-create]:visible")).to_have_count(4)
        gm.locator(f'[data-map-create="{kind}"]').click()

    def layers():
        return gm.evaluate("id=>gravewrightMaps.scenes.filter(m=>m.parentId===id).map(m=>m.name).sort()", data["map"])

    picture = BytesIO()
    Image.new("RGB", (280, 280), "#446688").save(picture, "PNG")
    inside("upload")
    form = gm.locator("form:has([name=gridType]):visible").last
    form.locator("input[type=file]").set_input_files({"name": "isle.png", "mimeType": "image/png", "buffer": picture.getvalue()})
    form.locator("[name=name]").fill("Isle")
    form.locator("button[type=submit]").click()
    gm.wait_for_function("id=>gravewrightMaps.scenes.some(m=>m.parentId===id&&m.name==='Isle')", arg=data["map"])
    inside("uvtt")
    document = {"format": .3, "resolution": {"map_origin": {"x": 0, "y": 0}, "map_size": {"x": 4, "y": 4}, "pixels_per_grid": 70},
                "line_of_sight": [], "objects_line_of_sight": [], "portals": [], "lights": [],
                "environment": {"baked_lighting": False, "ambient_light": "ffffffff"}, "image": base64.b64encode(picture.getvalue()).decode()}
    gm.locator("[data-uvtt-file]").set_input_files({"name": "Tower.uvtt", "mimeType": "application/json", "buffer": json.dumps(document).encode()})
    gm.locator("[data-uvtt-submit]").click()
    gm.wait_for_function("id=>gravewrightMaps.scenes.some(m=>m.parentId===id&&m.name==='Tower')", arg=data["map"])
    gm.locator("[data-uvtt-close]").click()
    inside("builder")
    gm.wait_for_url("**/map-builder?project=*")
    gm.locator("[data-builder-generate]").click()
    gm.wait_for_url(lambda url: "map-builder" not in url, timeout=20_000)
    gm.wait_for_function("window.gravewrightMaps?.board?.viewport()?.scale > 0")
    assert layers() == ["Isle", "Northern Continent", "Tower", "Untitled map"], layers()
    expect(gm.locator("[data-map-trail] [data-trail-map]")).to_have_text(["World", "Untitled map"])
    gm.screenshot(path=str(output / f"hexcrawl-{KIND[4:]}-kinds.png"))
    print("Map types: empty, image, Map Builder and Universal VTT inside another map", flush=True)

    player.wait_for_timeout(500)
    status = player.evaluate("async id=>(await fetch(`/api/maps/${id}/hexes`)).status", data["map"])
    page, received = player.content(), "\n".join(frames)
    assert status == 404
    assert "maps.layers" in received, "the player's frames were not recorded"
    for secret in ("Untitled map", "Sunken temple", "mimic", "lich", "Northern Continent", "maps.hexes", "parentId", land["id"]):
        assert secret not in received and secret not in page, secret
    assert player.evaluate("gravewrightMaps.scenes.length") == 0
    player.screenshot(path=str(output / f"hexcrawl-{KIND[4:]}-player.png"))
    print("Player: no region, place or layer reaches the browser", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
