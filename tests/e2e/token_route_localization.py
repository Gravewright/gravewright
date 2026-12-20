"""Exercise translated movement routes without instructional status banners.

Set TRANSLATOR_ZIP to an official Translator package containing route messages.
Uses disposable campaigns and the shared GM/player browser fixture.
"""
import os
from pathlib import Path
import secrets

from migration_closure import main
from playwright.sync_api import expect


def environment(temp):
    for name in ('api', 'django'):
        (Path(temp) / name).mkdir()
    return {
        'PYTHON_DOTENV_DISABLED': '1', 'DJANGO_SETTINGS_MODULE': 'config.settings',
        'DJANGO_DEBUG': 'true', 'DJANGO_SECRET_KEY': secrets.token_urlsafe(64),
        'DEFAULT_LOCALE': 'en', 'DJANGO_ALLOWED_HOSTS': '127.0.0.1,localhost,testserver',
        'DJANGO_SECURE_COOKIES': 'false', 'GRAVEWRIGHT_PUBLIC_ORIGIN': '',
        'TRUSTED_PROXIES': '', 'GRAVEWRIGHT_REDIS_URL': '',
        'GRAVEWRIGHT_MARKETPLACE_URL': '', 'GRAVEWRIGHT_MARKETPLACE_KEYS_FILE': '',
        'GRAVEWRIGHT_RELEASES_REPOSITORY': '',
        'GRAVEWRIGHT_MODULES_ROOT': temp + '/modules',
        'GRAVEWRIGHT_CONTENT_ROOT': temp + '/content',
        'GRAVEWRIGHT_API_MODULES_ROOT': temp + '/api',
        'GRAVEWRIGHT_DJANGO_MODULES_ROOT': temp + '/django',
        'GRAVEWRIGHT_DJANGO_REGISTRY': temp + '/modules/server-apps.json',
        'GRAVEWRIGHT_SERVER_APPS': '', 'GRAVEWRIGHT_SERVER_APP_PATHS': '',
    }


def check(gm, player, data, output):
    actor = gm.evaluate("()=>gravewrightRealtime.resourceCommand('actors','actor.create',{name:'Route hero'})")
    gm.evaluate("p=>gravewrightRealtime.resourceCommand('actors','actor.permissions',p)", {
        'id': actor['id'], 'permissions': {data['player_id']: 'owner'},
    })
    gm.evaluate("p=>gravewrightRealtime.resourceCommand('tokens','place',p)", {
        'mapId': data['map'], 'actorId': actor['id'], 'gridX': 3, 'gridY': 3,
    })
    gm.evaluate("p=>gravewrightRealtime.mapCommand('objects',p)", {
        'mapId': data['map'], 'area': 'walls', 'action': 'create',
        'data': {'kind': 'door', 'x1': 385, 'y1': 70, 'x2': 385, 'y2': 350, 'door_state': 'closed'},
    })
    # Token identity is independent of translated accessibility labels.
    hero = player.locator('svg [role="button"][aria-label$="Route hero"]').first
    expect(hero).to_be_visible(timeout=15000)
    hero.click()
    player.keyboard.down('Control')
    for x, y in [(245, 455), (525, 455), (525, 245)]:
        player.mouse.click(x, y)
    route = player.locator('.token-workspace__route')
    expect(route.locator('circle')).to_have_count(3)
    locale = data['locale']
    labels = {
        'en': ('Your route:', 'Suggested:', 'Save ', 'Use suggested route', ' units'),
        'pt-BR': ('Sua rota:', 'Sugerida:', 'Economize ', 'Usar rota sugerida', ' unidades'),
        'es': ('Tu ruta:', 'Sugerida:', 'Ahorra ', 'Usar ruta sugerida', ' unidades'),
    }[locale]
    for label in labels[:3]:
        expect(route.get_by_text(label, exact=False)).to_be_visible()
    expect(route).to_contain_text(labels[4])
    expect(player.locator('.token-workspace__status')).to_be_hidden()
    player.screenshot(path=str(output / f'route-{locale}.png'))
    route.get_by_role('button', name=labels[3], exact=True).click()
    expect(route.get_by_role('button')).to_have_count(0)
    assert len(route.locator('polyline').first.get_attribute('points').split()) > 2
    player.keyboard.up('Control')
    player.wait_for_function(
        "async p=>{const s=await(await fetch('/api/containers/'+p.campaign+'/maps/'+p.map+'/tokens')).json();return s.tokens[0]?.gridX===7&&s.tokens[0]?.gridY===3}",
        arg=data,
    )
    expect(route).to_have_count(0)
    expect(player.locator('.token-workspace__status')).to_be_hidden()
    print(f'{locale}: translated route, wall detour, movement and no instructional banner passed', flush=True)


if __name__ == '__main__':
    archive = Path(os.environ['TRANSLATOR_ZIP']).resolve(strict=True)
    for locale in ('en', 'pt-BR', 'es'):
        seed = f"""
from pathlib import Path
from gravewright.accounts.models import UserPreference
from gravewright.modules.packages import host
from zipfile import ZipFile
archive = Path({str(archive)!r})
with ZipFile(archive) as z: manifest = json.loads(z.read('manifest.json'))
service = host()
service.install_local(archive.read_bytes())
state = service.state(c.pk)
service.configure(c.pk, {{manifest['id']: manifest['version']}}, state['replacements'], state['moduleSetRevision'])
for user in (owner, player): UserPreference.objects.update_or_create(user=user, defaults={{'locale': {locale!r}}})
Onboarding.objects.filter(membership__campaign=c).update(entry_settings_dismissed=True)
result['locale'] = {locale!r}
"""
        main(check, seed_extra=seed, environment=environment)
