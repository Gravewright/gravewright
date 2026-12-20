import { ModuleError } from './lifetime.js';

/** A presentation mount can read its document but never issue a mutation. */
export function presentationCall(call, ticket) {
  return async (domain, method, payload, options = {}) => {
    if (domain === 'actors' && method === 'sheet' || domain === 'items' && method === 'state') {
      const result = await call('table', 'presentation', {ticket}, options);
      if (domain === 'actors' && result.kind === 'actor' && payload.id === result.view.id
          && (payload.tokenId || null) === (result.tokenId || null)) return result.view;
      if (domain === 'items' && result.kind === 'item') return {items:[result.view], folders:[], types:[], isGM:false};
      throw new ModuleError('not_found');
    }
    if (method === 'state' || domain === 'maps' && method === 'layers'
        || domain === 'compendiums' && method === 'read') return call(domain, method, payload, options);
    throw new ModuleError('permission_denied');
  };
}
