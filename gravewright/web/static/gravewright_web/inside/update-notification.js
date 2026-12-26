import { HttpClient } from '/static/gravewright_modules/http-client.js';
import { showStopped } from './update-impact.js';

const http = new HttpClient();
const POLL_MS = 5 * 60 * 1000;
let root, latest, open = false, lastRequest = 0, pending, controller, timer, generation = 0;
let updating = false, coreRevision = 0;
let packageListRoot, packageListKey, stoppedChecked = false;

function text(selector, value) {
  const element = root?.querySelector(selector);
  if (element && element.textContent !== value) element.textContent = value;
}

function render() {
  if (!root) return;
  const value = latest ?? {status: 'checking'};
  const available = value.status === 'available' && value.available !== false && !!value.availableVersion;
  const packages = value.packages ?? {status: 'checking', updates: []};
  const updates = packages.status === 'available' ? packages.updates ?? [] : [];
  const anyAvailable = available || updates.length > 0;
  const labels = root.dataset;
  const messages = {available: labels.labelNew, current: labels.labelCurrent,
    'ahead-of-channel': labels.labelAhead, failed: labels.labelFailed};
  root.dataset.updateStatus = value.status;
  root.classList.toggle('gw-update-notification--available', anyAvailable);
  root.querySelector('.gw-update-notification__badge').hidden = !anyAvailable;
  const trigger = root.querySelector('[data-update-toggle]');
  trigger.title = anyAvailable ? labels.labelAvailable : labels.labelTitle;
  trigger.setAttribute('aria-label', trigger.title);
  trigger.setAttribute('aria-expanded', String(open));
  root.querySelector('.gw-update-notification__panel').hidden = !open;
  text('[data-update-message]', messages[value.status] ?? labels.labelChecking);
  text('[data-update-current]', value.currentVersionLabel ?? value.currentVersion ?? '');
  text('[data-update-available]', value.availableVersionLabel ?? value.availableVersion ?? '');
  root.querySelector('[data-update-current-row]').hidden = !value.currentVersion;
  root.querySelector('[data-update-available-row]').hidden = !available;
  root.querySelector('[data-update-action]').hidden = !available;
  const packageMessages = {current: labels.labelPackagesCurrent, failed: labels.labelPackagesFailed,
    unconfigured: labels.labelPackagesUnconfigured, available: labels.labelPackagesAvailable};
  const packageMessage = packageMessages[packages.status] ?? labels.labelChecking;
  text('[data-package-update-message]', packageMessage);
  root.dataset.packageUpdateStatus = packages.status;
  root.querySelector('[data-package-updates]').hidden = !updates.length;
  root.querySelector('[data-module-update-action]').hidden = !updates.some(item => item.type !== 'system');
  root.querySelector('[data-system-update-action]').hidden = !updates.some(item => item.type === 'system');
  const key = JSON.stringify(updates);
  const list = root.querySelector('[data-package-updates]');
  if (packageListRoot !== root || packageListKey !== key || list.childElementCount !== updates.length) {
    const entries = updates.map(item => {
      const entry = document.createElement('li');
      const name = document.createElement('strong');
      name.textContent = item.name;
      const version = document.createElement('span');
      version.textContent = `${item.currentVersion} → ${item.availableVersion}`;
      entry.append(name, version);
      return entry;
    });
    list.replaceChildren(...entries);
    packageListRoot = root;
    packageListKey = key;
  }
  text('[data-update-announcement]', [
    available ? `${labels.labelAvailable}: ${value.availableVersionLabel ?? value.availableVersion}` : '',
    updates.length ? `${labels.labelPackagesAvailable} (${updates.length})` : '',
  ].filter(Boolean).join('. '));
}

function close(restoreFocus = false) {
  if (!open) return;
  open = false;
  render();
  if (restoreFocus) root?.querySelector('[data-update-toggle]').focus();
}

