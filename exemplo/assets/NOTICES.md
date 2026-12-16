# Local prototype assets

- `tokens.css`: unchanged copy of the host's design tokens.
- `dock.js`: snapshot of `gravewright/table/dock.json`.
- `house-menu.css`: unchanged copy of the host's house-menu stylesheet.
- `house-templates.js`: local renderings of
  `gravewright/table/jinja2/gravewright_table/house.html`, using synthetic data
  and the official catalogs. Host event bindings and remote form actions are
  removed; `house.js` supplies disposable, in-memory behavior.
- `translator.js`: the host's official Translator adapter (`i18n.js`) and
  `lifetime.js`, wrapped as a classic script so a `file://` preview works.
  Only module packaging was changed.
- `catalogs.js`: snapshots of the official Gravewright Translator catalogs
  (`en`, `pt-BR`, `es`) and existing host overrides.
- `icons.js`: SVGs from the existing local Phosphor and RPG icon collections.
  Phosphor is Copyright 2020 Phosphor Icons, MIT; the original notice is retained
  in `PHOSPHOR-LICENSE.txt`.
- The crossed-swords icon is by Lorc, [Game-icons.net](https://game-icons.net/),
  licensed under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).
  Source SVG is unmodified; its color is applied using a CSS mask.
- The backpack and open book icons are from CoMiGo Fantasy Icons by Cosmo
  Myzrail Gorynych, [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).
  Source: [CoMiGo Fantasy Icons](https://comigo.itch.io/fantasy-icons-ink).

Host-derived source remains subject to the repository's `LICENSE` and
`LICENSE-EXCEPTION`. No third-party map artwork or private campaign data is used.
