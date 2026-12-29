export const plain = value => !!value && typeof value === 'object' && !Array.isArray(value);
/** `changes` over `data`: objects merge, anything else is replaced. */
export function merged(data, changes) {
  if (!plain(data) || !plain(changes)) return structuredClone(changes);
  const result = { ...data };
  for (const [key, value] of Object.entries(changes)) result[key] = plain(value) ? merged(data[key], value) : structuredClone(value);
  return result;
}
