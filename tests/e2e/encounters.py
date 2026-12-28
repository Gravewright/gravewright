"""The party meets something on the way: the GM reads it, the player is told nothing."""

import sys

from migration_closure import main
from playwright.sync_api import expect

CELL, ROW, LEFT, TOP = 80, 3**.5 / 2, 40, 20
KIND = next((kind for flag, kind in (("--square", "square"), ("--horizontal", "hex-horizontal")) if flag in sys.argv), "hex-vertical")
# Along a line of cells beside the panel.
LINE = [(6, r) for r in range(1, 7)] if KIND == "square" else [(q, 6 - q // 2) for q in range(6, 12)] if KIND == "hex-horizontal" else [(6 + q, 3) for q in range(6)]


def center(q, r):
    """Center of a cell, in cells."""
    if KIND == "square":
        return q + .5, r + .5
    if KIND == "hex-vertical":
        return q + r / 2 + .5, 3**-.5 + r * ROW
    return 3**-.5 + q * ROW, r + q / 2 + .5


HERO, END = LINE[0], LINE[5]
SEED = f"""
import uuid
from gravewright.actors.models import Actor
from gravewright.journals.models import Journal
from gravewright.maps.models import MapBuilderProject
from gravewright.pdf_system.schema import normalize
from gravewright.tokens.models import Token
s.name='World';s.settings={{**s.settings,'gridType':'{KIND}','gridSize':80,'gridOffsetX':40,'gridOffsetY':20,'gridColor':'#ffffff','gridOpacity':.5}}
s.save()
def piece(name, at, **permissions):
    actor=Actor.objects.create(campaign=c,name=name,permissions=permissions,data=normalize({{'token':{{'size':1,'display':{{'name':True}}}}}}))
    return Token.objects.create(scene=s,actor=actor,grid_x=at[0]-.5,grid_y=at[1]-.5)
hero=piece('Hero',{center(*HERO)},**{{str(player.pk):'owner'}});piece('Wagon',(3,3))
floor=dict(assetId=None,layerId='a',x=0,y=0,width=s.width/80,height=s.height/80,paint=dict(color='#3f7a45',opacity=1))
MapBuilderProject.objects.create(campaign=c,scene=s,name='World',generation=dict(sourceDocument=dict(cellSize=80,layers=[dict(id='a')],floors=[dict(floor,id='1')])))
def table(title, name):
    return str(Journal.objects.create(campaign=c,creator=c.owner,title=title,type='roll_table',data=dict(entries=[dict(id=str(uuid.uuid4()),name=name,result=name+' attack at dawn',weight=1)],withReplacement=True,resultVisibility='public')).pk)
result.update(hero=str(hero.pk),roads=table('Secret roads','Bandits'),swamp=table('Secret swamp','Hydra'))
"""


def check(gm, player, data, output):
    errors, heard = [], []
    for page in (gm, player):
        page.set_default_timeout(6_000)
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: errors.append(str(error)))
    # Everything the server sends the player, over both channels.
    player.on("websocket", lambda socket: socket.on("framereceived", lambda frame: heard.append(str(frame))))

    def relay(route):
        reply = route.fetch()
        heard.append(f"{route.request.url} {reply.body().decode(errors='replace')}")
        route.fulfill(response=reply)

    player.route("**/api/**", relay)
    player.reload()
    for page in (gm, player):
        page.wait_for_function("window.gravewrightMaps?.board?.viewport()?.scale > 0 && window.gravewrightTokenState?.tokens.length === 2")

    def screen(page, cell):
        x, y = center(*cell)
        view, box = page.evaluate("gravewrightMaps.board.viewport()"), page.locator(".game-board canvas").first.bounding_box()
        return (box["x"] + view["x"] + (LEFT + x * CELL) * view["scale"], box["y"] + view["y"] + (TOP + y * CELL) * view["scale"])

    def shot(name):
        for role, page in (("gm", gm), ("player", player)):
            page.screenshot(path=str(output / f"encounters-{KIND}-{name}-{role}.png"))

    def journey(page=gm):
        return page.evaluate("async id=>(await fetch(`/api/maps/${id}/travel`)).json()", data["map"])

    def until(ready, message):
        for _ in range(60):
            if ready():
                return
            gm.wait_for_timeout(100)
        shot("failed")
        raise AssertionError(message)

    def stands(cell):
        x, y = center(*cell)
        return all(abs(a - b) < .01 for page in (gm, player) for a, b in zip(
            page.evaluate("id=>{const t=gravewrightTokenState.tokens.find(t=>t.id===id);return [t.gridX,t.gridY]}", data["hero"]), (x - .5, y - .5), strict=True))

    def number(field, value):
        field.fill(value)
        field.press("Tab")

    gm.locator("[data-hex-tool=travel]").click()
    panel = gm.locator(".game-panel--hexes")
    panel.locator("[name=enabled]").check()
    player.locator("[data-hex-tool=travel]").click()
    expect(player.locator(".game-panel--hexes [data-date]")).to_have_text("Day 1")

    # A table for the map; its terrain is safe until it has a chance of its own.
    panel.locator("summary").click()
    panel.locator("[name=map-table]").select_option(label="Secret roads")
    until(lambda: journey()["table"] == data["roads"], "the map has a table")
    number(panel.locator("[name=map-chance]"), "100")
    until(lambda: journey()["chance"] == 100, "the map has a chance")
    terrain = panel.locator("[data-terrain]")
    number(terrain.locator("input[name$=-chance]"), "0")
    until(lambda: journey()["terrains"][0]["chance"] == 0, "the terrain is safe")
    shot("settings")

    # The region tool gives a region its own.
    run = "(data)=>window.gravewrightRealtime.mapCommand('hexes',{...data,mapId:gravewrightMaps.current.id})"
    region = gm.evaluate(run, {"op": "region-create", "name": "Marsh", "color": "#336699", "cells": [[LINE[2][1], LINE[2][0], LINE[2][0]]]})["region"]
    gm.locator("[data-hex-tool=region]").click()
    panel.locator(f"[data-region='{region['id']}']").click()
    # Both fields at once: the second save waits for the first.
    panel.evaluate("""(panel, table) => { for (const [name, value] of [['region-table', table], ['region-chance', '100']]) {
        const field = panel.querySelector(`[name=${name}]`); field.value = value; field.dispatchEvent(new Event('change', { bubbles: true }));
    } }""", data["swamp"])
    until(lambda: gm.evaluate("async id=>(await fetch(`/api/maps/${id}/hexes`)).json()", data["map"])["regions"][0]["chance"] == 100, "the region has a chance")
    expect(panel.locator("[name=region-table]")).to_have_value(data["swamp"])
    expect(panel.locator("[name=region-chance]")).to_have_value("100")
    expect(panel.locator("[role=alert]")).to_be_hidden()
    shot("region")
    print("Set: a table for the map, a safe terrain, a dangerous region", flush=True)

    gm.locator("[data-hex-tool=travel]").click()
    gm.mouse.click(*screen(gm, END))
    panel.locator("[data-go=end]").click()
    until(lambda: stands(LINE[2]), "the party stops in the marsh")
    expect(panel.locator("[data-met]")).to_have_count(1)
    expect(panel.locator(".travel-log [data-met]")).to_contain_text("Hydra attack at dawn")
    expect(panel.locator("[data-go=end]")).to_be_visible()
    shot("met")
    panel.locator("[data-go=end]").click()
    until(lambda: stands(END), "the rest of the way is safe")
    expect(panel.locator(".travel-log [data-met]")).to_have_count(1)
    panel.locator("[data-encounter]").click()
    expect(panel.locator("[data-met]").first).to_contain_text("Bandits attack at dawn")
    shot("rolled")
    print("Walk: the marsh stops the party; the GM rolls once more", flush=True)

    # Nothing of it reaches the player: not in the window, the chat, the log or the traffic.
    expect(player.locator(".game-panel--hexes [data-entry]")).to_have_count(2)
    expect(player.locator("[data-met], [data-encounter]")).to_have_count(0)
    journey(player)
    player.reload()
    player.wait_for_function("window.gravewrightTokenState?.tokens.length === 2")
    player.wait_for_timeout(500)
    told = "".join(heard) + player.content()
    assert any("/travel " in text for text in heard) and any('"travel"' in text for text in heard if not text.startswith("http")), "the player's traffic was read"
    for word in ("Hydra", "Bandits", "attack at dawn", "Secret roads", "Secret swamp", "Marsh", data["roads"], data["swamp"]):
        assert word not in told, f"{word} reached the player"
    assert not errors, errors
    print("Secret: nothing reached the player", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
