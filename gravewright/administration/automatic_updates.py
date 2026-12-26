"""Owner-authorized handoff to the source-installation supervisor."""
import os
from pathlib import Path
import shutil
import subprocess
from django.conf import settings
from gravewright.accounts.services import AuthError
from . import update_impact
from .updates import CoreUpdateService


def status():
    from scripts.update_supervisor import read
    state = os.environ.get('GRAVEWRIGHT_MANAGED_STATE')
    if not state:
        return {'supported': False, 'reason': 'managed_start_required', 'stage': 'idle'}
    progress = read(Path(state) / 'progress.json', {'stage': 'idle'})
    return {**progress, 'supported': True, 'busy': (Path(state) / 'job.lock').exists()}


def impact(*, marketplace=False):
    """Analyse the update on offer and leave a copy for the native launcher."""
    service = CoreUpdateService()
    status, pending = service.status(), service.pending_changes()
    base = {'status': status['status'], 'currentVersion': status['currentVersion']}
    if status['status'] == 'failed':
        base['offline'] = bool(status.get('offline'))
    if status['status'] != 'available':
        if status['status'] in ('failed', 'current', 'ahead-of-channel'):
            publish(base)
        return None
    records = update_impact.marketplace_records() if marketplace else None
    result = {**base, 'availableVersion': status['availableVersion'],
              **update_impact.analyse(pending, records)}
    publish(result)
    return result


def publish(value):
    """The launcher runs outside Django and reads this file; other hosts have no folder for it."""
    from scripts.update_supervisor import read, write
    folder = Path(settings.BASE_DIR) / 'data/launcher'
    target = folder / 'update.json'
    if folder.is_dir() and read(target) != value:
        write(target, value)


def request_update(version, keep_old=True):
    from scripts.update_supervisor import write
    state = os.environ.get('GRAVEWRIGHT_MANAGED_STATE')
    if not state:
        raise AuthError('managed_start_required', 409)
    root = settings.BASE_DIR
    if (root / '.git').exists():
        result = subprocess.run(['git', 'status', '--porcelain'], cwd=root, capture_output=True, text=True, timeout=10, check=True)
        if result.stdout.strip():
            raise AuthError('local_changes_present', 409)
    folder = Path(state)
    try:
        (folder / 'job.lock').mkdir()
    except FileExistsError:
        raise AuthError('update_in_progress', 409) from None
    try:
        service = CoreUpdateService()
        result = service.check()
        if result['status'] != 'available' or result['availableVersion'] != version:
            raise AuthError('release_changed', 409)
        # The previous version stays at hand whenever something stops working.
        keep_old = keep_old or bool(update_impact.analyse(service.pending_changes())['stops'])
        write(folder / 'progress.json', {'stage': 'queued', 'version': version})
        write(folder / 'job.json', {'version': version, 'artifact': result['artifact'], 'keep_old': keep_old})
    except BaseException:
        shutil.rmtree(folder / 'job.lock')
        raise
    return status()
