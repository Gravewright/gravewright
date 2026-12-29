import { traders } from './model.js';

/** The characters this player can act with, and the control that chooses one of them. */
export function createCharacters({ api, t, node, authored, signal, report, sheets, changed }) {
  let actors = [], chosen = null;
  const available = () => traders(actors, sheets());
  const actor = () => available().find(row => row.id === chosen) || available()[0];
  const receive = state => { if (Array.isArray(state?.actors)) { actors = state.actors; changed(); } };
  window.addEventListener('gravewright:actors.state', event => receive(event.detail), { signal });
  function control(pick) {
    const select = authored(node('select'));
    select.setAttribute('aria-label', t('Character'));
    select.addEventListener('change', () => { chosen = select.value; pick(); });
    select._show = () => {
      const people = available(), key = people.map(row => `${row.id}:${row.name}`).join('\n');
      if (select._key !== key) { select._key = key; select.replaceChildren(...people.map(row => { const option = node('option', '', row.name); option.value = row.id; return option; })); }
      if (actor()) select.value = actor().id;
    };
    return select;
  }
  return {
    actor, available, control,
    payer: () => actor() ? { actorId: actor().id } : {},
    load() { if (!actors.length) void api.actors.state({}, { signal }).then(receive).catch(report); },
  };
}
