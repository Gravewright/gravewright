import { confirmRemoval } from '/static/gravewright_table/form-modal.js';

export const rectangle = ({ x, y, width, height }) => [[x, y], [x + width, y], [x + width, y + height], [x, y + height]];
export function rectangleBounds(points) {
  if (points?.length !== 4) return null;
  const x = Math.min(...points.map(p => p[0])), y = Math.min(...points.map(p => p[1]));
  const width = Math.max(...points.map(p => p[0])) - x, height = Math.max(...points.map(p => p[1])) - y;
  return width > 0 && height > 0 && new Set(points.map(p => p.join(','))).size === 4 && points.every(p => [x, x + width].includes(p[0]) && [y, y + height].includes(p[1])) ? { x, y, width, height } : null;
}

export function button(label, action, t) {
  const result = document.createElement('button'); result.type = 'button'; result.textContent = t(label);
  result.addEventListener('click', action); return result;
}

/** Native numeric controls remain available alongside the geometry preview. */
export function polygonFields({ points, name, caption, maximum = 32, changed, t, owner }) {
  const field = document.createElement('fieldset'); field.className = 'floor-shape-fields';
  const legend = document.createElement('legend'); legend.textContent = t(caption); field.append(legend);
  const shapeLabel = document.createElement('label'), shapeCaption = document.createElement('span');
  shapeCaption.textContent = t('Shape');
  const shape = document.createElement('select'); shape.name = name + 'Shape';
  for (const [value, label] of [['rect', 'Rectangle'], ['polygon', 'Polygon']]) shape.add(new Option(t(label), value));
  shape.value = rectangleBounds(points) ? 'rect' : 'polygon'; shapeLabel.append(shapeCaption, shape); field.append(shapeLabel);
  const controls = document.createElement('div'); field.append(controls);
  let current = structuredClone(points);
  const update = () => changed(structuredClone(current));
  function coordinate(parent, key, value, input) {
    const label = document.createElement('label'), text = document.createElement('span'), element = document.createElement('input');
    text.textContent = t(key.caption); element.type = 'number'; element.step = 'any'; element.required = true;
    element.name = name + key.name; element.value = value;
    if (key.positive) element.min = '0.000001';
    element.addEventListener('input', () => input(element.valueAsNumber)); label.append(text, element); parent.append(label);
  }
  function render() {
    controls.replaceChildren();
    if (shape.value === 'rect') {
      const box = rectangleBounds(current) || { x: Math.min(...current.map(p => p[0])), y: Math.min(...current.map(p => p[1])),
        width: Math.max(...current.map(p => p[0])) - Math.min(...current.map(p => p[0])),
        height: Math.max(...current.map(p => p[1])) - Math.min(...current.map(p => p[1])) };
      current = rectangle(box); controls.className = 'floor-shape-grid';
      for (const [key, label] of [['x', 'X (px)'], ['y', 'Y (px)'], ['width', 'Width (px)'], ['height', 'Height (px)']])
        coordinate(controls, { name: key[0].toUpperCase() + key.slice(1), caption: label, positive: key === 'width' || key === 'height' }, box[key], value => {
          box[key] = value; current = rectangle(box); update();
        });
    } else {
      controls.className = 'floor-shape-vertices';
      current.forEach((point, index) => {
        const row = document.createElement('div'); row.className = 'floor-shape-vertex'; controls.append(row);
        coordinate(row, { name: `${index}X`, caption: 'X (px)' }, point[0], value => { current[index][0] = value; update(); });
        coordinate(row, { name: `${index}Y`, caption: 'Y (px)' }, point[1], value => { current[index][1] = value; update(); });
        const remove = button('Remove vertex', () => confirmRemoval({ title: 'Remove vertex', owner,
          action: () => { current.splice(index, 1); render(); update(); } }), t);
        remove.disabled = current.length <= 3; row.append(remove);
      });
      const add = button('Add vertex', () => {
        const first = current[0], last = current.at(-1), midpoint = [(first[0] + last[0]) / 2, (first[1] + last[1]) / 2];
        const centre = [0, 1].map(axis => current.reduce((sum, point) => sum + point[axis], 0) / current.length);
        current.push(midpoint.map((value, axis) => value + (value - centre[axis]) * .05));
        render(); update();
      }, t);
      add.disabled = current.length >= maximum; controls.append(add);
    }
  }
  shape.addEventListener('change', () => { render(); update(); }); render();
  return field;
}

export function geometryPreview(map, t) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.classList.add('floor-geometry-preview'); svg.setAttribute('viewBox', `0 0 ${map.width} ${map.height}`);
  svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', t('Map geometry preview'));
  const draw = (outline, holes = []) => {
    svg.replaceChildren();
    for (const [index, points] of [outline, ...holes].entries()) {
      if (!points?.flat().every(Number.isFinite)) continue;
      const polygon = document.createElementNS(svg.namespaceURI, 'polygon');
      polygon.setAttribute('points', points.map(p => p.join(',')).join(' '));
      polygon.setAttribute('vector-effect', 'non-scaling-stroke'); polygon.classList.add(index ? 'floor-geometry-opening' : 'floor-geometry-boundary');
      svg.append(polygon);
    }
  };
  return { element: svg, draw };
}

export async function floorState(map, signal, t) {
  if (!map?.id) throw Error(t('Scene not found or access denied.'));
  const response = await fetch(`/api/maps/${encodeURIComponent(map.id)}/state`, { cache: 'no-store', credentials: 'same-origin', signal });
  const data = await response.json(); signal?.throwIfAborted();
  if (!response.ok) throw Error(t(data.error || 'Could not load scene.'));
  if (data.levelId) throw Error(t('Select the base level before configuring floor connections.'));
  return data;
}

export function showFormError(modal, error, t) {
  const alert = modal.querySelector('[role=alert]'); alert.textContent = t(error.message); alert.hidden = false;
}
