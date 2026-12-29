import { confirmRemoval } from './form-modal.js';
import { createRollSoundTracker, playTableSound } from './sound-effects.js';
import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { commandChoices, liveReceived, messageHidden, messageShown, runCommand, serverClock } from '/static/gravewright_modules/table-hooks.js';
import { openDetachedWindow } from './window-controls.js';
import {createCommandRecovery, createFrameAssembler, createProjectionState, createResourceCache} from './realtime-state.js';
import {indexedResourceStorage} from '/static/gravewright_web/resource-cache.js';
let chatMapId = null;
let streamRegion, streamGeneration = 0;
const resourceCommands=new Map();let actorsSubscribed=!!document.getElementById('actors-panel'),tokenMapId=null;
// Bidirectional table transport. Django owns identity, authorization and rendered content.
import {mergePatch, getPath} from '/static/gravewright_web/vendor/datastar-1.0.3.js';
import {contentStates, initialContent, contentReady, afterContentReady, clearContent} from './content-state.js';

const root = document.getElementById('table-workspace');
const tableId = root.dataset.tableId;
const { t } = createTranslator();
let moderationModal;
const detached = root.dataset.detachedChat === 'true';
const log = document.getElementById('chat-log');
const roster = document.getElementById('table-roster');
const emptyRoster = roster?.innerHTML || '';
const messages = new Map();
const rollSound = createRollSoundTracker();
const rolls = new Map();
const journalCommands = new Map();
const mapCommands = new Map();
const tableCommands = new Map();
const tableSubscriptions = new Map();
let mapsSubscribed = false;
let mapLayerId;
let journalsSubscribed = !!document.getElementById('journals-panel');
let socket, retryTimer, watchdog, popup, popupTimer, retry = 500, stopping = false, joined = false, pending, lastReceived = 0;

// Only commands that end in an acknowledgement or an error have a deadline and
// `busy` retries; replies such as `table.search` answer with their own type.
const RECOVERABLE = new Set(['resources.command', 'actors.command', 'tokens.command',
  'maps.command', 'journals.command', 'dice.roll', 'chat.say']);
// The error reply of each command, as consumers.py BUSY_REPLIES sends it.
const ERROR_REPLIES = {'resources.command': 'resources.error', 'actors.command': 'actors.error',
  'tokens.command': 'tokens.error', 'maps.command': 'maps.error', 'journals.command': 'journals.error',
  'dice.roll': 'dice.error', 'chat.say': 'error'};
const TOO_LARGE_MESSAGE = 'This change is too large to send to the table.';
// Close code for a frame over the server's limits (consumers.py TOO_LARGE).
const TOO_LARGE = 4413;
// Frame limits announced in table.joined (consumers.py message_limits).
let limits = null;
const projections = createProjectionState();
const frames = createFrameAssembler();
// Large projections kept between visits; must match consumers.py CACHED_RESOURCES.
const CACHED_RESOURCES = new Set(['compendiums']);
const resourceCache = createResourceCache(indexedResourceStorage(), `${tableId}:${root.dataset.profileId || ''}:`);
const recovery = createCommandRecovery({send, fail: () => {
  joined = false;
  recovery.clear();
  socket?.close(4000, 'command deadline');
}});