function schedule() {
  clearTimeout(timer);
  if (!root || document.hidden || updating) return;
  const delay = checking() ? 5000 : Math.max(1000, POLL_MS - (Date.now() - lastRequest));
  timer = setTimeout(() => void refresh(), delay);
}

function checking() {
  return latest?.status === 'checking' || latest?.packages?.status === 'checking';
}

async function refresh() {
  if (!root || document.hidden || pending || updating) return;
  if (Date.now() - lastRequest < POLL_MS && !checking()) return schedule();
  const revision = generation;
  const coreRequestRevision = coreRevision;
  controller = new AbortController();
  lastRequest = Date.now();
  pending = http.post('/api/admin/updates/notification', {}, {signal: controller.signal, timeoutMs: 120000});
  try {
    const value = await pending;
    if (revision === generation) {
      latest = coreRequestRevision === coreRevision ? value : {...latest, packages: value.packages};
      render();
    }
  } catch (error) {
    if (revision === generation && error.name !== 'AbortError') {
      latest = {...latest,
        ...(coreRequestRevision === coreRevision ? {status: 'failed', available: false} : {}),
        packages: {status: 'failed', updates: []}};
      render();
    }
  } finally {
    if (revision === generation) { pending = undefined; controller = undefined; schedule(); }
  }
}

/** Name what the last update stopped. The server repeats it until it is closed. */
async function announceStopped() {
  if (stoppedChecked) return;
  stoppedChecked = true;
  try {
    const {modules} = await http.post('/api/admin/updates/stopped', {}, {timeoutMs: 30000});
    if (modules.length && root) showStopped(modules, () => {
      void http.post('/api/admin/updates/stopped-seen', {}).catch(() => {});
    });
  } catch { stoppedChecked = false; }
}

function sync() {
  const current = document.querySelector('[data-update-notification]');
  if (root !== current) {
    root = current;
    open = false;
    if (!root) {
      ++generation;
      controller?.abort();
      controller = pending = latest = undefined;
      packageListRoot = packageListKey = undefined;
      lastRequest = 0;
      clearTimeout(timer);
      return;
    }
    render();
    void refresh();
    void announceStopped();
  } else render();
}

document.addEventListener('click', event => {
  if (!root) return;
  if (event.target.closest('[data-update-toggle]')) {
    open = !open;
    render();
    if (open) { root.querySelector('[data-update-close]').focus(); void refresh(); }
  } else if (event.target.closest('[data-update-close]')) close(true);
  else if (!root.contains(event.target) || event.target.closest('a')) close();
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && open && !event.defaultPrevented) {
    event.preventDefault();
    close(true);
  }
});
document.addEventListener('focusin', event => {
  if (open && !root?.contains(event.target)) close();
});
document.addEventListener('visibilitychange', () => {
  if (document.hidden) clearTimeout(timer);
  else void refresh();
});
window.addEventListener('gravewright:core-update-status', event => {
  if (!root || !event.detail?.status) return;
  ++coreRevision;
  // A manual core check supersedes only the core part of a pending response.
  // Let its independent package discovery finish.
  if (event.detail.status === 'unchecked') {
    ++generation;
    controller?.abort();
    controller = pending = undefined;
  }
  latest = {...event.detail, packages: latest?.packages ?? {status: 'checking', updates: []}};
  lastRequest = latest.status === 'unchecked' ? 0 : Date.now();
  render();
  if (latest.status === 'unchecked') void refresh();
  else schedule();
});
document.addEventListener('packages-changed', () => {
  lastRequest = 0;
  void refresh();
}, true);
window.addEventListener('gravewright:core-update-progress', event => {
  updating = event.detail?.active === true;
  if (updating) {
    ++generation;
    controller?.abort();
    controller = pending = undefined;
    clearTimeout(timer);
  } else schedule();
});
new MutationObserver(sync).observe(document.documentElement, {childList: true, subtree: true});
sync();
