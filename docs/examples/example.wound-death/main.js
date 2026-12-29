// This module's own rule: three conditions named "Wound" kill a token.
const WOUNDS = 3;
const LABEL = 'Died of wounds';

export default {
  setup(api) {
    // The server refuses players anyway; only the GM's browser applies the rule.
    if (api.me.role !== 'gm') return;
    let queue = Promise.resolve();

    const apply = async tokens => {
      const wounded = token => token.conditions.filter(row => row.label === 'Wound').length >= WOUNDS;
      const die = tokens.filter(token => wounded(token) && !token.deathMarker).map(token => token.id);
      // Clear only this module's marker, never one the GM placed by hand.
      const recover = tokens.filter(token => !wounded(token) && token.deathMarker?.label === LABEL).map(token => token.id);
      if (die.length) await api.tokens.deathMarker.set(die, { label: LABEL });
      if (recover.length) await api.tokens.deathMarker.clear(recover);
    };

    // Runs now, after each token change and on reconnection. It ends with the module.
    api.tokens.onChange(({ tokens }) => {
      queue = queue.then(() => apply(tokens)).catch(error => {
        if (error.code !== 'stale_context') console.error(error);
      });
    });
  },
};
