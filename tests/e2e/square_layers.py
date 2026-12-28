"""Regions, points and maps inside a square map in two real browsers."""

import json

from migration_closure import main
from playwright.sync_api import expect

CELL, LEFT, TOP = 80, 40, 20
SEED = """
s.name='Keep';s.settings={**s.settings,'gridType':'square','gridSize':80,'gridOffsetX':40,'gridOffsetY':20,'gridColor':'#ffffff','gridOpacity':.5}
s.save()
"""


def check(gm, player, data, output):
    for page in (gm, player):
        page.set_default_timeout(5_000)
    frames = []
    player.on("websocket", lambda socket: socket.on("framereceived", lambda frame: frames.append(str(frame))))
    player.reload()
    player.wait_for_function("window.gravewrightMaps?.board?.viewport()?.scale > 0")

    def until(ready, message):
        for _ in range(60):
            value = gm.evaluate("async id=>(await fetch(`/api/maps/${id}/hexes`)).json()", data["map"])
            if ready(value):
                return value
            gm.wait_for_timeout(100)
        gm.screenshot(path=str(output / "square-layers-failed.png"))
        raise AssertionError((message, json.dumps(value)[:1500]))

    def screen(column, row):
        view, box = gm.evaluate("gravewrightMaps.board.viewport()"), gm.locator(".game-board canvas").first.bounding_box()
        return (box["x"] + view["x"] + (LEFT + (column + .5) * CELL) * view["scale"],
                box["y"] + view["y"] + (TOP + (row + .5) * CELL) * view["scale"])

    def drag(start, end):
        gm.mouse.move(*screen(*start))
        gm.mouse.down()
        gm.mouse.move(*screen(*end), steps=8)
        gm.mouse.up()

    def empty(name):
        gm.locator('[data-map-create="empty"]').click()
        form = gm.locator("form:has([name=gridType]):visible").last
        form.locator("[name=name]").fill(name)
        form.locator("button[type=submit]").click()
        gm.wait_for_function("name=>gravewrightMaps.current?.name===name&&gravewrightMaps.board?.viewport()&&!document.querySelector('.map-still')", arg=name)

    def back():
        gm.locator("[data-map-trail] [data-trail-map]").first.click()
        gm.wait_for_function("id=>gravewrightMaps.current.id===id&&gravewrightMaps.board?.viewport()&&!document.querySelector('.map-still')", arg=data["map"])

    column, panel = gm.locator("[data-hex-tools]"), gm.locator(".game-panel--hexes")
    expect(column).to_be_visible()
    expect(player.locator("[data-hex-tools]")).to_have_count(0)
    expect(column.locator("button:visible")).to_have_count(4)

    gm.locator("[data-hex-tool=region]").click()
    drag((6, 2), (9, 2))
    form = gm.locator(".table-form-modal")
    form.locator("[name=name]").fill("Great Hall")
    form.locator("button[type=submit]").click()
    value = until(lambda v: v["regions"], "region")
    assert value["regions"][0]["cells"] == [[2, 6, 9]], value
    panel.locator("[data-add-map]").click()
    if gm.locator(".table-form-modal [data-create-map]").count():
        gm.locator(".table-form-modal [data-create-map]").click()
    expect(gm.locator("[data-map-create]:visible")).to_have_count(4)
    empty("Hall in detail")
    back()
    until(lambda v: v["regions"][0]["layerId"], "link")
    gm.locator("[data-region-label]").click()
    expect(gm.locator("[data-map-trail] [aria-current=page]")).to_have_text("Hall in detail")
    back()
    print("Region of squares: opens its own map", flush=True)

    gm.locator("[data-hex-tool=point]").click()
    gm.mouse.click(*screen(7, 4))
    panel.locator("[data-point]").fill("Secret stairs")
    panel.locator("[data-point]").press("Tab")
    value = until(lambda v: v["places"], "point")
    assert (value["places"][0]["q"], value["places"][0]["r"]) == (7, 4), value
    gm.screenshot(path=str(output / "square-layers-point.png"))
    print("Point on squares", flush=True)

    gm.keyboard.press("Escape")
    gm.keyboard.press("Escape")
    gm.locator("[data-hex-action=layer]").click()
    empty("Cellar")
    gm.wait_for_function("id=>gravewrightMaps.scenes.filter(m=>m.parentId===id).map(m=>m.name).sort().join()==='Cellar,Hall in detail'", arg=data["map"])
    back()
    print("Column: creates a map inside without a region", flush=True)

    # Each kind of grid keeps what was written on it.
    def turn(kind):
        gm.evaluate("""async([id,kind])=>{const m=gravewrightMaps.scenes.find(row=>row.id===id);
            await gravewrightRealtime.mapCommand('update',{mapId:id,version:m.version,settings:{gridType:kind}});}""", [data["map"], kind])

    turn("hex-vertical")
    expect(gm.locator("[data-region-label]")).to_have_count(0)
    turn("square")
    expect(gm.locator("[data-region-label]")).to_have_count(1)
    expect(gm.locator("[data-place='7,4']")).to_have_count(1)
    print("Grid change: hides and returns the contents", flush=True)

    player.wait_for_timeout(500)
    received = "\n".join(frames) + player.content()
    assert player.evaluate("async id=>(await fetch(`/api/maps/${id}/hexes`)).status", data["map"]) == 404
    assert "maps.layers" in received, "the player's frames were not recorded"
    for secret in ("Great Hall", "Hall in detail", "Secret stairs", "Cellar", "maps.hexes", "parentId"):
        assert secret not in received, secret
    print("Player: nothing reaches the browser", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
