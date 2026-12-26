const placeholder = /(\{(?:[A-Za-z_][A-Za-z0-9_.]*|\d+)\})/;

/**
 * Look up text already shown on the page: the exact message first, then the message
 * with parameters that has the most fixed text. Otherwise "Version {version}" would
 * take part of a longer sentence that begins the same way.
 */
export function createMessages(messages) {
  const patterns = Object.entries(messages).filter(([key]) => placeholder.test(key)).map(([key, translation]) => {
    const parts = key.split(placeholder), names = parts.filter((_, index) => index % 2);
    const fixed = parts.filter((_, index) => index % 2 === 0);
    const source = fixed.map(part => part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('(.+?)');
    return { regex: new RegExp('^' + source + '$'), names, translation, size: fixed.join('').length };
  }).sort((a, b) => b.size - a.size);
  return text => {
    const key = text.trim();
    if (Object.hasOwn(messages, key)) return text.replace(key, () => messages[key]);
    for (const { regex, names, translation } of patterns) {
      const match = key.match(regex);
      if (match) return text.replace(key, () => translation.split(placeholder)
        .map((part, index) => index % 2 ? match[names.indexOf(part) + 1] : part).join(''));
    }
    return undefined;
  };
}
