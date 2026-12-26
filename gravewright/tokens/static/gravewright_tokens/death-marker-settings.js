import { HttpClient } from '/static/gravewright_modules/http-client.js';
import { markerImage } from './death-marker-art.js';

/** The GM's choice of death mark for this campaign; tokens redraw through the socket. */
const settings = document.querySelector('[data-death-marker-settings]');
if (settings) {
  const workspace = document.getElementById('table-workspace');
  const endpoint = `/api/containers/${workspace.dataset.tableId}/death-marker`;
  const http = new HttpClient(), choice = settings.querySelector('[data-death-marker-choice]');
  const error = settings.querySelector('[data-death-marker-error]');
  let saved = choice.value;
  const preview = () => {
    const previous = settings.querySelector('[data-death-marker-preview]');
    const image = markerImage({ iconUrl: choice.selectedOptions[0].dataset.url });
    image.alt = ''; image.width = image.height = 48;
    image.dataset.deathMarkerPreview = '';
    previous.replaceWith(image);
  };
  choice.addEventListener('change', async () => {
    choice.disabled = true;
    error.hidden = true;
    preview();
    try {
      saved = (await http.post(endpoint, { icon: choice.value, requestId: crypto.randomUUID() })).icon;
    } catch { error.hidden = false; }
    choice.value = saved;
    choice.disabled = false;
    preview();
  });
  // Another GM window may have chosen a different mark meanwhile.
  window.addEventListener('gravewright:connected', async () => {
    try { saved = choice.value = (await http.get(endpoint)).icon; preview(); } catch { /* Keep the last known choice. */ }
  });
  preview();
}
