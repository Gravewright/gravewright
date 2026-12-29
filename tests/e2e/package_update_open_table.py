"""A package updated while its table is open: nothing of the previous release stays on screen."""

import base64
import json
from io import BytesIO
from zipfile import ZipFile

from migration_closure import main
from playwright.sync_api import expect

MAIN = """export default {setup(api){api.styles.load('look.css').applyTo(api.map.root);window.packageRuns=(window.packageRuns||[]).concat('%s');
api.map.root.dataset.release='%s';api.map.root.textContent='Release %s';}};"""


def package(version, entries, identifier="fixture.atlas", name="Fixture atlas"):
    manifest = {"id": identifier, "version": version, "name": name, "description": "Disposable package", "author": "Gravewright tests",
                "license": "MIT", "entry": "main.js", "sdk": {"requires": ">=1.0.0 <2.0.0", "tested": "1.4.0"},
                "content": {"compendiums": ["lore.json"]}}
    lore = {"name": "Atlas", "packs": [{"id": "places", "label": f"Places {version}", "type": "journal_pack",
            "entries": [{"id": entry.lower().replace(" ", "-"), "name": entry, "content": entry} for entry in entries]}]}
    output = BytesIO()
    with ZipFile(output, "w") as files:
        files.writestr("manifest.json", json.dumps(manifest))
        files.writestr("main.js", MAIN % (version, version, version))
        files.writestr("look.css", f":scope{{--release:release-{version}}}")
        files.writestr("lore.json", json.dumps(lore))
    return output.getvalue()


# Hosts before 0.3.9 kept releases side by side: 1.0.0 is left over from one of them.
SEED = f"""
import base64
from gravewright.modules.models import ModuleSet
from gravewright.modules.packages import host
for raw in ({base64.b64encode(package("1.0.0", ["Oldest town"]))!r},{base64.b64encode(package("1.1.0", ["Old harbor", "Capital"]))!r}):
    host().install_local(base64.b64decode(raw),expected_type='module')
ModuleSet.objects.update_or_create(campaign=c,defaults={{'modules':{{'fixture.atlas':'1.1.0'}}}})
import uuid
from gravewright.compendiums.models import ContentAccess
ContentAccess.objects.create(campaign=c,collection='module:'+str(uuid.uuid5(uuid.NAMESPACE_URL,'fixture.atlas/lore.json')),pack='places',role='player',level='read')
"""
INSTALL = """async raw=>{const csrf=await (await fetch('/__gravewright/csrf')).json(),form=new FormData();form.append('kind','module');
    form.append('file',new File([Uint8Array.from(atob(raw),c=>c.charCodeAt(0))],'package.zip'));
    const reply=await fetch('/api/module-packages/install-local',{method:'POST',body:form,headers:{[csrf.header]:csrf.token}});return [reply.status,await reply.json()]}"""
SEEN = """()=>({packs:(window.compendiumState?.packs||[]).map(pack=>pack.name.split(' / ').at(-1)),styles:[...document.querySelectorAll('style[data-gw-rules]')].map(style=>style.textContent.match(/release-([0-9.]+)/)[1]),
    mounts:[...document.querySelectorAll('[data-release]')].map(root=>root.dataset.release)})"""
WATCH = "window.addEventListener('gravewright:resources',({detail})=>{if(detail.module==='compendiums')window.compendiumState=detail.state})"


def check(gm, player, data, output):
    errors = []
    for page in (gm, player):
        page.set_default_timeout(8_000)
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
        page.add_init_script(WATCH)
        page.reload()
        page.wait_for_function("window.compendiumState?.packs?.length&&document.querySelector('[data-release]')&&document.querySelector('style[data-gw-rules]')")
        assert page.evaluate(SEEN) == {"packs": ["Places 1.1.0"], "styles": ["1.1.0"], "mounts": ["1.1.0"]}, page.evaluate(SEEN)
    gm.locator(".game-menubar__logo").click()
    gm.locator("[data-house-section=extensions]").click()
    rows = gm.locator("[data-table-modules] [data-package-id]")
    expect(rows).to_have_count(1)
    expect(rows).to_have_attribute("data-package-version", "1.1.0")
    gm.screenshot(path=str(output / "package-before.png"))
    status, reply = gm.evaluate(INSTALL, base64.b64encode(package("1.2.0", ["New harbor", "Capital"])).decode())
    assert (status, sorted(reply["replaced"])) == (200, ["1.0.0", "1.1.0"]), (status, reply)
    for page in (gm, player):
        page.wait_for_function("document.querySelector('[data-release]')?.dataset.release==='1.2.0'&&window.compendiumState.packs[0]?.name.endsWith('Places 1.2.0')&&document.querySelector('style[data-gw-rules]')")
        assert page.evaluate(SEEN) == {"packs": ["Places 1.2.0"], "styles": ["1.2.0"], "mounts": ["1.2.0"]}, page.evaluate(SEEN)
        assert page.evaluate("window.packageRuns") == ["1.1.0", "1.2.0"]
    expect(rows).to_have_count(1)
    expect(rows).to_have_attribute("data-package-version", "1.2.0")
    expect(rows.get_by_role("button", name="Deactivate")).to_be_visible()
    gm.screenshot(path=str(output / "package-after.png"))
    # Turning it off takes its compendiums away from open pages too.
    rows.get_by_role("button", name="Deactivate").click()
    for page in (gm, player):
        page.wait_for_function("!window.compendiumState.packs.length&&!document.querySelector('[data-release],link[href*=\"look.css\"]')")
    assert not errors, errors
    print("Open pages show only the new release", flush=True)


if __name__ == "__main__":
    main(check, seed_extra=SEED)
