import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { mountModal } from '/static/gravewright_table/modal.js';

const POLL_MS = 1500;
const MAX_FAILURES = 10;

export function createUpdateProgress(root, {requestStatus, onStatus}) {
  const t = createTranslator().t;
  const stages = {
    requesting: t('Confirming update'),
    queued: t('Update queued'),
    download: t('Downloading release'),
    verify: t('Verifying download'),
    dependencies: t('Preparing dependencies'),
    backup: t('Saving a recovery copy'),
    migrate: t('Applying migrations'),
    replace: t('Installing application files'),
    restart: t('Restarting server'),
    rollback: t('Restoring previous version'),
    rolled_back: t('Previous version restored'),
    failed: t('Update could not be completed'),
    complete: t('Update complete'),
  };
  const steps = [
    ['download', ['requesting', 'queued', 'download', 'verify'], t('Download and verification')],
    ['dependencies', ['dependencies'], t('Preparation')],
    ['backup', ['backup'], t('Recovery copy')],
    ['install', ['migrate', 'replace'], t('Installation')],
    ['restart', ['restart', 'complete'], t('Restart')],
  ];
  let modal, state = {}, target = '', initialVersion = '', startedAt = 0, finishedAt = 0;
  let active = false, paused = false, disconnected = false, disposed = false, inFlight = false;
  let failures = 0, mismatches = 0, confirmingStart = false, emptyChecks = 0;
  let reloaded = false, timer, elapsedTimer, controller;

  const find = selector => modal?.querySelector(selector);
  const setText = (selector, value) => {
    const node = find(selector);
    if (node && node.textContent !== value) node.textContent = value;
  };
  const announceBusy = value => window.dispatchEvent(new CustomEvent('gravewright:core-update-progress', {detail: {active: value}}));
  const runnable = () => !disposed && root.isConnected && !document.hidden && navigator.onLine !== false;

  function ensureModal() {
    if (modal?.isConnected) return;
    modal = document.createElement('section');
    modal.className = 'gw-update-progress';
    modal.dataset.updateProgress = '';
    const titleId = 'update-progress-' + crypto.randomUUID();
    modal.setAttribute('aria-labelledby', titleId);
    // All markup and localized labels below are fixed application copy.
    // Release names, versions and server responses only enter textContent.
    modal.innerHTML = `
      <header class="gw-update-progress__header"><span class="gw-update-progress__symbol" aria-hidden="true">↻</span><div><p>${t('Gravewright update')}</p><h2 id="${titleId}" data-update-stage></h2></div></header>
      <p class="gw-update-progress__version" data-update-target></p>
      <div class="gw-update-progress__meter"><progress data-update-progress-bar max="100" aria-label="${t('Current step progress')}"></progress><span data-update-progress-value aria-hidden="true" hidden></span></div>
      <ol class="gw-update-progress__steps" data-update-steps></ol>
      <p class="gw-update-progress__hint" data-update-hint></p>
      <p class="gw-update-progress__last" data-update-last hidden></p>
      <footer><span data-update-elapsed></span><div><button class="gw-button" type="button" data-update-reconnect hidden>${t('Check connection')}</button><button class="gw-button gw-button--primary" type="button" data-update-refresh hidden>${t('Reload page')}</button><button class="gw-button" type="button" data-update-close hidden>${t('Close')}</button></div></footer>`;
    const list = find('[data-update-steps]');
    for (const [key, , label] of steps) {
      const item = document.createElement('li');
      item.dataset.step = key;
      item.textContent = label;
      list.append(item);
    }
    modal.querySelector('header').setAttribute('role', 'status');
    modal.querySelector('header').setAttribute('aria-live', 'polite');
    find('[data-update-reconnect]').onclick = () => {
      failures = mismatches = 0; paused = false;
      render(); schedule(0);
    };
    find('[data-update-refresh]').onclick = () => location.reload();
    find('[data-update-close]').onclick = () => modal.close();
    modal.addEventListener('close', () => { modal.remove(); modal = undefined; }, {once: true});
    mountModal(modal, {canClose: () => !active || paused});
    modal.parentElement.classList.add('gw-update-progress-overlay');
  }

  function render() {
    if (!modal) return;
    const terminal = !active && ['complete', 'failed', 'rolled_back'].includes(state.stage);
    const success = terminal && state.stage === 'complete';
    const failed = terminal && state.stage !== 'complete';
    modal.dataset.state = success ? 'complete' : failed ? 'failed' : paused ? 'paused' : disconnected ? 'reconnecting' : 'working';
    const title = paused ? t('Waiting for confirmation')
      : confirmingStart ? stages.requesting
      : disconnected ? t('Waiting for the server to restart')
      : stages[state.stage] ?? stages.requesting;
    setText('[data-update-stage]', title);
    setText('[data-update-target]', target ? `Gravewright ${target}` : 'Gravewright');
    const elapsed = startedAt ? Math.max(0, Math.floor(((finishedAt || Date.now()) - startedAt) / 1000)) : 0;
    setText('[data-update-elapsed]', startedAt ? `${t('Elapsed')} · ${Math.floor(elapsed / 60)}:${String(elapsed % 60).padStart(2, '0')}` : '');
    let hint = t('Keep the Runner open. This page will reload when the update finishes.');
    if (active && elapsed >= 120) hint = t('This step can take a few minutes. Keep the Runner open; checking the connection does not start another update.');
    if (disconnected) hint = confirmingStart
      ? t('The connection was interrupted before the request was confirmed. Checking the server does not send the update again.')
      : t('The server is temporarily unavailable while the update finishes. Reconnection is automatic.');
    if (paused) hint = t('The result has not been confirmed yet. Check the Runner window or its logs, then try the connection again.');
    if (navigator.onLine === false && active) hint = t('Your connection is offline. Checks resume when it returns.');
    if (success) hint = reloaded ? t('The server is ready with the updated version. Reloading the page…') : t('The server is ready with the updated version.');
    if (failed) hint = state.stage === 'rolled_back'
      ? t('The update failed and the previous version was restored. Check the Runner log before trying again.')
      : t('Check the Runner log and try again. The page can be closed without starting another update.');
    setText('[data-update-hint]', state.startError || hint);
    setText('[data-update-last]', `${t('Last confirmed step')}: ${stages[state.stage] ?? stages.requesting}`);
    find('[data-update-last]').hidden = !disconnected;
    const received = Number(state.received), total = Number(state.total);
    const determinate = !disconnected && state.stage === 'download' && Number.isFinite(received) && Number.isFinite(total) && total > 0;
    const percentage = success ? 100 : determinate ? Math.max(0, Math.min(100, Math.floor(100 * received / total))) : null;
    const bar = find('[data-update-progress-bar]');
    if (percentage === null) bar.removeAttribute('value'); else bar.value = percentage;
    setText('[data-update-progress-value]', percentage === null ? '' : `${percentage}%`);
    find('[data-update-progress-value]').hidden = percentage === null;
    const index = steps.findIndex(([, values]) => values.includes(state.stage));
    for (const [position, item] of [...find('[data-update-steps]').children].entries()) {
      item.dataset.state = success || position < index ? 'done' : position === index ? 'active' : 'pending';
      if (position === index && !terminal) item.setAttribute('aria-current', 'step'); else item.removeAttribute('aria-current');
    }
    find('[data-update-close]').hidden = active && !paused;
    find('[data-update-reconnect]').hidden = !active || (!paused && elapsed < 120);
    find('[data-update-reconnect]').disabled = inFlight || navigator.onLine === false;
    find('[data-update-refresh]').hidden = !success;
  }

  function schedule(delay = POLL_MS) {
    clearTimeout(timer);
    timer = undefined;
    if (!active || paused || !runnable()) return;
    timer = setTimeout(poll, delay);
  }

  async function poll() {
    timer = undefined;
    if (!active || paused || inFlight || !runnable()) return;
    inFlight = true;
    controller = new AbortController();
    render();
    try {
      const value = await requestStatus(controller.signal);
      if (!disposed) onStatus(value);
    } catch (error) {
      if (disposed || error.name === 'AbortError') return;
      disconnected = true;
      failures += 1;
      paused = failures >= MAX_FAILURES || [401, 403].includes(error.status);
      schedule(Math.min(10000 * 2 ** (failures - 1), 30000));
    } finally {
      inFlight = false;
      controller = undefined;
      render();
    }
  }

  function begin(version) {
    target = version || '';
    startedAt = Date.now();
    finishedAt = 0;
    active = true; paused = disconnected = false;
    failures = mismatches = emptyChecks = 0;
    confirmingStart = false;
    announceBusy(true);
    clearInterval(elapsedTimer);
    elapsedTimer = setInterval(render, 1000);
    ensureModal();
  }

  function update(value) {
    if (disposed) return;
    initialVersion ||= value.currentVersion || value.installedRelease?.version || '';
    if (confirmingStart) {
      const progress = value.automatic ?? {};
      // Intermediate supervisor stages omit the version. An active job is
      // enough to resume tracking; completion still confirms the installed version.
      const running = progress.busy && (!progress.version || progress.version === target);
      const completed = !progress.busy && progress.stage === 'complete' && (value.currentVersion || value.installedRelease?.version) === target;
      if (!running && !completed) {
        failures = 0;
        disconnected = true;
        if (++emptyChecks >= 3) {
          failStart(t('The server is available, but no update to this version is running. Check the release and try again.'));
        } else { render(); schedule(5000); }
        return;
      }
      confirmingStart = false;
    }
    state = value.automatic ?? state;
    if (!active) {
      if (!state.busy) return;
      begin(state.version || value.availableVersion);
    }
    failures = 0; paused = disconnected = false;
    target ||= state.version || value.availableVersion || '';
    const terminal = !state.busy && ['complete', 'failed', 'rolled_back'].includes(state.stage);
    if (terminal && state.stage === 'complete' && target && (value.currentVersion || value.installedRelease?.version) !== target) {
      paused = ++mismatches >= 3;
      disconnected = true;
      render(); schedule(5000); return;
    }
    if (terminal) {
      active = false;
      finishedAt = Date.now();
      clearTimeout(timer); clearInterval(elapsedTimer);
      announceBusy(false);
      if (state.stage === 'complete' && target && target !== initialVersion && !reloaded) {
        reloaded = true;
        timer = setTimeout(() => { if (!disposed && root.isConnected) location.reload(); }, 1500);
      }
    } else schedule();
    render();
  }

  function start(version) {
    state = {stage: 'requesting', busy: true};
    begin(version);
    render();
  }

  function failStart(message) {
    active = false;
    paused = disconnected = confirmingStart = false;
    finishedAt = Date.now();
    state = {stage: 'failed', startError: message};
    clearTimeout(timer); clearInterval(elapsedTimer);
    announceBusy(false);
    render();
  }

  function awaitConfirmation() {
    confirmingStart = disconnected = true;
    render(); schedule(10000);
  }

  function resume() {
    if (!active) return;
    render();
    if (runnable()) schedule(2000); else clearTimeout(timer);
  }
  document.addEventListener('visibilitychange', resume);
  window.addEventListener('online', resume);
  window.addEventListener('offline', resume);
  const observer = new MutationObserver(() => { if (!root.isConnected) dispose(); });
  observer.observe(document.documentElement, {childList: true, subtree: true});
  function dispose() {
    if (disposed) return;
    disposed = true;
    clearTimeout(timer); clearInterval(elapsedTimer);
    controller?.abort(); observer.disconnect();
    document.removeEventListener('visibilitychange', resume);
    window.removeEventListener('online', resume);
    window.removeEventListener('offline', resume);
    modal?.close(true);
    announceBusy(false);
  }
  return {update, start, failStart, awaitConfirmation, dispose, isActive: () => active,
    hasProgress: () => active || startedAt > 0,
    open: () => { ensureModal(); render(); }};
}
