"""Trusted packaged Manim Community template: animated pipeline stages and flow."""
import json
import os
from pathlib import Path
from manim import (
    Arrow, DOWN, FadeIn, GrowArrow, Indicate, RIGHT, RoundedRectangle, Scene, Text, UP, VGroup, config
)

PARAMS = json.loads(Path(os.environ["WUYONG_MANIM_PARAMS"]).read_text(encoding="utf-8"))
config.pixel_width = int(PARAMS["width"])
config.pixel_height = int(PARAMS["height"])
config.frame_rate = int(PARAMS["fps"])
config.background_color = "#0B192C"


class TrustedShot(Scene):
    def construct(self):
        accent = PARAMS.get("accent", "#45E5C5")
        title = Text(PARAMS["title"], font_size=38, color="#F2F8FA").to_edge(UP, buff=0.6)
        self.play(FadeIn(title, shift=DOWN * 0.2), run_time=0.45)
        stages = PARAMS["stages"]
        box_w = min(2.6, 11.5 / max(2, len(stages)))
        nodes = VGroup()
        for item in stages:
            rect = RoundedRectangle(corner_radius=0.18, width=box_w, height=1.55,
                                    stroke_color=accent, stroke_width=2.2, fill_color="#133043", fill_opacity=0.95)
            label = Text(item["label"], font_size=24, color="#FFFFFF").move_to(rect.get_center() + UP * 0.2)
            group = VGroup(rect, label)
            if item.get("detail"):
                sub = Text(item["detail"], font_size=16, color="#9AC5D3").move_to(rect.get_center() + DOWN * 0.32)
                group.add(sub)
            nodes.add(group)
        nodes.arrange(RIGHT, buff=0.45).move_to(DOWN * 0.2)
        for idx, node in enumerate(nodes):
            self.play(FadeIn(node, shift=UP * 0.2), run_time=0.35)
            if idx > 0:
                arrow = Arrow(nodes[idx - 1].get_right(), node.get_left(), buff=0.08, color=accent, stroke_width=3)
                self.play(GrowArrow(arrow), run_time=0.25)
            self.play(Indicate(node[0], color=accent, scale_factor=1.04), run_time=0.25)
        self.wait(0.6)
        print("WUYONG_MANIM_TEMPLATE=pipeline_flow", flush=True)
