"""Screen-only tool and interaction detection in normalized HUD coordinates."""
from pathlib import Path

import numpy as np
from PIL import Image

from groups import FISH, LAND, SHORE
from rarity import UNKNOWN

with np.load(Path(__file__).with_name("hud.npz")) as data:
    REFERENCES = data["tools"].astype(np.float32)
    BADGE = data["badge"]

Y, X = np.indices((32, 32))
INNER = ((X-16)**2 + (Y-16)**2 < 12**2) & (Y < 25)


def tool_status(tool):
    gray = np.asarray(tool.convert("L").resize((32, 32)), dtype=np.float32)
    if (gray[INNER] > 185).mean() < 0.48:
        return None
    # The hand/tool animation bobs slightly around the resting position.
    samples = np.lib.stride_tricks.sliding_window_view(gray, (28, 28))[1:4, 1:4]
    area = INNER[2:-2, 2:-2]
    observed = samples[:, :, area].reshape(9, -1)
    expected = REFERENCES[:, 2:-2, 2:-2][:, area]
    errors = np.square(observed[None] - expected[:, None]).mean(axis=2).min(axis=1)
    best, second = np.argsort(errors)[:2]
    if errors[best] > 950 or errors[second] - errors[best] < 180:
        return UNKNOWN
    return (FISH, LAND, SHORE)[best]


def pickup_prompt(area):
    # Locate the F key at the left of the dark interaction pill. Limit
    # matching to white glyphs against a dark warm background.
    rgb = np.asarray(area.convert("RGB"), dtype=np.int16)
    r, g, b = rgb.transpose(2, 0, 1)
    dark = (r < 106) & (g < 92) & (b < 83) & (r >= b)
    bright = (g > 168) & (r > 178) & (b > 130)
    h, w = BADGE.shape
    y, x = np.where(bright[6:-h:2, 12:-125:2])
    y, x = 2*y, 2*x
    if not len(y):
        return False
    keep = dark[y+12, x+3] & dark[y+12, x+26] & dark[y+10, x+67]
    if not keep.any():
        return False
    patches = np.lib.stride_tricks.sliding_window_view(bright, (h, w))
    for top, left in zip(y[keep], x[keep]):
        if np.count_nonzero(patches[top, left] ^ BADGE) < 54:
            return True
    return False


class Hud:
    def __init__(self):
        self.tool = UNKNOWN
        self.last_seen = self.last_pickup = float("-inf")

    def observe(self, tool, prompt, now):
        current = tool_status(tool)
        if current is not None:
            self.tool = current
            self.last_seen = now
        if pickup_prompt(prompt):
            self.last_pickup = now
        # The rod vanishes during the entire fishing animation.
        timeout = 60 if self.tool == FISH else 4
        return self.tool if now - self.last_seen <= timeout else UNKNOWN
