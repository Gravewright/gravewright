"""The party travels in two real browsers: a player draws a route, the GM walks it by turns."""

import json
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


HERO, FIRST, END = LINE[0], LINE[2], LINE[5]
SEED = f"""
from gravewright.actors.models import Actor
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
result.update(hero=str(hero.pk))
"""


def check(gm, player, data, output):
    errors = []
    for page in (gm, player):
        page.set_default_timeout(6_000)
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.on("pageerror", lambda error: errors.append(str(error)))
    player.reload()
    for page in (gm, player):
        page.wait_for_function("window.gravewrightMaps?.board?.viewport()?.scale > 0 && window.gravewrightTokenState?.tokens.length === 2")

    def screen(page, cell):
        x, y = center(*cell)
        view, box = page.evaluate("gravewrightMaps.board.viewport()"), page.locator(".game-board canvas").first.bounding_box()
        return (box["x"] + view["x"] + (LEFT + x * CELL) * view["scale"], box["y"] + view["y"] + (TOP + y * CELL) * view["scale"])

    def shot(name):
        for role, page in (("gm", gm), ("player", player)):
            page.screenshot(path=str(output / f"travel-{KIND}-{name}-{role}.png"))

    def until(ready, message):
        for _ in range(60):
            if ready():
                return
            gm.wait_for_timeout(100)
        shot("failed")
        raise AssertionError(message)

    def journey(page):
        return page.evaluate("async id=>(await fetch(`/api/maps/${id}/travel`)).json()", data["map"])

    def figures(page):
        return page.locator(".travel-figures dd").all_inner_texts()

    expect(player.locator("[data-hex-tools]")).to_be_hidden()
    gm.locator("[data-hex-tool=travel]").click()
    panel = gm.locator(".game-panel--hexes")
    panel.locator("[name=enabled]").check()
    expect(panel.locator("[data-date]")).to_have_text("Day 1")
    panel.locator("summary").click()
    expect(panel.locator("[name=token]")).to_have_value(data["hero"])
    panel.locator("[name=pace]").fill("2")
    panel.locator("[name=pace]").press("Tab")
    until(lambda: journey(gm)["pace"] == 2, "the pace is saved")

    # A player has one tool: they draw, correct and propose.
    expect(player.locator("[data-hex-tools] button")).to_have_count(1)
    player.locator("[data-hex-tool=travel]").click()
    theirs = player.locator(".game-panel--hexes")
    expect(theirs.locator("[data-date]")).to_have_text("Day 1")
    expect(theirs.locator("details, [data-rest], [data-go]")).to_have_count(0)
    player.mouse.click(*screen(player, FIRST))
    until(lambda: figures(player) == ["2", "2", "1"], "the first leg")
    player.mouse.click(*screen(player, END))
    until(lambda: figures(player) == ["5", "5", "2.5"], "the second leg goes on from the first")
    player.keyboard.press("Backspace")
    until(lambda: figures(player) == ["2", "2", "1"], "a leg is taken back")
    player.mouse.click(*screen(player, END))
    shot("drawn")
    theirs.locator("[data-propose]").click()
    expect(theirs.locator("[data-cancel]")).to_be_visible()
    expect(gm.locator("[data-hex-tool=travel][data-waiting]")).to_be_visible()
    expect(panel.locator("[data-by]")).to_have_text("Player")
    print("Draw: a player proposes a route", flush=True)

    # What the ground costs: a terrain of the Map Builder and a region.
    terrain = panel.locator("[data-terrain] input")
    terrain.fill("2")
    terrain.press("Tab")
    until(lambda: figures(player) == ["5", "10", "5"], "the terrain costs double")
    run = "(data)=>window.gravewrightRealtime.mapCommand('hexes',{...data,mapId:gravewrightMaps.current.id})"
    region = gm.evaluate(run, {"op": "region-create", "name": "Marsh", "color": "#336699", "cells": [[LINE[1][1], LINE[1][0], LINE[1][0]]]})["region"]
    gm.evaluate(run, {"op": "region-update", "regionId": region["id"], "version": region["version"], "cost": 4})
    until(lambda: figures(player) == ["5", "12", "6"], "the marsh costs more")
    assert "Marsh" not in json.dumps(journey(player)), "a hidden name reached the player"
    shot("proposed")

    def hero(page):
        return page.evaluate("id=>{const t=gravewrightTokenState.tokens.find(t=>t.id===id);return [t.gridX,t.gridY]}", data["hero"])

    def stands(cell):
        x, y = center(*cell)
        return all(abs(a - b) < .01 for page in (gm, player) for a, b in zip(hero(page), (x - .5, y - .5), strict=True))

    panel.locator("[data-go=turn]").click()
    until(lambda: stands(LINE[1]), "one turn ends at the marsh")
    expect(panel.locator("[data-date]")).to_have_text("Day 3")
    until(lambda: figures(gm) == ["4", "8", "4"], "the rest of the route waits")
    panel.locator("[data-go=end]").click()
    until(lambda: stands(END), "the party arrives")
    expect(theirs.locator("[data-date]")).to_have_text("Day 7")
    expect(theirs.locator("[data-entry]")).to_have_count(2)
    expect(gm.locator("[data-hex-tool=travel][data-waiting]")).to_have_count(0)
    panel.locator("[data-rest=day]").click()
    expect(panel.locator("[data-date]")).to_have_text("Day 8")
    panel.locator("button[data-entry]").first.click()
    expect(gm.locator(".travel-past polyline")).to_have_count(2)
    shot("arrived")
    print("Walk: one turn, to the end, a day of rest and the log", flush=True)

    # The region tool offers the cost; the travel tool leaves with the option.
    gm.locator("[data-hex-tool=region]").click()
    panel.locator(f"[data-region='{region['id']}']").click()
    expect(panel.locator("[name=region-cost]")).to_have_value("4")
    panel.locator("[data-closed=region-cost]").click()
    until(lambda: any(row["cost"] == 0 for row in journey(gm)["costs"]), "the marsh is closed")
    shot("region")
    gm.locator("[data-hex-tool=travel]").click()
    panel.locator("[name=enabled]").uncheck()
    expect(player.locator("[data-hex-tools]")).to_be_hidden()
    expect(theirs).to_have_count(0)
    assert not errors, errors
    print("Off: the player's tool is gone", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
