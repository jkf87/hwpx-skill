#!/usr/bin/env node
// Page SVGs from the vendored rhwp runtime. Approximate evidence, never Hancom.
//
//   node rhwp_render.mjs <input.hwpx|input.hwp> <output-dir>
//
// Writes page-001.svg ... and pages.html (all pages, one per printed sheet) and
// prints one JSON object. Every glyph carries its own coordinates, so line and
// page breaks can be read from the SVG whatever font later draws the glyph.

import fs from "node:fs";
import path from "node:path";
import url from "node:url";


const scriptDir = path.dirname(url.fileURLToPath(import.meta.url));


function estimateTextWidth(font, text) {
  const match = String(font ?? "").match(/([0-9.]+)px/);
  const size = match ? Number.parseFloat(match[1]) : 12;
  let width = 0;
  for (const character of String(text ?? "")) {
    const codepoint = character.codePointAt(0) ?? 0;
    width += codepoint >= 0x1100 && codepoint <= 0xffdc ? size : size * 0.55;
  }
  return width;
}


function scopeIds(svg, page) {
  // Pages reuse clipPath ids; unscoped ids hide later pages in one HTML file.
  return svg
    .replace(/\bid="([^"]+)"/g, `id="p${page}-$1"`)
    .replace(/url\(#([^)]+)\)/g, `url(#p${page}-$1)`)
    .replace(/href="#([^"]+)"/g, `href="#p${page}-$1"`);
}


function svgSize(svg) {
  const root = svg.match(/<svg\b[^>]*>/)?.[0] ?? "";
  const width = Number.parseFloat(root.match(/\swidth="([\d.]+)"/)?.[1]);
  const height = Number.parseFloat(root.match(/\sheight="([\d.]+)"/)?.[1]);
  return Number.isFinite(width) && Number.isFinite(height) ? { width, height } : null;
}


async function main() {
  const [inputPath, outputDir] = process.argv.slice(2);
  if (!inputPath || !outputDir) {
    throw new Error("usage: rhwp_render.mjs <input.hwpx|input.hwp> <output-dir>");
  }
  globalThis.measureTextWidth = estimateTextWidth;
  const rhwp = await import("./vendor/rhwp/rhwp.js");
  const wasm = fs.readFileSync(
    path.join(scriptDir, "vendor", "rhwp", "rhwp_bg.wasm"),
  );
  await rhwp.default({ module_or_path: wasm });

  const document = new rhwp.HwpDocument(
    new Uint8Array(fs.readFileSync(inputPath)),
  );
  try {
    const pages = typeof document.pageCount === "function"
      ? document.pageCount()
      : JSON.parse(document.getDocumentInfo()).pageCount;
    fs.mkdirSync(outputDir, { recursive: true });
    const pageDetails = [];
    const scoped = [];
    let width = 793.7;
    let height = 1122.5;
    for (let page = 0; page < pages; page += 1) {
      const svg = document.renderPageSvg(page);
      const size = svgSize(svg);
      if (size && page === 0) {
        width = size.width;
        height = size.height;
      }
      const name = `page-${String(page + 1).padStart(3, "0")}.svg`;
      fs.writeFileSync(path.join(outputDir, name), svg);
      pageDetails.push({ page: page + 1, svg: name, size_px: size });
      scoped.push(scopeIds(svg, page));
    }
    const css = `@page{size:${width}px ${height}px;margin:0}`
      + "html,body{margin:0;padding:0;background:#fff}"
      + "svg{display:block;break-after:page}";
    fs.writeFileSync(
      path.join(outputDir, "pages.html"),
      `<!doctype html><meta charset="utf-8"><style>${css}</style>${scoped.join("\n")}`,
    );
    const warnings = JSON.parse(document.getValidationWarnings());
    const entries = warnings.warnings ?? [];
    const kinds = Object.create(null);
    for (const warning of entries) {
      kinds[warning.kind] = (kinds[warning.kind] ?? 0) + 1;
    }
    process.stdout.write(JSON.stringify({
      ok: true,
      engine: "rhwp",
      pages,
      width,
      height,
      svgs: pageDetails.map((detail) => detail.svg),
      html: "pages.html",
      page_details: pageDetails,
      rhwp_version: rhwp.version(),
      source_format: document.getSourceFormat(),
      validation_warnings: { count: warnings.count ?? entries.length, kinds },
    }));
  } finally {
    document.free();
  }
}


main().catch((error) => {
  process.stdout.write(JSON.stringify({ ok: false, message: String(error?.message ?? error) }));
  process.exitCode = 1;
});
