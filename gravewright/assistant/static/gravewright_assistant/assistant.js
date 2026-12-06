import { mountModal } from '/static/gravewright_table/modal.js';
import { modalText } from '/static/gravewright_table/form-modal.js';

/** GM assistant modal: sends one request at a time to the chosen CLI on the server. */
const table = document.querySelector('#table-workspace');
const opener = document.querySelector('[data-open-assistant]');
const csrf = () => decodeURIComponent(document.cookie.match(/(?:^|; )(?:__Host-)?gravewright-csrf=([^;]*)/)?.[1] || '');
let modal, poll;

async function fetchState(campaignId, body) {
  const url = `/api/tables/${campaignId}/assistant`;
  const response = await fetch(url, body ? {
    method: 'POST', headers: {'Content-Type': 'application/json', 'X-CSRF-Token': csrf()}, body: JSON.stringify(body),
  } : {headers: {Accept: 'application/json'}});
  const value = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(modalText(value.message || 'The assistant is unavailable.'));
  return value;
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

const KINDS = {
  journal: () => modalText('Journal', 'Diário'), quest: () => modalText('Quest', 'Missão'), folder: () => modalText('Folder', 'Pasta'),
  clock: () => modalText('Clock', 'Relógio'), clue: () => modalText('Clue', 'Pista'),
  actor: () => modalText('NPC', 'NPC'), board_entry: () => modalText('Quest board', 'Quadro de missões'),
  map_edit: () => modalText('Map project', 'Projeto de mapa'),
  map_scene: () => modalText('Scene', 'Cena'),
  map_image: () => modalText('Image', 'Imagem'),
  image_job: () => modalText('Image generation', 'Geração de imagem'),
};
const FIELDS = { blueprint: 'Behavior', name: 'Name', assetId: 'Image', lever: 'Initial state', torch: 'Torch',
  presenceRadius: 'Activation radius (cells)', interactionEnabled: 'Interaction', enabled: 'Enabled', filters: 'Filters',
  state: 'Initial state', color: 'Color', intensity: 'Intensity', brightRadius: 'Bright radius', dimRadius: 'Dim radius',
  paint: 'Material', artwork: 'Visible artwork' };

function choiceLabel(choice) {
  return `${choice.cliLabel} · ${choice.label || modalText('CLI default', 'padrão da CLI')}`;
}

export function openAssistant({campaignId = table?.dataset.tableId, prepare, finished, selectChanges} = {}) {
  if (modal?.isConnected) return;
  const request = body => fetchState(campaignId, body);
  modal = element('section', 'table-form-modal gm-assistant');
  const titleId = 'gm-assistant-title';
  modal.setAttribute('aria-labelledby', titleId);
  const header = element('header'), title = element('strong', '', modalText('GM assistant', 'Assistente do mestre'));
  title.id = titleId;
  const reset = element('button', '', modalText('New conversation', 'Nova conversa'));
  const close = element('button', '', '×');
  reset.type = close.type = 'button';
  close.setAttribute('aria-label', modalText('Close', 'Fechar'));
  header.append(title, reset, close);
  const log = element('div', 'gm-assistant__log');
  log.setAttribute('role', 'log');
  log.setAttribute('aria-live', 'polite');
  const form = element('form'), input = element('textarea'), footer = element('footer');
  input.rows = 3;
  input.maxLength = 8000;
  input.placeholder = modalText('Example: create a quest called The Drowned Bell, offered by the mayor, with 300 gold as a reward.',
    'Exemplo: crie uma missão chamada O Sino Afogado, oferecida pelo prefeito, com 300 peças de ouro de recompensa.');
  if (prepare) input.placeholder = modalText('Example: connect the selected lever to the exit door and test the behavior.',
    'Exemplo: conecte a alavanca selecionada à porta de saída e teste o comportamento.');
  input.setAttribute('aria-label', modalText('Request to the assistant', 'Pedido ao assistente'));
  const model = element('select', 'gm-assistant__model');
  model.setAttribute('aria-label', modalText('Assistant and model', 'Assistente e modelo'));
  const hint = element('small', '', modalText('Enter sends · Shift+Enter adds a line', 'Enter envia · Shift+Enter quebra a linha'));
  const send = element('button', '', modalText('Send', 'Enviar'));
  send.type = 'submit';
  footer.append(model, hint, send);
  form.append(input, footer);
  modal.append(header, log, form);

  let busy = false, current = {messages: [], choices: [], choice: null};
  function changes(message) {
    const list = element('ul', 'gm-assistant__changes');
    for (const change of message.changes) {
      const item = element('li'), label = element('span');
      const action = change.action === 'created' ? modalText('Created', 'Criado') : modalText('Changed', 'Alterado');
      label.textContent = `${action} · ${KINDS[change.kind]?.() || change.kind}: ${change.title}`;
      item.append(label);
      if (change.open && !message.undone) {
        const button = element('button', '', modalText('Open', 'Abrir'));
        button.type = 'button';
        button.onclick = () => {
          modal.close();
          if (change.open === 'map_project') {
            if (selectChanges) { void selectChanges(change); return; }
            location.assign(`/game/${campaignId}/map-builder?project=${encodeURIComponent(change.id)}`);
            return;
          }
          window.dispatchEvent(new CustomEvent('gravewright:search-open', {detail: {type: change.open, id: change.id}}));
        };
        item.append(button);
      }
      list.append(item);
      let elements = list;
      if ((change.elements || []).length > 5) {
        const row = element('li'), details = element('details');
        details.append(element('summary', '', `${modalText('Changed elements', 'Elementos alterados')}: ${change.elements.length}`));
        elements = element('ul'); details.append(elements); row.append(details); list.append(row);
      }
      for (const changed of change.elements || []) {
        const label = changed.name || modalText({floors: 'Floor', walls: 'Wall', doors: 'Door', decorations: 'Object',
          lights: 'Light', particles: 'Particles', shaders: 'Shader', regions: 'Region'}[changed.kind] || 'Map element');
        const detail = changed.action === 'created' ? modalText('Created', 'Criado')
          : changed.fields.map(field => field === 'artwork' ? modalText('Visible artwork', 'Aparência visível') : modalText(FIELDS[field] || field)).join(', ');
        elements.append(element('li', '', `${label}: ${detail}`));
      }
    }
    if (!message.undone && message.changes.some(change => change.undoable !== false)) {
      if (message.changes.some(change => change.kind === 'map_scene')) {
        list.append(element('li', '', modalText('The scene update is not undone.', 'A atualização da cena não é desfeita.')));
      }
      if (message.changes.some(change => change.kind === 'map_image')) {
        list.append(element('li', '', modalText('Imported images remain in the library.', 'As imagens importadas permanecem na biblioteca.')));
      }
      const item = element('li', 'gm-assistant__undo'), button = element('button', '', modalText('Undo this request', 'Desfazer este pedido'));
      button.type = 'button';
      // A second click confirms; the modal stays usable with the keyboard.
      button.onclick = async () => {
        if (button.dataset.confirm !== 'true') {
          button.dataset.confirm = 'true';
          button.textContent = modalText('Confirm undo', 'Confirmar desfazer');
          return;
        }
        button.disabled = true;
        try {
          await prepare?.();
          render(await request({undo: message.run}));
        } catch (error) { fail(error); }
        finally { try { await finished?.(); } catch (error) { fail(error); } }
      };
      item.append(button);
      list.append(item);
    }
    return list;
  }
  function undone(message) {
    const node = element('div', 'gm-assistant__message gm-assistant__message--undo');
    node.append(element('p', '', message.done.length
      ? modalText('Undone: {count} change(s).', 'Desfeito: {count} mudança(s).').replace('{count}', message.done.length)
      : modalText('Nothing was undone.', 'Nada foi desfeito.')));
    for (const skip of message.skipped || []) node.append(element('p', '', `${skip.title}: ${modalText(skip.reason)}`));
    return node;
  }
  function render(state, pending) {
    current = state;
    const selected = model.value || state.choice;
    model.replaceChildren(...(state.choices || []).map(choice => new Option(choiceLabel(choice), choice.id)));
    model.value = (state.choices || []).some(choice => choice.id === selected) ? selected : state.choice;
    model.hidden = (state.choices || []).length < 2;
    log.replaceChildren();
    const messages = [...(state.messages || [])];
    if (pending) messages.push({role: 'gm', text: pending});
    if (!messages.length) log.append(element('p', 'gm-assistant__empty', modalText(
      'Ask for something to prepare in this campaign. Changes appear on the table as soon as they are made.',
      'Peça algo para preparar nesta campanha. As mudanças aparecem na mesa assim que são feitas.')));
    for (const message of messages) {
      if (message.role === 'undo') { log.append(undone(message)); continue; }
      // Fixed server messages are translated; CLI output and replies are shown as written.
      const node = element('div', `gm-assistant__message gm-assistant__message--${message.role}`);
      node.append(element('p', '', message.role === 'error' ? modalText(message.text) : message.text));
      if (message.changes?.length) node.append(changes(message));
      log.append(node);
    }
    busy = Boolean(state.busy || pending);
    if (busy) log.append(element('p', 'gm-assistant__message gm-assistant__message--working', modalText('Working…', 'Trabalhando…')));
    send.disabled = reset.disabled = input.disabled = model.disabled = busy;
    log.scrollTop = log.scrollHeight;
    clearTimeout(poll);
    // Another tab may be waiting for a run; follow it until it ends.
    if (state.busy && !pending) poll = setTimeout(load, 3000);
  }
  function fail(error) {
    busy = false;
    send.disabled = reset.disabled = input.disabled = model.disabled = false;
    log.querySelector('.gm-assistant__message--working')?.remove();
    log.append(element('p', 'gm-assistant__message gm-assistant__message--error', error.message));
    log.scrollTop = log.scrollHeight;
  }
  async function load() {
    try { if (modal?.isConnected) render(await request()); } catch (error) { fail(error); }
  }
  form.onsubmit = async event => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text || busy) return;
    input.value = '';
    render({...current, busy: false}, text);
    try {
      const mapContext = await prepare?.();
      render(await request({text, choice: model.value, ...(mapContext ? {mapContext} : {})}));
    } catch (error) { input.value = text; fail(error); }
    finally { try { await finished?.(); } catch (error) { fail(error); } }
    input.focus();
  };
  input.onkeydown = event => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); form.requestSubmit(); }
  };
  reset.onclick = async () => {
    try { render(await request({reset: true})); input.focus(); } catch (error) { fail(error); }
  };
  close.onclick = () => modal.close();
  modal.addEventListener('close', () => clearTimeout(poll), {once: true});
  mountModal(modal);
  input.focus();
  void load();
}

opener?.addEventListener('click', () => openAssistant());
