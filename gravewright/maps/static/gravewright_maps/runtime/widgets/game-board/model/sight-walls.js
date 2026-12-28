// widgets/game-board/model/sight-walls.js
var blocks = (wall) => wall.door_state !== "open" && wall.blocks_sight !== 0 && wall.vision_behavior !== "pass";
var line = (wall) => `${wall.x1}:${wall.y1}:${wall.x2}:${wall.y2}:${wall.vertical_bottom ?? ""}:${wall.vertical_top ?? ""}`;
function closesView(previous, next) {
  const known = new Set(previous.filter(blocks).map(line));
  const doors = new Set(previous.filter((wall) => wall.kind === "door").map((wall) => wall.id));
  return next.some((wall) => blocks(wall) && !known.has(line(wall)) && !(wall.kind === "wall" && doors.has(wall.id)));
}
export {
  closesView
};
