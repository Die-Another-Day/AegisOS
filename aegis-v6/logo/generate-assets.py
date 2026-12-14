#!/usr/bin/env python3
"""Generate AegisOS Phase-0A visual assets with Pillow (original art).

Outputs:
  logo/logo-512.png, logo-128.png, logo-48.png, logo-24.png, logo.png (=512)
  plymouth/aegis/logo.png (=512), progress-track.png, progress-fill.png
  src/wayland/wallpapers/aegis-nebula-logo.png (1920x1080)

The logo geometry here mirrors logo/aegis-logo.svg exactly (same 512-unit
coordinates); it is rasterised at 4x and downscaled for clean edges.
Palette (Nebula): navy #0b1026, panel #141b3d, gold #ffd682,
orange #ff9a5c, ember #ff5e62.
Run: python3 generate-assets.py
"""
import math
import os
import random

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = 4  # supersample factor for the logo


def hexcol(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def vgradient(w, h, stops):
    """Vertical gradient; stops = [(pos0..1, (r,g,b)), ...]."""
    ys = np.linspace(0, 1, h)
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    for c in range(3):
        arr[:, :, c] = np.interp(ys, [s[0] for s in stops],
                                 [s[1][c] for s in stops])[:, None]
    return Image.fromarray(arr, "RGB")


def hgradient(w, h, stops):
    xs = np.linspace(0, 1, w)
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    for c in range(3):
        arr[:, :, c] = np.interp(xs, [s[0] for s in stops],
                                 [s[1][c] for s in stops])[None, :]
    return Image.fromarray(arr, "RGB")


def apply_mask(grad_rgb, mask_l):
    out = grad_rgb.convert("RGBA")
    out.putalpha(mask_l)
    return out


def bezier(p0, p1, p2, p3, n=48):
    pts = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        pts.append((u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
                    u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]))
    return pts


def shield_points(scale=1.0, cx=256, cy=256, scale_y=None):
    """Shield outline in 512-space, optionally scaled about (cx, cy)."""
    raw = [(256, 40), (400, 94), (400, 250)]
    raw += bezier((400, 250), (400, 358), (338, 430), (256, 472))[1:]
    raw += bezier((256, 472), (174, 430), (112, 358), (112, 250))[1:]
    raw += [(112, 94)]
    sy = scale if scale_y is None else scale_y
    return [(cx + (x - cx) * scale, cy + (y - cy) * sy) for x, y in raw]


def star_points(cx, cy, r_out, r_waist, ry=None):
    ry = ry or r_out
    return [(cx, cy - ry), (cx + r_waist, cy - r_waist), (cx + r_out, cy),
            (cx + r_waist, cy + r_waist), (cx, cy + ry), (cx - r_waist, cy + r_waist),
            (cx - r_out, cy), (cx - r_waist, cy - r_waist)]


