"""Render the landing page's scenery: hills behind the screen, and a tree canopy in front of it.

Both are height fields seen from a fixed camera, so the artwork is ours and can be drawn again.
Run from web/ with: python scripts/landing-scene.py [width] [hills] [canopy]. Needs numpy and Pillow.
"""

import sys

import numpy as np
from PIL import Image, ImageFilter

WIDTH = int(sys.argv[1]) if len(sys.argv) > 1 else 2560
SS = 2  # samples per pixel, each way
STRIP = 64  # columns worked out at a time, to keep memory low
F = np.float32
TREES = 2.3  # tree tops per unit of ground


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def rand(ix, iy, seed):
    h = (ix.astype(np.int64) * 374761393 + iy.astype(np.int64) * 668265263 + seed * 1274126177) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1103515245) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFF).astype(F) / 65535


def noise(x, y, seed=0):
    ix, iy = np.floor(x), np.floor(y)
    fx, fy = x - ix, y - iy
    ux, uy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    a, b = rand(ix, iy, seed), rand(ix + 1, iy, seed)
    c, d = rand(ix, iy + 1, seed), rand(ix + 1, iy + 1, seed)
    return (a + (b - a) * ux) * (1 - uy) + (c + (d - c) * ux) * uy


def fbm(x, y, octaves, seed=0, ridged=False):
    total, amp = 0, 0.5
    for i in range(octaves):
        n = noise(x, y, seed + i)
        total = total + amp * ((1 - np.abs(2 * n - 1)) ** 2 if ridged else n)
        x, y, amp = x * 1.62 + y * 1.21 + 7.3, y * 1.62 - x * 1.21 + 3.1, amp * 0.5
    return total


def crowns(x, z, seed):
    """Tree tops: a dome around a point in each cell. Returns the height and which tree it is."""
    ix, iz = np.floor(x), np.floor(z)
    best, who = np.zeros_like(x), np.zeros_like(x)
    for dx in (-1, 0, 1):
        for dz in (-1, 0, 1):
            cx, cz = ix + dx, iz + dz
            px, pz = cx + 0.15 + 0.7 * rand(cx, cz, seed), cz + 0.15 + 0.7 * rand(cx, cz, seed + 1)
            size = 0.62 + 0.45 * rand(cx, cz, seed + 2)
            d2 = ((x - px) ** 2 + (z - pz) ** 2) / size**2
            h = np.sqrt(np.clip(1 - d2, 0, 1)) * size
            who = np.where(h > best, rand(cx, cz, seed + 3), who)
            best = np.maximum(best, h)
    return best, who


def hills(x, z, fine=True):
    big = fbm(x * 0.17 + 2.2, z * 0.17 + 9.1, 7 if fine else 5, 11, ridged=True)
    rise = smooth(4, 26, z)
    side = 0.5 * smooth(0.1, 0.75, np.abs(x / z))
    return big * (0.5 + 3.4 * rise) * (0.75 + side) - 0.35


def canopy(x, z, fine=True):
    ground = 0.55 * fbm(x * 0.45 + 4, z * 0.45, 3, 40) + 0.74 * smooth(0.14, 0.85, np.abs(x / z)) - 0.02 * z
    top, _ = crowns(x * TREES, z * TREES, 70)
    h = ground + top * 0.40
    if fine:
        h = h + 0.075 * fbm(x * 17, z * 17, 2, 90) + 0.045 * noise(x * 52, z * 52, 95) + 0.022 * noise(x * 120, z * 120, 97) + 0.012 * noise(x * 260, z * 260, 98)
    return h


def view(height, w, h, horizon, focal, eye, zs):
    """For each pixel, how far away the ground is (0 where there is only sky)."""
    out = np.zeros((h, w), F)
    rows = np.arange(h, dtype=F)
    xs = (np.arange(w, dtype=F) - w / 2) / focal
    for start in range(0, w, STRIP):
        s = xs[start : start + STRIP, None]
        y = horizon + focal * (eye - height(s * zs, np.broadcast_to(zs, (s.shape[0], zs.size)))) / zs
        top = np.minimum.accumulate(y, axis=1)
        for i in range(s.shape[0]):
            k = np.searchsorted(-top[i], -rows)
            hit = k < zs.size
            out[hit, start + i] = zs[k[hit]]
    return out, xs


def normal(height, x, z, e):
    c = height(x, z)
    nx, nz = c - height(x + e, z), c - height(x, z + e)
    n = 1 / np.sqrt(nx * nx + nz * nz + e * e)
    return nx * n, e * n, nz * n, c


def col(*rgb):
    return np.array(rgb, F) / 255


def sky(w, h, horizon):
    y = (np.arange(h, dtype=F) / horizon)[:, None]
    x = (np.arange(w, dtype=F) / w - 0.5)[None, :]
    stops = [(0.0, col(5, 14, 11)), (0.35, col(8, 38, 30)), (0.62, col(20, 84, 64)), (0.82, col(98, 148, 96)), (1.0, col(226, 226, 156))]
    glow = np.clip(y + 0.10 * np.exp(-((x + 0.1) ** 2) / 0.06) * smooth(0.45, 1, y), 0, 1)
    img = np.stack([np.interp(glow, [s[0] for s in stops], [s[1][c] for s in stops]) for c in range(3)], -1).astype(F)
    streak = fbm(np.broadcast_to(x * 5, (h, w)).astype(F), np.broadcast_to(y * 16, (h, w)).astype(F), 5, 200)
    return img + (0.10 * smooth(0.45, 0.8, streak) * smooth(0.35, 0.95, y))[..., None] * col(255, 238, 170)


