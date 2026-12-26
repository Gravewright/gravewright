"""Update analysis in Administration, its confirmation and the list shown after.

Run with the project Python environment. Database, packages and storage are
temporary; the check result is stored directly, so nothing leaves the machine.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
UPDATES = "/inside?section=administration&tab=updates"
MARKUP = "<img src=x onerror=\"window.injected=1\">"

SEED = r"""
import json, os, sys, time
from pathlib import Path
from django.conf import settings
from gravewright.accounts.models import User
from gravewright.campaigns.models import Campaign
from gravewright.modules.models import ModuleSet, Package
from gravewright.version import release_version
owner, _ = User.objects.get_or_create(email='owner@example.test', defaults={'name': 'Owner', 'role': 'owner'})
owner.set_password('update-impact-password'); owner.save()
if not Package.objects.exists():
    rows = [('publisher.dice', '3D Dice', '0.1.3', '>=1.0.0 <2.0.0', ''),
            ('publisher.wound', 'Wound Marker', '1.0.0', '>=1.0.0 <2.0.0', ''),
            ('publisher.notes', 'Token Notes', '2.1.0', '>=1.0.0', 'api.i18n.register({})'),
            ('publisher.old', 'Old Clock', '0.9.0', '<1.0.0', '')]
    tables = [Campaign.objects.create(owner=owner, name=name) for name in ('Autumn Court', 'The Frontier')]
    for module, name, version, sdk, code in rows:
        digest = 'a' * 64
        folder = Path(settings.GRAVEWRIGHT_MODULES_ROOT) / 'packages' / module / version / digest
        folder.mkdir(parents=True); (folder / 'main.js').write_text(code)
        Package.objects.create(module_id=module, version=version, digest=digest, record={},
            manifest={'id': module, 'name': name, 'version': version, 'sdk': {'requires': sdk, 'tested': '1.0.0'}})
    ModuleSet.objects.create(campaign=tables[0], modules={'publisher.dice': '0.1.3'})
    ModuleSet.objects.create(campaign=tables[1], modules={'publisher.dice': '0.1.3', 'publisher.notes': '2.1.0', 'publisher.old': '0.9.0'})
