const bridge = window.gravewrightDetached;
if (bridge) {
    // Adopted nodes retain their source realm's prototypes. Let the popup's
    // runtime recognize them for input binding AND removed-node disposal.
    // Only this disposable popup's constructors are extended; node prototypes
    // and the host realm remain untouched, including custom elements.
    const nativeInstance = Function.prototype[Symbol.hasInstance];
    for (const name of ['HTMLElement','SVGElement','MathMLElement','HTMLInputElement',
        'HTMLSelectElement','HTMLTextAreaElement','HTMLButtonElement','HTMLOptionElement',
        'HTMLFormElement','HTMLTemplateElement','HTMLScriptElement','HTMLBodyElement',
        'HTMLHeadElement','HTMLHtmlElement']) {
        const constructor = window[name];
        if (!constructor) continue;
        Object.defineProperty(constructor, Symbol.hasInstance, {configurable:true, value(node) {
            return nativeInstance.call(this, node) || (node?.ownerDocument === document && bridge.matchesHostType(name, node));
        }});
    }
    const { effect, filtered, mergePatch } = await import('./vendor/datastar-1.0.3.js');
    mergePatch(bridge.snapshot());
    let previous = JSON.stringify(filtered());
    bridge.ready(value => {
        const serialized = JSON.stringify(value);
        if (serialized !== previous) { previous = serialized; mergePatch(value); }
    });
    const dispose = effect(() => {
        const value = filtered(), serialized = JSON.stringify(value);
        if (serialized !== previous) { previous = serialized; queueMicrotask(() => bridge.change(value)); }
    });
    window.addEventListener('pagehide', dispose, {once:true});
}
