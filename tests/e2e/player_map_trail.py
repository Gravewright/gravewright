"""A player moves between the maps that the GM opened to players, in two real browsers."""

import json

from migration_closure import main
from playwright.sync_api import expect

SEED = """
from gravewright.maps import services as scene_services
s.name='World';s.settings={**s.settings,'gridType':'square','playerNavigation':True}
s.save()
land=Scene.objects.create(campaign=c,name='Secret land',parent=s,width=700,height=700,settings={**scene_services.DEFAULTS})
forest=Scene.objects.create(campaign=c,name='Forest',parent=land,width=700,height=700,settings={**scene_services.DEFAULTS})
result.update(land=str(land.pk),forest=str(forest.pk))
"""


def check(gm, player, data, output):
    for page in (gm, player):
        page.set_default_timeout(6_000)
    frames = []
    player.on("websocket", lambda socket: socket.on("framereceived", lambda frame: frames.append(str(frame))))
    player.reload()
    ready = "id=>window.gravewrightMaps?.current?.id===id&&gravewrightMaps.board?.viewport()?.scale>0&&!document.querySelector('.map-still')"
    for page in (gm, player):
        page.wait_for_function(ready, arg=data["map"])
    trail = player.locator("[data-map-trail]")
    expect(trail).to_be_hidden()

    gm.evaluate("gravewrightMaps.toggle()")
    toggle = gm.locator(f"[data-map-layers='{data['map']}']")
    if toggle.get_attribute("aria-expanded") == "false":
        toggle.click()
    inner = gm.locator(f"[data-map-layers='{data['land']}']")
    if inner.get_attribute("aria-expanded") == "false":
        inner.click()

    def option(value, name=None):
        gm.locator(f"#maps-panel [data-scene-id='{data['forest']}']").click(button="right")
        gm.get_by_role("menuitem", name="Edit", exact=True).click()
        form = gm.locator(".game-scene-settings")
        box = form.locator("[name=playerNavigation]")
        expect(form.locator("[type=submit]")).to_be_enabled()
        expect(box).to_be_checked(checked=not value)
        form.locator("[name=visibility]").select_option("gm")
        expect(box).to_be_disabled()
        form.locator("[name=visibility]").select_option("players")
        box.set_checked(value)
        if name:
            gm.screenshot(path=str(output / f"player-trail-{name}.png"))
        form.locator("[type=submit]").click()
        expect(form).to_have_count(0)

    option(True, "settings")
    crumbs = trail.locator("[data-trail-map]")
    expect(crumbs).to_have_text(["World"])
    trail.locator("[data-trail-layers]").click()
    player.screenshot(path=str(output / "player-trail-menu.png"))
    player.locator(".directory-context-menu button", has_text="Forest").click()
    player.wait_for_function(ready, arg=data["forest"])
    expect(crumbs).to_have_text(["World", "Forest"])
    expect(trail.locator("[aria-current=page]")).to_have_text("Forest")
    player.screenshot(path=str(output / "player-trail-forest.png"))
    # The GM stays where they were and sees where the player went.
    assert gm.evaluate("gravewrightMaps.current.id") == data["map"]
    expect(gm.locator(f"#maps-panel [data-scene-id='{data['forest']}'] .game-scene-player-dot")).to_have_count(1)
    crumbs.first.click()
    player.wait_for_function(ready, arg=data["map"])
    expect(crumbs).to_have_text(["World", "Forest"])
    crumbs.last.click()
    player.wait_for_function(ready, arg=data["forest"])
    player.reload()
    player.wait_for_function(ready, arg=data["forest"])
    print("Player: goes down and up, and stays there after a reload", flush=True)

    status = player.evaluate("async ids=>Promise.all(ids.map(async id=>(await fetch(`/api/maps/${id}/manifest`)).status))", [data["map"], data["land"]])
    assert status == [404, 404], status
    refused = player.evaluate("id=>gravewrightRealtime.mapCommand('navigate',{mapId:id}).then(()=>'moved',e=>e.message)", data["land"])
    assert refused == "Scene not found or access denied.", refused
    option(False)
    player.wait_for_function(ready, arg=data["map"])
    expect(trail).to_be_hidden()
    received = "\n".join(frames)
    assert "maps.state" in received
    for secret in ("Secret land", data["land"], "playerNavigation"):
        assert secret not in received, secret
    assert "Secret land" not in player.content()
    print("GM: closing the map brings the player back", flush=True)

    gm.locator("#maps-panel [data-map-panel=create]").click()
    for kind in ("empty", "upload"):
        gm.locator(f'[data-map-create="{kind}"]').click()
        form = gm.locator("form:has([name=playerNavigation]):visible").last
        expect(form.locator("[name=playerNavigation]")).not_to_be_checked()
        if kind == "upload":
            break
        form.locator("[name=playerNavigation]").check()
        form.locator("[name=name]").fill("Harbor")
        gm.screenshot(path=str(output / "player-trail-create.png"))
        form.locator("[type=submit]").click()
        gm.wait_for_function("gravewrightMaps.scenes.find(m=>m.name==='Harbor')?.playerNavigation===true")
        gm.locator("#maps-panel [data-map-panel=create]").click()
    print("Creation: the option is offered and saved", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
