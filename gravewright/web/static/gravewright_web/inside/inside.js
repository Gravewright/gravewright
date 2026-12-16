// Movable window behavior is shared by gravewright_web/windows.js.
// Browser-only helpers; Django and Datastar own the page and form workflows.
// Format before Datastar reads the input so its signal and the submitted value agree.
document.addEventListener('input', event => {
  const input = event.target;
  if (!input.matches('input[data-code-mask]') || event.isComposing) return;
  const start = input.selectionStart ?? input.value.length;
  const before = input.value.slice(0, start).replace(/[^a-z0-9]/gi, '').length;
  const code = input.value.replace(/[^a-z0-9]/gi, '').toUpperCase().slice(0, 8);
  const formatted = code.length > 4 ? `${code.slice(0, 4)}-${code.slice(4)}` : code;
  if (input.value === formatted) return;
  input.value = formatted;
  const caret = Math.min(formatted.length, before + (before > 4 ? 1 : 0));
  input.setSelectionRange(caret, caret);
}, true);

window.gravewrightInside = {
  location(target, search, system) {
    const url = new URL(target, window.location.origin);
    if (search) url.searchParams.set('search', search);
    if (system) url.searchParams.set('system', system);
    return url.pathname + url.search;
  },
  conditionLayout() {
    try { return localStorage.getItem('gravewright.conditions.anonymous') === 'classic' ? 'classic' : 'gravewright'; }
    catch { return 'gravewright'; }
  },
  selectConditions(mode) {
    try { localStorage.setItem('gravewright.conditions.anonymous', mode); } catch {}
    window.dispatchEvent(new CustomEvent('gravewright:condition-layout'));
  },
  cover(file, element) {
    if (!file) return;
    const target = element.closest('#campaign-dialog');
    const emit = detail => target?.dispatchEvent(new CustomEvent('cover-ready', {detail}));
    if (!['image/png','image/jpeg','image/webp'].includes(file.type) || file.size > 5000000) {
      emit({image:'',name:'',size:0,error:true}); return;
    }
    const reader = new FileReader();
    reader.onload = () => emit({image:reader.result,name:file.name,size:file.size,error:false});
    reader.onerror = () => emit({image:'',name:'',size:0,error:true});
    reader.readAsDataURL(file);
  }
};
