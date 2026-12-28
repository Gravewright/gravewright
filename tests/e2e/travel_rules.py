"""A system package adds its rules to travel in two real browsers: costs by terrain, controls in
the window and notes in the log. The package, the campaign and every image are synthetic."""

import json

import travel
from migration_closure import main
from playwright.sync_api import expect

MAIN = """export default {
  start() {}, stop() {},
  register({register}) {
    register('scene.travel', {mode: 'augment', async mount({root, context, api, signal}) {
      if (!Object.isFrozen(context)) throw Error('Mutable context');
      window.travelMounts = [...(window.travelMounts || []), {...context, aborted: () => signal.aborted}];
      const box = document.createElement('div'), count = document.createElement('span'), rest = document.createElement('button');
      box.className = 'fixture-rations'; count.dataset.rations = ''; rest.type = 'button'; rest.textContent = 'Forage';
      let rations = 20;
      box.append(count, ...(context.canManage ? [rest] : [])); root.append(box);
      const show = () => { count.textContent = 'Rations: ' + rations; };
      rest.addEventListener('click', () => api.maps.updateTravel({op: 'rest', until: 'day'}), {signal});
      const read = async () => {
        const state = await api.maps.travel();
        if (signal.aborted || !state.enabled) return;
        for (const entry of state.log) {
          if (!context.canManage || entry.notes.some(note => note.key === 'fixture.wilds:rations')) continue;
          const spent = Math.ceil(entry.days) * (entry.terrains.woods ? 2 : 1);
          try { await api.maps.updateTravel({op: 'note', entryId: entry.id, key: 'fixture.wilds:rations', text: 'Rations: -' + spent, shown: true});
            await api.maps.updateTravel({op: 'note', entryId: entry.id, key: 'fixture.wilds:lost', text: ['Secret', 'drift', 'north'].join(' '), shown: false});
            rations -= spent; }
          catch (error) { if (error.code !== 'conflict') throw error; }
        }
        show();
      };
      api.events.on('maps.layersChanged', value => { if (value.travel?.enabled) read().catch(error => { if (!signal.aborted) throw error; }); });
      show(); await read();
    }});
  }
};"""
MANIFEST = {"id": "fixture.wilds", "version": "1.0.0", "name": "Fixture wilds", "description": "Disposable system", "author": "Gravewright tests",
            "license": "MIT", "entry": "main.js", "sdk": {"requires": ">=1.0.0 <2.0.0", "tested": "1.4.0"},
            "system": {"actorTypes": [{"id": "hero", "label": "Hero"}],
                       "travel": {"pace": 6, "turns": 2, "costs": {"woods": 3, "water": 0}}}}
SEED = f"""
from io import BytesIO as Buffer
from zipfile import ZipFile
from gravewright.modules.models import ModuleSet
from gravewright.modules.packages import host
from gravewright.maps import terrain
archive=Buffer()
with ZipFile(archive,'w') as files:
    files.writestr('manifest.json',{json.dumps(MANIFEST)!r});files.writestr('main.js',{MAIN!r})
host().install_local(archive.getvalue(),expected_type='system')
c.system='fixture.wilds';c.save()
ModuleSet.objects.update_or_create(campaign=c,defaults={{'modules':{{'fixture.wilds':'1.0.0'}}}})
""" + travel.SEED.replace("#3f7a45", "#3f6b3a") + "\nterrain.refresh(s)\n"


def check(gm, player, data, output):
    errors, heard = [], []
    for page in (gm, player):
        page.set_default_timeout(6_000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    player.on("websocket", lambda socket: socket.on("framereceived", lambda frame: heard.append(str(frame))))

    def relay(route):
        reply = route.fetch()
        heard.append(reply.body().decode(errors="replace"))
        route.fulfill(response=reply)

    player.route("**/api/**", relay)
    player.reload()
    for page in (gm, player):
        page.wait_for_function("window.gravewrightMaps?.board?.viewport()?.scale > 0 && window.gravewrightTokenState?.tokens.length === 2")

    def screen(cell):
        x, y = travel.center(*cell)
        view, box = gm.evaluate("gravewrightMaps.board.viewport()"), gm.locator(".game-board canvas").first.bounding_box()
        return (box["x"] + view["x"] + (travel.LEFT + x * travel.CELL) * view["scale"], box["y"] + view["y"] + (travel.TOP + y * travel.CELL) * view["scale"])

    gm.locator("[data-hex-tool=travel]").click()
    panel = gm.locator(".game-panel--hexes")
    panel.locator("[name=enabled]").check()
    expect(panel.locator("[data-rations]")).to_have_text("Rations: 20")
    panel.locator("summary").first.click()
    # The system's pace, turns and cost of woods; the GM sees them as the usual ones.
    expect(panel.locator("[name=pace]")).to_have_value("6")
    expect(panel.locator("[name=turns]")).to_have_value("2")
    cost = panel.locator("[data-terrain] input").first
    expect(cost).to_have_value("")
    expect(cost).to_have_attribute("placeholder", "3")
    expect(panel.locator("[data-terrain] select").first).to_have_value("woods")
    player.locator("[data-hex-tool=travel]").click()
    theirs = player.locator(".game-panel--hexes")
    expect(theirs.locator("[data-rations]")).to_have_text("Rations: 20")
    expect(theirs.locator(".fixture-rations button")).to_have_count(0)
    context = gm.evaluate("({...travelMounts.at(-1),aborted:undefined})")
    assert context["systemId"] == "fixture.wilds" and context["sceneId"] == data["map"] and context["canManage"] is True, context
    print("Rules: costs, pace and controls of the system", flush=True)

    gm.mouse.click(*screen(travel.END))
    expect(panel.locator(".travel-figures dd").nth(1)).to_have_text("15")
    panel.locator("[data-go=end]").click()
    expect(panel.locator(".travel-note")).to_have_text(["Rations: -4", "Secret drift north"])
    expect(theirs.locator(".travel-note")).to_have_text(["Rations: -4"])
    expect(panel.locator("[data-rations]")).to_have_text("Rations: 16")
    # What the package mounted stays while the window is drawn again, and so does its focus.
    assert gm.evaluate("travelMounts.length") == 1, "the package was mounted again"
    panel.locator(".fixture-rations button").focus()
    panel.locator(".fixture-rations button").press("Enter")
    expect(panel.locator(".travel-note").first).to_have_text("Rations: -1")
    assert gm.evaluate("document.activeElement?.textContent") == "Forage", "the focus was lost"
    for role, page in (("gm", gm), ("player", player)):
        page.screenshot(path=str(output / f"travel-rules-{role}.png"))
    print("Notes: written once, only the shown ones reach the player", flush=True)

    # The GM's own cost wins; without it the system's returns.
    cost.fill("1")
    cost.press("Tab")
    gm.wait_for_function("async id=>(await(await fetch(`/api/maps/${id}/travel`)).json()).terrains[0].cost===1", arg=data["map"])
    cost.fill("")
    cost.press("Tab")
    gm.wait_for_function("async id=>(await(await fetch(`/api/maps/${id}/travel`)).json()).terrains[0].cost===null", arg=data["map"])
    panel.locator("[data-frame-action=close]").click()
    expect(panel).to_have_count(0)
    gm.wait_for_function("travelMounts.at(-1).aborted()")
    seen = "".join(heard) + player.content()
    assert "Rations: -4" in seen and "Secret drift" not in seen, "a hidden note reached the player"
    assert not errors, errors
    print("Close: the package leaves with the window", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
