# SPDX-License-Identifier: GPL-3.0-or-later
"""A common zero baseline and staggered growth to exact relative heights."""
from pathlib import Path
import runpy

studio = runpy.run_path(str(Path(__file__).resolve().with_name("stage.py")))
box, ease = studio["box"], studio["ease"]


def build(s):
    data = s.spec["bars"]
    peak = max(b["value"] for b in data)
    width = 1.53*len(data)
    box((0, 0, .28), (width+.8, 1.84, .55), s.ink, .09)
    box((0, -.926, .51), (width+.52, .025, .035), s.accent, .01)
    bars = []
    for i, entry in enumerate(data):
        x = (i-(len(data)-1)/2)*1.53
        height = 3.8*entry["value"]/peak
        mat = s.accent if entry["value"] == peak else s.slate
        pillar = box((x, 0, .55), (.92, .90, 1), mat, .055)
        s.text(entry["label"], (x, -.94, .29), .28, 1.39)
        label = s.text(str(entry["value"]), (x, -.41, .85), .26, 1.3)
        bars.append((height, pillar, label))

    def animate(t):
        s.view(-.18 + .13*ease(t), 4.8, (0, 0, 2.72), width+2.2, 7.3, t)
        for i, (height, pillar, label) in enumerate(bars):
            delay = i*.33/max(1, len(bars)-1)
            current = height*ease((t-delay)/.60)
            pillar.hide_render = current == 0
            pillar.scale.z = current
            pillar.location.z = .555 + current/2
            # Clear the projected rear edge of the top face, including at full height.
            label.location.z = 1.12 + current
            label.hide_render = t < delay+.55
    return animate


if __name__ == "__main__":
    studio["run"]("data_bars_3d", build)
