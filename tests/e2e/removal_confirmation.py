"""Every removal at the table asks in the same window, and cancelling keeps what was there."""

import re

import merchants
from migration_closure import main
from playwright.sync_api import expect

SEED = merchants.SEED + """
from gravewright.actors.models import Actor, Folder as ActorFolder
from gravewright.items.models import Folder as ItemFolder
from gravewright.journals.models import Folder as JournalFolder
from gravewright.maps.models import Folder as SceneFolder, HexRegion, HexPlace
from gravewright.table.models import ProgressClock, ProgressClue, MindMap
from gravewright.tokens.models import Token
from gravewright.trade.models import Stock, StockEntry
aria=Actor.objects.create(campaign=c,name='Aria',type='hero',data={})
Token.objects.create(scene=s,actor=aria,linked=False,snapshot={'token':{'size':1,'name':'Aria','display':{'name':True}}},grid_x=8,grid_y=8)
Actor.objects.create(campaign=c,name='Bram',type='hero',data={})
ActorFolder.objects.create(campaign=c,name='Old heroes')
ItemFolder.objects.create(campaign=c,name='Old gear')
JournalFolder.objects.create(campaign=c,name='Old notes',creator=owner)
Scene.objects.create(campaign=c,name='Forgotten cave',width=512,height=512,max_lod=0,settings=s.settings)
kept=SceneFolder.objects.create(campaign=c,label='Kept scenes')
gone=SceneFolder.objects.create(campaign=c,label='Gone scenes')
Scene.objects.create(campaign=c,name='Kept shore',folder=kept,width=512,height=512,max_lod=0,settings=s.settings)
Scene.objects.create(campaign=c,name='Gone shore',folder=gone,width=512,height=512,max_lod=0,settings=s.settings)
ProgressClock.objects.create(campaign=c,name='Midnight');ProgressClue.objects.create(campaign=c,name='Muddy boots')
MindMap.objects.create(campaign=c,name='Conspiracy',document={'nodes':[],'edges':[]})
shop=Stock.objects.create(campaign=c,kind='merchant',name='Corner shop')
StockEntry.objects.create(stock=shop,name='Old lamp',type='gear',system_id=c.system,price=100,data={})
region=HexRegion.objects.create(scene=s,name='Northern woods',color='#6f9ad3',cells=[[12,12,14]],square=True)
result.update(region=str(region.pk))
"""


