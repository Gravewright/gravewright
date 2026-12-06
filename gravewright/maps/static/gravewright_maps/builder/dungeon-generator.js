/** Procedural maps: type, variant, size, per-type materials and the read-only server preview. */
// What each map type accepts; the server applies the same rules.
const DOORLESS = ['cave', 'labyrinth', 'ruins', 'forest', 'world'];
const NO_TRAPS = ['forest', 'city', 'world'];
const NO_LOOPS = ['castle', 'temple', 'ruins', 'city', 'world'];
const OPEN_TYPES = ['forest', 'city', 'world', 'ruins'];
const MIN_ROOMS = { castle: 5, temple: 4 };
// Subpresets of every type, as [value, name]; the first one is the default.
const VARIANTS = {
    dungeon: [['classic', 'Classic'],
        ['prison', 'Prison'],
        ['sewer', 'Sewers']],
    cave: [['natural', 'Natural'],
        ['volcanic', 'Volcanic'],
        ['ice', 'Ice'],
        ['fungal', 'Fungal']],
    hybrid: [['lair', 'Monster lair'],
        ['mine', 'Abandoned mine'],
        ['flooded', 'Flooded']],
    castle: [['stone', 'Stone fortress'],
        ['winter', 'Winter castle'],
        ['desert', 'Desert citadel']],
    temple: [['cathedral', 'Cathedral'],
        ['sun', 'Sun temple'],
        ['shadow', 'Shadow shrine'],
        ['jungle', 'Jungle temple']],
    catacombs: [['ossuary', 'Ossuary'],
        ['royal', 'Royal tombs'],
        ['flooded', 'Flooded crypts']],
    labyrinth: [['stone', 'Stone maze'],
        ['hedge', 'Hedge maze'],
        ['ice', 'Ice maze']],
    ruins: [['overgrown', 'Overgrown'],
        ['desert', 'Desert'],
        ['swamp', 'Swamp']],
    forest: [['temperate', 'Temperate'],
        ['autumn', 'Autumn'],
        ['winter', 'Winter'],
        ['jungle', 'Jungle']],
    city: [['medieval', 'Medieval'],
        ['desert', 'Desert'],
        ['port', 'Port'],
        ['winter', 'Winter']],
    world: [['continent', 'Continent'],
        ['archipelago', 'Archipelago'],
        ['frozen', 'Frozen'],
        ['arid', 'Arid']],
    puzzle: [['vault', 'Vault'],
        ['clockwork', 'Clockwork'],
        ['arcane', 'Arcane'],
        ['gauntlet', 'Gauntlet']],
};
const TYPE_HINTS = {
    castle: 'Castles need at least 5 rooms and a map of at least 24 × 22 cells.',
    temple: 'Temples need at least 4 rooms.',
    labyrinth: 'Rooms are open plazas; extra connections open more loops in the maze.',
    ruins: 'Rooms are the largest intact areas; fewer may fit.',
    forest: 'Rooms are clearings joined by paths; thickets block sight but not movement.',
    city: 'Rooms are the largest buildings; every building has a door to the street.',
    world: 'Rooms are provinces; the sea becomes the map background and there are no lights.',
    puzzle: 'Locked doors open from pressure plates placed so the goal is always reachable. The preview lists the solution.',
};
// Material slots: the asset role each one uses, its name, and the slots each type offers.
const SURFACES = ['floor', 'wall', 'door', 'ground', 'cover', 'path', 'clearing', 'thicket', 'water', 'courtyard', 'street',
    'plaza', 'roof', 'rubble', 'beach', 'plains', 'woods', 'desert', 'swamp', 'hills', 'mountains', 'snow'];
const OBJECTS = ['tree', 'bush', 'rock', 'slope', 'log', 'stump', 'flower', 'mushroom', 'reed', 'crystal', 'column',
    'altar', 'statue', 'pew', 'candle', 'brazier', 'tomb', 'coffin', 'bones', 'web', 'barrel', 'crate', 'chest', 'table',
    'cart', 'hay', 'stall', 'bench', 'lamp', 'fountain', 'plate', 'settlement', 'town', 'peak', 'ship'];
