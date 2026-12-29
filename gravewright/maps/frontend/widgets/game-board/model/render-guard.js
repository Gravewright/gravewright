/**
 * Draws the board without letting one module's layer blank all of it. When a frame fails, the
 * frame is drawn again without module layers and then with each one, so only the faulty layer
 * stays out. A layer is { attach(), detach() }: a hidden one would still take part in the frame.
 * `failed(layer, error)` hears about each layer left out.
 */
export function drawGuarded(draw, layers, recover, failed) {
    try {
        draw();
        return;
    }
    catch (error) {
        if (!layers.length)
            throw error;
        for (const layer of layers)
            layer.detach();
        try {
            recover();
            draw();
        }
        catch {
            // The board itself is failing: no layer is to blame.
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
        }
        catch (error) {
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
