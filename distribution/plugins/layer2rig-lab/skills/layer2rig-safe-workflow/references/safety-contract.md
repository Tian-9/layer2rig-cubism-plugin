# Layer2Rig safety contract

Use this reference before a transient parameter preview, any persistent Cubism
edit, or publication of a Layer2Rig package.

## Interaction labels

- `[AUTO]`: background API inspection, deterministic file validation, bounded
  preview control, and approved transactional edits on a working copy.
- `[HUMAN]`: Cubism UI, open/import/save/close, file dialogs, licensing,
  creative pivots, and visible-result judgment.
- `[REVIEW]`: explicit approval or rejection of a proposed or visible result.
- `[SCREENSHOT]`: foreground Cubism and capture immediately without clicking
  or editing; keep the window unchanged for at most two seconds.

## State model

Track these states independently:

1. **Disk state**: path, size, modification time, and SHA-256 of each `.cmo3`.
2. **Document state**: edit mode, document UID, model UID, active path, and
   unsaved Editor changes.
3. **Preview state**: current parameter values and any values supplied by an
   external application.

`EditEnd(Cancel=false)` changes the Editor document and undo history. It does
not save the `.cmo3`. `ClearParameterValues` releases external preview control.
It does not guarantee that Modeling view returns to configured defaults.

## Frozen baseline contract

- Treat a frozen model as immutable, even when it remains open in Cubism.
- Permit read-only API calls and disk hashing.
- Do not run persistent edits on a frozen model.
- Avoid unnecessary previews on a frozen model.
- Require a separately named human-created working copy before a new rig
  milestone.
- Verify the frozen source hash before and after every experiment on its copy.
- Stop on any path, size, time, hash, document UID, or model UID mismatch.

The hash verifier is read-only:

```bash
python3 scripts/verify_frozen_model.py \
  --path /absolute/model.cmo3 \
  --sha256 EXPECTED_SHA256 \
  --size EXPECTED_BYTES
```

## Identity preflight

Before preview or edit:

1. Check the bridge connection and both Cubism permissions.
2. Read current edit mode, document UID, model UID, and document list.
3. Match the active document to the exact approved path.
4. Verify the disk hash.
5. Read parameter definitions and current values.
6. Confirm controlled parameters are within their declared ranges.
7. Read the relevant hierarchy, keys, objects, pivots, scales, and controls.
8. Write down invariants that must survive the operation.

Use API `1.1.0` for current Cubism structure reads and Alpha editing methods.
The dedicated preview bridge defaults to API `0.9.1` for
`SetParameterValues` and `ClearParameterValues`.

## Transient preview contract

For each measurement checkpoint:

1. Read the definition and configured default.
2. Read the current value.
3. Set one bounded preview value.
4. Read it back exactly.
5. Capture or visually review the state.
6. Read the corresponding authored form when relevant.
7. Set every externally controlled parameter to its configured default.
8. Read back and verify every default.
9. Call `ClearParameterValues`.
10. Read back once more.
11. Re-hash frozen disk files when the preview is part of formal evidence.

Do not move directly through several endpoints before preserving the evidence
for each one. The pause is a measurement boundary.

If Random Pose or another time-varying UI mode remains active, ask the human to
stop it and use **Reset to default values**. Never choose **Set all parameter
values as default**; that edits model definitions.

## Persistent edit contract

Require:

- a separately named working copy;
- a bounded, versioned plan;
- exact object and parameter IDs;
- explicit preserved invariants;
- standing or per-milestone human authorization;
- a rollback strategy.

For an unfamiliar structural edit:

1. Bind identity and hashes.
2. Start `EditBegin`.
3. Apply the smallest temporary structure.
4. Read it back.
5. Check hierarchy and excluded controls.
6. Cancel with `EditEnd(Cancel=true)`.
7. Re-read the baseline and hashes.

For an approved persistent edit:

1. Repeat identity and invariant preflight immediately before writing.
2. Start `EditBegin`.
3. Apply only the scoped changes.
4. Read every affected object and key.
5. Cancel on any mismatch.
6. Commit with `EditEnd(Cancel=false)` only after checks pass.
7. Independently read the committed result again.
8. Ask the human to place creative pivots and judge visible states.
9. Restore preview defaults and clear external control.
10. Ask the human to save.
11. Verify disk persistence and all inherited invariants.

## Evidence contract

Record enough information to reproduce the conclusion:

- timestamps and request IDs;
- exact document path, document UID, model UID, and edit mode;
- before/after hashes for source and working copy;
- parameter definitions, current values, and exact keys;
- object hierarchy, included and excluded controls;
- Deformer forms, pivots, and scales;
- screenshot digest when visual evidence is retained locally;
- human decisions and remaining checkpoints;
- explicit non-claims.

## Publication contract

Do not distribute:

- official or third-party PSD files;
- `.cmo3`, `.moc3`, `.can3`, or exported model binaries;
- sample-derived screenshots unless the license explicitly permits them;
- Cubism authorization tokens or `.local/` contents;
- user-specific absolute paths;
- caches, `.DS_Store`, `__pycache__`, or `.pyc` files.

Publish only the reusable method, plugin/skill code, schemas, plans, redacted
evidence, and installation instructions that are safe to share.
