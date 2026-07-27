---
name: layer2rig-safe-workflow
description: Safely package approved RGBA layers for Cubism, inspect, preview, validate, and extend layered Live2D Cubism rigs through Cubism Bridge. Use when Codex packages a single-layer or multi-layer Cubism-safe PSD, resumes a Layer2Rig Lab project, handles a frozen .cmo3 baseline, audits Cubism document/model identity, previews authored parameter values, scopes a rollback-capable Deformer or parameter experiment, validates a human save, or prepares publishable Layer2Rig evidence without distributing licensed sample assets.
---

# Layer2Rig Safe Workflow

Treat the Cubism document, its disk file, and its visible preview as separate
states. Bind all three before acting, preserve frozen baselines byte-for-byte,
and keep creative judgment and document lifecycle actions with the human.

## Classify the request

Choose exactly one action class before calling a Cubism tool:

- **Package**: turn already-approved, full-canvas RGBA PNG layers into a
  validated PSD. This is an offline file operation; do not call a Cubism tool
  or make creative segmentation decisions.
- **Inspect**: read connection, permissions, identity, parameters, objects, or
  hierarchy. Do not move a preview value.
- **Preview**: temporarily display an already-authored parameter state. Do not
  edit model definitions.
- **Edit**: change model structure or keyforms on an approved working copy.
- **Human checkpoint**: ask the human to open, import, save, place a creative
  pivot, accept licensing, or judge the visible result.

Do not silently expand an inspection into a preview or an edit.

## Package approved layers

Use the PSD writers only when the layer artwork, names, order, canvas, and
coordinates are already approved. The scripts do not segment artwork or judge
whether the parts will deform well.

For one full-canvas RGBA PNG:

```bash
python3 -B scripts/write_single_layer_psd.py \
  --input ./parts/MouthInside.png \
  --output ./build/MouthInside.psd \
  --layer-name MouthInside \
  --report ./build/MouthInside.validation.json
```

For multiple equal-size, full-canvas RGBA PNGs, create a schema-version-1 JSON
plan with `canvas`, ordered `layers`, and `outputPsd`, then run:

```bash
python3 -B scripts/create_uncompressed_multi_layer_psd.py \
  --plan ./mouth-parts.plan.json \
  --report ./build/MouthParts.validation.json
```

Both writers must:

- refuse to overwrite an existing PSD or report;
- include the standard 72 ppi `ResolutionInfo` record used to avoid the Cubism
  5.4 Alpha empty-resource parser failure;
- store layer and composite channels uncompressed;
- reopen the result, prove exact pixels and layer names, and emit `PASS`;
- leave Cubism import, visible review, and model saving to the human.

Treat a missing or failed report as a failed package. A passing report is a
preflight result, not proof that every Cubism build will accept the artifact.

## Restore project state

1. Read `docs/NEXT_TASK_HANDOFF.md` when present.
2. Read every file the handoff marks as authoritative.
3. Call `cubism_status`, then `cubism_context`.
4. Match the exact document path, document UID, model UID, and edit mode.
5. If a frozen model is open, verify its disk hash before any preview or edit.
6. Read parameter definitions and current values. Confirm every value expected
   to be neutral equals its configured default.
7. Summarize the recovered milestone and recommend one bounded next scope.

Use `scripts/verify_frozen_model.py` for deterministic disk checks:

```bash
python3 scripts/verify_frozen_model.py \
  --path /absolute/path/model.cmo3 \
  --sha256 EXPECTED_SHA256 \
  --size EXPECTED_BYTES
```

Treat any mismatch as a stop condition. Do not repair, resave, or overwrite a
frozen file.

## Inspect safely

- Use `cubism_status`, `cubism_context`, and `cubism_read` freely.
- Pass the Cubism API version required by the method. Use `1.1.0` for structure
  reads such as `GetDeformerStructure`.
- Prefer exact IDs and UIDs over visible names.
- Record request IDs for evidence when the result closes a checkpoint.
- Do not call `cubism_preview` merely to prove the tool exists; tool discovery
  is sufficient.

## Preview an authored state

Before the first preview in a task, read
`references/safety-contract.md`, section **Transient preview contract**.

Use this exact sequence:

1. Read the parameter definition, range, and configured default.
2. Read and record the current value.
3. Set one bounded value with `cubism_preview`.
4. Read the value back.
5. Capture or review the visible result at the checkpoint.
6. Set every controlled parameter to its configured default.
7. Read back and verify the defaults.
8. Call `ClearParameterValues`.
9. Read back once more.

Never replace steps 6–9 with `ClearParameterValues` alone. In Modeling view,
clear can release external control while leaving the visible value unchanged.
If cleanup cannot be proven, stop and tell the human exactly which parameter
may still be controlled.

## Run a persistent experiment

Before any `cubism_edit`, read all of
`references/safety-contract.md`.

Proceed only when:

- the active file is a separately named working copy;
- the frozen source hash is known and still matches;
- the exact edit scope and preserved invariants are written down;
- the user has authorized the bounded milestone.

For a new structural pattern, run a canceled probe first. Wrap persistent work
in `EditBegin`/`EditEnd`, read every affected object during the transaction,
and verify again after commit. Cancel on any identity or invariant mismatch.

Keep these actions human-owned:

- Cubism mouse, keyboard, menus, open/import, Save, Save As, and Close;
- creative pivot placement;
- licensing acceptance;
- final visual judgment.

After a human save, verify size, modification time, SHA-256, live identity,
parameter defaults, keyforms, pivots, hierarchy, and every preserved baseline.

## Publish safely

Exclude sample-derived PSD, `.cmo3`, `.moc3`, `.can3`, screenshots, tokens,
`.local/`, and cache files from distributable output. Keep plans, schemas,
scripts, redacted reports, and method documentation only when their licenses
and privacy boundaries allow publication.

Do not claim production-ready rigging, automatic creative judgment, PSD import
automation, mesh authoring, or document-save automation. PSD packaging and
preflight validation are implemented; Cubism import is still human-owned.

## Report the outcome

State:

- the action class used;
- exact document/model binding;
- whether any transient or persistent state changed;
- cleanup or rollback evidence;
- frozen hashes before and after;
- human checkpoints still pending;
- the smallest safe next action.
