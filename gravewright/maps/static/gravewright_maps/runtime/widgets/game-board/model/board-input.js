// widgets/game-board/model/board-input.js
var LONG_PRESS_MS = 700;
var MOVE_THRESHOLD = 10;
var MIN_SCALE = 0.35;
var GM_MIN_SCALE = 0.1;
var MAX_SCALE = 3.2;
var GM_MAX_SCALE = 12.8;
var ZOOM_STEP = 1.15;
function movedBeyondThreshold(origin, current, threshold = MOVE_THRESHOLD) {
  return Math.hypot(current.x - origin.x, current.y - origin.y) > threshold;
}
function zoomAround(pointer, position, scale, deltaY, minimumScale = MIN_SCALE, maximumScale = MAX_SCALE) {
  const anchor = { x: (pointer.x - position.x) / scale, y: (pointer.y - position.y) / scale };
  const next = Math.max(minimumScale, Math.min(maximumScale, scale * (deltaY < 0 ? ZOOM_STEP : 1 / ZOOM_STEP)));
  return { scale: next, position: { x: pointer.x - anchor.x * next, y: pointer.y - anchor.y * next } };
}
export {
  GM_MAX_SCALE,
  GM_MIN_SCALE,
  LONG_PRESS_MS,
  MAX_SCALE,
  MIN_SCALE,
  MOVE_THRESHOLD,
  movedBeyondThreshold,
  zoomAround
};
