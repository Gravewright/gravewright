// features/effects/ui/EffectPicker.native.js
import { text as gwText } from "../../../shared/config/i18n/text.js";
import { shaderPresets } from "../../scene-layers/lib/shader-presets.js";
import { effectLabels } from "../model/legacy-labels.js";
import EffectPreview from "./EffectPreview.native.js";
import { widget } from "../../../native/widget.js";
var PhCloud = "PhCloud";
var PhFireSimple = "PhFireSimple";
var PhDotsThreeOutline = "PhDotsThreeOutline";
var PhSparkle = "PhSparkle";
var PhCloudRain = "PhCloudRain";
var PhSnowflake = "PhSnowflake";
var PhLightbulb = "PhLightbulb";
var PhLeaf = "PhLeaf";
var PhCirclesThreePlus = "PhCirclesThreePlus";
var PhWind = "PhWind";
var PhDrop = "PhDrop";
var PhPentagram = "PhPentagram";
var PhCode = "PhCode";
var PhCodeBlock = "PhCodeBlock";
var PhX = "PhX";
var EffectPicker_native_default = widget([{ "tag": "section", "attrs": { "ref": "panel", "class": "effect-picker", "role": "dialog", "data-window-top-boundary": ".game-menubar", "data-window-key": "effect-picker", "data-window-sizing": "content" }, "bind": { "class": "({ 'effect-picker--shader': kind === 'shader' })", "aria-label": "(title)", "data-window-key": "(`effect-picker-${kind}`)", "aria-modal": "('false')" }, "events": [{ "event": "keydown", "code": "emit('close');", "mods": ["esc", "stop"] }], "children": [{ "tag": "header", "attrs": { "class": "effect-picker__header", "data-move-handle": "" }, "bind": {}, "events": [], "children": [{ "tag": "strong", "attrs": {}, "bind": {}, "events": [], "children": [{ "tag": "component", "attrs": {}, "bind": { "is": "(kind === 'shader' ? PhCode : PhSparkle)" }, "events": [], "children": [] }, { "value": "(title)" }] }, { "tag": "button", "attrs": { "type": "button", "data-window-action": "close" }, "bind": { "aria-label": "(gwText('Close picker'))" }, "events": [{ "event": "click", "code": "emit('close');", "mods": [] }], "children": [{ "tag": "PhX", "attrs": {}, "bind": {}, "events": [], "children": [] }] }] }, { "tag": "div", "attrs": { "class": "effect-picker__body" }, "bind": {}, "events": [], "children": [{ "tag": "EffectPreview", "attrs": {}, "bind": { "kind": "(kind)", "choice": "(previewChoice)", "label": "(previewLabel)" }, "events": [], "children": [] }, { "tag": "div", "attrs": { "class": "effect-picker__particles" }, "bind": { "aria-label": "(gwText('Particle types'))" }, "events": [{ "event": "mouseleave", "code": "hovered = undefined;", "mods": [] }], "children": [{ "tag": "button", "attrs": { "type": "button" }, "bind": { "key": "(id)", "aria-pressed": "(particle === id)" }, "events": [{ "event": "mouseenter", "code": "hovered = id;", "mods": [] }, { "event": "focus", "code": "hovered = id;", "mods": [] }, { "event": "click", "code": "emit('choose', id);", "mods": [] }], "children": [{ "tag": "component", "attrs": {}, "bind": { "is": "(icon)" }, "events": [], "children": [] }, { "tag": "span", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(effectLabels[`lighting.particles.${id}`])" }] }], "each": { "names": ["icon", "id"], "value": "(icons)" } }], "when": "(kind === 'particle')" }, { "tag": "template", "attrs": {}, "bind": {}, "events": [], "children": [{ "tag": "div", "attrs": { "class": "effect-picker__presets", "role": "listbox" }, "bind": { "aria-label": "(gwText('Shader presets'))" }, "events": [{ "event": "mouseleave", "code": "hovered = undefined;", "mods": [] }], "children": [{ "tag": "button", "attrs": { "type": "button", "role": "option" }, "bind": { "key": "(preset.id)", "data-shader-preset": "(preset.id)", "aria-selected": "(shader === preset.id)", "title": "(preset.description)" }, "events": [{ "event": "mouseenter", "code": "hovered = preset.id;", "mods": [] }, { "event": "focus", "code": "hovered = preset.id;", "mods": [] }, { "event": "click", "code": "emit('choose', preset.id);", "mods": [] }], "children": [{ "tag": "span", "attrs": { "class": "effect-picker__swatch" }, "bind": { "style": "({ '--preset-color': preset.color })" }, "events": [], "children": [] }, { "tag": "span", "attrs": { "class": "effect-picker__label" }, "bind": {}, "events": [], "children": [{ "tag": "strong", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(preset.name)" }] }, { "tag": "small", "attrs": {}, "bind": {}, "events": [], "children": [{ "value": "(preset.category)" }] }] }], "each": { "names": ["preset"], "value": "(shaderPresets)" } }] }, { "tag": "button", "attrs": { "class": "effect-picker__custom", "type": "button" }, "bind": { "aria-pressed": "(!shader)" }, "events": [{ "event": "mouseenter", "code": "hovered = '';", "mods": [] }, { "event": "focus", "code": "hovered = '';", "mods": [] }, { "event": "click", "code": "emit('choose', '');", "mods": [] }], "children": [{ "tag": "PhCodeBlock", "attrs": {}, "bind": {}, "events": [], "children": [] }, { "value": "(gwText('Custom shader'))" }] }], "otherwise": true }] }] }], (options, { ref, computed, watch, onMounted, onBeforeUnmount, nextTick, defineExpose }) => {
  const HttpClient = options.HttpClient;
  const BlockStateApi = class {
    command(_c, _b, a, b, p) {
      return options.command(a, b, p);
    }
    state() {
      return options.read();
    }
  };
  const props = options.props;
  const emit = options.emit;
  const icons = { smoke: PhCloud, ember: PhFireSimple, dust: PhDotsThreeOutline, arcane: PhSparkle, rain: PhCloudRain, snow: PhSnowflake, firefly: PhLightbulb, leaves: PhLeaf, bubbles: PhCirclesThreePlus, ash: PhWind, blood: PhDrop, runes: PhPentagram };
  const title = computed(() => props.kind === "particle" ? gwText("Particles") : gwText("Shader presets"));
  const hovered = ref();
  const previewChoice = computed(() => hovered.value ?? (props.kind === "particle" ? props.particle : props.shader));
  const previewLabel = computed(() => props.kind === "particle" ? effectLabels[`lighting.particles.${previewChoice.value}`] ?? gwText("Particles") : shaderPresets.find((p) => p.id === previewChoice.value)?.name ?? gwText("Custom shader"));
  const panel = ref();
  function place() {
    const trigger = document.querySelector(`[data-effect-tool="${props.kind}"]`);
    if (!trigger)
      return;
    const r = trigger.getBoundingClientRect();
    const width = panel.value?.getBoundingClientRect().width ?? (props.kind === "shader" ? 754 : 430);
    Object.assign(panel.value.style, { left: `${Math.max(8, Math.min(innerWidth - width - 8, r.left))}px`, bottom: `${innerHeight - r.top + 8}px` });
  }
  onMounted(() => {
    place();
  });
  return { gwText, PhCloud, PhFireSimple, PhDotsThreeOutline, PhSparkle, PhCloudRain, PhSnowflake, PhLightbulb, PhLeaf, PhCirclesThreePlus, PhWind, PhDrop, PhPentagram, PhCode, PhCodeBlock, PhX, shaderPresets, effectLabels, EffectPreview, icons, title, hovered, previewChoice, previewLabel, panel, place, emit: options.emit };
});
export {
  EffectPicker_native_default as default
};
