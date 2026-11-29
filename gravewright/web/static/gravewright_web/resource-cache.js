// Browser copies of large table projections, kept between visits by
// gravewright_table/realtime-state.js createResourceCache. Each copy holds only what
// its member already received; the sign-in page deletes them all (signed-out.js).
const DATABASE = 'gravewright-resources';
const STORE = 'projections';
const RECENT = 'recent';
// Copies of the most recently changed tables stay; older ones are deleted.
const LIMIT = 8;

export function indexedResourceStorage(factory = globalThis.indexedDB) {
  if (!factory) return null;
  let opened;
  function database() {
    opened ??= new Promise((resolve, reject) => {
      const request = factory.open(DATABASE, 1);
      request.onupgradeneeded = () => request.result.createObjectStore(STORE);
      request.onsuccess = () => {
        const db = request.result;
        // Signing out in another tab deletes the database: let it proceed.
        db.onversionchange = () => { db.close(); opened = undefined; };
        resolve(db);
      };
      request.onerror = () => reject(request.error);
      request.onblocked = () => reject(new Error('The resource cache is open in an older page.'));
    }).catch(error => { opened = undefined; throw error; });
    return opened;
  }
  async function run(mode, work) {
    const db = await database();
    return new Promise((resolve, reject) => {
      const transaction = db.transaction(STORE, mode);
      const request = work(transaction.objectStore(STORE));
      transaction.oncomplete = () => resolve(request.result);
      transaction.onerror = transaction.onabort = () => reject(transaction.error);
    });
  }
  return {
    get: key => run('readonly', store => store.get(key)),
    set: (key, value) => run('readwrite', store => {
      const recent = store.get(RECENT);
      recent.onsuccess = () => {
        const keys = [key, ...(Array.isArray(recent.result) ? recent.result : []).filter(item => item !== key)];
        for (const old of keys.slice(LIMIT)) store.delete(old);
        store.put(keys.slice(0, LIMIT), RECENT);
      };
      return store.put(value, key);
    }),
  };
}

export function clearResourceCache(factory = globalThis.indexedDB) {
  return new Promise(resolve => {
    if (!factory) { resolve(false); return; }
    const request = factory.deleteDatabase(DATABASE);
    // A blocked deletion completes once open table pages close their connection.
    request.onsuccess = () => resolve(true);
    request.onerror = () => resolve(false);
  });
}
