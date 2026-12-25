# SPDX-License-Identifier: GPL-3.0-or-later
"""Tiered topology with rounded blocks and directed light pulses."""
from pathlib import Path
import math
import runpy

import bpy
from mathutils import Vector

studio = runpy.run_path(str(Path(__file__).resolve().with_name("stage.py")))
box, ease = studio["box"], studio["ease"]


def _link(s, a, b):
    # Route same-row edges over the blocks; reserve clear space for front labels.
    arch = Vector((0, .64, .85 if a.z == b.z else .92))
    def point(t):
        return a.lerp(b, t) + (4*t*(1-t)) * arch

    wire = bpy.data.curves.new("Connection", "CURVE")
    wire.dimensions = "3D"
    wire.bevel_depth = .019
    wire.bevel_resolution = 3
    path = wire.splines.new("POLY")
    path.points.add(32)
    for i, p in enumerate(path.points):
        p.co = (*point(i/32), 1)
    wire.materials.append(s.accent)
    s.scene.collection.objects.link(bpy.data.objects.new("Connection", wire))
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=.069)
    light = bpy.context.object
    light.data.materials.append(s.white)
    return light, point


def build(s):
    nodes = s.spec["nodes"]
    layers = sorted({n["layer"] for n in nodes})
    centers = {}
    width = 0
    for i, layer in enumerate(layers):
        row = [n for n in nodes if n["layer"] == layer]
        width = max(width, len(row)*2.7)
        y = (i - (len(layers)-1)/2)*1.85
        z = .61 + i*.79
        box((0, y, z-.47), (len(row)*2.7, 1.36, .14), s.slate, .06)
        for j, node in enumerate(row):
            x = (j - (len(row)-1)/2)*2.7
            centers[node["id"]] = Vector((x, y, z+.50))
            box((x, y, z), (2.36, 1.02, .82), s.ink, .11)
            box((x, y-.515, z+.25), (1.95, .024, .035), s.accent, .01)
            s.text(node["label"], (x, y-.535, z-.034), .29, 2.05)
    links = [_link(s, centers[e["from"]], centers[e["to"]]) for e in s.spec["edges"]]
    move = s.spec.get("camera_move", "push_in")

    def animate(t):
        angle = -.12
        progress = ease(t)
        if move == "orbit":
            angle = -.36 + .72*progress
            zoom = 1.10
        else:
            zoom = 1 + .15*(progress if move == "pull_out" else 1-progress)
        target = (0, 0, 1.27 + .45*(len(layers)-1))
        s.view(angle, 7.5, target, (width+1.95)*zoom, (2.3+2.08*len(layers))*zoom, t)
        for i, (light, point) in enumerate(links):
            light.location = point((.37 + t*2 + i*.17) % 1)
    return animate


if __name__ == "__main__":
    studio["run"]("architecture_nodes", build)
