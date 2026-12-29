import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import vm from 'node:vm';
import { webcrypto } from 'node:crypto';

const source = await readFile(new URL('../../gravewright/web/static/gravewright_web/plain-http.js', import.meta.url), 'utf8');

function load({ crypto, navigator = {} }) {
  vm.runInNewContext(source, { crypto, navigator, DOMException, Uint8Array, ArrayBuffer });
  return { crypto, navigator };
}
const insecure = () => load({ crypto: { getRandomValues: bytes => webcrypto.getRandomValues(bytes) } });
const hex = buffer => Buffer.from(buffer).toString('hex');

test('identifiers are distinct version 4 UUIDs', () => {
  const { crypto } = insecure(), values = Array.from({ length: 500 }, () => crypto.randomUUID());
  for (const value of values) assert.match(value, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  assert.equal(new Set(values).size, values.length);
});

test('SHA-256 matches the native digest across block boundaries', async () => {
  const { crypto } = insecure();
  for (const length of [0, 1, 3, 55, 56, 63, 64, 65, 119, 120, 1000, 70001]) {
    const data = Uint8Array.from({ length }, (_, i) => i * 31 + length);
    assert.equal(hex(await crypto.subtle.digest('SHA-256', data)), hex(await webcrypto.subtle.digest('SHA-256', data)), `${length} bytes`);
  }
  const view = new Uint8Array([9, 9, 1, 2, 3, 9]).subarray(2, 5);
  assert.equal(hex(await crypto.subtle.digest({ name: 'sha-256' }, view)), hex(await webcrypto.subtle.digest('SHA-256', view)));
  await assert.rejects(crypto.subtle.digest('SHA-1', view), { name: 'NotSupportedError' });
});

test('native implementations are kept', () => {
  const randomUUID = () => 'native', subtle = {}, clipboard = {};
  const { crypto, navigator } = load({ crypto: { randomUUID, subtle }, navigator: { clipboard } });
  assert.equal(crypto.randomUUID, randomUUID);
  assert.equal(crypto.subtle, subtle);
  assert.equal(navigator.clipboard, clipboard);
});
