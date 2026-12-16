// features/lighting/model/light-resize.js
function resizeLight(light, radius) {
  const dim_radius = Math.max(0.1, Math.min(200, Math.round(radius * 100) / 100));
  const ratio = light.dim_radius > 0 ? Math.min(1, light.bright_radius / light.dim_radius) : 1;
  return { dim_radius, bright_radius: Math.round(dim_radius * ratio * 100) / 100 };
}
export {
  resizeLight
};
