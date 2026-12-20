import { gravewright } from '/static/gravewright_modules/frontend-api.js';

/** Reuse native tool windows with recipient-filtered, read-only projections. */
export async function openToolPresentation(result, ticket) {
  const root = document.createElement('div'), scope = new AbortController();
  let current = result, widget, element;
  const t = key => gravewright.i18n.t(key);
  try {
    if (result.kind === 'mindmap') {
      const { mountMindmaps } = await import('./mindmaps.js');
      widget = mountMindmaps(root, { t, signal: scope.signal, api: { mindmaps: {
        read: async () => current.view,
        resolve: (...args) => gravewright.mindmaps.resolve(...args),
      } } });
      element = await widget.open(result.view.id);
    } else {
      const { createProgressDetails } = await import('./progress-details.js');
      widget = createProgressDetails({ root, kind: result.kind, signal: scope.signal, text: t,
        load: path => import(path), refresh: async () => {}, sceneId: () => current.view.sceneId,
        state: () => ({ [`${result.kind}s`]: [current.view], is_gm: false }) });
      element = await widget.open(result.view.id, { fresh: false });
    }
    const update = value => {
      current = value;
      if (value.kind === 'mindmap') widget.update({ mindmaps: [value.view], canManage: false });
      else widget.update();
    };
    element.dataset.presentationTicket = ticket;
    element.addEventListener('close', () => { scope.abort(); widget.destroy(); }, { once: true });
    return { element, close: force => element.close(force), update };
  } catch (error) { scope.abort(); widget?.destroy(); throw error; }
}
