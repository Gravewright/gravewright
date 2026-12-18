# Detect walls

[Documentation](../README.md) · [Português](../pt-BR/wall-training.md)

The magic wand in **Walls** opens compact controls in the shared system window
(reset, detach, minimize, close). Painting remains directly on the tabletop.
The window is at most 320 pixels wide, including restored layouts, with sample
classes and brush size in two columns. Dragging the header leaves the map still;
moving the brush cursor does not redraw the sample raster.

**Architecture** controls the centerlines: **Straight** favors longer segments and
fits horizontal, vertical and 45° diagonal lines, **Organic** preserves more curve detail
for caves, and **Hybrid** (default) balances both. The selection also chooses the
training profile: Straight uses directional line descriptors at
0°, 45°, 90° and 135°; Organic uses orientation-independent ridge, curvature and
local-contrast descriptors; Hybrid combines both. Color and local texture are
shared. These are learned cues, not rules that override painted labels. The
selection is retained when returning to **More samples**; each new preview
retrains from the existing samples using that profile, without relabeling them.
It also chooses a distinct training algorithm: **Straight → Extra Trees**,
**Organic → Random Forest**, **Hybrid → Gradient Boosting**. The feature profiles
remain in place; changing architecture changes both the estimator and its input
descriptors. These are default associations, not a proven ranking of algorithms
for every map style. Compare results on representative held-out maps before
assuming any model is more accurate for caves or mixed architecture.

Detection requires at least **15 separate green regions** in the current map’s training samples, plus examples of **Not wall**. The counter counts connected painted regions, not pixels, storage cells or repeated strokes over the same region. Touching marks count as one. Each scene has its own marks, including scenes that use the same image. Evaluation and Ignore samples do not count. Erasing, relabeling and Undo/Redo update the count. This is a geometric diversity check; it cannot identify whether two marks belong to the same physical wall.


Samples, the minimum count and model fitting are isolated by scene and current image. Opening another map starts with its own saved labels (zero on an unmarked map); returning restores the original labels. Switching scenes closes the tool and clears its preview and Undo/Redo history. Training labels from other maps never enter the current classifier. Only maps explicitly reserved for evaluation can contribute held-out metrics; they do not fit the model or unlock detection. Cached models are bound to their scene and image; older campaign-wide models require retraining, preserving saved annotations.

There is no sample-count quota. Closing the tool or switching maps retains the
pending annotations. Confirming atomically creates the reviewed walls and discards
that scene's samples (including older map images), classifier, evaluation and
training/preview history from the database. Other maps' pending work is retained.
Reopening after confirmation starts at 0/15. A failed confirmation retains the
pending work; a repeated confirmation request cannot duplicate walls. Closing the
tool also releases its browser canvases and in-memory history.

1. Paint **Walls** or **Not wall** examples. **Eraser** removes only the touched
   labels; repainting changes their class. Samples save after each stroke.
2. **Detect walls** trains the selected classifier and previews wall segments
   on the current map. No scene walls change during this step.
3. Optionally, **Refine** cleans the current preview once, without retraining or
   saving walls. Review the updated lines on the map.
4. **More samples** returns to painting. **Confirm** adds exactly the previewed
   segments as ordinary, editable walls and discards the temporary training data.
   Existing walls are retained and exact
   duplicates are skipped. Closing the window discards an unconfirmed preview.

Refinement runs in this order: remove short isolated open strokes; collapse tiny
solid loops attached to a wall into its centerline; prune short terminal branches;
join nearby facing endpoints with wall evidence; then simplify segments using
the selected architecture. Junctions are recomputed between stages. Independent
closed loops, including small cave pillars, remain closed. A loop with a non-wall
interior or explicit wall marks does not qualify for collapse. A loop attached
at only one junction loses its tiny lobe; a substantial supported extension
remains as a terminal centerline, leaving the wall intact.
Green anchors and short pieces cut by exclusions are protected. Gap joins use
the same conservative passage checks as detection. Straight alignment fits
0°/45°/90° directions and intersects corners; Organic preserves curves and Hybrid
uses intermediate simplification. Red and purple masks clip the finished lines
last, without closing or outlining excluded areas. Refinement reuses the trained
model, computes support in memory and writes no images. It replaces the signed
preview; only **Confirm** changes scene walls. Retrying the same operation is
idempotent, and an already refined preview cannot undergo cumulative cleanup.

