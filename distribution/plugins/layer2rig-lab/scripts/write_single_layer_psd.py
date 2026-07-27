#!/usr/bin/env python3
"""Write and validate a minimal one-layer RGBA PSD from a full-canvas PNG."""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image


TOOL_VERSION = "0.2.0"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def u16(value: int) -> bytes:
    return struct.pack(">H", value)


def i16(value: int) -> bytes:
    return struct.pack(">h", value)


def u32(value: int) -> bytes:
    return struct.pack(">I", value)


def i32(value: int) -> bytes:
    return struct.pack(">i", value)


def pascal_name(name: str) -> bytes:
    encoded = name.encode("macroman", errors="replace")[:255]
    value = bytes([len(encoded)]) + encoded
    return value + (b"\0" * ((-len(value)) % 4))


def additional_info(key: bytes, data: bytes) -> bytes:
    if len(key) != 4:
        raise ValueError("Additional layer-info keys must contain four bytes.")
    padding = b"\0" if len(data) % 2 else b""
    return b"8BIM" + key + u32(len(data)) + data + padding


def unicode_layer_name(name: str) -> bytes:
    encoded = name.encode("utf-16-be")
    return additional_info(b"luni", u32(len(encoded) // 2) + encoded)


def cubism_safe_image_resources() -> bytes:
    """Return the minimal ResolutionInfo block required by Cubism 5.4 alpha.

    An empty image-resource section is valid PSD, but Cubism 5.4 alpha tries
    to parse a resource signature at offset 0x26 even when that section is
    empty. A standard 72 ppi ResolutionInfo record avoids that parser bug.
    """

    resolution_data = (
        u32(72 << 16)
        + u16(1)
        + u16(1)
        + u32(72 << 16)
        + u16(1)
        + u16(1)
    )
    return (
        b"8BIM"
        + u16(1005)
        + b"\0\0"
        + u32(len(resolution_data))
        + resolution_data
    )


def layer_record(
    width: int,
    height: int,
    layer_name: str,
    channel_length: int,
) -> bytes:
    channel_descriptors = b"".join(
        i16(channel_id) + u32(channel_length)
        for channel_id in (0, 1, 2, -1)
    )
    extra = (
        u32(0)
        + u32(0)
        + pascal_name(layer_name)
        + unicode_layer_name(layer_name)
    )
    return (
        i32(0)
        + i32(0)
        + i32(height)
        + i32(width)
        + u16(4)
        + channel_descriptors
        + b"8BIM"
        + b"norm"
        + bytes((255, 0, 0, 0))
        + u32(len(extra))
        + extra
    )


def write_psd(pixels: np.ndarray, layer_name: str, output_path: Path) -> None:
    height, width, channels = pixels.shape
    if channels != 4 or pixels.dtype != np.uint8:
        raise ValueError("Expected an 8-bit RGBA array.")

    planar = [np.ascontiguousarray(pixels[:, :, index]).tobytes() for index in range(4)]
    channel_length = 2 + width * height
    channel_data = b"".join(u16(0) + data for data in planar)
    record = layer_record(width, height, layer_name, channel_length)
    layer_info_payload = i16(1) + record + channel_data
    if len(layer_info_payload) % 2:
        layer_info_payload += b"\0"
    layer_info = u32(len(layer_info_payload)) + layer_info_payload
    layer_mask_payload = layer_info + u32(0)
    if len(layer_mask_payload) % 2:
        layer_mask_payload += b"\0"

    header = (
        b"8BPS"
        + u16(1)
        + (b"\0" * 6)
        + u16(4)
        + u32(height)
        + u32(width)
        + u16(8)
        + u16(3)
    )
    composite = u16(0) + b"".join(planar)
    image_resources = cubism_safe_image_resources()
    document = (
        header
        + u32(0)
        + u32(len(image_resources))
        + image_resources
        + u32(len(layer_mask_payload))
        + layer_mask_payload
        + composite
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(document)


def inspect_psd(path: Path) -> dict[str, int | str]:
    data = path.read_bytes()
    offset = 0

    def take(count: int) -> bytes:
        nonlocal offset
        result = data[offset : offset + count]
        if len(result) != count:
            raise ValueError("PSD ended unexpectedly.")
        offset += count
        return result

    if take(4) != b"8BPS" or struct.unpack(">H", take(2))[0] != 1:
        raise ValueError("PSD header is invalid.")
    take(6)
    channels = struct.unpack(">H", take(2))[0]
    height = struct.unpack(">I", take(4))[0]
    width = struct.unpack(">I", take(4))[0]
    depth = struct.unpack(">H", take(2))[0]
    color_mode = struct.unpack(">H", take(2))[0]
    color_mode_data_length = struct.unpack(">I", take(4))[0]
    take(color_mode_data_length)
    image_resources_length = struct.unpack(">I", take(4))[0]
    image_resources = take(image_resources_length)
    if image_resources != cubism_safe_image_resources():
        raise ValueError("PSD lacks the Cubism-safe ResolutionInfo resource.")
    layer_mask_length = struct.unpack(">I", take(4))[0]
    layer_mask_end = offset + layer_mask_length
    layer_info_length = struct.unpack(">I", take(4))[0]
    if layer_info_length < 2:
        raise ValueError("PSD has no layer records.")
    layer_count = abs(struct.unpack(">h", take(2))[0])
    if layer_count != 1:
        raise ValueError(f"Expected one layer, found {layer_count}.")
    take(16)
    channel_count = struct.unpack(">H", take(2))[0]
    take(channel_count * 6)
    if take(4) != b"8BIM" or take(4) != b"norm":
        raise ValueError("PSD layer blend record is invalid.")
    take(4)
    extra_length = struct.unpack(">I", take(4))[0]
    extra_end = offset + extra_length
    mask_length = struct.unpack(">I", take(4))[0]
    take(mask_length)
    ranges_length = struct.unpack(">I", take(4))[0]
    take(ranges_length)
    pascal_length = take(1)[0]
    pascal_layer_name = take(pascal_length).decode(
        "macroman",
        errors="replace",
    )
    offset += (-((1 + pascal_length))) % 4
    layer_name = pascal_layer_name
    while offset < extra_end:
        if extra_end - offset < 12:
            raise ValueError(
                f"{pascal_layer_name} has truncated layer metadata."
            )
        if take(4) != b"8BIM":
            raise ValueError(
                f"{pascal_layer_name} has invalid layer metadata."
            )
        key = take(4)
        data_length = struct.unpack(">I", take(4))[0]
        block = take(data_length)
        if data_length % 2:
            take(1)
        if key == b"luni":
            if len(block) < 4:
                raise ValueError("Unicode layer name is truncated.")
            character_count = struct.unpack(">I", block[:4])[0]
            encoded_name = block[4:]
            if len(encoded_name) != character_count * 2:
                raise ValueError(
                    "Unicode layer-name length is inconsistent."
                )
            layer_name = encoded_name.decode("utf-16-be")
    if offset != extra_end or extra_end > layer_mask_end:
        raise ValueError("PSD layer record lengths are inconsistent.")
    return {
        "channels": channels,
        "width": width,
        "height": height,
        "depth": depth,
        "colorMode": color_mode,
        "layerCount": layer_count,
        "layerChannelCount": channel_count,
        "layerName": layer_name,
        "imageResourcesBytes": image_resources_length,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--layer-name", required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()

    input_path = args.input.expanduser().resolve()
    output_path = args.output.expanduser().resolve()
    report_path = args.report.expanduser().resolve()
    if output_path == report_path:
        raise SystemExit("The PSD output and JSON report must be different files.")
    for path in (output_path, report_path):
        if path.exists():
            raise SystemExit(f"Refusing to overwrite: {path}")
    with Image.open(input_path) as opened:
        opened.load()
        source = opened.convert("RGBA")
    source_pixels = np.asarray(source, dtype=np.uint8)
    if not np.any(source_pixels[:, :, 3]):
        raise SystemExit("The source PNG is fully transparent.")

    temporary_candidate = output_path.with_name(output_path.name + ".tmp")
    if temporary_candidate.exists():
        raise SystemExit(f"Refusing to overwrite: {temporary_candidate}")
    temporary_output: Path | None = temporary_candidate
    try:
        write_psd(source_pixels, args.layer_name, temporary_output)
        structure = inspect_psd(temporary_output)
        with Image.open(temporary_output) as reopened:
            reopened.load()
            decoded = np.asarray(reopened.convert("RGBA"), dtype=np.uint8)
        if decoded.shape != source_pixels.shape:
            raise SystemExit(
                f"Reopened PSD shape {decoded.shape} does not match "
                f"{source_pixels.shape}."
            )
        mismatch = int(
            np.count_nonzero(np.any(decoded != source_pixels, axis=2))
        )
        if mismatch:
            raise SystemExit(f"Reopened PSD differs at {mismatch} pixels.")
        temporary_output.replace(output_path)
        temporary_output = None
    finally:
        if temporary_output is not None and temporary_output.exists():
            temporary_output.unlink()

    report = {
        "schemaVersion": 1,
        "toolVersion": TOOL_VERSION,
        "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "result": "PASS",
        "source": {
            "path": str(input_path),
            "sha256": sha256_file(input_path),
        },
        "output": {
            "path": str(output_path),
            "sha256": sha256_file(output_path),
            "bytes": output_path.stat().st_size,
            **structure,
            "pixelExactAfterReopen": True,
            "mismatchPixels": mismatch,
            "resolutionInfoPpi": 72,
        },
        "cubismImportPerformed": False,
        "status": "review",
    }
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
