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
    const files = [];
    const scoped = [];
    let width = 793.7;
    let height = 1122.5;
    for (let page = 0; page < pages; page += 1) {
      const svg = document.renderPageSvg(page);
      const size = svg.match(/<svg[^>]*\swidth="([\d.]+)"[^>]*\sheight="([\d.]+)"/);
      if (size && page === 0) {
        width = Number(size[1]);
        height = Number(size[2]);
      }
      const name = `page-${String(page + 1).padStart(3, "0")}.svg`;
      fs.writeFileSync(path.join(outputDir, name), svg);
      files.push(name);
      scoped.push(scopeIds(svg, page));
    }
    const css = `@page{size:${width}px ${height}px;margin:0}`
      + "html,body{margin:0;padding:0;background:#fff}"
      + "svg{display:block;break-after:page}";
    fs.writeFileSync(
      path.join(outputDir, "pages.html"),
      `<!doctype html><meta charset="utf-8"><style>${css}</style>${scoped.join("\n")}`,
    );
    process.stdout.write(JSON.stringify({
      ok: true,
      engine: "rhwp",
      pages,
      width,
      height,
      svgs: files,
      html: "pages.html",
    }));
  } finally {
    document.free();
  }
}


main().catch((error) => {
  process.stdout.write(JSON.stringify({ ok: false, message: String(error?.message ?? error) }));
  process.exitCode = 1;
});
