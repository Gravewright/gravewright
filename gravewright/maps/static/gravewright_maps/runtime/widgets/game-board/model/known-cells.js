// widgets/game-board/model/known-cells.js
import { hexCenter, hexCorners, isHex } from "/static/gravewright_maps/hex-grid.js";
var SQUARE = [[0, 0], [1, 0], [1, 1], [0, 1]].map(([x, y]) => ({ x, y }));
function eachCell(grid, runs, visit) {
  const { cellSize: cell, offsetX = 0, offsetY = 0 } = grid, hex = isHex(grid.type);
  for (const [r, first, last] of runs) for (let q = first; q <= last; q += 1) {
    const at = hex ? hexCenter(grid.type, { q, r }) : { x: q, y: r };
    visit(offsetX + at.x * cell, offsetY + at.y * cell, q, r);
  }
}
function cellCorners(grid) {
  return (isHex(grid.type) ? hexCorners(grid.type) : SQUARE).map(({ x, y }) => ({ x: x * grid.cellSize, y: y * grid.cellSize }));
}
function traceCells(context, grid, runs) {
  const corners = cellCorners(grid);
  eachCell(grid, runs, (x, y) => {
    corners.forEach((corner, index) => context[index ? "lineTo" : "moveTo"](x + corner.x, y + corner.y));
    context.closePath();
  });
}
var mix = (q, r) => Math.imul(Math.imul(q + 2654435769, 2246822507) ^ r + 2135587861, 3266489909);
function tileCells(grid, runs, size, edge) {
  const corners = cellCorners(grid), xs = corners.map((point) => point.x), ys = corners.map((point) => point.y);
  const box = [Math.min(...xs) - edge, Math.min(...ys) - edge, Math.max(...xs) + edge, Math.max(...ys) + edge], tiles = /* @__PURE__ */ new Map();
  eachCell(grid, runs, (x, y, q, r) => {
    const value = mix(q, r);
    for (let row = Math.floor((y + box[1]) / size); row <= Math.floor((y + box[3]) / size); row += 1)
      for (let column = Math.floor((x + box[0]) / size); column <= Math.floor((x + box[2]) / size); column += 1) {
        const key = `${column}:${row}`, held = tiles.get(key) ?? [0, 0, 0];
        tiles.set(key, [held[0] + 1, held[1] + value | 0, held[2] ^ value]);
      }
  });
  return tiles;
}
export {
  cellCorners,
  eachCell,
  tileCells,
  traceCells
};
