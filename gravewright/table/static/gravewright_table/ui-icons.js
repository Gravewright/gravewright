/** A copy of an icon from the table page, or null where the page has none. */
export function uiIcon(name) {
  const source = globalThis.document?.getElementById?.('ui-icons')?.content?.querySelector(`[data-icon="${name}"]`);
  return source?.firstElementChild?.cloneNode(true) || null;
}

/** Puts the icon before the text of a control or window title. */
export function withIcon(element, name) {
  const glyph = name && uiIcon(name);
  if (glyph) element.prepend(glyph);
  return element;
}