function status(presence) {
  mergePatch({_presence: presence});
  if (presence !== 'seated') {
    mergePatch({_onlineCount: 0});
    if (roster) roster.innerHTML = emptyRoster;
  }
}
function send(type, payload = {}) {
  if (!joined || socket?.readyState !== WebSocket.OPEN) return false;
  const text = JSON.stringify({type, payload: {tableId, ...payload}});
  if (tooLarge(type, text)) {
    // The server would close the socket, and reconnecting would send it again.
    refuseTooLarge(type, payload);
    return true;
  }
  socket.send(text);
  if (RECOVERABLE.has(type)) recovery.sent(type, payload);
  return true;
}
function tooLarge(type, text) {
  if (!limits) return false;
  const limit = limits.largeFrameTypes?.includes(type) ? limits.messageBytes : limits.smallFrameBytes;
  // A UTF-16 code unit never takes more than three UTF-8 bytes.
  return Number.isFinite(limit) && text.length * 3 > limit && new TextEncoder().encode(text).length > limit;
}
// Answer a command the page could not send as the server answers a failed one.
function refuseTooLarge(type, payload) {
  const reply = ERROR_REPLIES[type];
  if (!reply) return;
  receive({data: JSON.stringify({type: reply, payload: {
    requestId: payload.requestId, code: 'too_large', message: TOO_LARGE_MESSAGE,
    ...(type === 'resources.command' ? {module: payload.module} : {}),
  }})});
}
// After a TOO_LARGE close the page cannot tell which queued command was refused:
// none is sent again, so reconnecting cannot repeat the close.
function refuseQueued() {
  const refused = () => Object.assign(new Error(TOO_LARGE_MESSAGE), {code: 'too_large'});
  for (const commands of [resourceCommands, mapCommands, journalCommands, tableCommands, rolls]) {
    for (const command of commands.values()) command.reject(refused());
    commands.clear();
  }
  if (pending) {
    pending = undefined;
    mergePatch({_chatPending: false, _chatError: TOO_LARGE_MESSAGE});
  }
}
// A cached module first reads its stored copy, so the request names the copy's digest.
function syncResource(module) {
  const subscription = tableSubscriptions.get(module);
  if (!CACHED_RESOURCES.has(module)) return send('resources.sync', {module, ...subscription});
  const current = socket;
  void resourceCache.load(module).then(() => {
    // A newer connection or subscription sends its own request.
    if (socket !== current || tableSubscriptions.get(module) !== subscription) return;
    const cached = resourceCache.digest(module);
    send('resources.sync', {module, ...subscription, ...(cached ? {cached} : {})});
  });
  return true;
}
function renderMessages(entries, live = false) {
  const pinned = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
  for (const message of entries) {
    if (message.deleted && message.tableId === tableId) { messages.delete(message.id); continue; }
    if ((!message.sceneId || !chatMapId || message.sceneId === chatMapId) && message.tableId === tableId && /^\d+$/.test(message.id) && typeof message.html === 'string') {
      messages.set(message.id, message);
      if (rollSound(message, live)) playTableSound('dice-roll');
    }
  }
  const ordered = [...messages.values()].sort((a,b) => Number(a.id)-Number(b.id)).slice(-100);
  const retained = new Set(ordered.map(m => m.id));
  for (const id of messages.keys()) if (!retained.has(id)) messages.delete(id);
  for (const node of [...log.children]) if (!retained.has(node.dataset.messageId)) { messageHidden(node.dataset.messageId); node.remove(); }
  for (const entry of ordered) {
    if (!log.querySelector(`[data-message-id="${entry.id}"]`)) {
      const template = document.createElement('template');
      // This is a Jinja2 fragment from our authenticated socket, never raw message text.
      template.innerHTML = entry.html;
      const element = template.content.firstElementChild;
      if (element?.dataset.messageId === entry.id) {
        // Chat fragments are shared across recipients; localize only marked interface text.
        for (const node of element.querySelectorAll('[data-roll-text]')) node.textContent = t(node.dataset.rollText);
        for (const node of element.querySelectorAll('[data-roll-title]')) node.title = t(node.dataset.rollTitle);
        const next = [...log.children].find(n => Number(n.dataset.messageId) > Number(entry.id));
        if (root.dataset.role === 'gm') {
          const remove = document.createElement('button');
          remove.type = 'button'; remove.className = 'chat-message-delete';
          remove.setAttribute('aria-label', t('Delete message')); remove.title = t('Delete message');
          remove.textContent = '×';
          remove.addEventListener('click', () => moderate('chat.delete', {messageId: entry.id}));
          element.append(remove);
        }
        log.insertBefore(element, next || null);
        messageShown(entry, element, live);
      }
    }
  }
  mergePatch({_hasChat: ordered.length > 0});
  if (pinned) requestAnimationFrame(() => { log.scrollTop = log.scrollHeight; });
}
function receive(event) {
  let message;
  try { message = JSON.parse(event.data); } catch { return; }
  if (message?.type === 'frame.part') {
    lastReceived = Date.now();
    const text = frames.add(message.payload);
    if (text === null) return;
    try { message = JSON.parse(text); } catch { return; }
  }
  const {type} = message;
  let payload = message.payload || {};
  if (payload.tableId && payload.tableId !== tableId) return;
  lastReceived = Date.now();
  if (type === 'error' || type.endsWith('.error')) {
    if (['busy', 'roll_in_progress'].includes(payload.code) && recovery.retry(payload.requestId)) return;
    recovery.complete(payload.requestId || (type === 'error' ? pending?.requestId : undefined));
  } else if (type.endsWith('.ack')) recovery.complete(payload.requestId);
  if (type === 'resources.state' && CACHED_RESOURCES.has(payload.module)) {
    const cached = resourceCache.receive(payload);
    // This page lacks the copy the server expected: ask for the projection whole.
    if (!cached) { syncResource(payload.module); return; }
    payload = cached;
  }
  const complete = projections.receive(type, payload);
  if (!complete) {
    if (type === 'tokens.state') send('tokens.sync', {mapId: payload.mapId});
    else if (type === 'live.state') send('api.watch');
    else if (type === 'resources.state') send('resources.sync', {
      module: payload.module, ...(tableSubscriptions.get(payload.module) || {sceneId: payload.sceneId}),
    });
    else send('maps.layers', {mapId: payload.sceneId});
    return;
  }
  payload = complete;
  window.dispatchEvent(new CustomEvent('gravewright:api-event', { detail: { type, payload: { ...payload, tableId } } }));
  if (type === 'table.joined') {
    joined = true;
    limits = payload.limits || null;
    serverClock(payload.serverTime);
    retry = 500;
    status('seated');
    // Restore the scene before directory, chat and optional module subscriptions.
    mapsSubscribed ||= !!window.gravewrightMaps && !!document.getElementById('maps-panel');
    if(mapsSubscribed) send('maps.sync');
    if(actorsSubscribed)send('actors.sync');
    if(journalsSubscribed)send('journals.sync');
    send('api.watch');
    send('chat.sync', {mapId:chatMapId});
    if(tokenMapId)send('tokens.sync',{mapId:tokenMapId});
    for(const c of resourceCommands.values())send(c.area+'.command',c.payload);
    if(mapLayerId) send('maps.layers',{mapId:mapLayerId});
    if(streamRegion)send('scene.viewport',streamRegion);
    for(const command of mapCommands.values()) send('maps.command',command.payload);
    for (const command of journalCommands.values()) send('journals.command', command.payload);
    if(contentReady())for(const module of tableSubscriptions.keys())syncResource(module);
    for(const command of tableCommands.values())send('resources.command',command.payload);
    window.dispatchEvent(new Event('gravewright:connected'));
    if (pending) send('chat.say', pending);
    for (const roll of rolls.values()) send('dice.roll', roll.payload);
  } else if (type === 'session.ping') {
    send('session.pong');
  } else if (type === 'live.state') {
    liveReceived(payload);
  } else if (type === 'table.presence') {
    mergePatch({_onlineCount: payload.members.length});
    if (roster && typeof payload.html === 'string') {
      roster.innerHTML = payload.html;
      // One broadcast serves every member, so each page names the roles itself.
      for (const role of roster.querySelectorAll('.game-roster__member small, .game-roster__empty')) role.textContent = t(role.textContent);
    }
      window.dispatchEvent(new CustomEvent('gravewright:presence', {detail:payload}));
  } else if (type === 'chat.history') {
    for (const id of messages.keys()) messageHidden(id);
    messages.clear(); log.replaceChildren(); renderMessages(payload.messages || []);
  } else if (type === 'chat.message') {
    renderMessages([payload], true);
  } else if (type === 'chat.ack') {
    renderMessages([payload.message]);
    if (pending?.requestId === payload.requestId) {
      if (getPath('_chatDraft') === pending.text) mergePatch({_chatDraft: ''});
      pending = undefined;
      mergePatch({_chatPending: false, _chatError: ''});
    }
  } else if (type === 'scene.viewport.ready') {
    if (streamRegion && payload.region?.generation === streamRegion.generation && payload.region?.mapId === streamRegion.mapId)
      window.dispatchEvent(new CustomEvent('gravewright:'+type,{detail:payload}));
  } else if (['actors.state','tokens.state','tokens.sight','token.drag','handout.presented','modules.updated'].includes(type)) {
    if(type==='actors.state')contentStates.set('actors',payload);
    window.dispatchEvent(new CustomEvent('gravewright:'+type,{detail:payload}));
  } else if (['actors.ack','tokens.ack','actors.error','tokens.error'].includes(type)) {
    const c=resourceCommands.get(payload.requestId);
    if(c){resourceCommands.delete(payload.requestId);if(type.endsWith('.ack'))c.resolve(payload.result);else c.reject(Object.assign(new Error(payload.message),{code:payload.code}));}
  } else if (['lobby.state', 'table.search', 'table.tool_error'].includes(type)) {
    window.dispatchEvent(new CustomEvent('gravewright:'+type,{detail:payload}));
  } else if (['zone.entered','zone.left','zone.crossed'].includes(type)) {
    window.dispatchEvent(new CustomEvent('gravewright:'+type,{detail:payload}));
  } else if (type === 'resources.state') {
    if(payload.module==='items')contentStates.set('items',payload.state);
    window.dispatchEvent(new CustomEvent('gravewright:resources',{detail:payload}));
  } else if (type === 'resources.ack' || type === 'resources.error') {
    const command=tableCommands.get(payload.requestId);
    if(command){tableCommands.delete(payload.requestId);if(type==='resources.ack')command.resolve(payload.result);else command.reject(Object.assign(new Error(payload.message),{code:payload.code}));}
  } else if (type === 'maps.layers') {
    window.dispatchEvent(new CustomEvent('gravewright:map-layers',{detail:payload}));
  } else if (type === 'maps.hexes') {
    window.dispatchEvent(new CustomEvent('gravewright:map-hexes',{detail:payload}));
  } else if (type === 'maps.ping') {
    window.dispatchEvent(new CustomEvent('gravewright:map-ping',{detail:payload}));
  } else if (type === 'maps.cursor') {
    window.dispatchEvent(new CustomEvent('gravewright:map-cursor',{detail:payload}));
  } else if (type === 'maps.state') {
    window.dispatchEvent(new CustomEvent('gravewright:maps', {detail:payload}));
  } else if (type === 'maps.ack' || type === 'maps.error') {
    const command = mapCommands.get(payload.requestId);
    if (command) {
      mapCommands.delete(payload.requestId);
      if (type === 'maps.ack') command.resolve(payload.result);
      else command.reject(Object.assign(new Error(payload.message), {code:payload.code}));
    }
  } else if (type === 'journals.state') {
    contentStates.set('journals',payload);
    window.dispatchEvent(new CustomEvent('gravewright:journals', {detail:payload}));
  } else if (type === 'journals.ack' || type === 'journals.error') {
    const command = journalCommands.get(payload.requestId);
    if (command) {
      journalCommands.delete(payload.requestId);
      if (type === 'journals.ack') command.resolve(payload.result);
      else command.reject(Object.assign(new Error(payload.message), {code:payload.code}));
    }
  } else if (type === 'dice.ack') {
    renderMessages([payload.message], true);
    const roll = rolls.get(payload.requestId);
    if (roll) { rolls.delete(payload.requestId); roll.resolve(payload.message); }
  } else if (type === 'dice.error') {
    const roll = rolls.get(payload.requestId);
    if (roll && payload.code !== 'roll_in_progress') { rolls.delete(payload.requestId); roll.reject(new Error(payload.message)); }
  } else if (type === 'error') {
    const errors = {
      gm_required: 'Only the GM can remove chat messages.',
      invalid_chat_command: 'Choose a command from the / menu.',
      invalid_whisper_target: 'Choose a participant: /w Name message.',
      invalid_scene: 'The scene is no longer available.',
      invalid_message: 'Enter a message between 1 and 2000 characters.',
      too_many_messages: 'Too many messages. Please wait a moment and try again.',
      not_a_member: 'You no longer have access to this table.',
      too_large: TOO_LARGE_MESSAGE,
    };
    mergePatch({_chatError: errors[payload.code] || 'Could not send the message. Please try again.'});
    if (!payload.requestId || payload.requestId === pending?.requestId) {
      pending = undefined;
      mergePatch({_chatPending: false});
    }
  }
}
function connect() {
  if (stopping) return;
  clearTimeout(retryTimer);
  recovery.clear();
  projections.clear();
  frames.clear();
  status('connecting');
  joined = false;
  const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const current = new WebSocket(`${protocol}//${location.host}/ws/tables/${tableId}/`);
  socket = current;
  lastReceived = Date.now();
  current.addEventListener('message', event => { if (socket === current) receive(event); });
  current.addEventListener('error', () => {}); // close owns retry and status.
  current.addEventListener('close', event => {
    if (socket !== current) return;
    recovery.clear();
    projections.clear();
    frames.clear();
    joined = false;
    status('offline');
      window.dispatchEvent(new Event('gravewright:disconnected'));
    clearInterval(watchdog);
    if (!stopping && ![4401,4403].includes(event.code)) {
      if (event.code === TOO_LARGE) refuseQueued();
      retryTimer = setTimeout(connect, retry);
      retry = Math.min(retry * 2, 10000);
    } else if (!stopping) {
      pending = undefined;
      clearContent();
      mergePatch({_chatPending: false, _chatError: 'You no longer have access to this table.'});
      for (const roll of rolls.values()) roll.reject(new Error('You no longer have access to this table.'));
      rolls.clear();
      for (const command of journalCommands.values()) command.reject(new Error('You no longer have access to this table.'));
      journalCommands.clear();
      for(const command of mapCommands.values()) command.reject(new Error('You no longer have access to this table.'));
      mapCommands.clear();
      for(const c of resourceCommands.values())c.reject(new Error('You no longer have access to this table.'));resourceCommands.clear();
      for(const command of tableCommands.values())command.reject(new Error('Access revoked.'));tableCommands.clear();
      window.dispatchEvent(new Event('gravewright:access-revoked'));
    }
  });
  clearInterval(watchdog);
  watchdog = setInterval(() => {
    if (Date.now() - lastReceived > 20000) current.close(4000, 'heartbeat timeout');
  }, 5000);
}
window.gravewrightRealtime = {
  initialContent,
  // What this page already received for a scene; modules get it instead of a new read.
  projection: (domain, sceneId) => projections.read(domain, sceneId),
  subscribeModule(module,sceneId=null,previewTokenId=null){
    const subscription={sceneId,previewTokenId},previous=tableSubscriptions.get(module);
    if(previous?.sceneId===sceneId&&previous?.previewTokenId===previewTokenId)return;
    tableSubscriptions.set(module,subscription);
    projections.forgetResource(module);
    projections.awaiting(module);
    if(contentReady())syncResource(module);
  },
  moduleCommand(module,action,data={}){
    if(getPath('_presence')!=='seated')return Promise.reject(new Error('Connect before saving.'));
    const requestId=crypto.randomUUID(),payload={module,action,data,requestId};
    return new Promise((resolve,reject)=>{tableCommands.set(requestId,{payload,resolve,reject});if(!send('resources.command',payload)){tableCommands.delete(requestId);reject(new Error('Connect before saving.'));}});
  },
  tableTool(type, payload = {}) { return send(type, payload); },
  chatScope(mapId) {chatMapId=mapId || null; send('chat.sync',{mapId:chatMapId});},
  sceneViewport(region, signals = {}) {
    if (!streamRegion || Object.keys(region).some(key => region[key] !== streamRegion[key]))
      streamRegion = {...region, generation: ++streamGeneration};
    send('scene.viewport', {...streamRegion, ...signals});
  },
  stopViewport() {streamRegion = undefined; send('scene.viewport.stop');},
  actorsSubscribe(refresh=false){if(!actorsSubscribed||refresh){actorsSubscribed=true;send('actors.sync');}},
  tokensSubscribe(mapId){tokenMapId=mapId;projections.awaiting('tokens');send('tokens.sync',{mapId});},
  tokenDrag(payload){send('token.drag',payload);},
  resourceCommand(area,action,data){
    if(getPath('_presence')!=='seated')return Promise.reject(new Error('Connect to the table before saving.'));
    const requestId=crypto.randomUUID(),payload={action,data,requestId};
    return new Promise((resolve,reject)=>{resourceCommands.set(requestId,{area,payload,resolve,reject});if(!send(area+'.command',payload)){resourceCommands.delete(requestId);reject(new Error('Connect to the table before saving.'));}});
  },
  mapLayers(mapId) { mapLayerId=mapId;projections.awaiting('maps.layers');send('maps.layers',{mapId}); },
  mapPing(payload) { send('maps.ping',payload); },
  mapCursor(payload) { return send('maps.cursor',payload); },
  mapsSubscribe() { if(!mapsSubscribed){mapsSubscribed = true; send('maps.sync');} },
  mapCommand(action, data) {
    if (getPath('_presence') !== 'seated') return Promise.reject(new Error('Connect to the table before saving.'));
    const requestId = crypto.randomUUID();
    return new Promise((resolve,reject) => {
      const payload = {action,data:{...data},requestId};
      mapCommands.set(requestId,{payload,resolve,reject});
      if (!send('maps.command',payload)) {
        mapCommands.delete(requestId);reject(new Error('Connect to the table before saving.'));
      }
    });
  },
  journalsSubscribe() { if(!journalsSubscribed){journalsSubscribed = true; send('journals.sync');} },
  journalCommand(action, data) {
    if (getPath('_presence') !== 'seated') return Promise.reject(new Error('Connect to the table before saving.'));
    const requestId = crypto.randomUUID();
    return new Promise((resolve,reject) => {
      const payload = {action,data:{...data,mapId:chatMapId},requestId};
      journalCommands.set(requestId,{payload,resolve,reject});
      if (!send('journals.command',payload)) {
        journalCommands.delete(requestId);reject(new Error('Connect to the table before saving.'));
      }
    });
  },
  roll(payload, {requestId = crypto.randomUUID(), mapId = chatMapId} = {}) {
    if (getPath('_presence') !== 'seated') return Promise.reject(new Error('Connect to the table before rolling.'));
    if (rolls.size) return Promise.reject(new Error('A roll is already in progress.'));
    return new Promise((resolve, reject) => {
      rolls.set(requestId, {payload: {...payload, mapId, requestId}, resolve, reject});
      if (!send('dice.roll', {...payload, mapId, requestId})) {
        rolls.delete(requestId); reject(new Error('Connect to the table before rolling.'));
      }
    });
  },
  say(text) {
    if (pending || getPath('_chatPending') || getPath('_presence') !== 'seated' || typeof text !== 'string' || !text.trim()) return;
    const command = text.trim().match(/^\/(roll|r|rs|gmroll)\s+([\s\S]+)$/i);
    if (command) {
      const kind = command[1].toLowerCase(), sceneRoll = kind === 'rs', gmRoll = kind === 'gmroll';
      mergePatch({_chatPending: true, _chatError: ''});
      this.roll({expression: command[2], visibility: gmRoll ? 'gm' : 'public',
        ...(!gmRoll ? {scope: sceneRoll ? 'scene' : 'campaign'} : {})},
        {mapId: sceneRoll || gmRoll ? chatMapId : null})
        .then(() => { if (getPath('_chatDraft')===text) mergePatch({_chatDraft:''}); })
        .catch(error => mergePatch({_chatError: error.message}))
        .finally(() => mergePatch({_chatPending:false}));
      return;
    }
    // A module's command runs in this browser and is never sent as a message.
    const ran = runCommand(text);
    if (ran) {
      mergePatch({_chatDraft: '', _chatError: ''});
      ran.catch(error => mergePatch({_chatError: error.message}));
      return;
    }
    pending = {text, mapId:chatMapId, requestId: crypto.randomUUID()};
    mergePatch({_chatPending: true, _chatError: ''});
    if (!send('chat.say', pending)) { pending = undefined; mergePatch({_chatPending: false}); }
  },
  toggleChat() {
    if (popup && !popup.closed) { popup.focus(); return; }
    mergePatch({_chatOpen: !getPath('_chatOpen'), _chatMinimized: false});
    if (getPath('_chatOpen')) requestAnimationFrame(() => { log.scrollTop = log.scrollHeight; });
  },
  closeChat() {
    window.gravewrightDice?.close();
    if (detached) { window.close(); return; }
    popup?.close();
    mergePatch({_chatOpen: false, _chatMinimized: false, _chatDetached: false});
  },
  detach() {
    if (popup && !popup.closed) { popup.focus(); return; }
    popup = openDetachedWindow({url:`/game/${tableId}/chat`,width:420,height:760});
    if (!popup) return;
    mergePatch({_chatDetached: true});
    clearInterval(popupTimer);
    popupTimer = setInterval(() => {
      if (popup.closed) { clearInterval(popupTimer); popup = undefined; mergePatch({_chatDetached: false}); }
    }, 300);
  },
};
if (detached) document.body.classList.add('game-detached');
document.addEventListener('click', event => {
  if (!event.target.closest('.game-menubar__roster')) mergePatch({_roster: false});
});
window.addEventListener('pagehide', () => {
  stopping = true;
  moderationModal?.close(true);
  recovery.clear();
  projections.clear();
  frames.clear();
  clearTimeout(retryTimer); clearInterval(watchdog); clearInterval(popupTimer);
  socket?.close(1000, 'left table'); popup?.close();
});
window.addEventListener('pageshow', event => { if (event.persisted) { stopping = false; connect(); } });
afterContentReady(() => {
  for(const module of tableSubscriptions.keys())syncResource(module);
});
connect();

