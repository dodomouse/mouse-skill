# SPDX-License-Identifier: GPL-3.0-or-later
"""A machined plinth, raked studio lighting and one full camera orbit."""
from pathlib import Path
import math
import runpy

import bpy
from mathutils import Vector

studio = runpy.run_path(str(Path(__file__).resolve().with_name("stage.py")))
disc, box = studio["disc"], studio["box"]


def _model(path, base):
    # The host validates a self-contained GLB/glTF and stages only that file.
    existing = set(bpy.data.objects)
    if "FINISHED" not in bpy.ops.import_scene.gltf(filepath=path, import_pack_images=True):
        raise RuntimeError("Could not import staged glTF")
    imported = set(bpy.data.objects) - existing
    for obj in imported:
        obj.animation_data_clear()
        if obj.type in ("CAMERA", "LIGHT"):
            obj.hide_render = True
    bpy.context.view_layer.update()
    corners = [obj.matrix_world @ Vector(p) for obj in imported if obj.type == "MESH"
               for p in obj.bound_box]
    if not corners or not all(math.isfinite(v) for p in corners for v in p):
        raise ValueError("No finite mesh bounds")
    low = Vector([min(p[i] for p in corners) for i in range(3)])
    high = Vector([max(p[i] for p in corners) for i in range(3)])
    center = (high + low) / 2
    center.z = low.z
    size = high - low
    span = max(size.z, math.hypot(size.x, size.y))
    if span < 1e-7:
        raise ValueError("Empty model")
    bpy.ops.object.empty_add()
    anchor = bpy.context.object
    for obj in imported:
        if not obj.parent:
            obj.parent = anchor
    factor = 2.65 / span
    anchor.scale = (factor,)*3
    anchor.location = Vector((0, 0, base)) - center * factor


def _speaker(s, base):
    # Default product: satin cap, concentric controls and fluted aluminium grille.
    disc((0, 0, base+.12), .89, .24, s.silver, .04)
    disc((0, 0, base+1.24), .94, 2.16, s.ink, .08)
    for i in range(48):
        angle = math.tau*i/48
        rib = box((.935*math.cos(angle), .935*math.sin(angle), base+1.18),
                  (.062, .067, 1.83), s.slate, .022)
        rib.rotation_euler.z = angle
    disc((0, 0, base+2.14), .955, .055, s.accent, .012)
    disc((0, 0, base+2.24), .957, .14, s.silver, .04)
    disc((0, 0, base+2.315), .88, .035, s.ink, .015)
    disc((0, 0, base+2.34), .38, .042, s.accent, .01)
    disc((0, 0, base+2.385), .33, .09, s.light, .028)
    box((0, -.22, base+2.432), (.028, .11, .008), s.slate, .003)
    box((0, -.981, base+1.38), (.54, .07, .22), s.ink, .033)
    for x in (-.12, 0, .12):
        box((x, -1.022, base+1.38), (.06, .016, .06), s.accent, .008)


def build(s):
    disc((0, 0, .09), 1.86, .18, s.ink, .055)
    disc((0, 0, .20), 1.78, .04, s.accent, .015)
    disc((0, 0, .28), 1.82, .12, s.slate, .035)
    disc((0, 0, .355), 1.58, .03, s.silver, .01)
    if s.spec.get("model"):
        _model(s.spec["model"], .37)
        s.scene.camera = s.camera
    else:
        _speaker(s, .37)

    def animate(t):
        s.view(math.tau*t - .42, 5.8 + 1.3*math.sin(math.pi*t), (0, 0, 1.62), 5.85, 4.8, t)
    return animate


if __name__ == "__main__":
    studio["run"]("product_turntable", build)
