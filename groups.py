"""Compare compact silhouettes without storing screenshots."""
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from rarity import UNKNOWN

FISH, LAND, SHORE = "Thủy sinh", "Đất liền", "Bờ biển"
GROUPS = (FISH, LAND, SHORE, UNKNOWN)
AUTO = "Tự nhận diện"


def signature(mask):
    y, x = np.where(mask)
    if len(x) < 50:
        return None
    # Trim small stray marks and preserve the aspect ratio.
    left, right = np.percentile(x, [1, 99]).astype(int)
    top, bottom = np.percentile(y, [1, 99]).astype(int)
    size = max(right - left, bottom - top) + 1
    if size < 10:
        return None
    canvas = Image.new("L", (size, size))
    part = Image.fromarray(mask[top:bottom+1, left:right+1].astype(np.uint8) * 255)
    canvas.paste(part, ((size-part.width)//2, (size-part.height)//2))
    return np.asarray(canvas.resize((24, 24), Image.Resampling.BOX)) > 100


def outline(tile):
    rgb = np.asarray(tile.resize((92, 92)), dtype=np.int16)
    y, x = np.indices((92, 92))
    radius = np.hypot(x-45.5, y-45.5)
    background = np.median(rgb[(radius > 33) & (radius < 39)], axis=0)
    mask = (np.max(abs(rgb-background), axis=2) > 38) & (radius < 39)
    mask[(x < 33) & (y < 18)] = False
    mask[(x > 64) & (y > 61)] = False
    return signature(mask)


@lru_cache(maxsize=1)
def references():
    with np.load(Path(__file__).with_name("shapes.npz")) as data:
        return data["masks"], data["groups"]


def identify(tile):
    shape = outline(tile)
    if shape is None:
        return UNKNOWN
    masks, labels = references()
    overlap = np.count_nonzero(masks & shape, axis=(1, 2))
    scores = 2 * overlap / (masks.sum(axis=(1, 2)) + shape.sum())
    best = scores.argmax()
    runner = scores[labels != labels[best]].max()
    if scores[best] < 0.79 or scores[best] - runner < 0.045:
        return UNKNOWN
    return GROUPS[labels[best]]
