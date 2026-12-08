"""Check the rhwp render summary against the generated page files."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import render_hwpx

SAMPLE = ROOT / "assets" / "gyehoek-reference.hwpx"


@unittest.skipUnless(shutil.which("node"), "node unavailable")
class RhwpRenderTests(unittest.TestCase):
    def test_renders_pages_and_labels_fidelity(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            self.check_page_evidence(out)

    def check_page_evidence(self, out):
        result = render_hwpx.render_document(SAMPLE, out, engine="rhwp")
        self.assertEqual(result["engine"], "rhwp")
        self.assertIn("approximate", result["fidelity"])
        self.assertEqual(result["visual_review"]["status"], "not_run")
        self.assertEqual(result["source_format"], "hwpx")
        self.assertRegex(result["rhwp_version"], r"^\d+\.\d+\.\d+")

        pages = result["pages"]
        self.assertGreater(pages, 0)
        self.assertEqual(len(result["page_details"]), pages)
        self.assertEqual(len(result["page_review"]["pages"]), pages)
        self.assertEqual(len(result["page_svgs"]), pages)
        for number, detail in enumerate(result["page_details"], 1):
            self.assertEqual(detail["page"], number)
            svg = Path(result["page_svgs"][number - 1])
            expected_svg = out / detail["svg"]
            self.assertTrue(svg.samefile(expected_svg), (svg, expected_svg))
            root = ET.parse(svg).getroot()
            self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
            self.assertEqual(detail["size_px"], {
                "width": float(root.attrib["width"]),
                "height": float(root.attrib["height"]),
            })
        warnings = result["validation_warnings"]
        self.assertGreater(warnings["kinds"]["LinesegTextRunReflow"], 0)
        self.assertEqual(warnings["count"], sum(warnings["kinds"].values()))

        images = result["page_images"]
        self.assertEqual(result["render_ok"], bool(images))
        if images:
            self.assertTrue(result["ok"])
            self.assertEqual(len(images), pages)
            for png in images:
                with Path(png).open("rb") as stream:
                    self.assertEqual(stream.read(8), b"\x89PNG\r\n\x1a\n")
        else:
            self.assertFalse(result["ok"])
            self.assertEqual(result["status"], "partial")
        saved = json.loads((out / "render.json").read_text(encoding="utf-8"))
        self.assertEqual(saved, result)
        return result

    def test_png_evidence_with_aliased_output_path(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "parent").mkdir()
            out = base / "parent" / ".." / "render"
            # Run the real Node renderer. Supply only the browser and PNG stages.
            run_process = subprocess.run

            def print_or_run(command, **kwargs):
                if command[0] != "mock-chromium":
                    return run_process(command, **kwargs)
                pdf_option = next(arg for arg in command if arg.startswith("--print-to-pdf="))
                Path(pdf_option.split("=", 1)[1]).write_bytes(b"mock browser PDF")
                return subprocess.CompletedProcess(command, 0)

            def write_pngs(pdf, output):
                self.assertTrue(pdf.is_file())
                images = []
                for svg in sorted(output.glob("page-*.svg")):
                    png = svg.with_suffix(".png")
                    shutil.copyfile(ROOT / "templates/base/Preview/PrvImage.png", png)
                    images.append(str(png))
                return images

            with (
                patch.object(render_hwpx, "_find_chrome", return_value="mock-chromium"),
                patch.object(subprocess, "run", side_effect=print_or_run),
                patch.object(render_hwpx, "_rasterize", side_effect=write_pngs) as rasterize,
            ):
                result = self.check_page_evidence(out)
            rasterize.assert_called_once()
            self.assertTrue(result["ok"])
            self.assertEqual(result["status"], "passed")

    def test_page_count_works_without_png_converter(self):
        with tempfile.TemporaryDirectory() as td, patch.object(
            render_hwpx, "_rasterize", return_value=[]
        ):
            out = Path(td)
            wrong = render_hwpx.render_document(
                SAMPLE, out / "wrong", expected_pages=1, engine="rhwp"
            )
            pages = len(list((out / "wrong").glob("page-*.svg")))
            self.assertGreater(pages, 1)
            self.assertEqual(wrong["status"], "failed")
            self.assertFalse(wrong["ok"])
            self.assertEqual(wrong["page_count_check"], {
                "expected": 1, "actual": pages, "status": "failed", "ok": False,
            })

            match = render_hwpx.render_document(
                SAMPLE, out / "match", expected_pages=pages, engine="rhwp"
            )
            self.assertEqual(match["page_count_check"], {
                "expected": pages, "actual": pages, "status": "passed", "ok": True,
            })
            self.assertEqual(match["status"], "partial")
            self.assertEqual(match["page_images"], [])
            self.assertFalse(match["render_ok"])
            self.assertFalse(match["ok"])


if __name__ == "__main__":
    unittest.main()
