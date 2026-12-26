import { createTranslator } from '/static/gravewright_modules/i18n.js';
import { mountModal } from '/static/gravewright_table/modal.js';

const GROUPS = [
  ['stops', 'Stops working', 'Stop: {count}'],
  ['may', 'May stop', 'May stop: {count}'],
  ['changes', 'Changes', 'Change: {count}'],
];
const AREAS = {modules: 'Modules', campaign: 'Campaign', game: 'Game', settings: 'Settings'};
const MISSING = {
  unpublished: 'Version {version} did not publish the list of changes.',
  offline: 'No connection to GitHub.',
  unavailable: 'The list of changes of version {version} could not be downloaded.',
  invalid: 'The list of changes of version {version} is invalid.',
};

/** Pick the reader's language, then its base language, then English. */
export function localized(text, locale) {
  return text[locale] ?? text[String(locale).split('-')[0]] ?? text.en;
}

function sentence(item, t) {
  const {name, version} = item;
  if (item.kind === 'texts') return item.count === 1
    ? t('{name} {version}: 1 text stays in English.', {name, version})
    : t('{name} {version}: {count} texts stay in English.', {name, version, count: item.count});
  if (item.kind !== 'api') return t('{name} {version} stops working.', {name, version});
  const removed = item.state === 'removed';
  if (item.apis.length === 1) return t(removed
    ? '{name} {version} uses {api}, removed in {release}.'
    : '{name} {version} uses {api}, changed in {release}.',
  {name, version, api: item.apis[0].name, release: item.apis[0].version});
  return t(removed ? '{name} {version} uses removed APIs: {api}.' : '{name} {version} uses changed APIs: {api}.',
    {name, version, api: item.apis.map(api => `${api.name} (${api.version})`).join(', ')});
}

export function tablesText(tables, t) {
  return tables.length ? t('Active in: {tables}.', {tables: tables.join(', ')}) : t('Not active in any table.');
}

function newer(item, group, t) {
  // Accepting the new SDK proves compatibility only for a package that stops for it.
  const compatible = group === 'stops';
  if (item.newer === undefined) return t('Marketplace unavailable');
  if (item.newer === null) return t(compatible ? 'No compatible version' : 'No newer version');
  return t(compatible ? 'Compatible version: {version}' : 'Newer version: {version}', {version: item.newer});
}

/** Turn the server's analysis into plain text, ready for textContent. */
export function describeImpact(impact, {t, locale}) {
  const groups = GROUPS.map(([key, title, total]) => ({
    key, title: t(title), total: t(total, {count: impact[key].length}),
    items: impact[key].map(item => item.kind === 'change'
      ? {label: t(AREAS[item.area]), text: localized(item.text, locale)}
      : {text: `${sentence(item, t)} ${tablesText(item.tables, t)}`, note: newer(item, key, t)}),
  })).filter(group => group.items.length);
  const missing = [...new Set(impact.missing.map(({version, reason}) => t(MISSING[reason] ?? MISSING.unpublished, {version})))];
  const summary = groups.length ? groups.map(group => group.total).join(' · ')
    : missing.length ? '' : t('No installed module is affected.');
  return {summary, groups, missing};
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function groupSection(group) {
  const section = element('section', `gw-update-impact__group gw-update-impact__group--${group.key}`);
  const heading = element('h4', '', group.title);
  heading.append(element('span', '', String(group.items.length)));
  const list = element('ul');
  for (const item of group.items) {
    const row = element('li');
    if (item.label) row.append(element('b', '', item.label), ' ');
    row.append(element('span', '', item.text));
    if (item.note) row.append(element('small', '', item.note));
    list.append(row);
  }
  section.append(heading, list);
  return section;
}

export function renderImpact(host, impact, options) {
  const view = describeImpact(impact, options);
  host.replaceChildren(
    ...view.summary ? [element('h3', '', view.summary)] : [],
    ...view.missing.map(text => element('p', '', text)),
    ...view.groups.map(groupSection),
  );
}

function dialog(title, body, buttons) {
  const modal = element('section', 'gw-update-impact gw-update-impact--window');
  const header = element('header'), heading = element('h2', '', title);
  heading.id = 'update-impact-' + crypto.randomUUID();
  modal.setAttribute('aria-labelledby', heading.id);
  header.append(heading);
  const content = element('div', 'gw-update-impact__body');
  content.append(...body);
  const footer = element('footer');
  footer.append(...buttons);
  modal.append(header, content, footer);
  mountModal(modal);
  modal.parentElement.classList.add('gw-update-impact-overlay');
  return modal;
}

function button(text, primary = false) {
  const node = element('button', 'gw-button' + (primary ? ' gw-button--primary' : ''), text);
  node.type = 'button';
  return node;
}

/** Ask before an update that stops something. Resolves to true to install. */
export function confirmImpact(impact, {t, locale, currentVersion, version}) {
  const stops = describeImpact(impact, {t, locale}).groups.find(group => group.key === 'stops');
  return new Promise(resolve => {
    let accepted = false;
    const cancel = button(t('Cancel')), install = button(t('Install update'), true);
    const modal = dialog(t('Install version {version}', {version}), [
      groupSection(stops), element('p', '', t('A copy of version {version} is kept.', {version: currentVersion})),
    ], [cancel, install]);
    cancel.onclick = () => modal.close();
    install.onclick = () => { accepted = true; modal.close(); };
    modal.addEventListener('close', () => resolve(accepted), {once: true});
    cancel.focus();
  });
}

/** After an update, name what stopped; `seen` runs when the owner closes it. */
export function showStopped(modules, seen) {
  const t = createTranslator().t;
  const close = button(t('Close'), true);
  const modal = dialog(t('Stopped working'), [groupSection({
    key: 'stops', title: t('Stopped working'),
    items: modules.map(({name, version, tables}) => ({
      text: `${t('{name} {version} stopped working.', {name, version})} ${tablesText(tables, t)}`,
    })),
  })], [close]);
  close.onclick = () => modal.close();
  modal.addEventListener('close', seen, {once: true});
  close.focus();
  return modal;
}
