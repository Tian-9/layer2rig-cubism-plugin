# Public validation summary — M1 through M4R

Layer2Rig Lab was evaluated as a bounded, human-reviewed Cubism workflow on
one official sample case. The following outcomes are public claims, not a
promise of general automatic rigging.

| Milestone | What was validated |
| --- | --- |
| M1 | Head Z on the intended head objects, with keys, visual review, a human save, and post-save verification. |
| M2 | Nested Body Z without breaking M1 invariants. |
| M3 | One independent arm control with the opposite arm unchanged. |
| M4R | Reused the same safety procedure for the opposite arm, with a canceled probe, scoped structure/key changes, human-reviewed pivot, neutral cleanup, human save, and post-save revalidation. |

Across the validation case, 32 ArtMeshes and 16 Parts were reconciled, and the
layer-to-rig plan passed 17 of 17 consistency checks. M4R supports
same-character paired-limb procedure reuse only. It does not establish that
art mesh IDs, pivots, hierarchy, or motion values transfer automatically to an
unrelated character.

The public demo and submission material deliberately distinguish visual proof
from audited evidence: the recorded Cubism clip visibly shows body rotation,
breathing, hair, and left-arm response; the right-arm M4R result is presented
as audited evidence rather than falsely claimed as visible in that clip.
