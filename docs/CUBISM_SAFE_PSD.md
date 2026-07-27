# Cubism-safe PSD packaging

## What the compatibility issue is

The PSD specification permits an empty image-resource section. Some generic
image readers accept such a file, but Cubism Editor 5.4 Alpha can still try to
read a resource signature near byte offset `0x26` and reject the file.

The workaround used here is deliberately small: every generated PSD contains a
standard `ResolutionInfo` image resource (resource ID `1005`) set to 72 ppi.
That metadata does not resize or resample the artwork. It gives Cubism a
well-formed resource record to parse.

The writers also use raw, uncompressed layer and composite channels. This
avoids a separate RLE-decoding failure observed during the Layer2Rig
experiments, at the cost of larger PSD files.

## What is included

- `write_single_layer_psd.py` packages one full-canvas RGBA PNG.
- `create_uncompressed_multi_layer_psd.py` packages an ordered list of
  equal-size, full-canvas RGBA PNGs.
- Both refuse to overwrite existing output.
- Both reopen and inspect the generated PSD, compare pixels exactly, and emit a
  JSON validation report.
- No PSD assets are distributed in this repository.
- Importing the PSD into Cubism and accepting the visible result remain human
  checkpoints.

The scripts require Python 3.10 or newer plus the packages listed in
`requirements-psd.txt`.

## Single-layer example

```bash
python3 -B scripts/write_single_layer_psd.py \
  --input ./parts/MouthInside.png \
  --output ./build/MouthInside.psd \
  --layer-name MouthInside \
  --report ./build/MouthInside.validation.json
```

## Multi-layer example

Create a plan next to the source PNGs:

```json
{
  "schemaVersion": 1,
  "canvas": {
    "width": 1254,
    "height": 1254
  },
  "layers": [
    {
      "name": "MouthInside",
      "path": "parts/MouthInside.png"
    },
    {
      "name": "MouthTongue",
      "path": "parts/MouthTongue.png"
    }
  ],
  "outputPsd": "build/MouthParts.psd"
}
```

Then run:

```bash
python3 -B scripts/create_uncompressed_multi_layer_psd.py \
  --plan ./mouth-parts.plan.json \
  --report ./build/MouthParts.validation.json
```

Paths inside the plan must be relative to the plan file and cannot escape its
folder.

## What “validated” means

The automated report proves that:

1. the PSD header, dimensions, channel layout, and layer records are coherent;
2. the 72 ppi `ResolutionInfo` record is present;
3. all layer channels and the composite are uncompressed;
4. layer names and pixels are unchanged after reopening;
5. the composite Pillow decodes is pixel-exact.

It does not prove that a particular Cubism build will accept every PSD. A human
still imports the artifact into the intended Cubism version and reviews the
visible result before it becomes production input.