def shrink(img):
    h, w = img.shape[0] // SS * SS, img.shape[1] // SS * SS
    return img[:h, :w].reshape(h // SS, SS, w // SS, SS, -1).mean((1, 3))


def save(img, path, **options):
    grain = np.random.default_rng(4).normal(0, 1.6, img.shape[:2])[..., None]
    rgb = np.clip(img[..., :3] * 255 + grain, 0, 255)
    data = np.concatenate([rgb, img[..., 3:] * 255], -1) if img.shape[-1] == 4 else rgb
    Image.fromarray(data.round().astype(np.uint8)).save(path, quality=84, method=4, **options)
    print(path, img.shape)


def blur(img, radius):
    picture = Image.fromarray((np.clip(img, 0, 1) * 255).round().astype(np.uint8), "RGBA")
    return np.asarray(picture.filter(ImageFilter.GaussianBlur(radius)), F) / 255


def soften(img):
    """Put the tree line slightly out of focus, sharpening little by little further down. Alpha is premultiplied."""
    h, w = img.shape[:2]
    edge = np.argmax(img[..., 3] > 0.5, axis=0).astype(F)
    edge = np.convolve(np.pad(edge, 60, mode="edge"), np.ones(121, F) / 121, "valid")
    depth = (np.arange(h, dtype=F)[:, None] - edge[None]) / w  # below the tree line, as a share of the width
    level = 4 * (1 - np.clip(depth / 0.12, 0, 1)) ** 1.5  # 4 at the edge, 0 where the trees are sharp
    out = np.zeros_like(img)
    for i, radius in enumerate((0, 0.0004, 0.0008, 0.0014, 0.0022)):
        share = np.clip(1 - np.abs(level - i), 0, 1)[..., None]
        out += (blur(img, w * radius) if radius else img) * share
    return out * smooth(-0.007, 0.007, depth)[..., None]


def back():
    w = WIDTH * SS
    h = int(w * 0.62)
    horizon, focal = h * 0.60, w * 0.62
    img = sky(w, h, horizon)
    dist, xs = view(lambda x, z: hills(x, z), w, h, horizon, focal, 1.15, np.geomspace(2.2, 60, 1300).astype(F))
    haze = img[int(horizon) - 2]
    for a in range(0, w, STRIP):
        z = dist[:, a : a + STRIP]
        hit = z > 0
        zz = z[hit]
        xx = np.broadcast_to(xs[a : a + STRIP], z.shape)[hit] * zz
        nx, ny, nz, _ = normal(hills, xx, zz, 0.02)
        sun = np.clip(nx * -0.62 + ny * 0.42 + nz * 0.62, 0, 1)
        trees = fbm(xx * 9, zz * 9, 4, 300)
        base = col(7, 30, 23) + (trees * 0.9)[:, None] * col(18, 58, 40)
        c = base + (sun**1.4 * (0.35 + trees))[:, None] * col(176, 176, 84) * 0.85
        fog = (1 - np.exp(-((zz / 24) ** 1.35)))[:, None]
        tint = np.broadcast_to(haze[a : a + STRIP][None], (*z.shape, 3))[hit] * 0.80
        img[:, a : a + STRIP][hit] = c * (1 - fog) + tint * fog
    save(shrink(img), "public/landing/hills.webp")


def front():
    w = WIDTH * SS
    h = int(w * 0.34)
    horizon, focal = h * 0.02, w * 0.62
    dist, xs = view(canopy, w, h, horizon, focal, 1.55, np.geomspace(1.0, 9, 1900).astype(F))
    small = np.zeros((h // SS, w // SS, 4), F)
    # The nearest ground, in the bottom corners, is too close to draw well, so the dark comes up sooner there.
    corner = smooth(0.30, 0.5, np.abs(np.arange(w, dtype=F) / w - 0.5))
    fade = smooth(0.34, 0.70 - 0.22 * corner[None], (np.arange(h, dtype=F) / h)[:, None])[..., None]
    for a in range(0, w, STRIP):
        z = dist[:, a : a + STRIP]
        hit = z > 0
        zz = z[hit]
        xx = np.broadcast_to(xs[a : a + STRIP], z.shape)[hit] * zz
        nx, ny, nz, y = normal(canopy, xx, zz, 0.006)
        dome, who = crowns(xx * TREES, zz * TREES, 70)
        sun = np.clip(nx * -0.55 + ny * 0.50 + nz * 0.60, 0, 1)
        open_sky = smooth(0.05, 0.85, dome)
        leaf = noise(xx * 90, y * 90 + zz * 60, 410)
        kind = np.where(who[:, None] > 0.72, col(198, 170, 62), np.where(who[:, None] > 0.4, col(150, 186, 70), col(70, 138, 74)))
        c = col(4, 17, 13) + (0.30 * open_sky * (0.4 + leaf))[:, None] * col(26, 84, 56)
        c = c + (sun**1.6 * (0.12 + open_sky) * (0.45 + 0.8 * leaf))[:, None] * kind * 1.15
        far = smooth(3.0, 9, zz)[:, None]
        c = c * (1 - 0.45 * far) + col(120, 150, 98) * 0.45 * far
        block = np.zeros((h, z.shape[1], 4), F)
        block[hit] = np.concatenate([c, np.ones((c.shape[0], 1), F)], -1)
        dark = fade[:, a : a + STRIP]
        block[..., :3] = (block[..., :3] * (1 - dark) + col(11, 12, 11) * dark) * block[..., 3:]
        small[:, a // SS : (a + STRIP) // SS] = shrink(block)
    small = soften(small)
    small[..., :3] /= np.maximum(small[..., 3:], 1e-3)
    save(small, "public/landing/trees.webp")


if __name__ == "__main__":
    for layer in sys.argv[2:] or ["hills", "canopy"]:
        {"hills": back, "canopy": front}[layer]()
