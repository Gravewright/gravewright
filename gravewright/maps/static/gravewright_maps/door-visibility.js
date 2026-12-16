import { createVisibilityContext } from './runtime/widgets/game-board/model/visibility-polygon.js';
import { lightWalls } from './runtime/widgets/game-board/model/light-polygons.js';
import { effectLights } from './runtime/widgets/game-board/model/effect-lighting.js';

function contains(op, x, y) {
  const g = op.geom;
  if (op.shape === 'circle') return Math.hypot(x - g.center_x_cells, y - g.center_y_cells) <= g.radius_cells;
  if (op.shape === 'square') return Math.max(Math.abs(x - g.center_x_cells), Math.abs(y - g.center_y_cells)) <= g.size_cells / 2;
  const points = g.points_cells || [];
  let inside = false;
  for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
    const [ax, ay] = points[i], [bx, by] = points[j];
    if ((ay > y) !== (by > y) && x < (bx - ax) * (y - ay) / (by - ay) + ax) inside = !inside;
  }
  return inside;
}

/** SVG handles must obey sight too: they sit above the GPU's darkness and fog. */
export function createDoorVisibility() {
  let walls, context, lightContext, lightState, lightGeometry, lights = [];
  return (door, state, sources, cell, gm, width = 0, height = 0) => {
    if (gm) return true;
    const x = (door.x1 + door.x2) / 2, y = (door.y1 + door.y2) / 2;
    if (state.lighting.mode === 'manual' && state.fog.enabled) {
      let revealed = state.fog.baseline !== 'hide_all';
      for (const op of state.fog.ops) if (contains(op, x / cell, y / cell)) revealed = op.mode === 'reveal';
      if (!revealed) return false;
    }
    if (walls !== state.walls) {
      walls = state.walls;
      context = createVisibilityContext(walls);
      lightContext = createVisibilityContext(lightWalls(walls));
    }
    const geometry = `${cell}:${width}:${height}`;
    if (lightState !== state || lightGeometry !== geometry) {
      lightState = state;
      lightGeometry = geometry;
      lights = effectLights({ lights: [], particles: [], shaders: [], ...state }, cell, width, height)
        .filter(light => light.provides_vision === true && light.enabled && light.intensity > 0)
        .map(light => ({ ...light, radius: light.dim_radius === 0 ? 0 : Math.max(light.dim_radius, light.bright_radius) * cell }));
    }
    const sees = (source, context) => {
      const elevation = source.elevation ?? 0;
      if (door.vertical_bottom != null && elevation < door.vertical_bottom ||
          door.vertical_top != null && elevation > door.vertical_top) return false;
      const dx = x - source.x, dy = y - source.y, distance = Math.hypot(dx, dy);
      if (source.radius > 0 && distance > source.radius) return false;
      if ((source.angle ?? 360) < 360) {
        const angle = Math.atan2(dy, dx) - (source.rotation ?? 0) * Math.PI / 180;
        if (Math.abs(Math.atan2(Math.sin(angle), Math.cos(angle))) > source.angle * Math.PI / 360) return false;
      }
      // A closed door is itself the last occluder; its near face remains visible.
      return distance < 1e-7 || context.index.cast(source, dx / distance, dy / distance, distance, elevation) >= distance - 1e-7;
    };
    return sources.some(source => sees(source, context)) || lights.some(source => sees(source, lightContext));
  };
}
