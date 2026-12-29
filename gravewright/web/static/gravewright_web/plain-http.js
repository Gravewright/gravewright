// Browsers withhold these APIs from pages served over plain HTTP at any address
// other than localhost. Tables on a local network or a VPN are opened that way,
// so supply the parts the host and its packages use, before any of them loads.
(() => {
  const define = (target, name, value) => Object.defineProperty(target, name, { value, configurable: true, writable: true });

  if (!crypto.randomUUID) define(crypto, 'randomUUID', () => {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = bytes[6] & 0x0f | 0x40;
    bytes[8] = bytes[8] & 0x3f | 0x80;
    const hex = Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
    return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
  });

  // SHA-256 (FIPS 180-4). Its constants are the first 32 fractional bits of the
  // square and cube roots of the first primes.
  function sha256(input) {
    const primes = [];
    for (let n = 2; primes.length < 64; n++) if (primes.every(prime => n % prime)) primes.push(n);
    const fraction = value => (value - Math.floor(value)) * 2 ** 32 | 0;
    const constants = primes.map(prime => fraction(Math.cbrt(prime)));
    const hash = Int32Array.from(primes.slice(0, 8), prime => fraction(Math.sqrt(prime)));
    const padded = new Uint8Array(Math.ceil((input.length + 9) / 64) * 64), view = new DataView(padded.buffer);
    padded.set(input); padded[input.length] = 0x80;
    view.setUint32(padded.length - 8, Math.floor(input.length / 2 ** 29));
    view.setUint32(padded.length - 4, input.length << 3);
    const words = new Int32Array(64), rotate = (value, bits) => value >>> bits | value << 32 - bits;
    for (let offset = 0; offset < padded.length; offset += 64) {
      for (let i = 0; i < 64; i++) {
        if (i < 16) { words[i] = view.getInt32(offset + i * 4); continue; }
        const x = words[i - 15], y = words[i - 2];
        words[i] = words[i - 16] + (rotate(x, 7) ^ rotate(x, 18) ^ x >>> 3)
          + words[i - 7] + (rotate(y, 17) ^ rotate(y, 19) ^ y >>> 10);
      }
      let [a, b, c, d, e, f, g, h] = hash;
      for (let i = 0; i < 64; i++) {
        const first = h + (rotate(e, 6) ^ rotate(e, 11) ^ rotate(e, 25)) + (e & f ^ ~e & g) + constants[i] + words[i] | 0;
        const second = (rotate(a, 2) ^ rotate(a, 13) ^ rotate(a, 22)) + (a & b ^ a & c ^ b & c) | 0;
        h = g; g = f; f = e; e = d + first | 0; d = c; c = b; b = a; a = first + second | 0;
      }
      [a, b, c, d, e, f, g, h].forEach((value, i) => { hash[i] += value; });
    }
    const result = new DataView(new ArrayBuffer(32));
    hash.forEach((value, i) => result.setInt32(i * 4, value));
    return result.buffer;
  }

  if (!crypto.subtle) define(crypto, 'subtle', {
    async digest(algorithm, data) {
      if (String(algorithm?.name ?? algorithm).toUpperCase() !== 'SHA-256') {
        throw new DOMException('Only SHA-256 is available over plain HTTP.', 'NotSupportedError');
      }
      return sha256(ArrayBuffer.isView(data) ? new Uint8Array(data.buffer, data.byteOffset, data.byteLength) : new Uint8Array(data));
    },
  });

  if (!navigator.clipboard) define(navigator, 'clipboard', {
    async writeText(value) {
      // Copy through a selection, without moving focus out of the open window.
      const selection = document.getSelection(), focused = document.activeElement;
      const field = typeof focused?.selectionStart === 'number' ? [focused.selectionStart, focused.selectionEnd] : null;
      const ranges = Array.from({ length: selection.rangeCount }, (_, i) => selection.getRangeAt(i));
      const source = document.createElement('span');
      source.textContent = String(value) || ' ';
      source.setAttribute('aria-hidden', 'true'); source.setAttribute('translate', 'no');
      source.style.cssText = 'position:fixed;top:0;opacity:0;pointer-events:none;white-space:pre;user-select:text';
      let written = false;
      const copy = event => {
        event.clipboardData.setData('text/plain', String(value));
        event.preventDefault(); event.stopImmediatePropagation(); written = true;
      };
      window.addEventListener('copy', copy, true);
      document.body.append(source);
      try {
        selection.removeAllRanges();
        const range = document.createRange(); range.selectNodeContents(source); selection.addRange(range);
        written = document.execCommand('copy') && written;
      } finally {
        window.removeEventListener('copy', copy, true);
        source.remove(); selection.removeAllRanges();
        for (const range of ranges) selection.addRange(range);
        if (field) focused.setSelectionRange(...field);
      }
      if (!written) throw new DOMException('The browser refused to copy.', 'NotAllowedError');
    },
  });
})();
