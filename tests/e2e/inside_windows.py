"""The home page's windows: one design, Close as the only control and 4px corners."""
from __future__ import annotations

from playwright.sync_api import expect

from migration_closure import main

SEED = """
from datetime import date
from django.utils import timezone
from gravewright.campaigns.models import SessionPlan
c.description='A road that ends at the sea.';c.save()
SessionPlan.objects.create(campaign=c,title='The sunken gate',status='completed',summary='The party opened the gate.\\nThe tide came in.',scheduled_for=date(2026,5,2),completed_at=timezone.now())
SessionPlan.objects.create(campaign=c,title='The far shore',scheduled_for=date(2026,6,1))
"""

CORNERS = """root => [root, ...root.querySelectorAll('*')].filter(node => node.getClientRects().length).flatMap(node => {
    const style = getComputedStyle(node);
    return ['borderTopLeftRadius','borderTopRightRadius','borderBottomLeftRadius','borderBottomRightRadius']
        .filter(name => !['0px','4px','50%'].includes(style[name])).map(name => `${node.className} ${style[name]}`);
})"""


def check(gm, player, data, output):
    base = gm.url.split("/game/")[0]
    shape = {}

    def window(page, name, title):
        dialog = page.locator("#campaign-dialog [role=dialog]")
        expect(dialog.locator("header h2")).to_have_text(title)
        controls = dialog.locator("header button")
        expect(controls).to_have_count(1)
        assert controls.get_attribute("data-frame-action") == "close"
        page.wait_for_timeout(350)
        assert page.evaluate(CORNERS, dialog.element_handle()) == [], name
        box, bar = dialog.bounding_box(), dialog.locator("header").bounding_box()
        shape[name] = (round(box["width"]), round(bar["height"]), dialog.evaluate(
            "node => { const s = getComputedStyle(node); return [s.backgroundColor, s.borderColor, s.boxShadow] }"))
        assert box["y"] >= 0 and box["y"] + box["height"] <= page.viewport_size["height"], (name, box)
        page.screenshot(path=str(output / f"inside-{name}.png"))
        return dialog

    gm.goto(f"{base}/inside")
    card = gm.locator(".gw-campaign").first
    expect(card.get_by_text("Manage campaign")).to_have_count(0)
    gm.screenshot(path=str(output / "inside-library.png"))
    card.get_by_role("button", name="Open", exact=True).click()
    preview = window(gm, "preview", "Table")
    recap = preview.locator(".gw-table-modal__recap")
    for text in ("The sunken gate", "The tide came in.", "The far shore"):
        expect(recap).to_contain_text(text)
    expect(recap.locator("time").first).to_have_text(gm.evaluate(
        "() => new Date('2026-05-02T00:00').toLocaleDateString(document.documentElement.lang)"))
    # The window keeps its design when its content is replaced.
    preview.get_by_role("button", name="Invite", exact=True).click()
    invite = window(gm, "invite", "Invite participants")
    invite.get_by_role("button", name="Generate new code", exact=True).click()
    code = invite.locator(".campaign-dialog__code strong")
    expect(code).to_be_visible()
    window(gm, "invite-code", "Invite participants")
    invitation = code.inner_text()
    gm.keyboard.press("Escape")
    expect(gm.locator("#campaign-dialog")).to_have_count(0)
    for key, label, title in (("remove", "Remove", "Remove table"), ("edit", "Edit", "Edit table")):
        card.get_by_role("button", name="Table options").click()
        card.get_by_role("button", name=label, exact=True).click()
        window(gm, key, title).locator("header button").click()
        expect(gm.locator("#campaign-dialog")).to_have_count(0)

    player.goto(f"{base}/inside")
    player.locator(".gw-campaign").first.get_by_role("button", name="Open", exact=True).click()
    seen = window(player, "player-preview", "Table")
    expect(seen.locator(".gw-table-modal__recap")).to_have_count(0)
    assert "sunken gate" not in player.content()
    seen.locator("header button").click()
    player.get_by_role("button", name="Join campaign", exact=True).click()
    join = window(player, "join", "Join a table")
    join.get_by_placeholder("XXXX-XXXX").fill("aaaabbbb")
    join.get_by_role("button", name="Join a table", exact=True).click()
    expect(join.get_by_role("alert").first).to_be_visible()
    window(player, "join-error", "Join a table")
    same = {str(shape[name]) for name in ("preview", "invite", "invite-code", "remove", "join", "join-error")}
    assert len(same) == 1, shape

    # A GM shares the finished session's summary; players get it, never the plan ahead.
    gm.goto(f"{base}/campaigns/{data['campaign']}/manage")
    expect(gm.locator('[data-manager-ready="true"]')).to_be_attached(timeout=30_000)
    gm.locator('[data-manager-section="sessions"]').click()
    gm.locator('[data-manager-view="sessions"]').get_by_text("The sunken gate").first.click()
    editor = gm.locator("[data-session-editor]")
    share = editor.get_by_role("checkbox", name="Show to players")
    expect(share).not_to_be_checked()
    share.check()
    share.scroll_into_view_if_needed()
    gm.screenshot(path=str(output / "inside-share.png"))
    editor.get_by_role("button", name="Save changes").click()
    expect(editor.get_by_role("button", name="Saved")).to_be_visible()
    expect(share).to_be_checked()
    gm.goto(f"{base}/inside")
    player.goto(f"{base}/inside")
    player.locator(".gw-campaign").first.get_by_role("button", name="Open", exact=True).click()
    recap = window(player, "player-recap", "Table").locator(".gw-table-modal__recap")
    expect(recap).to_contain_text("The tide came in.")
    expect(recap.locator("section")).to_have_count(1)
    assert "far shore" not in player.content()

    # Someone who just signed up starts without a table and joins with the code.
    context = gm.context.browser.new_context(viewport={"width": 1440, "height": 900})
    guest = context.new_page()
    guest.goto(f"{base}/register")
    guest.locator("#owner-name").fill("New guest")
    guest.locator("#owner-email").fill("guest@example.test")
    guest.locator("#owner-password").fill("synthetic-guest-pass")
    guest.get_by_role("button", name="Create my account", exact=True).click()
    expect(guest.get_by_role("heading", name="Your next journey has not arrived yet.")).to_be_visible()
    guest.screenshot(path=str(output / "inside-guest.png"))
    guest.get_by_role("button", name="Join campaign", exact=True).click()
    join = window(guest, "guest-join", "Join a table")
    join.get_by_placeholder("XXXX-XXXX").fill(invitation.lower())
    join.get_by_role("button", name="Join a table", exact=True).click()
    expect(guest.locator("#campaign-dialog")).to_have_count(0)
    expect(guest.locator(".gw-campaign")).to_have_count(1)
    context.close()

    # The page's other windows follow the same rule, and so does a phone.
    gm.set_viewport_size({"width": 390, "height": 780})
    card.get_by_role("button", name="Open", exact=True).click()
    window(gm, "phone", "Table").locator("header button").click()
    gm.set_viewport_size({"width": 1440, "height": 900})
    card.get_by_role("button", name="Table options").click()
    card.get_by_role("button", name="Backup", exact=True).click()
    expect(gm.locator(".campaign-backups [data-frame-action]")).to_have_count(1)
    gm.screenshot(path=str(output / "inside-backup.png"))
    gm.locator(".campaign-backups [data-frame-action]").click()
    for section in ("campaigns", "theme", "profile", "settings", "privacy", "administration"):
        gm.goto(f"{base}/inside?section={section}")
        gm.wait_for_timeout(400)
        assert gm.evaluate(CORNERS, gm.locator("body").element_handle()) == [], section
        gm.screenshot(path=str(output / f"inside-page-{section}.png"))
    for section, opener in (("systems", "Install system"), ("addons", "Install module")):
        gm.goto(f"{base}/inside?section={section}")
        gm.wait_for_timeout(500)
        button = gm.get_by_role("button", name=opener)
        if button.count():
            button.first.click()
            panel = gm.locator(".module-catalog__browser-panel")
            expect(panel.locator("[data-frame-action]")).to_have_count(1)
            gm.wait_for_timeout(500)
            gm.screenshot(path=str(output / f"inside-{section}.png"))
        else:
            print("no opener", section, gm.locator("button").all_inner_texts()[:40])


if __name__ == "__main__":
    main(check, seed_extra=SEED)
