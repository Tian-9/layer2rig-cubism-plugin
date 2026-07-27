#!/usr/bin/env python3
"""Regression tests for the Cubism-safe PSD writers."""

from __future__ import annotations

import importlib.util
import json
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


DEPENDENCIES_AVAILABLE = (
    importlib.util.find_spec("numpy") is not None
    and importlib.util.find_spec("PIL") is not None
)

if DEPENDENCIES_AVAILABLE:
    from PIL import Image
else:
    Image = None


SCRIPTS = Path(__file__).resolve().parent
SINGLE_WRITER = SCRIPTS / "write_single_layer_psd.py"
MULTI_WRITER = SCRIPTS / "create_uncompressed_multi_layer_psd.py"
EXPECTED_RESOLUTION_DATA = (
    struct.pack(">I", 72 << 16)
    + struct.pack(">H", 1)
    + struct.pack(">H", 1)
    + struct.pack(">I", 72 << 16)
    + struct.pack(">H", 1)
    + struct.pack(">H", 1)
)


def run_writer(*arguments: object) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", *(str(argument) for argument in arguments)],
        check=False,
        capture_output=True,
        text=True,
    )


def image_resources(path: Path) -> tuple[int, dict[int, bytes]]:
    data = path.read_bytes()
    if data[:4] != b"8BPS":
        raise AssertionError("not a PSD")
    offset = 26
    color_mode_length = struct.unpack(">I", data[offset : offset + 4])[0]
    offset += 4 + color_mode_length
    section_length = struct.unpack(">I", data[offset : offset + 4])[0]
    offset += 4
    section = data[offset : offset + section_length]
    if len(section) != section_length:
        raise AssertionError("truncated image-resource section")

    resources: dict[int, bytes] = {}
    offset = 0
    while offset < len(section):
        if section[offset : offset + 4] != b"8BIM":
            raise AssertionError("invalid image-resource signature")
        resource_id = struct.unpack(
            ">H",
            section[offset + 4 : offset + 6],
        )[0]
        offset += 6
        name_length = section[offset]
        offset += 1 + name_length
        if (1 + name_length) % 2:
            offset += 1
        data_length = struct.unpack(">I", section[offset : offset + 4])[0]
        offset += 4
        resource_data = section[offset : offset + data_length]
        offset += data_length
        if data_length % 2:
            offset += 1
        resources[resource_id] = resource_data
    return section_length, resources


@unittest.skipUnless(
    DEPENDENCIES_AVAILABLE,
    "PSD writer tests require numpy and Pillow",
)
class PsdWriterTests(unittest.TestCase):
    def test_single_layer_is_pixel_exact_and_cubism_safe(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.png"
            output = root / "single.psd"
            report = root / "single.report.json"
            duplicate = root / "single-copy.psd"
            duplicate_report = root / "single-copy.report.json"

            image = Image.new("RGBA", (3, 2), (0, 0, 0, 0))
            image.putdata(
                [
                    (255, 0, 0, 255),
                    (0, 255, 0, 128),
                    (0, 0, 255, 64),
                    (1, 2, 3, 4),
                    (9, 8, 7, 6),
                    (50, 60, 70, 80),
                ]
            )
            image.save(source)

            result = run_writer(
                SINGLE_WRITER,
                "--input",
                source,
                "--output",
                output,
                "--layer-name",
                "脸部✨",
                "--report",
                report,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(payload["result"], "PASS")
            self.assertEqual(payload["output"]["layerName"], "脸部✨")
            self.assertTrue(payload["output"]["pixelExactAfterReopen"])

            section_length, resources = image_resources(output)
            self.assertEqual(section_length, 28)
            self.assertEqual(resources[1005], EXPECTED_RESOLUTION_DATA)

            second = run_writer(
                SINGLE_WRITER,
                "--input",
                source,
                "--output",
                duplicate,
                "--layer-name",
                "脸部✨",
                "--report",
                duplicate_report,
            )
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(output.read_bytes(), duplicate.read_bytes())

            refusal = run_writer(
                SINGLE_WRITER,
                "--input",
                source,
                "--output",
                output,
                "--layer-name",
                "脸部✨",
                "--report",
                root / "third.report.json",
            )
            self.assertNotEqual(refusal.returncode, 0)
            self.assertIn("Refusing to overwrite", refusal.stderr)

    def test_multi_layer_preserves_names_pixels_and_resource(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bottom_path = root / "bottom.png"
            top_path = root / "top.png"
            output = root / "multi.psd"
            report = root / "multi.report.json"
            plan = root / "plan.json"

            bottom = Image.new("RGBA", (3, 2), (180, 30, 20, 255))
            top = Image.new("RGBA", (3, 2), (0, 0, 0, 0))
            top.putpixel((1, 0), (20, 50, 220, 128))
            top.putpixel((2, 1), (250, 240, 20, 255))
            bottom.save(bottom_path)
            top.save(top_path)
            plan.write_text(
                json.dumps(
                    {
                        "schemaVersion": 1,
                        "canvas": {"width": 3, "height": 2},
                        "layers": [
                            {"name": "底色", "path": bottom_path.name},
                            {"name": "Mouth✨", "path": top_path.name},
                        ],
                        "outputPsd": output.name,
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            result = run_writer(
                MULTI_WRITER,
                "--plan",
                plan,
                "--report",
                report,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(payload["result"], "PASS")
            self.assertEqual(payload["writer"], "native-cubism-safe")
            self.assertEqual(
                payload["output"]["layerOrder"],
                ["底色", "Mouth✨"],
            )
            self.assertEqual(payload["output"]["imageResourcesBytes"], 28)
            self.assertTrue(
                all(layer["pixelExactAfterReopen"] for layer in payload["layers"])
            )

            section_length, resources = image_resources(output)
            self.assertEqual(section_length, 28)
            self.assertEqual(resources[1005], EXPECTED_RESOLUTION_DATA)

            expected = Image.alpha_composite(bottom, top)
            with Image.open(output) as reopened:
                reopened.load()
                actual = reopened.convert("RGBA")
            self.assertEqual(actual.tobytes(), expected.tobytes())

    def test_multi_layer_plan_cannot_escape_its_folder(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "layer.png"
            plan = root / "plan.json"
            report = root / "report.json"
            escaped = root.parent / f"{root.name}-escaped.psd"
            Image.new("RGBA", (1, 1), (1, 2, 3, 255)).save(source)
            plan.write_text(
                json.dumps(
                    {
                        "schemaVersion": 1,
                        "canvas": {"width": 1, "height": 1},
                        "layers": [{"name": "Layer", "path": source.name}],
                        "outputPsd": f"../{escaped.name}",
                    }
                ),
                encoding="utf-8",
            )

            result = run_writer(
                MULTI_WRITER,
                "--plan",
                plan,
                "--report",
                report,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("escapes the plan directory", result.stderr)
            self.assertFalse(escaped.exists())


if __name__ == "__main__":
    unittest.main()
