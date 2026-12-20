/** Keep source keys stable when Translator changes an open or detached panel. */
export function mountVisibilityPanelText(panel, { translator, getPopup = () => undefined }) {
  let state, disposed = false;
  const text = (selector, source) => {
    const element = panel.querySelector(selector), value = translator.t(source);
    if (element.textContent !== value) element.textContent = value;
  };
  function dynamicText() {
    if (disposed || !state) return;
    text('[role=alert]', state.error || '');
  }
  function translate() {
    if (disposed) return;
    for (const element of panel.querySelectorAll('[data-visibility-text]')) {
      const value = translator.t(element.dataset.visibilityText);
      if (element.textContent !== value) element.textContent = value;
    }
    panel.setAttribute('aria-label', translator.t('Visibility'));
    for (const element of panel.querySelectorAll('[data-visibility-aria]'))
      element.setAttribute('aria-label', translator.t(element.dataset.visibilityAria));
    const actions = { detach: 'Detach', minimize: 'Minimize', close: 'Close' };
    for (const element of panel.querySelectorAll('[data-visibility-action]')) {
      const value = translator.t(actions[element.dataset.visibilityAction]);
      element.setAttribute('aria-label', value);
      element.setAttribute('title', value);
    }
    const popup = getPopup();
    if (popup && !popup.closed) {
      popup.document.title = translator.t('Visibility');
      popup.document.documentElement.lang = translator.locale;
    }
    dynamicText();
  }
  const stop = translator.onChange(translate);
  translate();
  return {
    update(next) { if (!disposed) { state = next; dynamicText(); } },
    destroy() { if (!disposed) { disposed = true; stop(); state = undefined; } },
  };
}
