// features/drawing/model/drawing.js
var textLayouts = /* @__PURE__ */ new Map();
var textContext;
function textFontFamily(row) {
  return ["sans-serif", "serif", "monospace"].includes(row.fontFamily) ? row.fontFamily : "sans-serif";
}
function measureText(text, row) {
  if (!textContext && typeof document !== "undefined") textContext = document.createElement("canvas").getContext("2d");
  if (textContext) {
    textContext.font = `${row.fontStyle === "italic" ? "italic" : "normal"} ${row.fontWeight === "bold" ? "bold" : "normal"} ${row.fontSize}px ${textFontFamily(row)}`;
    return textContext.measureText(text).width;
  }
  return Array.from(text).length * row.fontSize * 0.6;
}
function textLayout(row) {
  const key = JSON.stringify([row.text, row.fontSize, textFontFamily(row), row.fontWeight, row.fontStyle, row.textWidth]);
  const cached = textLayouts.get(key);
  if (cached) return cached;
  const limit = row.textWidth > 0 ? row.textWidth : 0;
  const lines = [];
  for (const paragraph of String(row.text ?? "").replace(/\r\n?/g, "\n").split("\n")) {
    if (!limit || measureText(paragraph, row) <= limit) {
      lines.push(paragraph);
      continue;
    }
    let pending = paragraph;
    while (pending.length) {
      const characters = Array.from(pending);
      let low = 1, high = characters.length;
      while (low < high) {
        const middle = Math.ceil((low + high) / 2);
        if (measureText(characters.slice(0, middle).join(""), row) <= limit) low = middle;
        else high = middle - 1;
      }
      let count = low;
      if (count < characters.length && !/\s/u.test(characters[count])) {
        for (let i = count - 1; i > 0; i--) if (/\s/u.test(characters[i])) {
          count = i + 1;
          break;
        }
      }
      lines.push(characters.slice(0, count).join(""));
      pending = characters.slice(count).join("");
    }
  }
  const lineWidths = lines.map((line) => measureText(line, row));
  const lineHeight = row.fontSize * 1.3;
  const metrics = textContext?.measureText("|\xC9q\xC5M");
  const ascent = metrics?.actualBoundingBoxAscent ?? row.fontSize * 0.8;
  const descent = metrics?.actualBoundingBoxDescent ?? row.fontSize * 0.2;
  const baseline = ascent + Math.max(0, (lineHeight - ascent - descent) / 2);
  const result = { lines, lineWidths, width: Math.max(1, limit, ...lineWidths), height: lines.length * lineHeight, lineHeight, baseline };
  if (textLayouts.size >= 128) textLayouts.delete(textLayouts.keys().next().value);
  textLayouts.set(key, result);
  return result;
}
function bounds(row) {
  if (row.kind === "text") {
    const layout = textLayout(row), pad2 = 2 + (row.textOutline && row.textOutline !== "none" ? (row.textOutlineWidth ?? 0) / 2 : 0);
    return { x: row.points[0].x - pad2, y: row.points[0].y - pad2, width: layout.width + pad2 * 2, height: layout.height + pad2 * 2 };
  }
  const xs = row.points.map((p) => p.x), ys = row.points.map((p) => p.y), pad = row.width / 2 + 2;
  const x = Math.min(...xs), y = Math.min(...ys);
  return { x: x - pad, y: y - pad, width: Math.max(1, Math.max(...xs) - x) + pad * 2, height: Math.max(1, Math.max(...ys) - y) + pad * 2 };
}
function rotatedBounds(row) {
  const box = bounds(row), origin = row.points[0], angle = (row.rotation ?? 0) * Math.PI / 180;
  const corners = [[box.x, box.y], [box.x + box.width, box.y], [box.x, box.y + box.height], [box.x + box.width, box.y + box.height]].map(([x2, y2]) => ({
    x: origin.x + (x2 - origin.x) * Math.cos(angle) - (y2 - origin.y) * Math.sin(angle),
    y: origin.y + (x2 - origin.x) * Math.sin(angle) + (y2 - origin.y) * Math.cos(angle)
  }));
  const x = Math.min(...corners.map((p) => p.x)), y = Math.min(...corners.map((p) => p.y));
  return { x, y, width: Math.max(...corners.map((p) => p.x)) - x, height: Math.max(...corners.map((p) => p.y)) - y };
}
function translated(row, dx, dy) {
  return { ...row, points: row.points.map((p) => ({ x: p.x + dx, y: p.y + dy })) };
}
function arrowHead(row) {
  const a = row.points[0], b = row.points.at(-1), angle = Math.atan2(b.y - a.y, b.x - a.x), size = Math.max(13, row.width * 3);
  return [-0.5, 0.5].map((offset) => ({ x: b.x - Math.cos(angle + offset) * size, y: b.y - Math.sin(angle + offset) * size }));
}
function path(row) {
  const a = row.points[0], b = row.points.at(-1);
  if (row.kind === "rect")
    return `M${a.x},${a.y}H${b.x}V${b.y}H${a.x}Z`;
  if (row.kind === "ellipse") {
    const rx = Math.abs(b.x - a.x) / 2, ry = Math.abs(b.y - a.y) / 2, cx = (a.x + b.x) / 2, cy = (a.y + b.y) / 2;
    return `M${cx - rx},${cy}a${rx},${ry} 0 1,0 ${rx * 2},0a${rx},${ry} 0 1,0 ${-rx * 2},0`;
  }
  let d = row.points.map((p, i) => `${i ? "L" : "M"}${p.x},${p.y}`).join(" ");
  if (row.points.length === 1)
    d += `l0.01,0`;
  if (row.kind === "arrow")
    d += arrowHead(row).map((p) => `M${b.x},${b.y}L${p.x},${p.y}`).join("");
  return d;
}
function hit(row, p, tolerance) {
  const origin = row.points[0], r = -(row.rotation ?? 0) * Math.PI / 180, dx = p.x - origin.x, dy = p.y - origin.y;
  p = { x: origin.x + dx * Math.cos(r) - dy * Math.sin(r), y: origin.y + dx * Math.sin(r) + dy * Math.cos(r) };
  const a = row.points[0], b = row.points.at(-1), box = bounds(row), t = tolerance + (row.kind === "text" ? 0 : row.width / 2);
  if (p.x < box.x - t || p.y < box.y - t || p.x > box.x + box.width + t || p.y > box.y + box.height + t)
    return false;
  if (row.kind === "text")
    return true;
  if (row.kind === "ellipse") {
    const rx = Math.abs(b.x - a.x) / 2, ry = Math.abs(b.y - a.y) / 2;
    if (rx < 1 || ry < 1)
      return false;
    const r2 = Math.hypot((p.x - (a.x + b.x) / 2) / rx, (p.y - (a.y + b.y) / 2) / ry);
    return row.fill !== "none" ? r2 <= 1 + t / Math.min(rx, ry) : Math.abs(r2 - 1) <= t / Math.min(rx, ry);
  }
  if (row.kind === "rect" && row.fill !== "none")
    return true;
  const points = row.kind === "rect" ? [a, { x: b.x, y: a.y }, b, { x: a.x, y: b.y }, a] : row.points;
  if (points.length === 1)
    return Math.hypot(p.x - a.x, p.y - a.y) <= t;
  return points.slice(1).some((q, i) => {
    const o = points[i], dx2 = q.x - o.x, dy2 = q.y - o.y, n = dx2 * dx2 + dy2 * dy2, k = n ? Math.max(0, Math.min(1, ((p.x - o.x) * dx2 + (p.y - o.y) * dy2) / n)) : 0;
    return Math.hypot(p.x - o.x - k * dx2, p.y - o.y - k * dy2) <= t;
  });
}
export {
  arrowHead,
  bounds,
  hit,
  path,
  rotatedBounds,
  textFontFamily,
  textLayout,
  translated
};
