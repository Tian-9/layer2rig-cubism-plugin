#!/usr/bin/env python3
"""Package full-canvas RGBA layers as a Cubism-safe uncompressed PSD."""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

TOOL_VERSION = "0.2.0"


class PsdBuildError(RuntimeError):
    """The PSD plan or generated artifact failed validation."""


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


def native_layer_record(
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


def cubism_safe_image_resources() -> bytes:
    """Return the minimal ResolutionInfo block Cubism expects to exist.

    The PSD specification permits an empty image-resource section, but Cubism
    Editor 5.4 alpha attempts to parse one resource even when the section
    length is zero and then fails with ``error signature @ 0x00000026``.
    This standard 72 ppi ResolutionInfo record avoids that parser bug.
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


def composite_layers(arrays: list[np.ndarray]) -> np.ndarray:
    height, width, _channels = arrays[0].shape
    composite = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    for pixels in arrays:
        composite = Image.alpha_composite(
            composite,
            Image.fromarray(pixels, "RGBA"),
        )
    return np.asarray(composite, dtype=np.uint8)


def native_write_psd(
    arrays: list[np.ndarray],
    names: list[str],
    output_path: Path,
) -> np.ndarray:
    height, width, channels = arrays[0].shape
    if channels != 4 or any(
        pixels.shape != (height, width, 4) or pixels.dtype != np.uint8
        for pixels in arrays
    ):
        raise PsdBuildError("Native PSD writer expected equal-sized RGBA arrays.")
    if not (1 <= len(arrays) <= 32767):
        raise PsdBuildError("Native PSD layer count is outside PSD limits.")

    pixel_count = width * height
    channel_length = 2 + pixel_count
    records = b"".join(
        native_layer_record(width, height, name, channel_length)
        for name in names
    )
    channel_data = bytearray()
    for pixels in arrays:
        for channel_index in range(4):
            channel_data += u16(0)
            channel_data += np.ascontiguousarray(
                pixels[:, :, channel_index]
            ).tobytes()

    layer_info_payload = i16(len(arrays)) + records + bytes(channel_data)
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
    composite = composite_layers(arrays)
    composite_data = u16(0) + b"".join(
        np.ascontiguousarray(composite[:, :, index]).tobytes()
        for index in range(4)
    )
    image_resources = cubism_safe_image_resources()
    document = (
        header
        + u32(0)
        + u32(len(image_resources))
        + image_resources
        + u32(len(layer_mask_payload))
        + layer_mask_payload
        + composite_data
    )
    output_path.write_bytes(document)
    return composite


def native_verify_psd(
    path: Path,
    expected_names: list[str],
    expected_arrays: list[np.ndarray],
    expected_composite: np.ndarray,
) -> list[dict[str, Any]]:
    data = path.read_bytes()
    offset = 0

    def take(count: int) -> bytes:
        nonlocal offset
        result = data[offset : offset + count]
        if len(result) != count:
            raise PsdBuildError("PSD ended unexpectedly.")
        offset += count
        return result

    def read_u16() -> int:
        return struct.unpack(">H", take(2))[0]

    def read_i16() -> int:
        return struct.unpack(">h", take(2))[0]

    def read_u32() -> int:
        return struct.unpack(">I", take(4))[0]

    if take(4) != b"8BPS" or read_u16() != 1:
        raise PsdBuildError("Native PSD header is invalid.")
    take(6)
    channels = read_u16()
    height = read_u32()
    width = read_u32()
    depth = read_u16()
    color_mode = read_u16()
    expected_height, expected_width, _ = expected_arrays[0].shape
    if (
        channels,
        width,
        height,
        depth,
        color_mode,
    ) != (4, expected_width, expected_height, 8, 3):
        raise PsdBuildError("Native PSD document properties changed.")

    take(read_u32())
    image_resources_length = read_u32()
    image_resources = take(image_resources_length)
    if image_resources != cubism_safe_image_resources():
        raise PsdBuildError(
            "PSD lacks the exact Cubism-safe ResolutionInfo resource."
        )
    layer_mask_length = read_u32()
    layer_mask_end = offset + layer_mask_length
    layer_info_length = read_u32()
    layer_info_end = offset + layer_info_length
    layer_count = abs(read_i16())
    if layer_count != len(expected_names):
        raise PsdBuildError(
            f"Expected {len(expected_names)} layers, found {layer_count}."
        )

    records: list[dict[str, Any]] = []
    for _index in range(layer_count):
        top, left, bottom, right = struct.unpack(">iiii", take(16))
        channel_count = read_u16()
        descriptors = []
        for _channel in range(channel_count):
            descriptors.append((read_i16(), read_u32()))
        if take(4) != b"8BIM" or take(4) != b"norm":
            raise PsdBuildError("Native PSD layer blend record is invalid.")
        take(4)
        extra_length = read_u32()
        extra_end = offset + extra_length
        take(read_u32())
        take(read_u32())
        name_length = take(1)[0]
        pascal_layer_name = take(name_length).decode(
            "macroman",
            errors="replace",
        )
        take((-(1 + name_length)) % 4)
        name = pascal_layer_name
        while offset < extra_end:
            if extra_end - offset < 12:
                raise PsdBuildError(
                    f"{pascal_layer_name} has truncated layer metadata."
                )
            signature = take(4)
            key = take(4)
            data_length = read_u32()
            block = take(data_length)
            if data_length % 2:
                take(1)
            if signature != b"8BIM":
                raise PsdBuildError(
                    f"{pascal_layer_name} has invalid layer metadata."
                )
            if key == b"luni":
                if len(block) < 4:
                    raise PsdBuildError("Unicode layer name is truncated.")
                character_count = struct.unpack(">I", block[:4])[0]
                encoded_name = block[4:]
                if len(encoded_name) != character_count * 2:
                    raise PsdBuildError(
                        "Unicode layer-name length is inconsistent."
                    )
                name = encoded_name.decode("utf-16-be")
        if offset != extra_end:
            raise PsdBuildError(f"{name} has inconsistent layer metadata.")
        if (top, left, bottom, right) != (
            0,
            0,
            expected_height,
            expected_width,
        ):
            raise PsdBuildError(f"{name} has an unexpected layer rectangle.")
        records.append(
            {
                "name": name,
                "channels": descriptors,
                "channelCount": channel_count,
            }
        )

    actual_names = [record["name"] for record in records]
    if actual_names != expected_names:
        raise PsdBuildError("Native PSD layer order or names changed.")

    verification = []
    pixel_count = expected_width * expected_height
    for record, expected in zip(records, expected_arrays, strict=True):
        decoded_channels: dict[int, np.ndarray] = {}
        for channel_id, declared_length in record["channels"]:
            if declared_length != 2 + pixel_count:
                raise PsdBuildError(
                    f"{record['name']} has an unexpected channel length."
                )
            if read_u16() != 0:
                raise PsdBuildError(
                    f"{record['name']} contains a compressed channel."
                )
            decoded_channels[channel_id] = np.frombuffer(
                take(pixel_count),
                dtype=np.uint8,
            ).reshape(expected_height, expected_width)
        if set(decoded_channels) != {-1, 0, 1, 2}:
            raise PsdBuildError(
                f"{record['name']} does not contain RGBA channels."
            )
        actual = np.stack(
            [
                decoded_channels[0],
                decoded_channels[1],
                decoded_channels[2],
                decoded_channels[-1],
            ],
            axis=2,
        )
        if not np.array_equal(expected, actual):
            mismatch = int(np.count_nonzero(expected != actual))
            raise PsdBuildError(
                f"{record['name']} changed after reopen "
                f"({mismatch} channels)."
            )
        verification.append(
            {
                "name": record["name"],
                "pixelExactAfterReopen": True,
                "compression": "RAW",
            }
        )

    if offset > layer_info_end:
        raise PsdBuildError("Native PSD layer data exceeds its section.")
    offset = layer_mask_end
    if read_u16() != 0:
        raise PsdBuildError("Native PSD composite image is compressed.")
    composite_channels = [
        np.frombuffer(take(pixel_count), dtype=np.uint8).reshape(
            expected_height,
            expected_width,
        )
        for _index in range(4)
    ]
    actual_composite = np.stack(composite_channels, axis=2)
    if not np.array_equal(actual_composite, expected_composite):
        mismatch = int(np.count_nonzero(actual_composite != expected_composite))
        raise PsdBuildError(
            f"Native PSD composite changed ({mismatch} channels)."
        )

    with Image.open(path) as reopened:
        reopened.load()
        decoded_composite = np.asarray(
            reopened.convert("RGBA"),
            dtype=np.uint8,
        )
    if not np.array_equal(decoded_composite, expected_composite):
        mismatch = int(
            np.count_nonzero(decoded_composite != expected_composite)
        )
        raise PsdBuildError(
            f"Pillow decoded composite changed ({mismatch} channels)."
        )
    return verification


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def resolve_local(root: Path, value: Any, label: str) -> Path:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise PsdBuildError(f"{label} must be a non-empty relative path.")
    relative = Path(value)
    if relative.is_absolute() or value.startswith("~"):
        raise PsdBuildError(f"{label} must be relative to the plan.")
    resolved = (root / relative).resolve()
    try:
        resolved.relative_to(root.resolve())
    except ValueError as error:
        raise PsdBuildError(f"{label} escapes the plan directory.") from error
    return resolved


def parse_positive_int(value: Any, label: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise PsdBuildError(f"{label} must be a positive integer.")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()

    plan_path = args.plan.expanduser().resolve()
    report_path = args.report.expanduser().resolve()
    temporary_output: Path | None = None
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        if plan.get("schemaVersion") != 1:
            raise PsdBuildError("schemaVersion must be 1.")

        canvas = plan.get("canvas")
        if not isinstance(canvas, dict):
            raise PsdBuildError("canvas must be an object.")
        width = parse_positive_int(canvas.get("width"), "canvas.width")
        height = parse_positive_int(canvas.get("height"), "canvas.height")

        layer_specs = plan.get("layers")
        if not isinstance(layer_specs, list) or not layer_specs:
            raise PsdBuildError("layers must be a non-empty array.")

        root = plan_path.parent
        output_path = resolve_local(root, plan.get("outputPsd"), "outputPsd")
        if output_path == report_path:
            raise PsdBuildError(
                "The PSD output and JSON report must be different files."
            )
        for path in (output_path, report_path):
            if path.exists():
                raise PsdBuildError(f"Refusing to overwrite: {path}.")

        names: list[str] = []
        sources: list[Path] = []
        arrays: list[np.ndarray] = []
        for index, spec in enumerate(layer_specs):
            if not isinstance(spec, dict):
                raise PsdBuildError(f"layers[{index}] must be an object.")
            name = spec.get("name")
            if not isinstance(name, str) or not name:
                raise PsdBuildError(f"layers[{index}].name must be non-empty.")
            if name in names:
                raise PsdBuildError(f"Duplicate layer name: {name}.")
            source = resolve_local(
                root,
                spec.get("path"),
                f"layers[{index}].path",
            )
            if not source.is_file():
                raise PsdBuildError(f"Missing source layer: {source}.")
            with Image.open(source) as opened:
                opened.load()
                image = opened.convert("RGBA")
            if image.size != (width, height):
                raise PsdBuildError(
                    f"{name} size {image.size} does not match "
                    f"{width}x{height}."
                )
            pixels = np.asarray(image, dtype=np.uint8)
            if not np.any(pixels[:, :, 3]):
                raise PsdBuildError(f"{name} has no visible pixels.")
            names.append(name)
            sources.append(source)
            arrays.append(pixels)

        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_candidate = output_path.with_name(output_path.name + ".tmp")
        if temporary_candidate.exists():
            raise PsdBuildError(
                f"Refusing to overwrite: {temporary_candidate}."
            )
        temporary_output = temporary_candidate

        expected_composite = native_write_psd(
            arrays,
            names,
            temporary_output,
        )
        verification = native_verify_psd(
            temporary_output,
            names,
            arrays,
            expected_composite,
        )
        writer = "native-cubism-safe"

        for item, source in zip(verification, sources, strict=True):
            item["source"] = str(source)
            item["sourceSha256"] = sha256_file(source)

        temporary_output.replace(output_path)
        temporary_output = None
        report = {
            "schemaVersion": 1,
            "toolVersion": TOOL_VERSION,
            "createdAt": datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            ),
            "result": "PASS",
            "action": "create-uncompressed-multi-layer-psd",
            "writer": writer,
            "plan": {
                "path": str(plan_path),
                "sha256": sha256_file(plan_path),
            },
            "output": {
                "path": str(output_path),
                "sha256": sha256_file(output_path),
                "bytes": output_path.stat().st_size,
                "width": width,
                "height": height,
                "layerCount": len(names),
                "layerOrder": names,
                "compositeCompression": "RAW",
                "imageResourcesBytes": len(cubism_safe_image_resources()),
                "resolutionInfoPpi": 72,
            },
            "layers": verification,
            "humanCubismImportRequired": True,
        }
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(report, ensure_ascii=False))
        return 0
    except (
        PsdBuildError,
        OSError,
        ValueError,
        json.JSONDecodeError,
    ) as error:
        if temporary_output is not None and temporary_output.exists():
            temporary_output.unlink()
        print(f"Uncompressed PSD build failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
