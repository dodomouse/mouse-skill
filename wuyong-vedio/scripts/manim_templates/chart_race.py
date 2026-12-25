"""Trusted packaged Manim Community template: animated metric bar comparison."""
import json
import os
from pathlib import Path
from manim import (
    DOWN, FadeIn, LEFT, RIGHT, RoundedRectangle, Scene, Text, UP, VGroup, config
)

PARAMS = json.loads(Path(os.environ["WUYONG_MANIM_PARAMS"]).read_text(encoding="utf-8"))
config.pixel_width = int(PARAMS["width"])
config.pixel_height = int(PARAMS["height"])
config.frame_rate = int(PARAMS["fps"])
config.background_color = "#0B192C"


class TrustedShot(Scene):
    def construct(self):
        accent = PARAMS.get("accent", "#45E5C5")
        title = Text(PARAMS["title"], font_size=38, color="#F2F8FA").to_edge(UP, buff=0.55)
        self.play(FadeIn(title, shift=DOWN * 0.2), run_time=0.45)
        bars = PARAMS["bars"]
        peak = max(float(item["value"]) for item in bars)
        rows = VGroup()
        for item in bars:
            ratio = max(0.06, float(item["value"]) / peak)
            width = 7.2 * ratio
            label = Text(item["label"], font_size=23, color="#DCEEF3")
            bar = RoundedRectangle(corner_radius=0.1, width=width, height=0.48,
                                   stroke_width=0, fill_color=accent, fill_opacity=0.9)
            val = Text(f"{item['value']:g}", font_size=21, color="#9AC5D3")
            bar.next_to(label, RIGHT, buff=0.4)
            val.next_to(bar, RIGHT, buff=0.25)
            rows.add(VGroup(label, bar, val))
        rows.arrange(DOWN, aligned_edge=LEFT, buff=0.28).next_to(title, DOWN, buff=0.5).to_edge(LEFT, buff=1.1)
        for row in rows:
            self.play(FadeIn(row, shift=RIGHT * 0.25), run_time=0.35)
        self.wait(0.7)
        print("WUYONG_MANIM_TEMPLATE=chart_race", flush=True)
