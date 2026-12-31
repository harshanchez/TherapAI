"""Draw the valley, talk button and shadow images used by the desktop interface.

The app only loads the finished images. Run this again to change the scenery:

    uv run python scripts/render_world.py
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float32]

OUTPUT = Path(__file__).parents[1] / "src/therapai/desktop/qml/world"
WIDTH, HEIGHT = 2400, 1500
SHIPPED = (1920, 1200)
HORIZON = 690
FOCAL = 1500.0
EYE = 96.0
SUN_X = 1010
SUN = np.array([-0.30, 0.34, 0.89], np.float32)  # Low, ahead of the viewer and slightly left.
# Each depth range becomes one picture, so the app can shift near ones further than far ones.
LAYERS = {"far": (3200, 14000), "middle": (900, 3200), "near": (210, 900), "front": (60, 210)}


def colour(value: str) -> Array:
    return np.array([int(value[i : i + 2], 16) / 255 for i in (1, 3, 5)], np.float32)


SKY_TOP, SKY_MIDDLE = colour("#081319"), colour("#2c5862")
SKY_LOW, SUNLIGHT = colour("#e8a273"), colour("#ffc48d")
SHADE, MEADOW, ROCK = colour("#071519"), colour("#1f3b42"), colour("#33474f")


def smooth(low: float, high: float, value: Array) -> Array:
    amount = np.clip((value - low) / (high - low), 0, 1)
    return amount * amount * (3 - 2 * amount)


def noise(x: Array, y: Array, seed: int) -> Array:
    """Smooth value noise at any coordinates."""
    table = np.random.default_rng(seed).random((256, 256), np.float32)
    column, row = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    across, down = (x - column).astype(np.float32), (y - row).astype(np.float32)
    across, down = across**3 * (across * (across * 6 - 15) + 10), down**3 * (down * (down * 6 - 15) + 10)

    def corner(dx: int, dy: int) -> Array:
        return table[(row + dy) & 255, (column + dx) & 255]

    top = corner(0, 0) * (1 - across) + corner(1, 0) * across
    bottom = corner(0, 1) * (1 - across) + corner(1, 1) * across
    return top * (1 - down) + bottom * down


def rough(x: Array, y: Array, seed: int, octaves: int) -> Array:
    total, weight = np.zeros(np.broadcast(x, y).shape, np.float32), 0.5
    for octave in range(octaves):
        total += weight * noise(x * 2**octave + 31.7 * octave, y * 2**octave + 17.3 * octave, seed)
        weight /= 2
    return total


def ridges(x: Array, y: Array, seed: int, octaves: int) -> Array:
    """Sharp mountain crests, with finer crests growing out of larger ones."""
    total, weight, carry = np.zeros(np.broadcast(x, y).shape, np.float32), 0.55, 1.0
    for octave in range(octaves):
        crest = (1 - np.abs(noise(x * 2**octave + 9.1 * octave, y * 2**octave, seed) * 2 - 1)) ** 2
        total += weight * crest * carry
        carry, weight = np.clip(crest * 1.6, 0, 1), weight * 0.52
    return total


def ground(x: Array, z: Array) -> Array:
    """Height of the land: a lake in the valley floor, hills beside it, mountains behind."""
    winding = -40 + 190 * np.sin(z / 1500 + 0.4)
    beside = np.abs(x - winding)
    valley = smooth(60 + z * 0.10, 420 + z * 0.55, beside)
    lumps = rough(x / 520, z / 520, 3, 7)
    hills = valley * (60 + 0.20 * np.minimum(z, 3200)) * (0.35 + 1.25 * lumps)
    detail = (rough(x / 60, z / 60, 5, 4) - 0.47) * 16 * smooth(60, 400, z)
    distance = smooth(3000, 8000, z)
    peaks = ridges(x / 3600 + 0.35, z / 3600, 8, 8) * 2700 * (0.10 + 0.90 * smooth(200, 3600, beside))
    bank = 30 * smooth(330, 90, z) * smooth(10, 120, np.abs(x + 20))
    return (hills * (1 - 0.7 * distance) + detail + distance * peaks + bank - 9).astype(np.float32)


def sky() -> Array:
    row, column = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float32)
    height = np.clip(1 - row / HORIZON, 0, 1)[..., None]
    picture = SKY_LOW + (SKY_MIDDLE - SKY_LOW) * smooth(-0.04, 0.46, height)
    picture = picture + (SKY_TOP - picture) * smooth(0.36, 1.0, height)
    streaks = rough(column / 520, row / 60 + column / 2600, 12, 6)
    cloud = smooth(0.50, 0.86, streaks) * smooth(0.02, 0.25, height[..., 0]) * 0.5
    picture = picture + (colour("#c98a6e") - picture) * cloud[..., None]
    away = np.hypot(column - SUN_X, (row - HORIZON + 120) * 1.15)
    picture = picture + (SUNLIGHT - picture) * (np.exp(-away / 300) * 0.8)[..., None]
    random = np.random.default_rng(3)
    stars = np.zeros((HEIGHT, WIDTH), np.float32)
    for _ in range(420):
        x, y = int(random.integers(2, WIDTH - 2)), int(random.triangular(0, 0, HORIZON * 0.75))
        cv2.circle(stars, (x, y), int(random.integers(1, 3)), float(random.uniform(0.15, 0.85)), -1, cv2.LINE_AA)
    stars = cv2.GaussianBlur(stars, (0, 0), 0.8) * (1 - cloud) * smooth(0.25, 0.8, height[..., 0])
    picture = picture + (colour("#f4ead9") - picture) * stars[..., None]
    return picture + (colour("#ffe3bd") - picture) * smooth(39, 35, away)[..., None]


def tree_shape(seed: int) -> Array:
    """The outline of one conifer, 1 where the tree is."""
    random = np.random.default_rng(seed)
    height, width = 240, 110
    row, column = np.mgrid[0:height, 0:width].astype(np.float32)
    down = row / height
    tiers = 9 + random.integers(0, 4)
    drop = (down * tiers) % 1
    reach = (0.05 + 0.44 * down) * (0.45 + 0.55 * drop) * width
    ragged = 1 + 0.55 * (noise(column / 5 + seed, row / 4, seed) - 0.5)
    inside = np.abs(column - width / 2) < reach * ragged
    trunk = (np.abs(column - width / 2) < 3) & (down > 0.9)
    return cv2.GaussianBlur((inside & (down < 0.95) | trunk).astype(np.float32), (3, 3), 0)


def layer(near: float, far: float, trees: list[Array], random: np.random.Generator) -> Array:
    """Paint one depth range, nearest first, each step filling only what is still empty."""
    picture = np.zeros((HEIGHT, WIDTH, 4), np.float32)
    column = np.arange(WIDTH, dtype=np.float32)
    lowest = np.full(WIDTH, HEIGHT, np.float32)
    for z in np.geomspace(near, far, 1000):
        x = (column - WIDTH / 2) * z / FOCAL
        depth = np.full_like(x, z)
        height = ground(x, depth)
        water = height < 0
        gap = max(1.5, z * 0.0025)
        slope_x = (ground(x + gap, depth) - ground(x - gap, depth)) / (2 * gap)
        slope_z = (ground(x, depth + gap) - ground(x, depth - gap)) / (2 * gap)
        length = np.sqrt(slope_x**2 + slope_z**2 + 1)
        light = np.clip((-slope_x * SUN[0] + SUN[1] - slope_z * SUN[2]) / length, 0, 1)
        grain = rough(x / (z * 0.012), np.full_like(x, np.log(z) * 90), 21, 4)
        cover = MEADOW + (ROCK - MEADOW) * smooth(0.12, 0.6, length - 1 + height / 4000)[:, None]
        shade = SHADE + (cover * (0.55 + 0.8 * grain[:, None]) - SHADE) * 0.42
        land = shade + (SUNLIGHT * cover * 1.9 - shade) * (light**1.2)[:, None] * 0.85
        ripple = noise(x / (z * 0.05), np.full_like(x, np.log(z) * 130), 40)
        glint = np.exp(-np.abs(column - SUN_X) / (60 + 16000 / z)) * smooth(0.25, 0.85, ripple)
        lake = colour("#122c35") + (SKY_LOW - colour("#122c35")) * smooth(500, 3000, depth)[:, None]
        lake = lake * (0.90 + 0.14 * ripple[:, None])
        lake = lake + (SUNLIGHT - lake) * glint[:, None] * 0.9
        surface = np.where(water[:, None], lake, land)
        toward = np.exp(-np.abs(column - SUN_X) / 430)[:, None]
        air = colour("#35606a") + (SKY_LOW - colour("#35606a")) * toward
        # Mist gathers low in the valley and thins with height.
        haze = 1 - np.exp(-z / 7600 - (z / 3600) * np.exp(-np.maximum(height, 0) / 260))
        # A sheet of mist lies over the far end of the lake.
        haze = haze + 0.62 * np.exp(-((np.log(z / 3100) / 0.42) ** 2) - np.maximum(height, 0) / 90)
        surface = surface + (air - surface) * np.clip(haze, 0, 0.92)[:, None]
        edge = HORIZON + (EYE - np.maximum(height, 0)) * FOCAL / z

        for place in random.integers(0, WIDTH, 5) if near >= 150 and z < 3000 else ():
            wooded = rough(np.array([x[place] / 300]), np.array([z / 300]), 60, 3)[0]
            tall = int(FOCAL / z * random.uniform(14, 27))
            if height[place] < 6 or wooded < 0.42 or not 5 < tall < 420:
                continue
            shape = cv2.resize(
                trees[random.integers(len(trees))],
                (max(3, int(tall * 0.42)), tall),
                interpolation=cv2.INTER_AREA,
            )
            tint = SHADE * random.uniform(0.62, 0.95)
            tint = tint + (air[place] - tint) * min(0.85, haze[place] * 1.1)
            stamp(picture, shape, int(place), int(edge[place]) + 2, tint.astype(np.float32))

        first, last = max(0, int(edge.min()) - 1), min(HEIGHT, int(lowest.max()) + 1)
        if first < last:
            rows = np.arange(first, last, dtype=np.float32)[:, None]
            covered = np.clip(rows - edge + 0.5, 0, 1)[..., None]
            under(picture[first:last], surface[None], covered)
        lowest = np.minimum(lowest, edge)
    picture[..., :3] /= np.maximum(picture[..., 3:], 1e-4)
    return picture


def under(target: Array, paint: Array, amount: Array) -> None:
    """Add paint behind whatever is already there."""
    room = (1 - target[..., 3:]) * amount
    target[..., :3] += paint * room
    target[..., 3:] += room


def stamp(picture: Array, shape: Array, x: int, base: int, tint: Array) -> None:
    height, width = shape.shape
    left, top = x - width // 2, base - height
    x0, y0, x1, y1 = max(0, left), max(0, top), min(WIDTH, left + width), min(HEIGHT, base)
    if x0 >= x1 or y0 >= y1:
        return
    part = shape[y0 - top : y1 - top, x0 - left : x1 - left, None]
    # Sunlight catches the side of each tree that faces the sun.
    side = np.linspace(-1, 1, width, dtype=np.float32)[x0 - left : x1 - left]
    lit = np.clip(side if x < SUN_X else -side, 0, 1)[None] * 0.10
    under(picture[y0:y1, x0:x1], tint + (SUNLIGHT - tint) * lit[..., None], part)


def pearl(size: int = 640) -> Array:
    """The talk button: a pearl lit by the valley's low sun."""
    row, column = np.mgrid[0:size, 0:size].astype(np.float32)
    radius = size * 0.485
    x, y = (column - size / 2 + 0.5) / radius, (row - size / 2 + 0.5) / radius
    distance = np.sqrt(x * x + y * y)
    z = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
    sun = np.array([-0.46, -0.62, 0.64], np.float32)
    sun /= np.linalg.norm(sun)
    light = x * sun[0] + y * sun[1] + z * sun[2]
    body = colour("#7fb3a8") + (colour("#f3ead8") - colour("#7fb3a8")) * smooth(-0.45, 0.85, light)[..., None]
    body = colour("#2f5f5f") + (body - colour("#2f5f5f")) * smooth(-1.0, 0.25, light)[..., None]
    # Light passing through warms the side away from the sun.
    through = smooth(0.35, 1.0, -light) * smooth(0.55, 1.0, distance)
    body = body + (colour("#f0b98a") - body) * through[..., None] * 0.75
    # What the pearl reflects: bright sky above, dark hills below.
    mirror_y = 2 * z * y
    reflected = SKY_MIDDLE + (colour("#fdf3df") - SKY_MIDDLE) * smooth(0.1, -0.9, mirror_y)[..., None]
    reflected = reflected + (SHADE - reflected) * smooth(0.05, 0.45, mirror_y)[..., None] * 0.7
    strength = 0.07 + 0.55 * (1 - z) ** 3.2
    body = body + (reflected - body) * strength[..., None]
    sheen = 0.06 * np.sin(distance[..., None] * 7 + np.array([0.0, 2.1, 4.2], np.float32) + y[..., None] * 2)
    body = body + sheen * (1 - z)[..., None]
    half = sun + np.array([0, 0, 1], np.float32)
    half /= np.linalg.norm(half)
    shine = np.clip(x * half[0] + y * half[1] + z * half[2], 0, 1)
    body = body + (1 - body) * (0.75 * shine**190 + 0.22 * shine**22)[..., None]
    opacity = np.clip((1 - distance) * radius + 0.5, 0, 1)
    return np.dstack([body, opacity]).astype(np.float32)


