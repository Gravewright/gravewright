// Where the table meets module code. The table publishes here what it draws and asks
// here for the entries modules add; the module engine (workspace.js) answers. Neither
// side imports the other, and without modules every call below does nothing.

const menus = new Map(), commands = new Map();
const messages = new Map(), readers = new Set();
const followers = new Set();
let tokens = null;

/** Answers the entries modules add to one of the table's context menus. */
export function provideMenu(area, provider) {
  menus.set(area, provider);
  return () => { if (menus.get(area) === provider) menus.delete(area); };
}
/** [{ label, glyph, run, danger, disabled, dress }] for what was clicked; glyph is an element or null and dress styles the entry. */
export function moduleMenu(area, subject) {
  return menus.get(area)?.(subject) ?? [];
}

const COMMAND = /^\/([a-z][a-z0-9-]*)(?:\s+([\s\S]*))?$/i;
export const RESERVED_COMMANDS = new Set(['roll', 'r', 'rs', 'gmroll', 'w', 'gm', 'me']);
export function provideCommand(name, command) {
  commands.set(name, command);
  return () => { if (commands.get(name) === command) commands.delete(name); };
}
export const hasCommand = name => commands.has(name);
/** [[token, description]] for the composer's list, as the commands of the table. */
export const commandChoices = () => [...commands].map(([name, { label }]) => [`/${name}`, label]);
/** Runs a module's command; undefined when the text is not one. */
export function runCommand(text) {
  const match = COMMAND.exec(text.trim()), command = match && commands.get(match[1].toLowerCase());
  return command ? Promise.resolve().then(() => command.run({ text: (match[2] ?? '').trim() })) : undefined;
}

/** The chat reports each message it puts on or takes off the screen. */
export function messageShown(entry, element, live) {
  const shown = { entry, element };
  messages.set(entry.id, shown);
  for (const reader of readers) reader.shown(shown, live);
}
export function messageHidden(id) {
  const shown = messages.get(id);
  if (!shown) return;
  messages.delete(id);
  for (const reader of readers) reader.hidden(shown);
}
export function readMessages(reader) {
  readers.add(reader);
  for (const shown of messages.values()) reader.shown(shown, false);
  return () => readers.delete(reader);
}

/**
 * The board reports the tokens it draws, at every paint and camera move. `frame` is
 * { sceneId, rows, place, area }: place(row) answers the token's box on the board surface and
 * area(row) its box in map pixels.
 */
export function tokensDrawn(frame) {
  tokens = frame;
  for (const follower of followers) follower(frame);
}
export function followTokens(follower) {
  followers.add(follower);
  if (tokens) follower(tokens);
  return () => followers.delete(follower);
}

/** What modules share live, whole each time, and the server's clock for its expiry. */
let live = null, clock = 0;
const listeners = new Set();
export function liveReceived(state) {
  live = state;
  for (const listener of listeners) listener(state);
}
export function readLive(listener) {
  listeners.add(listener);
  if (live) listener(live);
  return () => listeners.delete(listener);
}
export function serverClock(now) { if (Number.isFinite(now)) clock = now - Date.now(); }
export const serverNow = () => Date.now() + clock;

/** Keyboard shortcuts modules suggest; Settings lists them beside the table's own. */
const shortcuts = new Set(), shortcutReaders = new Set();
const shortcutsChanged = () => { for (const reader of shortcutReaders) reader([...shortcuts]); };
export function provideShortcut(entry) {
  shortcuts.add(entry); shortcutsChanged();
  return () => { if (shortcuts.delete(entry)) shortcutsChanged(); };
}
export function readShortcuts(reader) {
  shortcutReaders.add(reader); reader([...shortcuts]);
  return () => shortcutReaders.delete(reader);
}

let isReady = false;
const waiting = new Set();
/** The table finished opening and the person is past its entry window. */
export function tableReady() {
  if (isReady) return;
  isReady = true;
  for (const run of [...waiting]) run();
  waiting.clear();
}
/** Runs once: after this turn when the table is already open. */
export function onTableReady(run) {
  let stopped = false;
  const once = () => { if (!stopped) { stopped = true; waiting.delete(once); run(); } };
  if (isReady) queueMicrotask(once); else waiting.add(once);
  return () => { stopped = true; waiting.delete(once); };
}
