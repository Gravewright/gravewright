import { ApiError } from "./api-error.js";
import { FetchHttpTransport } from "./fetch-http-transport.js";
import { ApiError as ApiError2, TransportError } from "./api-error.js";
const TIMEOUT_MS = 1e4;
function configuredPath(metaName, fallback) {
  return globalThis.document?.querySelector(`meta[name="${metaName}"]`)?.content || fallback;
}
function backendPath(path) {
  return path.startsWith("/api") ? `${configuredPath("gravewright-backend-api", "/api")}${path.slice(4)}` : path;
}
class HttpClient {
  constructor(transport = new FetchHttpTransport(), scopeSignal) {
    this.transport = transport;
    this.scopeSignal = scopeSignal;
  }
  transport;
  scopeSignal;
  get(path, options = {}) {
    return this.#send({ method: "GET", path: backendPath(path), cache: options.cache, signal: options.signal ?? this.scopeSignal?.(), ...timing(options) });
  }
  post(path, body, options) {
    return this.#guarded("POST", path, body, options);
  }
  patch(path, body, options) {
    return this.#guarded("PATCH", path, body, options);
  }
  delete(path, body, options) {
    return this.#guarded("DELETE", path, body, options);
  }
  /**
   * Sends a form and reports how much of it has gone up. Nothing cuts an upload short: a large map
   * legitimately takes longer than any request ceiling worth setting.
   */
  async upload(path, form, onProgress, options = {}) {
    const signal = options.signal ?? this.scopeSignal?.();
    return this.#withToken(signal, (csrf) => this.#send({ method: "POST", path: backendPath(path), headers: csrf, body: form, onProgress, signal,
      ...(options.timeoutMs === undefined ? {} : timing(options)) }));
  }
  /** Download authenticated bytes without routing them through JSON decoding. */
  async download(path, options = {}) {
    const signal = options.signal ?? this.scopeSignal?.();
    signal?.throwIfAborted();
    const exchange = this.transport.request || ((...args) => globalThis.fetch(...args));
    const combined = options.timeoutMs == null ? signal
      : AbortSignal.any([AbortSignal.timeout(options.timeoutMs), ...(signal ? [signal] : [])]);
    const response = await exchange(backendPath(path), { method: 'GET', credentials: 'same-origin',
      cache: options.cache ?? 'no-store', signal: combined });
    if (!response.ok) throw failure(response.status, await response.text());
    const blob = options.onProgress ? await received(response, options.onProgress) : await response.blob();
    combined?.throwIfAborted();
    const disposition = response.headers.get('content-disposition') || '';
    let name = disposition.match(/filename="([^"\r\n]*)"/)?.[1] || 'download.bin';
    const encoded = disposition.match(/filename\*=utf-8''([^;]+)/i)?.[1];
    if (encoded) { try { name = decodeURIComponent(encoded); } catch { /* Keep the fallback filename. */ } }
    return { blob, name, contentType: blob.type, size: blob.size };
  }
  /** Every state change carries the CSRF token; the server refuses the ones that do not. */
  async #guarded(method, path, body, options = {}) {
    const signal = options.signal ?? this.scopeSignal?.();
    return this.#withToken(signal, (csrf) => this.#send({
      method,
      signal,
      path: backendPath(path),
      headers: body === void 0 ? csrf : { ...csrf, "content-type": "application/json" },
      body: body === void 0 ? void 0 : JSON.stringify(body),
      ...timing(options)
    }));
  }
  /**
   * One token serves every state change of this client: it stays valid until the session
   * rotates its CSRF secret (sign-in or sign-out). A refused token is read again once; the
   * refusal happens before the view runs, so repeating the request cannot repeat its effect.
   */
  #token;
  async #withToken(signal, send) {
    try {
      return await send(await this.#csrf(signal));
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 403 || error.code !== "invalid_csrf_token") throw error;
      this.#token = void 0;
      return send(await this.#csrf(signal));
    }
  }
  async #csrf(signal) {
    if (!this.#token) {
      // Only a completed read is kept, so one caller's cancellation never reaches another.
      const { token, header } = await this.#send({ method: "GET", path: configuredPath("gravewright-csrf-url", "/__gravewright/csrf"), timeoutMs: TIMEOUT_MS, signal });
      this.#token = { [header]: token };
    }
    return { ...this.#token };
  }
  async #send(request) {
    request.signal?.throwIfAborted();
    const reply = await this.transport.send(request);
    request.signal?.throwIfAborted();
    if (!reply.ok) throw failure(reply.status, reply.text);
    if (reply.status === 204 || reply.text === "") return void 0;
    return JSON.parse(reply.text);
  }
}
/** The body of a response, telling how much of it arrived. */
async function received(response, onProgress) {
  const type = response.headers.get('content-type') || '', total = Number(response.headers.get('content-length')) || 0, parts = [];
  let loaded = 0;
  if (response.body) for (const reader = response.body.getReader(); ;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value); loaded += value.length;
    if (total) onProgress({ loaded, total });
  }
  onProgress({ loaded, total: loaded });
  return new Blob(parts, { type });
}
function failure(status, body) {
  try {
    const payload = JSON.parse(body);
    const error = new ApiError(status, typeof payload?.error === 'string' ? payload.error : 'request_failed',
      typeof payload?.message === 'string' && payload.message ? payload.message : undefined);
    // The whole reply stays available, e.g. the field a validation error names.
    if (payload && typeof payload === 'object') error.details = payload;
    return error;
  } catch {
    return new ApiError(status, 'request_failed');
  }
}
function timing({ timeoutMs }) {
  if (timeoutMs === null) return {};
  return { timeoutMs: timeoutMs ?? TIMEOUT_MS };
}
export {
  ApiError2 as ApiError,
  HttpClient,
  TransportError
};