def shadow(size: int, corner: int, blur: float, strength: float) -> Array:
    """A soft shadow the app stretches to fit any panel."""
    picture = np.zeros((size, size, 4), np.float32)
    margin = (size - corner * 2) // 2
    solid = np.zeros((size, size), np.float32)
    cv2.rectangle(solid, (margin + 24, margin), (size - margin - 25, size - margin - 1), 1.0, -1)
    cv2.rectangle(solid, (margin, margin + 24), (size - margin - 1, size - margin - 25), 1.0, -1)
    picture[..., :3] = colour("#0b1b20")
    picture[..., 3] = cv2.GaussianBlur(solid, (0, 0), blur) * strength
    return picture


def save(picture: Array, name: str, quality: int = 90) -> None:
    """Write 8-bit colour, with a little grain so smooth skies do not show bands."""
    grain = np.random.default_rng(1).normal(0, 0.0035, picture.shape[:2])[..., None]
    picture = picture.copy()
    picture[..., :3] += grain
    if picture.shape[1] == WIDTH:  # Drawn larger than shipped, which smooths every edge.
        # Weigh colour by opacity while shrinking, or see-through edges turn into dark lines.
        opacity = picture[..., 3:] if picture.shape[2] == 4 else np.ones_like(picture[..., :1])
        weighed = np.dstack([picture[..., :3] * opacity, opacity]).astype(np.float32)
        weighed = cv2.resize(weighed, SHIPPED, interpolation=cv2.INTER_AREA)
        colours = weighed[..., :3] / np.maximum(weighed[..., 3:], 1e-4)
        picture = np.dstack([colours, weighed[..., 3:]])[..., : picture.shape[2]]
    encoded = (np.clip(picture, 0, 1) * 255 + 0.5).astype(np.uint8)
    options = [cv2.IMWRITE_WEBP_QUALITY, quality] if name.endswith(".webp") else []
    code = cv2.COLOR_RGBA2BGRA if picture.shape[2] == 4 else cv2.COLOR_RGB2BGR
    cv2.imwrite(str(OUTPUT / name), cv2.cvtColor(encoded, code), options)