def render_logo_master():
    """2048x2048 RGBA master (512-space * S)."""
    n = 512 * S
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))

    def P(pts):
        return [(x * S, y * S) for x, y in pts]

    gold_grad = vgradient(n, n, [(0, hexcol("#ffe9b0")), (0.45, hexcol("#ffd682")),
                                 (1, hexcol("#ff9a5c"))])
    # Gold shield body (outer edge of the 30-unit SVG stroke), then the navy
    # interior inset by the stroke width. Filled polygons, not stroked lines:
    # PIL line joints leave notches/ticks at the shield apex and shoulders.
    mask = Image.new("L", (n, n), 0)
    ImageDraw.Draw(mask).polygon(P(shield_points(1.104, scale_y=1.069)), fill=255)
    img.alpha_composite(apply_mask(gold_grad, mask))
    mask = Image.new("L", (n, n), 0)
    ImageDraw.Draw(mask).polygon(P(shield_points(0.896, scale_y=0.931)), fill=255)
    img.alpha_composite(apply_mask(
        vgradient(n, n, [(0, hexcol("#1b2452")), (1, hexcol("#0b1026"))]), mask))

    # Inner pinstripe as a ring mask (filled shield minus a smaller shield).
    outer = Image.new("L", (n, n), 0)
    ImageDraw.Draw(outer).polygon(P(shield_points(0.845, scale_y=0.885)), fill=115)
    inner = Image.new("L", (n, n), 0)
    ImageDraw.Draw(inner).polygon(P(shield_points(0.828, scale_y=0.872)), fill=115)
    pin = Image.new("RGBA", (n, n), hexcol("#ffd682") + (0,))
    pin.putalpha(ImageChops.subtract(outer, inner))
    img.alpha_composite(pin)

    # Orbit ring: ellipse on its own layer, rotated so it rises to the right.
    orbit = Image.new("L", (n, n), 0)
    od = ImageDraw.Draw(orbit)
    od.ellipse([(256 - 138) * S, (244 - 54) * S, (256 + 138) * S, (244 + 54) * S],
               outline=255, width=17 * S)
    orbit = orbit.rotate(22, resample=Image.BICUBIC, center=(256 * S, 244 * S))
    img.alpha_composite(apply_mask(
        hgradient(n, n, [(0, hexcol("#ff9a5c")), (1, hexcol("#ff5e62"))]), orbit))

    # Nebula star (gold gradient)
    mask = Image.new("L", (n, n), 0)
    ImageDraw.Draw(mask).polygon(P(star_points(256, 244, 90, 27, ry=108)), fill=255)
    img.alpha_composite(apply_mask(
        vgradient(n, n, [(0, hexcol("#ffe9b0")), (0.45, hexcol("#ffd682")),
                         (1, hexcol("#ff9a5c"))]), mask))

    d = ImageDraw.Draw(img)
    # Star core highlight
    d.polygon(P(star_points(256, 244, 37, 9, ry=37)), fill=(255, 247, 224, 230))
    # Ember planet on the orbit + navy separator ring
    d.ellipse([(345 - 23) * S, (173 - 23) * S, (345 + 23) * S, (173 + 23) * S],
              fill=hexcol("#0b1026") + (255,))
    d.ellipse([(345 - 20) * S, (173 - 20) * S, (345 + 20) * S, (173 + 20) * S],
              fill=hexcol("#ff5e62") + (255,))
    # Small companion star
    d.polygon(P(star_points(176, 158, 16, 5)), fill=hexcol("#ffd682") + (255,))

    return img


def screen_blend(base, layer):
    a = np.asarray(base).astype(np.float32) / 255.0
    b = np.asarray(layer).astype(np.float32) / 255.0
    return Image.fromarray((255 * (1 - (1 - a) * (1 - b))).astype(np.uint8))


