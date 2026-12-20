#!/usr/bin/env python3
"""Capture 10.0 seconds (300 frames @ 30fps, 1920x1080) of the REAL live website https://openui-blender.wallyson.cyou/."""

from pathlib import Path
import subprocess
from playwright.sync_api import sync_playwright

OUT_MP4 = Path("/home/boxd/openui-blender/dist/web_segment.mp4")


def main() -> None:
    OUT_MP4.parent.mkdir(parents=True, exist_ok=True)
    ff = subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-f",
            "image2pipe",
            "-vcodec",
            "mjpeg",
            "-framerate",
            "30",
            "-i",
            "-",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            str(OUT_MP4),
        ],
        stdin=subprocess.PIPE,
    )

    def snap(page, count: int = 1) -> None:
        jpg = page.screenshot(type="jpeg", quality=92)
        assert ff.stdin is not None
        for _ in range(count):
            ff.stdin.write(jpg)

    with sync_playwright() as p:
        # Use installed Chromium or cloakbrowser binary with swiftshader WebGL
        browser = None
        for ch_args in (
            {"headless": True, "args": ["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist"]},
            {"executable_path": "/home/boxd/.cloakbrowser/chromium/chrome", "headless": True, "args": ["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist"]},
        ):
            try:
                browser = p.chromium.launch(**ch_args)
                break
            except Exception:
                continue
        if browser is None:
            # Find chromium binary under ~/.cache/ms-playwright or ~/.cloakbrowser
            import glob

            bins = glob.glob("/home/boxd/.cache/ms-playwright/**/chrome", recursive=True) + glob.glob("/home/boxd/.cloakbrowser/**/chrome", recursive=True)
            browser = p.chromium.launch(
                executable_path=bins[0],
                headless=True,
                args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist"],
            )

        ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        page = ctx.new_page()
        page.goto("https://openui-blender.wallyson.cyou/", wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(1200)

        # 1. Hero view + smooth scroll down to #demo (60 frames = 2.0s)
        print("[WebCap] Capturing Hero & smooth scroll to #demo...")
        for i in range(18):
            page.wait_for_timeout(30)
            snap(page, 1)

        target_y = page.evaluate("document.getElementById('demo').getBoundingClientRect().top + window.scrollY - 68")
        for i in range(42):
            u = (i + 1) / 42.0
            ease = u * u * (3.0 - 2.0 * u)
            page.evaluate(f"window.scrollTo(0, {target_y * ease:.1f})")
            page.wait_for_timeout(25)
            snap(page, 1)

        # 2. Switch to Mesh Tab & smoothly drag Array Clones 1 -> 4 + Torus + Wireframe (120 frames = 4.0s)
        print("[WebCap] Capturing Mesh Tab & live Array Clones drag...")
        mesh_btn = page.locator(".b-tab-btn", has_text="Mesh").first
        mesh_btn.dispatch_event("pointerdown", {"button": 0})
        page.wait_for_timeout(60)
        for _ in range(15):
            page.wait_for_timeout(28)
            snap(page, 1)

        arr_slider = page.locator(".b-slider", has_text="Array Clones").first
        box = arr_slider.bounding_box()
        if box:
            cy = box["y"] + box["height"] / 2
            page.mouse.move(box["x"] + box["width"] * 0.10, cy)
            page.mouse.down()
            for i in range(45):
                frac = 0.10 + 0.78 * (i / 44.0)
                page.mouse.move(box["x"] + box["width"] * frac, cy)
                page.wait_for_timeout(25)
                snap(page, 1)
            page.mouse.up()

        torus_btn = page.locator(".b-tab-btn", has_text="Torus").first
        torus_btn.dispatch_event("pointerdown", {"button": 0})
        for _ in range(25):
            page.wait_for_timeout(28)
            snap(page, 1)

        wire_btn = page.locator(".b-toggle", has_text="Wireframe").first
        wire_btn.dispatch_event("pointerdown", {"button": 0})
        for _ in range(35):
            page.wait_for_timeout(28)
            snap(page, 1)

        # 3. Switch to Shader Tab, open Sheen / Emission Color Popover & trigger Live Patch (120 frames = 4.0s)
        print("[WebCap] Capturing unclipped Color Popover & Live Patch...")
        wire_btn.dispatch_event("pointerdown", {"button": 0})  # solid PBR
        shader_btn = page.locator(".b-tab-btn", has_text="Shader").first
        shader_btn.dispatch_event("pointerdown", {"button": 0})
        page.wait_for_timeout(50)

        sheen_btn = page.locator(".b-color-row", has_text="Sheen").locator(".b-color-swatch-btn").first
        sheen_btn.dispatch_event("click")
        page.wait_for_timeout(40)
        for _ in range(45):
            page.wait_for_timeout(28)
            snap(page, 1)

        # Click a gold swatch inside the open popover
        swatches = page.locator(".b-cpop-sw")
        if swatches.count() > 1:
            swatches.nth(0).dispatch_event("click")
        for _ in range(25):
            page.wait_for_timeout(28)
            snap(page, 1)

        # Close popover & click Live Patch
        if page.locator(".b-cpop-close").count() > 0:
            page.locator(".b-cpop-close").first.dispatch_event("click")
        patch_btn = page.locator("[data-stream-preset='patch_crystal']").first
        patch_btn.dispatch_event("pointerdown", {"button": 0})
        for _ in range(50):
            page.wait_for_timeout(30)
            snap(page, 1)

        browser.close()

    assert ff.stdin is not None
    ff.stdin.close()
    ff.wait(timeout=30)
    print(f"[WebCap] Saved 10.0s web capture: {OUT_MP4} ({OUT_MP4.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
