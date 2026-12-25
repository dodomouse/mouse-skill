"""Trusted packaged Manim Community template: step-by-step derivation cards."""
import json
import os
from pathlib import Path
from manim import (
     config, DOWN, LEFT, ORIGIN, RIGHT, UP, FadeIn, RoundedRectangle, Scene, Text, Transform, VGroup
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
        self.play(FadeIn(title, shift=DOWN * 0.2), run_time=0.5)
        cards = VGroup()
        for idx, raw in enumerate(PARAMS["lines"], 1):
            box = RoundedRectangle(corner_radius=0.16, width=11.2, height=0.82,
                                   stroke_color=accent, stroke_width=2, fill_color="#122C3D", fill_opacity=0.92)
            badge = Text(f"{idx:02d}", font_size=22, color=accent).move_to(box.get_left() + RIGHT * 0.55)
            body = Text(raw, font_size=26, color="#E7F4F8").next_to(badge, RIGHT, buff=0.35)
            row = VGroup(box, badge, body)
            cards.add(row)
        cards.arrange(DOWN, buff=0.22).next_to(title, DOWN, buff=0.45)
        for row in cards:
            self.play(FadeIn(row, shift=RIGHT * 0.25), run_time=0.45)
            self.wait(0.25)
        self.wait(0.6)
        print("WUYONG_MANIM_TEMPLATE=formula_steps", flush=True)
