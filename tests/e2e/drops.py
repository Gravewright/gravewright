"""Two creatures of one sheet die: each leaves its own chest, looted from the map; hidden drops wait for the GM."""

from migration_closure import main
from playwright.sync_api import expect
from trading import SEED as WARES

SEED = WARES + """
from gravewright.maps.models import SceneState
from gravewright.tokens.models import Token
SceneState.objects.update_or_create(scene=s,defaults={'lighting':{'mode':'manual','darkness':0,'lights_out':False}})
Token.objects.filter(scene=s).delete()
goblin=Actor.objects.create(campaign=c,name='Goblin sentry',type='hero',data={'token':{'size':1}})
result['goblin']=str(goblin.pk)
result['tokens']=[str(Token.objects.create(scene=s,actor=goblin,linked=False,snapshot={'token':{'size':1,'name':'Goblin sentry','display':{'name':True}}},grid_x=x,grid_y=y).pk) for x,y in ((3,9),(7,9))]
chest=Stock.objects.create(campaign=c,kind='chest',name='SECRET_LIST',money=3000,currency='gp')
for name,kind,quantity,hidden in (('Rusty dagger','weapon',1,False),('Bone ring','relic',1,True)):
    StockEntry.objects.create(stock=chest,name=name,type=kind,system_id=c.system,quantity=quantity,hidden=hidden,data={})
result['chest']=str(chest.pk)
"""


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
        page.wait_for_function("window.gravewrightMaps?.board?.viewport()?.scale > 0 && window.gravewrightStocks && window.gravewrightTokenState?.tokens.length === 2")
        page.keyboard.press("Escape")
    mark = lambda method, *ids: gm.evaluate("""async([method,ids])=>{const s=await import('/static/gravewright_modules/frontend-api.js');
        await s.gravewright.forTable(document.querySelector('#table-workspace').dataset.tableId).tokens.deathMarker[method](ids)}""", [method, list(ids)])
    editor, view = gm.locator(".trade-window"), player.locator(".trade-window")
    of = lambda page, index: page.locator(f"[data-loot-token='{data['tokens'][index]}']")

    gm.locator("[data-dock-menu-toggle]").click()
    gm.locator("[data-chests-open]").click()
    editor.locator(".trade-merchant").click()
    expect(editor.get_by_role("button", name="Place on map")).to_be_visible()
    drop = '''id=>{const t=new DataTransfer();t.setData('application/x-gravewright-actor',JSON.stringify({actorId:id}));const w=document.querySelector('.trade-window');
        for(const type of ['dragover','drop'])w.dispatchEvent(new DragEvent(type,{bubbles:true,cancelable:true,dataTransfer:t}))}'''
    gm.evaluate(drop, data["goblin"])
    expect(editor.get_by_label("Sheet").locator("option:checked")).to_have_text("Goblin sentry")
    editor.get_by_label("Sheet").select_option(label="No sheet")
    expect(editor.get_by_role("button", name="Place on map")).to_be_visible()
    expect(editor.get_by_label("Open to players")).not_to_be_checked()
    editor.get_by_label("Sheet").select_option(label="Goblin sentry")
    expect(editor.get_by_role("button", name="Place on map")).to_have_count(0)
    expect(editor.get_by_label("Open to players")).to_be_checked()
    gm.screenshot(path=str(output / "drops-editor.png"))
    editor.get_by_role("button", name="Treasure").first.click()
    expect(editor.locator(".trade-merchant small")).to_have_text("Goblin sentry")
    gm.keyboard.press("Escape")
    player.wait_for_timeout(400)
    expect(player.locator(".loot-marker")).to_have_count(0)
    text = "".join(heard)
    for secret in ("SECRET_LIST", "Rusty dagger", "Bone ring", data["chest"]):
        assert secret not in text, secret
    print("GM: the chest became the drops of a sheet; the player knows nothing", flush=True)

    mark("set", *data["tokens"])
    for page in (gm, player):
        expect(page.locator(".loot-marker")).to_have_count(2)
    player.wait_for_timeout(500)
    player.screenshot(path=str(output / "drops-map.png"))
    of(player, 0).click()
    expect(view.get_by_role("heading", name="Goblin sentry")).to_be_visible()
    view.locator(".trade-entry", has_text="Rusty dagger").get_by_role("button", name="Take").click()
    expect(view.locator(".trade-note")).to_have_text("Took 1 × Rusty dagger.")
    view.locator(".trade-coins").get_by_role("button", name="Take").click()
    expect(of(player, 0)).to_have_class("stock-pin loot-marker is-empty")
    expect(of(player, 1)).to_have_class("stock-pin loot-marker")
    expect(of(gm, 0)).to_have_class("stock-pin loot-marker")
    assert "Bone ring" not in "".join(heard) and "SECRET_LIST" not in "".join(heard)
    print("Player: looted one creature; the other keeps its own; the hidden drop stayed secret", flush=True)

    of(gm, 0).click()
    ring = editor.locator(".trade-entry", has_text="Bone ring")
    ring.get_by_role("button", name="Show to players").click()
    expect(view.locator(".trade-entry", has_text="Bone ring")).to_be_visible()
    expect(of(player, 0)).to_have_class("stock-pin loot-marker")
    player.screenshot(path=str(output / "drops-player.png"))
    gm.screenshot(path=str(output / "drops-gm.png"))
    # The chest follows the creature while the map moves.
    before = of(player, 1).bounding_box()
    player.mouse.move(1150, 750)
    player.mouse.wheel(0, -400)
    player.wait_for_timeout(500)
    assert of(player, 1).bounding_box() != before
    mark("clear", data["tokens"][0])
    expect(of(player, 0)).to_have_count(0)
    expect(view.get_by_role("heading", name="Goblin sentry")).to_be_visible()  # The other one, now the only chest in reach.
    mark("clear", data["tokens"][1])
    expect(view).to_have_count(0)
    mark("set", data["tokens"][0])
    of(player, 0).click()
    expect(view.locator(".trade-entry")).to_have_count(1)
    assert not errors, errors
    print("GM: shows the hidden drop; without the marker the loot goes away and returns as it was", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