Refinement recognizes exact contacts in the middle of a segment and removes
overlapping subdivisions before inspecting connectivity. Small solid polygon
clusters with internal diagonals can collapse into a connected line or branch;
their limits follow local wall thickness. Isolated open strokes use an 18–24
classifier-pixel cutoff, while connected walls and marked or exclusion-cut pieces
remain protected. An unsupported shortcut only prevents simplification locally,
not along the entire wall. Collinear subdivisions merge without moving the wall,
including painted stretches, reducing the number of saved wall objects. These
checks preserve independent closed pillars and retain the final exclusion cut.

Small disconnected trees are also removed when their extent is below 24
classifier pixels and total length below 48, unless painted or cut by an
exclusion. Terminal spurs are pruned repeatedly with a cumulative 12–18 pixel
length budget based on local thickness, so exposing another branch does not
allow pruning to advance indefinitely. A bent solid two-sided link can become
a supported centerline following its bend when a straight shortcut is invalid.
If that centerline is unsupported, the shorter existing side is retained;
the fallback removes the redundant side without introducing a new shortcut.

Curve simplification tolerates narrow uncertain texture defects next to an
existing wall, while rejecting confident floor pixels. This support is used
only for reducing detail and collapsing attached noise, never for detecting
new walls or joining gaps. Refine uses bounded deviations of 4 classifier pixels
for Organic, 4.5 for Hybrid and 5 for Straight, and still requires each shortcut
to stay in supported wall pixels. Continuous green strokes retain their ends
and junctions; their internal subdivisions can merge only within the painted
stroke. Painted cycles retain a bend on each side so they cannot collapse into
duplicate lines. Ignore clips the final result rather than creating extra
vertices around its boundary. The initial preview also simplifies texture
detail, with finer tolerances than Refine.

Use **W** for walls, **E** for the eraser, **G** for not wall and **I** for ignore. **A** or **−**
reduces thickness; **D** or **+** increases it. The slider adjusts brush and line
thickness from 1 to 64 pixels. Keys work only while the tool is active, without
intercepting text fields or other modals. The eraser always uses a round brush
with its own size. Switching to it restores the eraser size and locks Shape to
Brush; returning to Walls, Not wall or Ignore restores the painting shape and
thickness. The slider and size shortcuts change only the active tool's size.

The **Undo** and **Redo** icon buttons to the right of Architecture restore painting,
relabeling, Ignore and erasing, up to 50 steps while the tool remains open. A new
changed stroke discards redo. Buttons are disabled during strokes, requests and
preview, or when their history is empty. Shape and size settings are unaffected.
Closing or reloading clears the window's history, while saved labels remain.
The server records compressed numeric changes in operation receipts, not image
snapshots. Restoring checks ownership, scene, source, dataset revision and the
current labels; retries reuse their receipt, and conflicting edits reload the
latest labels instead of overwriting another GM's work. Undo does not remove
confirmed scene walls.

Training/detection and refinement display an indeterminate activity bar until
the request completes or fails. The translated status identifies the operation;
no percentage is estimated. Reduced-motion preferences disable the animation.

Choose **Brush**, **Rectangle**, **Polygon** or **Line**. Drag to paint, fill a
rectangle or draw a thick line. Click polygon vertices and finish with a double
click, Enter or a click on its first vertex; Backspace removes its last vertex.
Escape cancels an unfinished shape before closing the window. All shapes support
both classes and ignoring; erasing always uses the brush. Right-drag pans; the wheel zooms. The GM's maximum zoom
is 12.8×; the player ceiling remains 3.2×.