const SLOT_ROLES = Object.fromEntries([...SURFACES.map(slot => [slot, slot === 'wall' || slot === 'door' ? slot : 'floor']),
    ...OBJECTS.map(slot => [slot, 'decoration'])]);
const SLOT_NAMES = {
    floor: 'Floor', wall: 'Walls', door: 'Doors', ground: 'Ground', cover: 'Ground cover', path: 'Trails', clearing: 'Clearings',
    thicket: 'Thickets', water: 'Water', courtyard: 'Courtyard and road', street: 'Streets', plaza: 'Plazas',
    roof: 'Roofs', rubble: 'Rubble', beach: 'Beaches', plains: 'Plains', woods: 'Woods', desert: 'Deserts',
    swamp: 'Swamps', hills: 'Hills', mountains: 'Mountains', snow: 'Snow', tree: 'Trees', bush: 'Bushes',
    rock: 'Rocks', slope: 'Slopes', log: 'Fallen logs', stump: 'Stumps', flower: 'Flowers', mushroom: 'Mushrooms',
    reed: 'Reeds', crystal: 'Crystals', column: 'Columns', altar: 'Altar', statue: 'Statues', pew: 'Pews',
    candle: 'Candles', brazier: 'Braziers', tomb: 'Tombs', coffin: 'Coffins', bones: 'Bones', web: 'Spider webs',
    barrel: 'Barrels', crate: 'Crates', chest: 'Chests', table: 'Tables', cart: 'Carts', hay: 'Hay bales',
    stall: 'Market stalls', bench: 'Benches', lamp: 'Street lamps', fountain: 'Fountains and wells',
    plate: 'Pressure plates', settlement: 'Settlements', town: 'Towns', peak: 'Mountain peaks', ship: 'Ships',
};
const TYPE_SLOTS = {
    dungeon: ['floor', 'wall', 'door', 'water', 'column', 'barrel', 'crate', 'chest', 'table', 'brazier', 'bones', 'web'],
    cave: ['floor', 'wall', 'water', 'rock', 'crystal', 'mushroom', 'bones', 'web'],
    hybrid: ['floor', 'wall', 'door', 'water', 'rock', 'barrel', 'crate', 'cart', 'mushroom', 'bones', 'web'],
    castle: ['floor', 'wall', 'door', 'ground', 'courtyard', 'water', 'tree', 'fountain', 'barrel', 'crate', 'cart', 'hay',
        'table', 'brazier'],
    temple: ['floor', 'wall', 'door', 'cover', 'column', 'altar', 'statue', 'pew', 'brazier', 'candle'],
    catacombs: ['floor', 'wall', 'door', 'water', 'tomb', 'coffin', 'bones', 'candle', 'web'],
    labyrinth: ['floor', 'wall', 'statue', 'fountain', 'bench', 'flower'],
    ruins: ['ground', 'floor', 'wall', 'rubble', 'cover', 'water', 'column', 'statue', 'rock', 'tree', 'bush', 'log', 'flower'],
    forest: ['ground', 'hills', 'path', 'clearing', 'thicket', 'water', 'tree', 'bush', 'rock', 'slope', 'log', 'stump', 'flower',
        'mushroom', 'reed'],
    city: ['ground', 'street', 'plaza', 'roof', 'wall', 'door', 'water', 'tree', 'fountain', 'stall', 'cart', 'barrel',
        'crate', 'bench', 'lamp', 'ship'],
    world: ['ground', 'wall', 'beach', 'plains', 'woods', 'desert', 'swamp', 'hills', 'mountains', 'snow', 'water', 'settlement', 'town',
        'peak', 'tree', 'ship'],
    puzzle: ['floor', 'wall', 'door', 'plate', 'column', 'chest', 'barrel', 'crate', 'brazier', 'web'],
};
// Slots a variant renames, and slots only some variants use.
const VARIANT_SLOT_NAMES = {
    'dungeon.sewer': { water: 'Sewage' }, 'cave.volcanic': { water: 'Lava' }, 'cave.ice': { water: 'Ice' },
    'castle.winter': { water: 'Ice' }, 'forest.winter': { water: 'Ice' },
    'world.continent': { tree: 'Forest symbols' }, 'world.archipelago': { tree: 'Forest symbols' },
    'world.frozen': { tree: 'Forest symbols' }, 'world.arid': { tree: 'Forest symbols' },
};
const SLOT_VARIANTS = {
    'dungeon.water': ['sewer'], 'hybrid.water': ['flooded'], 'hybrid.cart': ['mine'], 'catacombs.water': ['flooded'],
    'castle.water': ['stone', 'winter'], 'cave.mushroom': ['natural', 'fungal'], 'city.water': ['port'],
    'city.ship': ['port'], 'ruins.water': ['swamp'], 'temple.cover': ['jungle'],
};
const BASE_SLOTS = { forest: 'ground', city: 'ground', world: 'ground', ruins: 'ground' };
// Element and layer names the server gives generated objects, in the editor's language.
const LABELS = {
    room: 'Room {n}', entrance: 'Entrance', goal: 'Goal', cave: 'Cave', passages: 'Passages', maze: 'Maze',
    ruins: 'Ruins', layerFloors: 'Floors', layerWalls: 'Walls and doors', layerObjects: 'Objects', layerLights: 'Lights',
    layerMechanisms: 'Mechanisms', approach: 'Approach', gatehouse: 'Gatehouse', courtyard: 'Courtyard',
    tower: 'Tower', hall: 'Hall', building: 'Building', porch: 'Porch', narthex: 'Narthex', nave: 'Nave',
    sanctum: 'Sanctum', chapel: 'Chapel', vestry: 'Vestry', treasury: 'Treasury', clearing: 'Clearing',
    province: 'Province', plaza: 'Plaza', cavern: 'Cavern', grotto: 'Grotto', greatHall: 'Great hall',
    throne: 'Throne room', barracks: 'Barracks', stables: 'Stables', smithy: 'Smithy', kitchen: 'Kitchen',
    storehouse: 'Storehouse', tavern: 'Tavern', inn: 'Inn', guildhall: 'Guildhall', manor: 'Manor',
    warehouse: 'Warehouse', shrine: 'Shrine', marketHall: 'Market hall', bakery: 'Bakery', tannery: 'Tannery',
    library: 'Library', forest: 'Forest', thicket: 'Thicket', streets: 'Streets', rubble: 'Rubble', land: 'Land',
    river: 'River', beach: 'Beach', plains: 'Plains', woods: 'Woods', desert: 'Desert', swamp: 'Swamp',
    hills: 'Hills', mountains: 'Mountains', snow: 'Snow', water: 'Water', lava: 'Lava', ice: 'Ice',
    sewage: 'Sewage', overgrowth: 'Overgrowth', sand: 'Sand', moss: 'Moss',
    high: 'High ground', shallows: 'Shallows', dock: 'Docks',
    ground: 'Ground', cover: 'Ground cover', path: 'Trail',
    access: 'Entrance approach', bridge: 'Bridge {n}', ford: 'Shallow crossing {n}', bank: 'Bank', deepWater: 'Deep water',
    plate: 'Pressure plate {n}', shortcut: 'Shortcut {n}', trap: 'Trap {n}',
    plateMessage: 'Somewhere, a heavy door grinds open.', shortcutMessage: 'A latch clicks open nearby.',
    trapMessage: 'Click! You triggered a trap.', trapRoll: 'Avoid the trap',
};
const MAX_UPLOAD = 25 * 1024 * 1024;
const UPLOAD_TYPES = ['image/png', 'image/jpeg', 'image/webp', 'image/tiff'];

