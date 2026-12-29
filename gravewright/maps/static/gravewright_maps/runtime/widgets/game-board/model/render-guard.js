// widgets/game-board/model/render-guard.js
function drawGuarded(draw, layers, recover, failed) {
  try {
    draw();
    return;
  } catch (error) {
    if (!layers.length)
      throw error;
    for (const layer of layers)
      layer.detach();
    try {
      recover();
      draw();
    } catch {
      for (const layer of layers)
        layer.attach();
      throw error;
    }
  }
  const faulty = [];
  for (const layer of layers) {
    layer.attach();
    try {
      draw();
    } catch (error) {
      layer.detach();
      recover();
      faulty.push([layer, error]);
    }
  }
  if (faulty.length)
    draw();
  for (const [layer, error] of faulty)
    failed(layer, error);
}
export {
  drawGuarded
};
