# Layer2Rig Lab — Cubism Safety Workflow

**Layer2Rig** means **layer-to-rig**: a workflow that takes an approved
layer/part plan and turns it into small, inspectable Cubism rig operations.

This repository contains the portable Cubism side of the Layer2Rig Lab Build
Week project: a local Codex marketplace, a Cubism Bridge MCP server, a safety
workflow skill, and a narrow pre-import PSD compatibility packager. It is
deliberately **not** a one-click Live2D rigger.

## What it does

- inspect the local Cubism connection, document/model identity, parameters,
  objects, and hierarchy;
- perform bounded transient parameter previews and explicitly restore neutral
  state;
- allow scoped Cubism edits only through the documented bridge surface;
- guide a human-in-the-loop workflow: validate identity, use a cancelable
  probe, read results back, request visual review, then hand saving to a human;
- package one or more approved full-canvas RGBA PNG layers as deterministic,
  uncompressed PSDs with the metadata Cubism 5.4 Alpha expects;
- reopen generated PSDs, verify their structure and pixels, and emit a JSON
  validation report before a human imports anything;
- package the workflow as a local Codex plugin with distribution-safety checks.

## Scope boundary

The wider research experiment began with layered character art, but this
hackathon repository contains only portable workflow code. Photoshop layer
inspection and creative image decomposition were inputs to the research, not
product automation being submitted here. The PSD utilities package already
approved transparent layers; they do not decide how artwork should be cut,
control Photoshop, or import anything into Cubism.

No Photoshop automation, generated PSDs, `.cmo3` files, tokens, sample
screenshots, or raw reports with local paths are included.

## Tested workflow

The workflow was validated on an official Live2D Mark-kun sample case study:

- 32 ArtMeshes and 16 Parts reconciled against an approved plan;
- 17 of 17 rig-plan checks passed;
- M1 validated Head Z, M2 nested Body Z, M3 validated one arm, and M4R
  repeated the bounded arm procedure on the opposite side;
- each unfamiliar structural operation was first exercised in a canceled
  transaction before a scoped working-copy change;
- human review retained pivots, visible acceptance, licensing, and saving.

This demonstrates a safer, repeatable **method**, not cross-character
copy-paste rig data or production-ready automatic rigging. See
[the public validation summary](docs/VALIDATION_SUMMARY.md).

## Quick check

The package uses only the Python standard library for these checks:

```bash
python3 -B distribution/plugins/layer2rig-lab/scripts/test_server.py
python3 -B distribution/plugins/layer2rig-lab/scripts/validate_distribution.py \
  distribution/plugins/layer2rig-lab
```

Expected result: both commands pass. The second command also rejects tokens,
sample model assets, local paths, `.DS_Store`, and unfinished placeholders.

The optional PSD regression suite requires NumPy and Pillow:

```bash
python3 -m pip install \
  -r distribution/plugins/layer2rig-lab/requirements-psd.txt
python3 -B \
  distribution/plugins/layer2rig-lab/scripts/test_psd_writers.py
```

It generates only temporary fixtures and checks single-layer and multi-layer
output, Unicode layer names, deterministic bytes, the 72 ppi `ResolutionInfo`
record, exact pixels, overwrite refusal, and plan path containment. See
[Cubism-safe PSD packaging](docs/CUBISM_SAFE_PSD.md) for the plain-language
compatibility explanation and usage.

## Install locally in Codex

This changes local Codex configuration, so perform it only when you want to
test the plugin.

```bash
codex plugin marketplace add <absolute-path-to-this-repo>/distribution
codex plugin add layer2rig-lab@layer2rig-local
```

Start a new Codex task after installation. Then open Cubism 5.4 Alpha in
Modeling mode and grant the bridge **Allow** permission. Grant **Edit** only
when working on a separately named, human-approved working copy.

## How Codex and GPT-5.6 were used

GPT-5.6 was used for visual and structural reasoning over layered-art evidence,
Cubism structure, and validation results. Codex orchestrated the local workflow
and the Cubism Bridge calls. The system did not make creative or lifecycle
decisions autonomously: people retained pivot placement, visible-result review,
licensing, and document save decisions.

## Asset and scope boundary

The validation case used the official Live2D Mark-kun sample data. The artwork,
PSD, and base model are not owned by this project and are not distributed here.
Read [the asset boundary](docs/ASSET_BOUNDARY.md) before publishing derivatives
or reusing the test case.