export function randomSeed() {
    const letters = 'abcdefghjkmnpqrstuvwxyz23456789';
    const values = crypto.getRandomValues(new Uint8Array(8));
    return Array.from(values, value => letters[value % letters.length]).join('');
}

/** The material slots a type and variant use, in the order the form lists them. */
export function slotsFor(type, variant) {
    return (TYPE_SLOTS[type] || []).filter(slot => !SLOT_VARIANTS[`${type}.${slot}`] || SLOT_VARIANTS[`${type}.${slot}`].includes(variant));
}

/** Whether a slot of a type has an include checkbox. */
export function isOptional(type, slot) {
    return slot !== (BASE_SLOTS[type] || 'floor');
}

/** Objects start left out and surfaces start included, unless the GM chose otherwise. */
export function isIncluded(slot, included) {
    return included[slot] ?? SLOT_ROLES[slot] !== 'decoration';
}

/**
 * The recipe's materials and left-out features for a type and variant: unchecked
 * optional slots go to ``omit``; objects without art are never drawn.
 */
export function recipeMaterials(type, variant, theme, included) {
    const slots = slotsFor(type, variant);
    const omit = slots.filter(slot => isOptional(type, slot) && !isIncluded(slot, included));
    return { theme: Object.fromEntries(slots.map(slot => [slot, omit.includes(slot) ? null : theme[slot] || null])), omit };
}

