import { ModuleError } from './lifetime.js';

// Small elements shared by everything the module API puts on screen.
const CATALOG = '/static/gravewright_web/vendor/rpg-icons/';
const CATALOG_NAME = /^(?:game-icons|comigo)\/(?:[A-Za-z0-9_-]+\/)?[A-Za-z0-9_-]+(?:\.svg)?$/;

export function make(doc, tag, attributes = {}, ...children) {
  const element = doc.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (value === undefined || value === false || value === null) continue;
    element.setAttribute(name, value === true ? '' : value);
  }
  element.append(...children);
  return element;
}

/** The address of a catalog icon ("game-icons/lorc/drama-masks") or of the package's own SVG. */
export function iconUrl(name, packageUrl) {
  if (typeof name !== 'string' || !name) throw new ModuleError('invalid_data', 'An icon is a catalog name or an SVG of the package.');
  if (CATALOG_NAME.test(name)) return `${CATALOG}${name.replace(/\.svg$/, '')}.svg`;
  if (!name.toLowerCase().endsWith('.svg') || !packageUrl) throw new ModuleError('invalid_data', `Unknown icon: ${name}`);
  return packageUrl(name);
}

/** An icon in the color of the control that holds it. */
export function iconElement(doc, url) {
  const icon = make(doc, 'span', { class: 'rpg-icon', 'aria-hidden': 'true' });
  icon.style.setProperty('--rpg-icon', `url("${url}")`);
  return icon;
}

let notice, timer;
/** What went wrong with an action this person asked for. */
export function showNotice(message, doc = document) {
  notice?.remove();
  clearTimeout(timer);
  notice = make(doc, 'p', { class: 'gw-module-notice', role: 'alert' }, String(message));
  notice.addEventListener('click', () => notice?.remove());
  doc.body.append(notice);
  timer = setTimeout(() => notice?.remove(), 8000);
}