def render_wallpaper(logo_master):
    W, H = 1920, 1080
    img = vgradient(W, H, [(0, hexcol("#070b20")), (0.55, hexcol("#0b1026")),
                           (1, hexcol("#141b3d"))])

    # Nebula blobs (indigo / violet / teal), heavily blurred, screen-blended.
    neb = Image.new("RGB", (W, H), (0, 0, 0))
    nd = ImageDraw.Draw(neb)
    for cx, cy, r, col in [(420, 280, 340, (18, 24, 62)), (1520, 300, 380, (30, 19, 56)),
                           (1180, 780, 420, (10, 32, 46)), (300, 840, 320, (13, 20, 52)),
                           (960, 470, 300, (21, 18, 52))]:
        nd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=col)
    img = screen_blend(img, neb.filter(ImageFilter.GaussianBlur(130)))

    # Gold/orange horizon glow, low and wide.
    glow = Image.new("RGB", (W, H), (0, 0, 0))
    ImageDraw.Draw(glow).ellipse([W // 2 - 720, H - 330, W // 2 + 720, H + 260],
                                 fill=(66, 34, 15))
    img = screen_blend(img, glow.filter(ImageFilter.GaussianBlur(110)))

    # Stars (seeded; a few gold, a few sparkles).
    rng = random.Random(20261213)
    d = ImageDraw.Draw(img, "RGBA")
    for _ in range(1150):
        x, y = rng.randrange(W), rng.randrange(H)
        s = rng.random()
        r = 1 if s < 0.86 else (2 if s < 0.98 else 3)
        bright = rng.randint(110, 255)
        col = ((bright, bright, min(255, bright + 18)) if rng.random() < 0.78
               else (bright, int(bright * 0.85), int(bright * 0.55)))
        d.ellipse([x - r, y - r, x + r, y + r], fill=col + (rng.randint(120, 255),))
        if r == 3:
            d.line([x - 7, y, x + 7, y], fill=col + (160,), width=1)
            d.line([x, y - 7, x, y + 7], fill=col + (160,), width=1)

    img = img.convert("RGBA")

    # Soft gold halo behind the logo, then the logo itself.
    halo = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(halo).ellipse([W // 2 - 300, 455 - 300, W // 2 + 300, 455 + 300],
                                 fill=(255, 180, 92, 34))
    img.alpha_composite(halo.filter(ImageFilter.GaussianBlur(90)))

    logo = logo_master.resize((400, 400), Image.LANCZOS)
    img.alpha_composite(logo, (W // 2 - 200, 455 - 200))

    # Wordmark: letterspaced AEGISOS + thin rule + NEBULA.
    d = ImageDraw.Draw(img)
    font_b = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"
    font_r = "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"

    def tracked(text, font_path, size, cy, tracking, fill):
        font = ImageFont.truetype(font_path, size)
        widths = [d.textlength(ch, font=font) for ch in text]
        total = sum(widths) + tracking * (len(text) - 1)
        x = W / 2 - total / 2
        for ch, w in zip(text, widths):
            d.text((x, cy), ch, font=font, fill=fill, anchor="lm")
            x += w + tracking
        return total

    tracked("AEGISOS", font_b, 56, 712, 20, (245, 234, 208, 255))
    d.line([W // 2 - 130, 756, W // 2 + 130, 756], fill=(255, 214, 130, 150), width=2)
    tracked("NEBULA", font_r, 26, 792, 14, (255, 214, 130, 210))

    # Gentle vignette.
    vig = Image.new("L", (W, H), 0)
    ImageDraw.Draw(vig).ellipse([-W * 0.25, -H * 0.35, W * 1.25, H * 1.35], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(180))
    black = Image.new("RGBA", (W, H), (2, 3, 10, 255))
    img = Image.composite(img, black, vig)
    return img.convert("RGB")


def progress_assets():
    track = Image.new("RGBA", (360, 8), (0, 0, 0, 0))
    ImageDraw.Draw(track).rounded_rectangle([0, 0, 359, 7], radius=4,
                                            fill=(255, 255, 255, 36))
    fill_mask = Image.new("L", (360, 8), 0)
    ImageDraw.Draw(fill_mask).rounded_rectangle([0, 0, 359, 7], radius=4, fill=255)
    fill = apply_mask(hgradient(360, 8, [(0, hexcol("#ffd682")),
                                         (1, hexcol("#ff9a5c"))]), fill_mask)
    return track, fill


def main():
    master = render_logo_master()
    logo_dir = os.path.join(ROOT, "logo")
    for size in (512, 128, 48, 24):
        out = os.path.join(logo_dir, f"logo-{size}.png")
        master.resize((size, size), Image.LANCZOS).save(out)
        print("wrote", out)
    master.resize((512, 512), Image.LANCZOS).save(os.path.join(logo_dir, "logo.png"))
    print("wrote", os.path.join(logo_dir, "logo.png"))

    ply = os.path.join(ROOT, "plymouth", "aegis")
    master.resize((512, 512), Image.LANCZOS).save(os.path.join(ply, "logo.png"))
    track, fill = progress_assets()
    track.save(os.path.join(ply, "progress-track.png"))
    fill.save(os.path.join(ply, "progress-fill.png"))
    print("wrote plymouth logo.png + progress-track/fill.png")

    wall = render_wallpaper(master)
    out = os.path.join(ROOT, "src", "wayland", "wallpapers", "aegis-nebula-logo.png")
    wall.save(out)
    print("wrote", out)


if __name__ == "__main__":
    main()
