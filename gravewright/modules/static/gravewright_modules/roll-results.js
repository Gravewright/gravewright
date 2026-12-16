// Host-owned presentation snapshots for already-authorized chat messages.
// Weak keys keep removed cards and their data collectible after surface disposal.
const contexts = new WeakMap();
const presentations = new WeakMap();

export function bindRollResult(element, message) {
  if (!element || !message.roll) return;
  presentations.set(element, {
    native: [...element.children].map(node => [node, node.hidden]),
    replacements: new Set(),
  });
  contexts.set(element, structuredClone({
    messageId: message.id,
    sceneId: message.sceneId ?? null,
    author: message.from,
    visibility: message.visibility,
    createdAt: message.at,
    label: message.text ?? '',
    displayLabel: element.querySelector('.chat-roll-label')?.textContent ?? '',
    roll: message.roll,
  }));
}

export function rollResultContext(element) {
  const context = contexts.get(element);
  return context ? structuredClone(context) : undefined;
}

// Host-page and installed-package renderers may coexist. The default stays
// hidden until every replacement has released its own visibility claim.
export function setRollResultVisible(element, owner, visible) {
  const presentation = presentations.get(element);
  if (!presentation) return false;
  if (visible) presentation.replacements.delete(owner);
  else presentation.replacements.add(owner);
  for (const [node, hidden] of presentation.native) {
    node.hidden = presentation.replacements.size > 0 || hidden;
  }
  return true;
}
