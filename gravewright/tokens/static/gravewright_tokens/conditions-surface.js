// Conditions extensions receive only the server's visible token identity.
// Sheet contents remain behind the authorized actor/token API.
const contexts = new WeakMap();
export function projectTokenConditionsContext(token, sceneId) {
  if (!token || typeof token.id !== 'string' || !token.id || typeof sceneId !== 'string' || !sceneId || token.mapId !== sceneId) return null;
  // The server withholds the actor of a token whose name is masked for this member.
  const actorId = typeof token.actorId === 'string' && token.actorId ? token.actorId : null;
  const snapshot = Object.freeze({
    id: token.id, actorId, actorType: String(token.actorType || ''),
    name: String(token.name || ''), linkMode: token.linkMode === 'snapshot' ? 'snapshot' : 'linked',
    version: Number.isInteger(token.version) ? token.version : 0,
    canControl: token.canControl === true, canOpenSheet: token.canOpenSheet === true,
  });
  return Object.freeze({ sceneId, tokenId: token.id, actorId,
    actorType: snapshot.actorType, systemId: String(token.systemId || ''),
    canEdit: snapshot.canControl, token: snapshot });
}

export function tokenConditionsContext(element) { return contexts.get(element) || null; }

export function attachTokenConditionsSurfaces(editor, tokens, sceneId) {
  const roots = [];
  for (const token of tokens) {
    const context = projectTokenConditionsContext(token, sceneId);
    if (!context) continue;
    const root = editor.ownerDocument.createElement('section');
    root.dataset.tokenConditionsSurface = ''; root.dataset.sceneId = sceneId;
    contexts.set(root, context); roots.push(root);
    editor.insertBefore(root, editor.querySelector('form'));
  }
  const remove = editor.remove.bind(editor); let closed = false;
  const dispose = () => {
    if (closed) return;
    closed = true;
    for (const root of roots) {
      contexts.delete(root);
      root.dispatchEvent(new Event('gravewright:surface-close'));
    }
  };
  editor.addEventListener('close', dispose, {once:true});
  editor.remove = () => { dispose(); remove(); };
  return roots;
}