"""


def text(en, pt, es):
    return {"en": en, "pt-BR": pt, "es": es}


PENDING = {
    "sdk": "2.0.0", "removed": {"i18n.register": "9.9.0"}, "changed": {}, "texts": [], "missing": [],
    "changes": [
        {"id": "a", "area": "game", "severity": "changes", "text": text(
            "A hidden combatant no longer takes a visible turn.", "Um combatente oculto não ocupa mais um turno visível.",
            "Un combatiente oculto ya no ocupa un turno visible.")},
        {"id": "b", "area": "settings", "severity": "changes", "text": {"en": MARKUP}},
    ],
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser-executable")
    parser.add_argument("--output", type=Path, default=ROOT / "test-results/update-impact")
    parser.add_argument("--translator", type=Path, help="Translator ZIP; adds pt-BR and es captures")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gravewright-update-impact-") as temporary:
        work = Path(temporary)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = {key: value for key, value in os.environ.items() if not key.startswith(("GRAVEWRIGHT_", "DJANGO_"))}
        for name in ("media", "content", "modules", "api", "django", "runtime"):
            (work / name).mkdir()
        env.update({
            "PYTHON_DOTENV_DISABLED": "1", "PYTHONUTF8": "1", "DJANGO_SETTINGS_MODULE": "config.settings",
            "DJANGO_DEBUG": "true", "GRAVEWRIGHT_PORT": str(port),
            "GRAVEWRIGHT_DATABASE": str(work / "browser.sqlite3"), "GRAVEWRIGHT_MEDIA_ROOT": str(work / "media"),
            "GRAVEWRIGHT_CONTENT_ROOT": str(work / "content"), "GRAVEWRIGHT_MODULES_ROOT": str(work / "modules"),
            "GRAVEWRIGHT_API_MODULES_ROOT": str(work / "api"), "GRAVEWRIGHT_DJANGO_MODULES_ROOT": str(work / "django"),
            "GRAVEWRIGHT_MANAGED_STATE": str(work / "runtime"), "GRAVEWRIGHT_MARKETPLACE_URL": "",
            "GRAVEWRIGHT_RELEASES_REPOSITORY": "example/gravewright",
        })

        def manage(*command, **options):
            return subprocess.run([sys.executable, "manage.py", *command], cwd=ROOT, env=env, check=True,
                                  text=True, stdout=subprocess.PIPE, **options).stdout

        manage("migrate", "--noinput")
        manage("shell", "-v", "0", "-c", SEED)
        with (output / "server.log").open("w", encoding="utf-8") as log:
            server = subprocess.Popen([sys.executable, "manage.py", "runserver", f"127.0.0.1:{port}", "--noreload"],
                                      cwd=ROOT, env=env, stdout=log, stderr=log)
            try:
                base = f"http://127.0.0.1:{port}"
                for _ in range(150):
                    try:
                        urlopen(base, timeout=1).close()
                        break
                    except OSError:
                        if server.poll() is not None:
                            raise RuntimeError("Django exited; inspect server.log")
                        time.sleep(.1)
                report = scenarios(base, output, args, manage)
            finally:
                server.terminate()
                server.wait(timeout=10)
    print(json.dumps({"cases": report}))


def analysis(manage, pending):
    """Run the real analysis on the seeded packages with a synthetic release."""
    code = ("import json\nfrom gravewright.administration import update_impact\n"
            f"print(json.dumps(update_impact.analyse(json.loads({json.dumps(pending)!r}), [])))")
    return json.loads(manage("shell", "-v", "0", "-c", code))


def scenarios(base, output, args, manage):
    report = []
    current = json.loads(manage("shell", "-v", "0", "-c",
                                "import json\nfrom gravewright.version import release_version\nprint(json.dumps(release_version()))"))
    broken = {"currentVersion": current, "availableVersion": "9.9.0", **analysis(manage, PENDING)}
    quiet = {"currentVersion": current, "availableVersion": "9.9.0", "stops": [], "may": [], "changes": [], "missing": []}
    state = {"impact": broken, "format": "source"}
    applied = []

    def updates():
        return {"status": "available", "available": True, "currentVersion": current, "currentVersionLabel": current,
                "availableVersion": "9.9.0", "availableVersionLabel": "9.9.0", "releaseName": "Gravewright 9.9.0",
                "releaseNotes": "# Notes", "releaseUrl": "", "installFormat": state["format"], "releases": [],
                "automatic": {"supported": state["format"] == "source", "busy": False}, "packages": {"status": "current", "updates": []}}

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=args.browser_executable)
        context = browser.new_context(viewport={"width": 1280, "height": 1000})
        context.route("**/api/admin/status", lambda route: route.fulfill(json={"updates": updates()}))
        context.route("**/api/admin/updates/notification", lambda route: route.fulfill(json=updates()))
        context.route("**/api/admin/updates/impact", lambda route: (
            route.fulfill(json={"impact": state["impact"]}) if state["impact"] else route.fulfill(status=500, json={})))
        context.route("**/api/admin/updates/apply", lambda route: (applied.append(route.request.post_data_json), route.fulfill(
            status=400, json={"error": "test"})))
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(base)
        page.locator("input[type=email]").fill("owner@example.test")
        page.locator("input[type=password]").first.fill("update-impact-password")
        page.locator("form button[type=submit]").first.click()

        stopped = page.locator(".gw-update-impact--window")
        expect(stopped).to_contain_text("Old Clock 0.9.0 stopped working. Active in: The Frontier.")
        expect(stopped.locator("li")).to_have_count(1)
        page.screenshot(path=str(output / "stopped-en.png"))
        page.reload()
        expect(stopped).to_be_visible()
        with page.expect_response("**/api/admin/updates/stopped-seen"):
            page.keyboard.press("Escape")
        page.goto(base + UPDATES)
        page.wait_for_load_state("networkidle")
        expect(stopped).to_have_count(0)
        report.append("modules the update stopped are listed until the owner closes the list, then never again")

        panel = page.locator("[data-update-impact]")
        expect(panel.locator("h3")).to_have_text("Stop: 2 · May stop: 1 · Change: 2")
        expect(panel).to_contain_text("3D Dice 0.1.3 stops working. Active in: Autumn Court, The Frontier.")
        expect(panel).to_contain_text("Wound Marker 1.0.0 stops working. Not active in any table.")
        expect(panel).to_contain_text("Token Notes 2.1.0 uses i18n.register, removed in 9.9.0. Active in: The Frontier.")
        expect(panel).not_to_contain_text("Old Clock")
        report.append("three groups name the package, its version and every table")

        expect(panel).to_contain_text(MARKUP)
        assert panel.locator("img").count() == 0 and page.evaluate("window.injected") is None
        report.append("markup in a published text is shown as text")

        keep = page.locator("[data-update-keep-old]")
        expect(keep).to_be_checked()
        expect(keep).to_be_disabled()
        install = page.locator("[data-action=apply-update]")
        panel.scroll_into_view_if_needed()
        page.screenshot(path=str(output / "updates-en.png"))
        install.click()
        dialog = page.locator(".gw-update-impact--window")
        expect(dialog).to_contain_text("3D Dice 0.1.3")
        expect(dialog).to_contain_text(f"A copy of version {current} is kept.")
        page.screenshot(path=str(output / "confirm-en.png"))
        assert dialog.evaluate("node => node.contains(document.activeElement)")
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(install).to_be_enabled()
        assert not applied and install.evaluate("node => node === document.activeElement")
        install.click()
        with page.expect_request("**/api/admin/updates/apply"):
            dialog.get_by_role("button", name="Install update", exact=True).click()
        assert applied == [{"version": "9.9.0", "keep_old": True}], applied
        report.append("installing asks first; cancelling keeps focus and sends nothing; the copy stays marked")

        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(base + UPDATES)
        expect(panel.locator("h3")).to_be_visible()
        assert panel.evaluate("node => node.scrollWidth <= node.clientWidth + 1")
        install.click()
        box = dialog.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= 390 and box["y"] + box["height"] <= 844, box
        page.screenshot(path=str(output / "confirm-mobile.png"))
        page.keyboard.press("Escape")
        page.set_viewport_size({"width": 1280, "height": 1000})
        report.append("390px screens keep the list and the confirmation inside")

        applied.clear()
        state["impact"] = quiet
        page.goto(base + UPDATES)
        expect(panel.locator("h3")).to_have_text("No installed module is affected.")
        expect(panel.locator("section")).to_have_count(0)
        expect(keep).to_be_enabled()
        with page.expect_request("**/api/admin/updates/apply"):
            install.click()
        report.append("nothing affected installs without asking")

        state["impact"] = {**quiet, "missing": [{"version": "9.9.0", "reason": "unpublished"}]}
        page.goto(base + UPDATES)
        expect(panel).to_have_text("Version 9.9.0 did not publish the list of changes.")
        state["impact"] = None
        page.goto(base + UPDATES)
        expect(panel).to_have_text("The installed modules could not be checked.")
        report.append("a missing list or a failed check is said, never shown as no effect")

        state.update(impact=broken, format="container")
        page.goto(base + UPDATES)
        expect(panel.locator("h3")).to_be_visible()
        expect(install).to_be_hidden()
        expect(page.locator("[data-container-update]")).to_be_visible()
        expect(page.locator("[data-automatic-help]")).to_be_hidden()
        page.screenshot(path=str(output / "container-en.png"))
        report.append("containers show the same list")

        if args.translator:
            # Installed after the analysis above, which would list it too.
            manage("shell", "-v", "0", "-c", "import sys\nfrom pathlib import Path\nfrom gravewright.modules.packages import host\n"
                   f"host().install_local(Path({str(args.translator.resolve())!r}).read_bytes(), expected_type='module')\n"
                   "from gravewright.modules.models import Package\nPackage.objects.filter(module_id='gravewright.translator').update(global_enabled=True)")
            state["format"] = "source"
            for locale, summary in (("pt-BR", "Param: 2 · Podem parar: 1 · Mudam: 2"),
                                    ("es", "Dejan de funcionar: 2 · Pueden dejar de funcionar: 1 · Cambian: 2")):
                manage("shell", "-v", "0", "-c", "from gravewright.accounts.models import User, UserPreference\n"
                       f"UserPreference.objects.update_or_create(user=User.objects.get(), defaults={{'locale': {locale!r}}})\n"
                       "from gravewright.administration.models import HostSettings\nHostSettings.objects.update(stopped_seen=[])")
                page.goto(base + UPDATES)
                expect(stopped).to_be_visible()
                page.screenshot(path=str(output / f"stopped-{locale}.png"))
                with page.expect_response("**/api/admin/updates/stopped-seen"):
                    page.keyboard.press("Escape")
                expect(panel.locator("h3")).to_have_text(summary)
                panel.scroll_into_view_if_needed()
                page.screenshot(path=str(output / f"updates-{locale}.png"))
                install.click()
                expect(dialog).to_be_visible()
                page.screenshot(path=str(output / f"confirm-{locale}.png"))
                page.keyboard.press("Escape")
            report.append("Portuguese and Spanish come from the Translator package")
        assert not errors, errors
        browser.close()
    return report


if __name__ == "__main__":
    main()