## Model, storage and consistency

The server uses scikit-learn's `ExtraTreesClassifier` for Straight and
`RandomForestClassifier` for Organic: 64 trees, balanced class weights,
deterministic seed, maximum depth 12 and 128 leaves per tree. Hybrid uses
`GradientBoostingClassifier`: 64 sequential regression trees, depth 3, at most
8 leaves per tree, learning rate 0.1 and the same deterministic seed. Its sample
weights apply the same class balancing used by the forests. Detection multiplies
the non-wall class weight by 1.25; larger negative
areas do not overwhelm wall examples. Both training classes still need examples.
Legacy training retains equal class weights. Numeric tree arrays are stored as JSON;
no pickle files, sample image files, image crops or image caches are written.
Models use the versioned `wall-ensemble-pixels-v4` schema and record their
estimator, architecture and feature count (25 Straight, 26 Organic, 34 Hybrid). Training,
held-out evaluation and inference all use the same profile on every map; readers
reject incompatible descriptor dimensions. The common color/texture descriptors
use stable variance calculations. Directional descriptors cover 9- and 17-pixel
spans; organic descriptors use scale-normalized Hessian eigenvalues and local
contrast at scales 1, 2 and 4. Forest inference averages leaf probabilities;
boosting stores the initial log odds, learning rate and regression leaf values,
then applies the logistic function to their accumulated score. Scalar evaluation
and batched inference are tested against scikit-learn probabilities after JSON
serialization. Existing Extra Trees v1 patch, v2 pixel and v3 profile models remain
readable; the next detection trains the selected v4 model automatically.
Labels, source fingerprints, coordinates, compact pixel runs and numerical
descriptors are stored in the campaign database. The original map tiles are read
in memory to compute color, contrast, edge and luminance features.

Painted marks override inference after smoothing: red **Not wall** pixels are
cleared and green **Walls** pixels are forced into the detection mask. Cleanup
protects explicitly marked walls. The last stroke replaces any earlier label.

Purple **Ignore (I)** is optional: it has no class label or feature descriptors
and contributes neither training rows nor evaluation rows. It leaves the mask
used to trace centerlines unchanged. After simplification and alignment, the
finished lines are clipped at exact ignored-pixel boundaries. Crossing walls stop
at the borders, without a closing edge or a detour around the ignored area. This
does not teach the model that similar areas are negative: mark rock, logos and
other unwanted textures with **Not wall** to teach that distinction. **More
samples** handles ambiguous steps and changes in floor height. Ignore is stored
as a nullable label in migration `0019`; existing boolean labels are preserved.

Training uses a raster pyramid level of at most 1024 pixels on the longest side.
Annotations are grouped by class in 32-pixel cells, with a limit of 2,000 samples
per campaign. Detection samples up to 32 painted pixels per cell/class and uses
the same per-pixel color, multiscale contrast, gradient and ridge descriptors for
training and inference. Feature planes stay in memory. Existing annotations are
reused; an older patch classifier is retrained automatically by **Detect walls**.
The legacy train/preview endpoints retain their patch-format compatibility.