def check(gm, player, data, output):
    errors, done = [], []
    for page in (gm, player):
        page.set_default_timeout(6_000)
        page.on("pageerror", lambda error: errors.append(str(error)))
    modal = gm.locator(".removal-modal")

    def fresh():
        gm.reload()
        gm.wait_for_function("window.gravewrightMaps?.board?.viewport()?.scale > 0")
        gm.wait_for_timeout(500)

    def removes(title, button, ask, left, name=None, choose=None):
        """``ask`` opens the window; ``left`` counts what is still there."""
        before = left()
        assert before, title
        for close in ("cancel", "escape"):
            ask()
            expect(modal).to_have_count(1)
            expect(modal.locator("header strong")).to_have_text(title)
            if name:
                expect(modal.locator(".removal-modal__message strong")).to_have_text(name)
            cancel, submit = modal.locator("[data-cancel]"), modal.locator("[type=submit]")
            expect(cancel).to_be_focused()
            expect(submit).to_have_text(button)
            left_box, right_box = cancel.bounding_box(), submit.bounding_box()
            assert left_box["x"] + left_box["width"] <= right_box["x"], title
            red, green, blue = map(int, re.findall(r"\d+", submit.evaluate("e=>getComputedStyle(e).color"))[:3])
            assert red > green + 40 and red > blue + 40, (title, red, green, blue)
            if close == "cancel":
                gm.screenshot(path=str(output / f"removal-{len(done):02}.png"))
                cancel.click()
            else:
                gm.keyboard.press("Escape")
            expect(modal).to_have_count(0)
            gm.wait_for_timeout(150)
            assert left() == before, (title, close)
            done.append((title, close))
        ask()
        if choose:
            choose()
        modal.locator("[type=submit]").click()
        expect(modal).to_have_count(0)
        for _ in range(50):
            if left() < before:
                break
            gm.wait_for_timeout(100)
        assert left() < before, title
        print("Removed once confirmed:", title, flush=True)

    def panel(name):
        fresh()
        entry = gm.locator(f'[data-dock-entry="panel:{name}"]')
        if not entry.is_visible():
            gm.locator("[data-dock-menu-toggle]").click()
        entry.click()
        gm.wait_for_timeout(300)

    def menu(row, label):
        def ask():
            row.click(button="right")
            gm.locator(".gw-folder-menu, .directory-context-menu").last.get_by_role("menuitem", name=label).or_(
                gm.locator(".gw-folder-menu button, .directory-context-menu button").filter(has_text=re.compile(f"^{label}$"))).first.click()
        return ask

    def shown(text, scope="body"):
        return lambda: gm.locator(scope).get_by_text(text, exact=True).count()

    def rows(kind):
        return lambda: gm.evaluate("async([m,k])=>(await(await fetch(`/api/maps/${m}/state`)).json())[k].length", [data["map"], kind])

    def place(area, value):
        return gm.evaluate("p=>gravewrightRealtime.mapCommand('objects',p)", {"mapId": data["map"], "area": area, "action": "create", "data": value})

    panel("scenes")
    tree = "[data-map-tree]"
    removes("Remove scene", "Delete", menu(gm.locator(tree).get_by_text("Forgotten cave"), "Remove"), shown("Forgotten cave", tree), "Forgotten cave")
    removes("Delete folder", "Delete", menu(gm.locator(tree).get_by_text("Kept scenes"), "Delete folder"), shown("Kept scenes", tree), "Kept scenes")
    expect(gm.locator(tree).get_by_text("Kept shore", exact=True)).to_be_visible()
    if not shown("Gone shore", tree)():
        gm.locator(tree).get_by_text("Gone scenes", exact=True).click()
    removes("Delete folder", "Delete", menu(gm.locator(tree).get_by_text("Gone scenes"), "Delete folder"), shown("Gone scenes", tree), "Gone scenes",
            choose=lambda: modal.locator("select").select_option("all"))
    expect(gm.locator(tree).get_by_text("Gone shore", exact=True)).to_have_count(0)

    panel("actors")
    tree = "#actors-panel"
    removes("Delete folder", "Delete", menu(gm.locator(tree).get_by_text("Old heroes"), "Delete folder"), shown("Old heroes", tree), "Old heroes")
    removes("Remove character", "Delete", menu(gm.locator(tree).get_by_text("Bram"), "Remove"), shown("Bram", tree), "Bram")
    panel("items")
    tree = "#items-panel"
    removes("Delete folder", "Delete", menu(gm.locator(tree).get_by_text("Old gear"), "Delete folder"), shown("Old gear", tree), "Old gear")
    removes("Delete item", "Delete", menu(gm.locator(tree).get_by_text("Healing potion"), "Delete"), shown("Healing potion", tree), "Healing potion")
    panel("journals")
    tree = "#journals-panel"
    removes("Delete folder", "Delete", menu(gm.locator(tree).get_by_text("Old notes"), "Delete folder"), shown("Old notes", tree), "Old notes")
    removes("Delete journal", "Delete", menu(gm.locator(tree).get_by_text("Temporary handout"), "Delete journal"), shown("Temporary handout", tree), "Temporary handout")

    for opener, label, name in (("clues", "Delete clue", "Muddy boots"), ("clocks", "Delete clock", "Midnight"), ("mindmaps", "Delete mind map", "Conspiracy")):
        fresh()
        gm.locator("[data-dock-menu-toggle]").click()
        gm.locator(f"[data-{opener}-open]").click()
        gm.wait_for_timeout(400)
        window = gm.locator(f".{opener}:visible").last
        removes(label, label, lambda label=label, window=window: window.get_by_role("button", name=label).first.click(), shown(name, f".{opener}:visible"), name)

    fresh()
    gm.locator("[data-dock-menu-toggle]").click()
    gm.locator("[data-merchants-open]").click()
    gm.locator(".trade-merchant").click()
    entry = gm.locator(".trade-entry")
    removes("Remove entry", "Remove", lambda: entry.get_by_role("button", name="Remove", exact=True).click(), entry.count, "Old lamp")

    fresh()
    for x, y in ((460, 260), (560, 260)):
        place("lights", {"x": x, "y": y})
    for y in (400, 460):
        place("walls", {"x1": 420, "y1": y, "x2": 560, "y2": y})
    fresh()

    def layer(name):
        gm.keyboard.press("Escape")
        gm.get_by_role("group", name="Layers", exact=True).get_by_role("button", name=name, exact=True).click()
        gm.wait_for_timeout(300)

    def key(x, y):
        def ask():
            gm.mouse.click(x, y)
            gm.keyboard.press("Delete")
            gm.keyboard.press("Delete")
        return ask

    layer("Game")
    tokens = lambda: gm.evaluate("(window.gravewrightTokenState?.tokens||[]).length")  # noqa: E731
    size = gm.evaluate("gravewrightMaps.current.gridSize*gravewrightMaps.current.imageScale")
    removes("Remove tokens", "Remove", key(8.5 * size, 8.5 * size), tokens)
    layer("Walls")
    removes("Remove selection", "Remove", key(490, 400), rows("walls"))
    clear = lambda name: lambda: gm.locator(f'[data-dock-entry="tool:{name}"]').click()  # noqa: E731
    removes("Clear walls", "Clear", clear("walls:clear-walls"), rows("walls"))
    layer("Lighting")
    removes("Remove selection", "Remove", key(460, 260), rows("lights"))
    removes("Clear scene lights", "Clear", clear("lighting:clear-lights"), rows("lights"))

    fresh()
    if not gm.locator("#chat-form").is_visible():
        gm.get_by_role("button", name="Chat", exact=True).first.click()
    gm.locator("#chat-form textarea").fill("Forget this")
    gm.keyboard.press("Enter")
    log = gm.locator("#chat-log article")
    expect(log).to_have_count(1)
    removes("Delete message", "Delete message", lambda: gm.get_by_role("button", name="Delete message", exact=True).click(), log.count)

    assert not errors, errors
    print(f"{len(done) // 2} removals ask in the same window; Cancel and Escape keep everything", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
