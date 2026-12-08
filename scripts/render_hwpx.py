"""Page evidence: Hancom PDF + PNG, or rhwp SVG + PNG where Hancom is absent.

Rendering never implies visual approval. The rhwp engine is an approximation:
its page facts are advisory and Hancom remains the final check.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile
from hancom_worker import run_hancom

CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "chrome",
    "msedge",
)


def page_count_check(expected, actual=None):
    return {
        "expected": expected,
        "actual": actual,
        "status": "not_run"
        if actual is None
        else ("passed" if actual == expected else "failed"),
        "ok": None if actual is None else actual == expected,
    }


def _find_chrome():
    override = os.environ.get("HWPX_CHROME")
    for candidate in ([override] if override else []) + list(CHROME_CANDIDATES):
        if os.path.isabs(candidate):
            if Path(candidate).is_file():
                return candidate
        else:
            found = shutil.which(candidate)
            if found:
                return found
    return None


def _rasterize(pdf: Path, output: Path) -> list[str]:
    """PDF pages to PNG with Poppler, else PyMuPDF. Empty list when neither."""
    poppler = shutil.which("pdftoppm")
    if poppler:
        subprocess.run(
            [poppler, "-scale-to", "1600", "-png", str(pdf), str(output / "page")],
            check=True,
            capture_output=True,
            timeout=120,
        )
    else:
        try:
            import fitz  # PyMuPDF
        except ImportError:
            return []
        with fitz.open(pdf) as document:
            for number, page in enumerate(document, 1):
                zoom = 1600 / max(page.rect.height, 1)
                page.get_pixmap(matrix=fitz.Matrix(zoom, zoom)).save(
                    output / f"page-{number:03d}.png"
                )
    return [str(p) for p in sorted(output.glob("page-*.png"))]


_FLOW_TABLE = re.compile(
    rb'(<hp:tbl\b[^>]*\btextWrap="TOP_AND_BOTTOM"[^>]*\brepeatHeader="1"[^>]*>\s*'
    rb'<hp:sz\b[^>]*/>\s*<hp:pos\b[^>]*?)\btreatAsChar="0"'
)


def _rhwp_preview_copy(source: Path, target: Path) -> int:
    """Copy for the vendored rhwp 0.7.10 only; the source file is not changed.

    rhwp 0.7.10 splits a table that is treated as a character and repeats its
    header, but after a split table that is NOT treated as a character it places
    the following content too low (by the height of the part on the first page)
    and can draw it below the page. Hancom does the opposite on both counts. So
    header-repeating flow tables are drawn as inline tables in the preview copy.
    Returns the number of tables changed; 0 means no copy was written.
    """
    changed = 0
    with zipfile.ZipFile(source) as archive:
        entries = [(info, archive.read(info.filename)) for info in archive.infolist()]
    replaced = []
    for info, data in entries:
        if re.fullmatch(r"Contents/section\d+\.xml", info.filename):
            data, count = _FLOW_TABLE.subn(rb'\1treatAsChar="1"', data)
            changed += count
        replaced.append((info, data))
    if changed:
        with zipfile.ZipFile(target, "w") as archive:
            for info, data in replaced:
                archive.writestr(info, data)
    return changed


def _render_rhwp(source: Path, output: Path) -> dict:
    """rhwp SVG per page, page facts, and PNG when a Chromium browser exists."""
    from page_review import review_pages

    node = shutil.which("node")
    if not node:
        return {
            "ok": False,
            "status": "not_run",
            "engine": "rhwp",
            "message": "node unavailable",
        }
    output.mkdir(parents=True, exist_ok=True)
    script = Path(__file__).resolve().with_name("rhwp_render.mjs")
    preview = output / ".rhwp-preview.hwpx"
    adjusted = _rhwp_preview_copy(source, preview)
    try:
        run = subprocess.run(
            [node, str(script), str(preview if adjusted else source), str(output)],
            capture_output=True,
            encoding="utf-8",
            timeout=120,
        )
    finally:
        preview.unlink(missing_ok=True)
    try:
        report = json.loads(run.stdout)
    except ValueError:
        report = {"ok": False, "message": (run.stderr or run.stdout)[-400:]}
    report.update(engine="rhwp", fidelity="approximate; Hancom is the final check")
    if adjusted:
        report["rhwp_adjustments"] = [
            f"{adjusted} header-repeating flow table(s) drawn as inline tables: "
            "rhwp 0.7.10 misplaces the content after a split flow table. Page "
            "split and header repeat of these tables are not confirmed in Hancom."
        ]
    if not report.get("ok"):
        report["status"] = "failed"
        return report
    svgs = [output / name for name in report["svgs"]]
    report["page_svgs"] = [str(p) for p in svgs]
    report["page_review"] = review_pages(source, svgs)
    report["page_images"] = []
    chrome = _find_chrome()
    if chrome:
        pdf = output / "document.pdf"
        profile = output / ".chrome-profile"
        try:
            subprocess.run(
                [
                    chrome,
                    "--headless=new",
                    "--disable-gpu",
                    "--no-first-run",
                    "--allow-file-access-from-files",
                    f"--user-data-dir={profile}",
                    "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}",
                    (output / report["html"]).as_uri(),
                ],
                capture_output=True,
                timeout=120,
            )
        finally:
            shutil.rmtree(profile, ignore_errors=True)
        if pdf.is_file():
            report["page_images"] = _rasterize(pdf, output)
            report["pdf_sha256"] = hashlib.sha256(pdf.read_bytes()).hexdigest()
    report["ok"] = bool(report["page_images"])
    report["status"] = "passed" if report["ok"] else "partial"
    if not report["ok"]:
        report["message"] = (
            "page SVGs and page_review written; PNG needs a Chromium browser "
            "(set HWPX_CHROME) and pdftoppm or PyMuPDF"
        )
    return report


def render_document(
    source: Path, output: Path, expected_pages=None, engine: str = "hancom"
) -> dict:
    source = source.resolve()
    output = output.resolve()
    if expected_pages is not None and (
        type(expected_pages) is not int or expected_pages < 1
    ):
        raise ValueError("expected-pages must be a positive integer")
    if engine not in {"auto", "hancom", "rhwp"}:
        raise ValueError("engine must be auto, hancom or rhwp")
    if not source.is_file() or source.suffix.lower() != ".hwpx":
        raise ValueError("source must be an existing HWPX file")
    if output.exists() and any(output.iterdir()):
        raise ValueError(
            "render output directory must be new or empty; preserve earlier evidence"
        )
    if engine == "auto":
        engine = "hancom" if os.name == "nt" else "rhwp"
    if engine == "rhwp":
        report = _render_rhwp(source, output)
        report.update(
            source=str(source),
            source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
            visual_review={"status": "not_run", "ok": None},
        )
        report["render_ok"] = report["ok"]
        if expected_pages is not None:
            actual = report.get("pages")
            report["page_count_check"] = page_count_check(expected_pages, actual)
            if actual is not None and actual != expected_pages:
                report.update(
                    ok=False,
                    status="failed",
                    message=f"Expected {expected_pages} pages, rendered {actual} "
                    "(rhwp; confirm in Hancom).",
                )
        if output.is_dir():
            (output / "render.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        return report
    poppler = shutil.which("pdftoppm")
    if not poppler:
        return {
            "ok": False,
            "status": "not_run",
            "message": "pdftoppm unavailable",
            "visual_review": {"status": "not_run"},
            **(
                {"page_count_check": page_count_check(expected_pages)}
                if expected_pages is not None
                else {}
            ),
        }
    output.mkdir(parents=True, exist_ok=True)
    pdf = output / "document.pdf"
    report = run_hancom(source, pdf=pdf)
    report.update(
        source=str(source),
        source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        visual_review={"status": "not_run", "ok": None},
    )
    if report["ok"]:
        subprocess.run(
            [poppler, "-scale-to", "1600", "-png", str(pdf), str(output / "page")],
            check=True,
            capture_output=True,
            timeout=45,
        )
        report["page_images"] = [str(p) for p in sorted(output.glob("page-*.png"))]
        report["pdf_sha256"] = hashlib.sha256(pdf.read_bytes()).hexdigest()
        report["ok"] = bool(report["page_images"])
    report["render_ok"] = report["ok"]
    if expected_pages is not None:
        actual = len(report["page_images"]) if report["render_ok"] else None
        report["page_count_check"] = page_count_check(expected_pages, actual)
        if actual is not None and actual != expected_pages:
            report.update(
                ok=False,
                status="failed",
                message=f"Expected {expected_pages} pages, rendered {actual}.",
            )
    (output / "render.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument(
        "--expected-pages", type=int, help="explicit user-requested page count"
    )
    parser.add_argument(
        "--engine",
        choices=("auto", "hancom", "rhwp"),
        default="auto",
        help="auto: Hancom on Windows, vendored rhwp elsewhere (approximate)",
    )
    args = parser.parse_args()
    try:
        result = render_document(
            args.source, args.output_dir, args.expected_pages, engine=args.engine
        )
    except Exception as exc:
        result = {
            "ok": False,
            "status": "failed",
            "message": str(exc),
            "visual_review": {"status": "not_run"},
            "render_ok": False,
            **(
                {"page_count_check": page_count_check(args.expected_pages)}
                if args.expected_pages is not None
                else {}
            ),
        }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["ok"] else 2)