function moderate(type, payload = {}) {
  if (root.dataset.role !== 'gm') return;
  if (moderationModal) { moderationModal.focus(); return; }
  const all = type === 'chat.clear';
  moderationModal = confirmRemoval({
    title: all ? 'Clear chat history' : 'Delete message',
    text: all ? 'Delete all messages from this campaign, including other scenes? This cannot be undone.'
      : 'Delete this message for everyone? This cannot be undone.',
    submitLabel: all ? 'Delete all messages' : 'Delete message',
    action() {
      if (root.dataset.role !== 'gm' || !send(type, payload)) {
        throw new Error(t('Connect to the table before deleting messages.'));
      }
    },
  });
  moderationModal?.addEventListener('close', () => { moderationModal = undefined; }, {once: true});
}
root.querySelector('[data-chat-clear]')?.addEventListener('click', () => moderate('chat.clear'));
const composer = document.querySelector('#chat-form textarea');
if (composer && root.dataset.role !== 'streamer') {
  const menu = document.createElement('div');
  menu.className = 'chat-command-menu'; menu.hidden = true;
  menu.setAttribute('role', 'listbox'); menu.id = 'chat-command-menu';
  menu.setAttribute('aria-label', t('Chat commands'));
  composer.setAttribute('aria-controls', menu.id);
  composer.setAttribute('aria-autocomplete', 'list');
  composer.before(menu);
  const commands = [
    ['/roll', 'Roll for the campaign · /roll 2d6+1'],
    ['/rs', 'Roll for the current scene · /rs 2d6+1'], ['/gmroll', 'Roll to GM · /gmroll 2d6'],
    ['/w', 'Whisper · /w Name message'], ['/me', 'Describe an action'],
    ['/gm', 'Send a message to the GM'],
  ];
  let selected = 0, matches = [];
  function hide() { menu.hidden = true; composer.removeAttribute('aria-activedescendant'); }
  function highlight() {
    [...menu.children].forEach((button, index) => button.setAttribute('aria-selected', String(index === selected)));
    composer.setAttribute('aria-activedescendant', `chat-command-${selected}`);
  }
  function choose(index) {
    const value = matches[index][0] + ' ';
    composer.value = value; mergePatch({_chatDraft: value}); hide(); composer.focus();
    composer.setSelectionRange(value.length, value.length);
  }
  composer.addEventListener('input', () => {
    const value = composer.value;
    matches = /^\/\S*$/.test(value) ? [...commands, ...commandChoices()].filter(([token]) => token.startsWith(value.toLowerCase())) : [];
    menu.replaceChildren(); selected = 0;
    if (!matches.length) { hide(); return; }
    matches.forEach(([token, description], index) => {
      const button = document.createElement('button'); button.type = 'button';
      button.id = `chat-command-${index}`; button.setAttribute('role', 'option');
      const title = document.createElement('strong'), detail = document.createElement('span');
      title.textContent = token; detail.textContent = t(description); button.append(title, detail);
      button.addEventListener('mousedown', event => event.preventDefault());
      button.addEventListener('click', () => choose(index)); menu.append(button);
    });
    menu.hidden = false; highlight();
  });
  composer.addEventListener('keydown', event => {
    if (menu.hidden || event.isComposing) return;
    if (['ArrowDown', 'ArrowUp', 'Enter', 'Tab', 'Escape'].includes(event.key)) {
      event.preventDefault(); event.stopImmediatePropagation();
      if (event.key === 'Escape') hide();
      else if (event.key === 'Enter' || event.key === 'Tab') choose(selected);
      else { selected = (selected + (event.key === 'ArrowDown' ? 1 : -1) + matches.length) % matches.length; highlight(); }
    }
  }, true);
  composer.addEventListener('blur', hide);
}