def frost() -> None:
    """The whole view, blurred and darkened. Panels show their part of it, like frosted glass."""
    view = np.zeros((SHIPPED[1], SHIPPED[0], 3), np.float32)
    for name in ("sky", *LAYERS):
        painted = cv2.imread(str(OUTPUT / f"{name}.webp"), cv2.IMREAD_UNCHANGED)
        assert painted is not None
        part = painted.astype(np.float32) / 255
        opacity = part[..., 3:] if part.shape[2] == 4 else np.ones_like(part[..., :1])
        view = view * (1 - opacity) + part[..., :3] * opacity
    small = cv2.resize(view, (480, 300), interpolation=cv2.INTER_AREA)
    blurred = cv2.GaussianBlur(small, (0, 0), 11).astype(np.float32)
    # A little richer than the view itself, because blurring dulls colour.
    grey = blurred.mean(axis=2, keepdims=True)
    blurred = np.clip(grey + (blurred - grey) * 1.35, 0, 1)
    cv2.imwrite(
        str(OUTPUT / "frost.webp"), (blurred * 255 + 0.5).astype(np.uint8), [cv2.IMWRITE_WEBP_QUALITY, 95]
    )


def glow() -> None:
    """The soft light around the dot on the mood graph."""
    y, x = np.mgrid[-1:1:96j, -1:1:96j]
    strength = np.clip(1 - np.hypot(x, y), 0, 1) ** 2 * 0.75
    picture = np.zeros((96, 96, 4), np.float32)
    picture[..., :3] = np.array([154, 203, 255]) / 255  # Blue, green, red: the app's warm accent.
    picture[..., 3] = strength
    cv2.imwrite(str(OUTPUT / "glow.png"), (picture * 255 + 0.5).astype(np.uint8))


def main() -> None:
    OUTPUT.mkdir(exist_ok=True)
    random = np.random.default_rng(7)
    trees = [tree_shape(seed) for seed in range(8)]
    save(sky(), "sky.webp")
    for name, (near, far) in LAYERS.items():
        save(layer(near, far, trees, random), f"{name}.webp", 86)
    frost()
    save(pearl(), "pearl.webp", 95)
    save(shadow(256, 64, 26, 0.62), "shadow.png")
    glow()


if __name__ == "__main__":
    main()