/** The first checked object slot without an image or family, which the form must not submit. */
export function missingArt(type, variant, theme, included) {
    return slotsFor(type, variant).find(slot => SLOT_ROLES[slot] === 'decoration' && isIncluded(slot, included) && !theme[slot]);
}

export function createDungeonGenerator({ root, state, t, locale, signal, isBusy, isDisposed, modals, api,
    library, commit, refreshLibrary, beforeOpen, onPreview }) {
    const $ = selector => root.querySelector(selector);
    let settings = null, working = false;

    function defaults() {
        return { type: 'dungeon', variant: VARIANTS.dungeon[0][0], columns: Math.max(12, state.document.columns),
            rows: Math.max(12, state.document.rows), rooms: 8, loops: 1, doors: true, traps: false, algorithm: 'prim',
            lighting: 'sparse', mechanisms: true, entrance: 'none', entranceStyle: 'path', waterPercent: null,
            waterBanks: true, waterDepth: true, dryRoutes: false, waterCrossings: 'none', seed: randomSeed(), theme: {}, included: {} };
    }
    function labels() {
        return Object.fromEntries(Object.entries(LABELS).map(([key, text]) => [key, t(text)]));
    }
    function materialOptions(select, slot, chosen) {
        const role = SLOT_ROLES[slot];
        const byName = (a, b) => library.assetName(a).localeCompare(library.assetName(b), locale());
        // Surfaces fall back to the map's own colors; objects exist only with art.
        select.replaceChildren(new Option(t(role === 'decoration' ? 'Choose an image or family' : 'Default appearance'), ''));
        const groups = [
            ['Asset families', library.familyGroups(role).map(family => new Option(family.name, 'family:' + family.name))],
            ['Images', state.assets.filter(asset => library.roleFor(asset.id) === role).sort(byName)
                .map(asset => new Option(library.assetName(asset), asset.id))],
            // Library images this project has not classified yet become this slot's type when used.
            ['Other library images', state.assets.filter(asset => !library.assetInfo(asset.id)).sort(byName)
                .map(asset => new Option(library.assetName(asset), 'library:' + asset.id))],
        ];
        for (const [label, options] of groups) {
            if (!options.length) continue;
            const group = document.createElement('optgroup'); group.label = t(label);
            group.append(...options); select.append(group);
        }
        const value = chosen?.family ? 'family:' + chosen.family : chosen?.assetId || '';
        select.value = [...select.options].some(option => option.value === value) ? value : '';
    }
    function slotValue(value) {
        if (!value) return null;
        if (value.startsWith('family:')) return { family: value.slice(7) };
        return { assetId: value.startsWith('library:') ? value.slice(8) : value };
    }
    function hasContent() {
        return ['floors', 'walls', 'doors', 'decorations', 'lights', 'particles', 'shaders', 'regions']
            .some(kind => (state.document[kind] || []).length) || Boolean(state.document.backgroundImage);
    }

    function open(values = settings || defaults()) {
        if (isBusy() || isDisposed() || modals.current) return;
        beforeOpen();
        const modal = $('[data-builder-dungeon-template]').content.firstElementChild.cloneNode(true);
        const form = modal.querySelector('form'), alert = modal.querySelector('[role=alert]'), local = new AbortController();
        const listen = { signal: local.signal };
        const field = name => form.elements[name];
        const slotTemplate = modal.querySelector('[data-builder-dungeon-slot-template]');
        // Choices survive switching types: slots with the same name keep their material, each type its variant.
        const theme = { ...(values.theme || {}) };
        const included = { ...(values.included || {}) };
        const variants = { ...(values.variants || {}), [values.type]: values.variant };
        field('type').value = VARIANTS[values.type] ? values.type : 'dungeon';
        for (const name of ['columns', 'rows', 'rooms', 'loops', 'seed', 'lighting']) field(name).value = String(values[name]);
        field('algorithm').value = values.algorithm || 'prim';
        field('entrance').value = values.entrance || 'none';
        field('entranceStyle').value = values.entranceStyle || 'path';
        field('waterCrossings').value = values.waterCrossings || 'none';
        for (const name of ['waterBanks', 'waterDepth', 'dryRoutes']) field(name).checked = values[name] ?? name !== 'dryRoutes';
        field('waterPercent').value = values.waterPercent ?? '';
        field('mechanisms').checked = values.mechanisms ?? true;
        field('columns').max = String(state.limits.maxColumns || 200);
        field('rows').max = String(state.limits.maxRows || 200);
        // Preserve the GM's choices while switching types.
        const chosen = { doors: values.doors, traps: Boolean(values.traps) };
        modal.querySelector('[data-builder-dungeon-replace]').hidden = !hasContent();
        const type = () => field('type').value;
        const variant = () => field('variant').value;
        function readSlots() {
            for (const select of modal.querySelectorAll('[data-builder-dungeon-material]')) {
                theme[select.dataset.builderDungeonMaterial] = slotValue(select.value);
            }
            for (const box of modal.querySelectorAll('[data-builder-dungeon-include]')) {
                included[box.dataset.builderDungeonInclude] = box.checked;
            }
        }
        function syncRow(row) {
            const box = row.querySelector('[data-builder-dungeon-include]');
            const off = working || box && !box.checked;
            row.querySelector('[data-builder-dungeon-material]').disabled = off;
            row.querySelector('[data-builder-dungeon-upload]').disabled = off;
            row.classList.toggle('is-excluded', Boolean(box && !box.checked));
        }
        function renderSlots() {
            readSlots();
            const names = VARIANT_SLOT_NAMES[`${type()}.${variant()}`] || {};
            const containers = { surfaces: modal.querySelector('[data-builder-dungeon-slots=surfaces]'),
                objects: modal.querySelector('[data-builder-dungeon-slots=objects]') };
            for (const container of Object.values(containers)) container.replaceChildren();
            for (const slot of slotsFor(type(), variant())) {
                const row = slotTemplate.content.firstElementChild.cloneNode(true);
                const name = t(names[slot] || SLOT_NAMES[slot]);
                row.querySelector('[data-builder-dungeon-slot-name]').textContent = name;
                const select = row.querySelector('[data-builder-dungeon-material]');
                select.dataset.builderDungeonMaterial = slot;
                select.id = `builder-dungeon-material-${slot}-${crypto.randomUUID()}`;
                select.setAttribute('aria-label', name);
                const box = row.querySelector('[data-builder-dungeon-include]');
                if (isOptional(type(), slot)) {
                    box.dataset.builderDungeonInclude = slot;
                    box.checked = isIncluded(slot, included);
                } else {
                    // The base surface is always present; its name labels the list.
                    box.remove();
                    row.querySelector('.map-builder-dungeon__include').htmlFor = select.id;
                }
                row.querySelector('[data-builder-dungeon-upload]').dataset.builderDungeonUpload = slot;
                materialOptions(select, slot, theme[slot]);
                syncRow(row);
                containers[SLOT_ROLES[slot] === 'decoration' ? 'objects' : 'surfaces'].append(row);
            }
            // A group heading shows only when its group has slots.
            for (const container of Object.values(containers)) {
                container.hidden = container.previousElementSibling.hidden = !container.children.length;
            }
        }
        function renderVariants() {
            const select = field('variant'), options = VARIANTS[type()];
            select.replaceChildren(...options.map(([value, name]) => new Option(t(name), value)));
            select.value = options.some(([value]) => value === variants[type()]) ? variants[type()] : options[0][0];
        }
        function syncType() {
            const kind = type(), doorless = DOORLESS.includes(kind);
            field('doors').checked = !doorless && chosen.doors && isIncluded('door', included);
            field('doors').disabled = doorless || working;
            field('traps').checked = !NO_TRAPS.includes(kind) && chosen.traps;
            field('traps').disabled = NO_TRAPS.includes(kind) || working;
            modal.querySelector('[data-builder-dungeon-mechanisms]').hidden = kind !== 'puzzle';
            field('mechanisms').disabled = kind !== 'puzzle' || !field('doors').checked || included.wall === false || working;
            field('loops').disabled = NO_LOOPS.includes(kind) || working;
            field('lighting').disabled = kind === 'world' || working;
            field('columns').min = kind === 'castle' ? '24' : '12';
            field('rows').min = kind === 'castle' ? '22' : '12';
            modal.querySelector('[data-builder-dungeon-entrance]').hidden = OPEN_TYPES.includes(kind);
            field('entrance').disabled = OPEN_TYPES.includes(kind) || working || included.wall === false;
            modal.querySelector('[data-builder-dungeon-access]').hidden = OPEN_TYPES.includes(kind) || field('entrance').value === 'none';
            field('entranceStyle').disabled = field('entrance').disabled || working;
            const water = slotsFor(kind, variant()).includes('water');
            modal.querySelector('[data-builder-dungeon-water]').hidden = !water;
            field('waterPercent').disabled = !water || included.water === false || working;
            modal.querySelector('[data-builder-dungeon-water-details]').hidden = !water;
            for (const name of ['waterBanks', 'waterDepth', 'dryRoutes', 'waterCrossings']) {
                field(name).disabled = field('waterPercent').disabled || field('waterPercent').value === '0'
                    || kind === 'world' && ['dryRoutes', 'waterCrossings'].includes(name);
            }
            field('rooms').min = String(MIN_ROOMS[kind] || 2);
            modal.querySelector('[data-builder-dungeon-algorithm]').hidden = kind !== 'labyrinth';
            modal.querySelector('[data-builder-dungeon-cave-doors]').hidden = !doorless;
            const hint = modal.querySelector('[data-builder-dungeon-type-hint]');
            hint.textContent = TYPE_HINTS[kind] ? t(TYPE_HINTS[kind]) : '';
            hint.hidden = !TYPE_HINTS[kind];
        }
        function setWorking(value) {
            working = value;
            for (const control of modal.querySelectorAll('button,input,select')) control.disabled = value;
            form.setAttribute('aria-busy', String(value));
            if (!value) {
                syncType();
                for (const row of modal.querySelectorAll('.map-builder-dungeon__material')) syncRow(row);
            }
        }
        function fail(message) { alert.textContent = message; alert.hidden = false; }
        function read() {
            readSlots();
            const kind = type(), hasWater = slotsFor(kind, variant()).includes('water');
            return { type: kind, variant: variant(), variants: { ...variants, [kind]: variant() },
                columns: Number(field('columns').value), rows: Number(field('rows').value),
                rooms: Number(field('rooms').value), loops: Number(field('loops').value),
                doors: chosen.doors, traps: chosen.traps, mechanisms: field('mechanisms').checked && included.wall !== false,
                entrance: OPEN_TYPES.includes(kind) || included.wall === false ? 'none' : field('entrance').value,
                waterPercent: slotsFor(kind, variant()).includes('water') && field('waterPercent').value !== '' ? Number(field('waterPercent').value) : null, algorithm: field('algorithm').value,
                entranceStyle: field('entranceStyle').value,
                waterBanks: field('waterBanks').checked, waterDepth: field('waterDepth').checked,
                dryRoutes: hasWater && kind !== 'world' && field('dryRoutes').checked,
                waterCrossings: !hasWater || kind === 'world' ? 'none' : field('waterCrossings').value,
                lighting: field('lighting').value, seed: field('seed').value.trim(), theme: { ...theme },
                included: { ...included } };
        }
        // Library images chosen for a slot are classified for its asset type, like an import.
        function classifyChoices(values) {
            const { theme: chosen } = recipeMaterials(values.type, values.variant, values.theme, values.included);
            const pending = Object.entries(chosen).filter(([, value]) => value?.assetId && !library.assetInfo(value.assetId));
            for (const [slot, value] of pending) library.classify(value.assetId, SLOT_ROLES[slot]);
            if (pending.length) commit();
        }
        function close() { if (!working) modal.close(); }
        renderVariants(); syncType(); renderSlots();
        for (const name of ['entrance', 'waterPercent']) field(name).addEventListener('input', syncType, listen);
        field('type').addEventListener('change', () => { readSlots(); renderVariants(); syncType(); renderSlots(); }, listen);
        field('variant').addEventListener('change', () => { variants[type()] = variant(); syncType(); renderSlots(); }, listen);
        for (const name of ['doors', 'traps']) field(name).addEventListener('change', () => {
            chosen[name] = field(name).checked;
            if (name === 'doors') {
                included.door = chosen.doors;
                syncType();
                const box = modal.querySelector('[data-builder-dungeon-include=door]');
                if (box) { box.checked = chosen.doors; syncRow(box.closest('.map-builder-dungeon__material')); }
            }
        }, listen);
        modal.querySelector('[data-builder-dungeon-basic]').addEventListener('click', () => {
            readSlots();
            for (const box of modal.querySelectorAll('[data-builder-dungeon-include]')) {
                box.checked = false; included[box.dataset.builderDungeonInclude] = false;
                syncRow(box.closest('.map-builder-dungeon__material'));
            }
            chosen.doors = chosen.traps = false;
            field('lighting').value = 'none';
            field('mechanisms').checked = false;
            field('waterBanks').checked = field('waterDepth').checked = field('dryRoutes').checked = false;
            field('waterCrossings').value = 'none';
            syncType();
        }, listen);
        modal.querySelector('[data-builder-dungeon-seed]').addEventListener('click', () => { field('seed').value = randomSeed(); }, listen);
        modal.querySelector('[data-builder-dungeon-cancel]').addEventListener('click', close, listen);
        modal.querySelector('[data-builder-dungeon-close]').addEventListener('click', close, listen);
        modal.addEventListener('close', () => { local.abort(); if (modals.current === modal) modals.current = null; }, { once: true });
        signal.addEventListener('abort', () => modal.close(true), { once: true, signal: local.signal });
        modal.addEventListener('change', async event => {
            const row = event.target.closest('.map-builder-dungeon__material');
            if (event.target.matches('[data-builder-dungeon-include]')) {
                readSlots();
                if (event.target.dataset.builderDungeonInclude === 'door') chosen.doors = event.target.checked;
                syncRow(row); syncType(); return;
            }
            // Choosing art for an object includes it.
            if (event.target.matches('[data-builder-dungeon-material]')) {
                const box = row.querySelector('[data-builder-dungeon-include]');
                if (box && event.target.value && !box.checked) { box.checked = true; syncRow(row); }
                return;
            }
            const input = event.target.closest('[data-builder-dungeon-upload]');
            if (!input) return;
            const slot = input.dataset.builderDungeonUpload, file = input.files[0];
            input.value = '';
            if (!file || working) return;
            alert.hidden = true;
            if (!UPLOAD_TYPES.includes(file.type)) { fail(t('Choose a PNG, JPG, WebP or TIFF image.')); return; }
            if (file.size > MAX_UPLOAD) { fail(t('Choose an image up to 25 MB.')); return; }
            if (state.document.assets.length >= (state.limits.maxAssets || 256)) { fail(t('The map has too many assets.')); return; }
            readSlots();
            setWorking(true);
            try {
                // The normal library upload; the image is classified for this slot like an import.
                const body = new FormData(); body.append('file', file);
                const { id } = await api(`/api/containers/${root.dataset.campaignId}/library/upload`, body);
                library.classify(id, SLOT_ROLES[slot]); commit();
                await refreshLibrary();
                theme[slot] = { assetId: id };
                included[slot] = true;
            } catch (cause) {
                if (cause.name !== 'AbortError' && !isDisposed()) fail(cause.message);
            } finally {
                if (!isDisposed()) {
                    setWorking(false);
                    for (const select of modal.querySelectorAll('[data-builder-dungeon-material]')) {
                        materialOptions(select, select.dataset.builderDungeonMaterial, theme[select.dataset.builderDungeonMaterial]);
                    }
                    for (const box of modal.querySelectorAll('[data-builder-dungeon-include]')) {
                        box.checked = isIncluded(box.dataset.builderDungeonInclude, included);
                        syncRow(box.closest('.map-builder-dungeon__material'));
                    }
                }
            }
        }, listen);
        form.addEventListener('submit', async event => {
            event.preventDefault();
            if (working) return;
            alert.hidden = true;
            if (!form.checkValidity()) { form.reportValidity(); return; }
            const values = read();
            const unset = missingArt(values.type, values.variant, values.theme, values.included);
            if (unset) {
                const names = VARIANT_SLOT_NAMES[`${values.type}.${values.variant}`] || {};
                fail(t('Choose an image or a family for {slot}, or uncheck it.', { slot: t(names[unset] || SLOT_NAMES[unset]) }));
                modal.querySelector(`[data-builder-dungeon-material="${unset}"]`).focus();
                return;
            }
            try { classifyChoices(values); }
            catch (cause) { fail(cause.message); return; }
            setWorking(true);
            try {
                const result = await generate(values);
                settings = values;
                modal.close();
                onPreview(result, values);
            } catch (cause) {
                if (cause.name !== 'AbortError' && !isDisposed()) fail(cause.message);
            } finally {
                if (!isDisposed() && modal.isConnected) setWorking(false);
                else working = false;
            }
        }, listen);
        modals.current = modals.mount(modal, { canClose: () => !working });
        field('seed').focus({ preventScroll: true });
    }

    function generate(values) {
        const { variants, included, ...recipe } = values;
        const { theme, omit } = recipeMaterials(values.type, values.variant, values.theme, included || {});
        return api('/dungeons/preview', {
            projectId: state.id, name: state.document.name, background: state.document.background,
            assets: state.document.assets, labels: labels(),
            recipe: { ...recipe, theme, omit, cellSize: state.document.cellSize },
        });
    }

    async function reroll() {
        const values = { ...(settings || defaults()), seed: randomSeed() };
        const result = await generate(values);
        settings = values;
        onPreview(result, values);
    }

    return { open, reroll, get settings() { return settings; } };
}