The preview thins the predicted wall regions into single internal centerlines
using [Zhang–Suen thinning](https://doi.org/10.1145/357994.358023), implemented with
the existing NumPy/SciPy dependencies. Connected junctions share exact endpoints;
room walls form one loop instead of an inner and outer outline. Small isolated
fragments and short terminal spurs are removed. Component cleanup considers area,
span, separation from substantial components and explicit wall marks; a short
wall connected to a larger one is not treated as an isolated fragment. Spur pruning
compares branch thickness with the attached wall, preserves substantial short
branches and explicit green marks, and never removes a closed loop. Compact blobs
that thin to a point do not generate a wall segment.

Nearby free ends can be joined when both tangents face the gap, wall thicknesses
are comparable and the classifier supports a short uncertain interruption. The
search is bounded to 24 classifier pixels; unsupported portions total at most
8 pixels, with stricter limits for thin walls. Confident non-wall pixels, longer
openings, misaligned ends and any red or purple mark veto a join. No lone endpoint
is extended towards a passage. Ambiguous larger gaps remain for green samples or
manual walls; proximity alone is not evidence that a doorway should be closed.

The preview has at most 1,024 segments. Simplification increases within the
architecture's limits: 3–6 classifier pixels for Hybrid, 1.5–6 for Organic, and
4–8 for Straight. Chords are checked against the predicted wall region so they
do not cut through classified non-wall areas. Straight fits lines to multiples
of 45° and recomputes corners at their intersections, moving coordinates by at
most 6 classifier pixels per axis. A corner's movement must also stay inside the
wall so snapping cannot jump across a classified passage. Shared junctions stay connected. Unsupported
or excessive movements are rejected; painted exclusions take priority over
alignment. The final clipping step cannot create border walls. Geometry still over budget is rejected before
confirmation; it is never truncated to fit. Missed walls and false positives
still require more examples or manual correction. Zoom does not increase the
classifier's input resolution. No image files or feature caches are written.

Sampling does not broadcast a scene reload or re-fetch the map. Confirmation
uses a signed preview tied to the map image, training revision and scene state.
A changed or expired preview requires detection again. Repeated delivery of the
same operation cannot duplicate walls. Only confirmation broadcasts changed scene
layers; it does not reload raster tiles. All operations remain GM-only.

Legacy square annotations remain usable until confirmation. Whole-database backups
include pending training data; portable campaign exports and campaign restore points
do not include it. Earlier backups are not rewritten when a training session is discarded.

## The 70% target

The goal remains 70% mean balanced accuracy on held-out maps, not a guaranteed
result. The backend retains independent evaluation partitions and averages both
class recalls per map, then averages eligible maps equally. Exact duplicate images
cannot belong to both training and evaluation. Maps with fewer than two examples
of either class are excluded. The compact painting controls omit these diagnostics;
the service evaluation remains available for tests and assessment. Synthetic tests
verify behavior, not accuracy on representative real maps.

Validation: `gravewright.maps.tests.test_wall_training`, the board-input and
shortcut Node tests, and `tests/e2e/wall_training.py` cover the model, data isolation,
review/confirmation, retry safety, lack of sample-image writes, absence of scene
reloads during painting, zoom, shortcuts and the shared window in en/pt-BR/es.

## Database transactions

Image decoding, annotation masks/descriptors, model fitting, prediction, refinement
and response projection run before opening the write transaction. The final
transaction rechecks GM access, the original dataset revision, scene/raster
metadata for every input map, and the preview's scene revision. Only then does it
save samples/model, confirmed walls and the operation receipt together. A stale
candidate returns a conflict; it never overwrites newer samples or silently
adopts their revision. Concurrent delivery of the same request replays its receipt
without duplicating edits or walls. Receipt projection also runs outside the lock.
This keeps lengthy classification work from holding SQLite's single-writer lock
and delaying presence renewal. Computation time itself still depends on the map
and selected model.

`gravewright.maps.tests.test_wall_training_transactions` exercises a presence
write on a separate database connection during expensive stages, overlapping
sample/scene/raster edits, revoked permissions and simultaneous request retries.

## Interface translations

The tool uses the official Translator adapter for controls, guidance, progress,
accessibility labels and server errors. `wall_training_messages.json` inventories
English source keys for the Translator authoring workflow, not runtime translations.
Reviewed translations live in Translator's `en`, `pt-BR` and `es` catalogs and its
`scripts/reviewed.json`. Host corrections keep installed compatible Translator
packages working without rewriting signed archives. Open errors and progress
labels are translated again when the interface language changes. The guide
describes an attempt to detect walls, not a guaranteed result.

`tests/e2e/wall_training_translations.py` exercises the translated controls, guide,
progress, server errors and live language changes in en/pt-BR/es at 1440px and
320px. It simulates detection/refinement responses to isolate interface states;
the model itself is covered by the wall-training suites above.
