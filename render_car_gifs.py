"""Render animated Nitro Type cars to shareable GIFs via headless Chromium.

Uses the vendored animation pack in static/images/cars/anim (nt-animator.js +
car-data.json + cars/<key>.png) and drives the PIXI animator in a headless
browser, capturing frames and assembling a GIF per car.

Only cars WITHOUT an existing GIF (or whose spritesheet is newer) are rendered,
so daily runs only process new/updated cars.

Engine API mirrors ntrack/carpreview.py (teachingcom/nt-animator).
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
from io import BytesIO
from pathlib import Path

from PIL import Image

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ANIM_DIR = Path("static/images/cars/anim")
CARS_DIR = ANIM_DIR / "cars"
GIFS_DIR = ANIM_DIR / "gifs"
CAR_DATA_PATH = ANIM_DIR / "car-data.json"
TMP_HTML = ANIM_DIR / "_render_tmp.html"

# Capture settings
FRAMES = 20          # captured frames in the GIF
STEP = 5             # 60fps steps between captures (~12fps effective)
WIDTH, HEIGHT = 400, 300
BG = (11, 14, 23)    # #0b0e17 dark background (avoids GIF alpha fringing)


def _json(value: object) -> str:
    return json.dumps(value, separators=(",", ":")).replace("</", "<\\/")


PAGE_SCRIPT = r"""
(function () {
  "use strict";
  var CAR_KEY = __CAR_KEY__;
  var MANIFEST = __MANIFEST__;
  var CAR_PNG = __CAR_PNG__;
  var W = __W__, H = __H__;

  var host = document.getElementById("nt-car-stage");
  var NT = window.NT_ANIMATOR;
  if (!NT || !NT.PIXI) { window.__err = "no NT_ANIMATOR"; return; }
  var PIXI = NT.PIXI;

  var renderer, stage, car = null;

  function createRenderer() {
    var opts = { width: W, height: H, transparent: true, antialias: true,
                 resolution: 1, autoDensity: false, preserveDrawingBuffer: true };
    try {
      if (PIXI.utils && PIXI.utils.isWebGLSupported && PIXI.utils.isWebGLSupported()) {
        return new PIXI.Renderer(opts);
      }
    } catch (e) {}
    try { return new PIXI.CanvasRenderer(opts); } catch (e) { return null; }
  }

  stage = new PIXI.Container();
  stage.movement = 0.56; stage.base_speed = 0.56;
  stage.normalized_pointer_x = 0.5; stage.normalized_pointer_y = 0.5;
  stage.center_normalized_pointer_x = 0; stage.center_normalized_pointer_y = 0;
  stage.current_pointer_x = 0; stage.current_pointer_y = 0; stage.isPlayerRoot = true;

  renderer = createRenderer();
  if (!renderer) { window.__err = "no renderer"; return; }
  host.appendChild(renderer.view);

  function layout() {
    if (!car) return;
    var b = car.getLocalBounds();
    if (!b || b.width <= 0 || b.height <= 0) return;
    var pad = 20;
    var s = Math.min((W - pad * 2) / b.width, (H - pad * 2) / b.height);
    car.scale.set(s);
    car.x = W / 2 - (b.x + b.width / 2) * s;
    car.y = H / 2 - (b.y + b.height / 2) * s;
  }

  function installSheet(animator, sheetId, image, frames) {
    var base = PIXI.Texture.from(image);
    var sheet = { hasPng: true, hasJpg: false, __initialized__: true };
    for (var name in frames) {
      var f = frames[name];
      if (!Array.isArray(f) || f.length < 4) continue;
      var t = new PIXI.Texture(base, new PIXI.Rectangle(f[0], f[1], f[2], f[3]));
      t.identity = name;
      sheet[name] = t;
    }
    animator.manifest.spritesheets[sheetId] = sheet;
  }

  window.__step = function (dt) {
    if (car && typeof car.update === "function") car.update(dt);
    renderer.render(stage);
  };
  window.__grab = function () { return renderer.view.toDataURL("image/png"); };
  window.__ready = false;

  // Stub external spritesheets (e.g. "//particles/fire") that are not part of
  // the mirrored per-car data, so compositions that layer shared effects still
  // render the car body instead of crashing on an undefined sheet.
  function stubExternalSheets(animator, node) {
    if (node && typeof node === "object") {
      if (typeof node.image === "string" && node.image.indexOf("//") === 0) {
        // Absolute ref "//particles/fire" -> sheet id = first segment ("particles"),
        // frame = the rest ("fire"). Stub the sheet so compose doesn't crash.
        var parts = node.image.replace(/^\/+/, "").split("/");
        var sheetId = parts.shift();
        if (!animator.manifest.spritesheets[sheetId]) {
          animator.manifest.spritesheets[sheetId] = { hasPng: true, hasJpg: false, __initialized__: true, textures: {} };
        }
      }
      for (var k in node) stubExternalSheets(animator, node[k]);
    }
  }

  var animator;
  try {
    animator = new NT.Animator(MANIFEST, { baseUrl: "", seed: 20260118,
      animationUpdateFrequency: 1, emitterUpdateFrequency: 1 });
  } catch (e) { window.__err = "animator: " + e; return; }

  // Catch-all: any spritesheet id not in the mirrored per-car data (shared
  // effects like "particles", "particles/smoke", or basedOn-derived ids) resolves
  // to an empty initialized sheet, so the car body renders instead of crashing.
  var realSheets = animator.manifest.spritesheets;
  animator.manifest.spritesheets = new Proxy(realSheets, {
    get: function (t, p) {
      if (p in t) return t[p];
      return { hasPng: false, hasJpg: false, __initialized__: true, textures: {} };
    }
  });

  var sheetId = "cars/" + CAR_KEY;
  var img = new Image();
  img.onload = function () {
    installSheet(animator, sheetId, img, MANIFEST.spritesheets[sheetId]);
    animator.create(sheetId).then(function (d) {
      car = d; stage.addChild(car); layout();
      window.__step(1);
      window.__ready = true;
    }).catch(function (e) { window.__err = "create: " + e; });
  };
  img.onerror = function () { window.__err = "spritesheet load"; };
  img.src = CAR_PNG;
})();
"""

ANIMATOR_SHIM = """<script>
window.module = window.module || { exports: {} };
window.require = window.require || function (id) {
  if (id === "url") {
    return { parse: function (u) { return { protocol:"",host:"",pathname:String(u),hash:"",search:"",query:{} }; },
             format: function (o) { return String((o&&o.pathname)||""); },
             resolve: function (a,b) { return String(b); } };
  }
  return {};
};
</script>
<script src="nt-animator.js"></script>
<script>window.NT_ANIMATOR = window.module.exports;</script>"""


def load_data() -> dict:
    return json.loads(CAR_DATA_PATH.read_text(encoding="utf-8"))


def car_manifest(data: dict, key: str) -> dict | None:
    cars = data.get("cars", {})
    sheets = data.get("spritesheets", {})
    if key not in cars:
        return None
    sheet = sheets.get(f"cars/{key}")
    if not sheet:
        return None
    return {
        "version": data.get("version", "1"),
        "cars": {key: cars[key]},
        "spritesheets": {f"cars/{key}": sheet},
    }


def sheet_data_url(key: str) -> str | None:
    path = CARS_DIR / f"{key}.png"
    if not path.exists():
        return None
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def build_html(manifest: dict, png: str, key: str) -> str:
    js = (
        PAGE_SCRIPT.replace("__CAR_KEY__", _json(key))
        .replace("__MANIFEST__", _json(manifest))
        .replace("__CAR_PNG__", _json(png))
        .replace("__W__", str(WIDTH)).replace("__H__", str(HEIGHT))
    )
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"/>
<style>html,body{{margin:0;background:#0b0e17;overflow:hidden}}
#nt-car-stage{{position:fixed;inset:0}}</style></head>
<body><div id="nt-car-stage"></div>{ANIMATOR_SHIM}
<script>{js}</script></body></html>"""


