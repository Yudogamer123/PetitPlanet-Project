"""Rarity is encoded by the circular background, independent of star count."""
from collections import Counter

import numpy as np

WHITE, PURPLE, GOLD, UNKNOWN = "Trắng", "Tím", "Vàng", "Chưa rõ"
TIERS = (WHITE, PURPLE, GOLD, UNKNOWN)


def ring_samples(x, y, radius):
    # Twelve sectors with samples at multiple depths avoid the center sprite.
    angles = np.arange(120) * np.pi / 60
    radii = radius * np.array([0.70, 0.78, 0.86])[:, None]
    rows = np.rint(y + radii * np.sin(angles)).astype(int)
    cols = np.rint(x + radii * np.cos(angles)).astype(int)
    return rows, cols


SLOT_RING = ring_samples(45.5, 45.5, 43)
TOAST_RING = ring_samples(66.5, 148.5, 28)


def classify(image, *, toast=False):
    """Require a dominant color in several sectors, not just on one wing."""
    ring = TOAST_RING if toast else SLOT_RING
    red, green, blue = np.asarray(image)[ring].astype(np.int16).transpose(2, 0, 1)
    if toast:
        white = (abs(red - 196) <= 22) & (abs(green - 191) <= 21) & (abs(blue - 169) <= 24)
        white &= (abs(red - green) <= 16) & (green - blue >= 0) & (green - blue <= 42)
    else:
        white = (abs(red - 203) <= 14) & (abs(green - 203) <= 14) & (abs(blue - 198) <= 14)
        white &= abs(red - blue) <= 16
    purple = (red - green >= 12) & (blue - green >= 15) & (abs(red - blue) < 40)
    purple &= (red >= 110) & (red <= 198) & (green >= 80) & (green <= 164)
    gold = (red >= 166) & (red <= 243) & (green >= 120) & (green <= 193)
    gold &= (red - green >= 24) & (red - green <= 78) & (green - blue >= 66)
    masks = np.stack([white, purple, gold]).reshape(3, 3, 12, 10)
    coverage = masks.mean(axis=(1, 3))
    scores = coverage.mean(axis=1)
    best = int(scores.argmax())
    if scores[best] < 0.23 or np.count_nonzero(coverage[best] >= 0.32) < 4:
        return UNKNOWN
    if scores[best] < 1.5 * np.partition(scores, -2)[-2]:
        return UNKNOWN
    return TIERS[best]


def group_counts(items):
    counts = Counter()
    for tier, quantity in items:
        counts[tier] += quantity
    return counts


def summary(counts):
    return "   ·   ".join(f"{tier} {counts[tier]}" for tier in TIERS
                          if tier != UNKNOWN or counts[tier])
