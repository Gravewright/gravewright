// Animate only the glyph, preserving the SVG group's map placement and hit target.
export function createDoorFeedback(surface, doors, translate) {
  const animations = new Map();
  const notice = document.createElement('div');
  notice.className = 'wall-workspace__hint';
  notice.setAttribute('role', 'status');
  notice.hidden = true;
  surface.append(notice);
  let noticeTimer;
  function clear() {
    clearTimeout(noticeTimer);
    notice.hidden = true;
  }
  return {
    clear,
    locked(id) {
      clear();
      const glyph = doors.querySelector(`[data-door-id="${CSS.escape(id)}"] [data-door-glyph]`);
      if (!glyph || animations.has(id)) return;
      const style = getComputedStyle(glyph);
      const duration = parseFloat(style.getPropertyValue('--motion-base')) || 160;
      const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
      const frames = reduced
        ? [{ opacity: 1 }, { opacity: 0.6 }, { opacity: 1 }]
        : [0, -2, 2, -1, 1, 0].map(x => ({ transform: `translateX(${x}px)` }));
      const animation = glyph.animate(frames, { duration, easing: style.getPropertyValue('--ease').trim() || 'linear' });
      animations.set(id, animation);
      animation.onfinish = animation.oncancel = () => animations.delete(id);
    },
    error(message) {
      clearTimeout(noticeTimer);
      notice.textContent = translate(message);
      notice.hidden = false;
      noticeTimer = setTimeout(() => { notice.hidden = true; }, 3000);
    },
    destroy() {
      clear();
      for (const animation of animations.values()) animation.cancel();
      animations.clear();
      notice.remove();
    },
  };
}