def render_gif(page, key: str) -> bool:
    """Drive the page to capture frames and write gifs/<key>.gif."""
    page.wait_for_function("window.__ready === true || window.__err", timeout=30000)
    err = page.evaluate("window.__err")
    if err:
        print(f"  ! {key}: {err}")
        return False

    frames = []
    for i in range(FRAMES):
        page.evaluate(f"for (var i=0;i<{STEP};i++) window.__step(1);")
        data_url = page.evaluate("window.__grab()")
        raw = base64.b64decode(data_url.split(",", 1)[1])
        frames.append(Image.open(BytesIO(raw)).convert("RGB"))

    GIFS_DIR.mkdir(parents=True, exist_ok=True)
    out = GIFS_DIR / f"{key}.gif"
    frames[0].save(
        out, save_all=True, append_images=frames[1:],
        duration=int(1000 / 12), loop=0, disposal=2,
    )
    return True


def needs_render(key: str) -> bool:
    out = GIFS_DIR / f"{key}.gif"
    if not out.exists():
        return True
    sheet = CARS_DIR / f"{key}.png"
    return sheet.exists() and sheet.stat().st_mtime > out.stat().st_mtime


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="re-render all cars")
    ap.add_argument("--only", help="render a single asset key")
    args = ap.parse_args()

    if not CAR_DATA_PATH.exists():
        print("missing car-data.json; run update_anim.py first")
        sys.exit(1)

    from playwright.sync_api import sync_playwright

    data = load_data()
    keys = [args.only] if args.only else list(data.get("cars", {}).keys())
    todo = [k for k in keys if args.force or needs_render(k)]
    print(f"{len(todo)}/{len(keys)} cars to render")

    if not todo:
        print("all GIFs up to date")
        return

    TMP_HTML.write_text("", encoding="utf-8")
    done = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT})
        for key in todo:
            manifest = car_manifest(data, key)
            png = sheet_data_url(key)
            if not manifest or not png:
                print(f"  skip {key}: missing data")
                continue
            TMP_HTML.write_text(build_html(manifest, png, key), encoding="utf-8")
            page.goto(TMP_HTML.resolve().as_uri())
            try:
                if render_gif(page, key):
                    done += 1
                    print(f"  ok {key}")
            except Exception as e:
                print(f"  ! {key}: {type(e).__name__}: {e}")
        browser.close()

    TMP_HTML.unlink(missing_ok=True)
    print(f"rendered {done}/{len(todo)} GIFs -> {GIFS_DIR}")


if __name__ == "__main__":
    main()