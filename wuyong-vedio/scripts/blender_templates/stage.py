# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared studio for the three trusted Blender scripts. Runs only inside Blender."""
import json
import math
import os
from pathlib import Path
import sys
import tempfile

import bpy
from mathutils import Euler, Vector


def arguments():
    raw = sys.argv[sys.argv.index("--") + 1:]
    if len(raw) != 2:
        raise ValueError("Expected a parameter file and output directory")
    source, output = map(Path, raw)
    if not source.is_absolute() or not output.is_absolute() or not source.is_file():
        raise ValueError("Expected absolute stage paths")
    if source.is_symlink() or output.is_symlink() or not output.is_dir() or any(output.iterdir()):
        raise ValueError("Expected isolated input and empty frame directory")
    return source, output


def _eevee(scene):
    for name in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            scene.render.engine = name
        except TypeError:  # Blender 4.x and 5.x use different RNA identifiers.
            continue
        if scene.render.engine == name:
            return name
    return None


def _metal():
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "METAL"
    prefs.refresh_devices()
    return list(prefs.devices)


def capabilities():
    scene = bpy.context.scene
    eevee = _eevee(scene)
    engines = ["eevee"] if eevee else []
    devices = []
    try:
        scene.render.engine = "CYCLES"
        scene.cycles.device = "CPU"
        engines.append("cycles_cpu")
        devices = [dev.name for dev in _metal() if dev.type == "METAL"]
        if devices:
            engines.append("cycles_metal")
    except (KeyError, TypeError, AttributeError, RuntimeError):
        # Discovery only. Actual renders never silently change device.
        pass
    return dict(schema_version=1, blender_version=bpy.app.version_string,
                engines=engines, eevee_engine=eevee, metal_devices=devices)


def select_engine(scene, engine):
    if engine == "eevee":
        if not _eevee(scene):
            raise RuntimeError("No EEVEE engine available")
        if hasattr(getattr(scene, "eevee", None), "taa_render_samples"):
            scene.eevee.taa_render_samples = 32
    elif engine in ("cycles_cpu", "cycles_metal"):
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 32
        scene.cycles.use_denoising = True
        scene.cycles.max_bounces = 5
        if engine == "cycles_metal":
            devices = _metal()
            for dev in devices:
                dev.use = dev.type == "METAL"
            if not any(d.use and d.type == "METAL" for d in devices):
                raise RuntimeError("No Cycles Metal device available")
            scene.cycles.device = "GPU"
        else:
            scene.cycles.device = "CPU"
    else:
        raise ValueError("Host must select a concrete local renderer")


def configured_engine(scene):
    if scene.render.engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        return "eevee"
    if scene.render.engine == "CYCLES":
        if scene.cycles.device == "CPU":
            return "cycles_cpu"
        prefs = bpy.context.preferences.addons["cycles"].preferences
        enabled = {d.type for d in prefs.devices if d.use}
        if scene.cycles.device == "GPU" and prefs.compute_device_type == "METAL" and enabled == {"METAL"}:
            return "cycles_metal"
    raise RuntimeError("Unverified render configuration")


def ease(t):
    t = max(0, min(1, t))
    return t*t*(3-2*t)


def _color(code):
    return tuple((int(code[i:i+2], 16)/255) ** 2.2 for i in (1, 3, 5)) + (1,)


def finish(name, code, metal=0, roughness=.34, glow=0):
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    shader = next(n for n in mat.node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled")
    color = _color(code)
    shader.inputs["Base Color"].default_value = color
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Emission Color"].default_value = color
    shader.inputs["Emission Strength"].default_value = glow
    return mat


def _solid(mat, bevel):
    obj = bpy.context.object
    obj.data.materials.append(mat)
    if bevel:
        modifier = obj.modifiers.new("Edge highlights", "BEVEL")
        modifier.width = bevel
        modifier.segments = 5
        modifier.harden_normals = True
        obj.modifiers.new("Face normals", "WEIGHTED_NORMAL")
    return obj


def box(xyz, size, mat, bevel=.055):
    bpy.ops.mesh.primitive_cube_add(size=1, location=xyz)
    obj = bpy.context.object
    obj.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return _solid(mat, bevel)


def disc(xyz, radius, height, mat, bevel=.025):
    bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=radius, depth=height, location=xyz)
    return _solid(mat, bevel)


def _aim(obj, point):
    obj.rotation_euler = (Vector(point) - obj.location).to_track_quat("-Z", "Y").to_euler()


def _light(name, xyz, power, size, tint):
    bpy.ops.object.light_add(type="AREA", location=xyz)
    obj = bpy.context.object
    obj.name = name
    obj.data.shape = "DISK"
    obj.data.energy = power
    obj.data.size = size
    obj.data.color = tint
    _aim(obj, (0, 0, 1.5))


def _world(scene, hdri):
    world = scene.world = bpy.data.worlds.new("Studio environment")
    if bpy.app.version < (5, 0, 0):
        world.use_nodes = True
    nodes = world.node_tree.nodes
    background = next(n for n in nodes if n.bl_idname == "ShaderNodeBackground")
    background.inputs["Color"].default_value = _color("#334969")
    background.inputs["Strength"].default_value = .35
    if hdri:
        env = nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(hdri, check_existing=False)
        world.node_tree.links.new(env.outputs["Color"], background.inputs["Color"])


def _font():
    # Fixed OS fonts only. Do not try to open user-selected font files.
    for name in ("/System/Library/Fonts/Supplemental/Songti.ttc",
                 "/System/Library/Fonts/Hiragino Sans GB.ttc",
                 "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                 "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
                 "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf"):
        path = Path(name)
        if path.is_absolute() and path.is_file():
            try:
                return bpy.data.fonts.load(str(path), check_existing=True)
            except RuntimeError:
                continue
    raise RuntimeError("No supported local CJK font for non-ASCII labels")


class Stage:
    def __init__(self, scene, spec):
        self.scene = scene
        self.spec = spec
        self.aspect = spec["width"] / spec["height"]
        self.font = None
        self.ink = finish("Midnight enamel", "#172842", .35)
        self.slate = finish("Blue ceramic", "#355174", .25)
        self.light = finish("Porcelain", "#DAE7EE", .12)
        self.silver = finish("Machined rim", "#B6CAE1", .82, .24)
        self.accent = finish("Accent", spec.get("accent", "#45E5C5"), .26, .26, .28)
        self.white = finish("Lettering", "#F6FBFF", glow=1.15)
        _world(scene, spec.get("hdri"))
        _light("Warm key", (-4, -5, 8), 880, 5, (1, .90, .80))
        _light("Cool fill", (5, -2, 4), 470, 4, (.63, .78, 1))
        _light("Edge light", (1, 4, 7), 1120, 3, (.74, .95, 1))
        box((0, 0, -.13), (100, 100, .24), finish("Backdrop", "#101C32", .04, .56), 0)
        bpy.ops.object.camera_add()
        self.camera = scene.camera = bpy.context.object
        self.camera.data.type = "ORTHO"
        self.camera.data.sensor_fit = "HORIZONTAL"
        self.heading = None
        if spec.get("title"):
            self.heading = self.text(spec["title"], (0, 0, 0), 1, 12)
            self.heading.parent = self.camera
            self.heading.rotation_euler = (0, 0, 0)
            self.heading_scale = self.heading.scale.copy()

    def text(self, value, xyz, size, span):
        bpy.ops.object.text_add(location=xyz, rotation=(math.pi/2, 0, 0))
        obj = bpy.context.object
        if not value.isascii():
            self.font = self.font or _font()
            obj.data.font = self.font
        obj.data.body = value
        obj.data.align_x = "CENTER"
        obj.data.align_y = "CENTER"
        obj.data.size = size
        obj.data.extrude = .002
        obj.data.materials.append(self.white)
        bpy.context.view_layer.update()
        if obj.dimensions.x > span:
            obj.scale *= span / obj.dimensions.x
        return obj

    def view(self, angle, elevation, target, width, height, time):
        # Horizontal sensor fit keeps a portrait render from cropping outer labels.
        cam = self.camera
        horizontal = max(width, height * self.aspect)
        vertical = horizontal / self.aspect
        cam.data.ortho_scale = horizontal
        cam.location = Vector(target) + Vector((15*math.sin(angle), -15*math.cos(angle), elevation))
        _aim(cam, target)
        if "shake_offsets" in self.spec:
            # Apply relative to this frame's authored pose, never to the previous frame.
            offset = self.spec["shake_offsets"][self.scene.frame_current - 1]
            orientation = cam.rotation_euler.to_quaternion()
            cam.location += orientation @ Vector(offset[:3])
            cam.rotation_euler = (orientation @ Euler(offset[3:]).to_quaternion()).to_euler()
        if self.heading:
            self.heading.location = (0, vertical * (.37 + .034*ease(time/.22)), -3)
            self.heading.scale = self.heading_scale * min(vertical*.065, horizontal*.065)


def run(template, build):
    params, output = arguments()
    spec = json.loads(params.read_text(encoding="utf-8"))
    if spec["template"] != template:
        raise ValueError("Unexpected template")
    for key, extensions in (("model", {".glb", ".gltf"}), ("hdri", {".hdr"})):
        if key in spec:
            path = Path(spec[key])
            if (not path.is_absolute() or path.suffix.lower() not in extensions or not path.is_file()
                    or path.is_symlink() or not path.resolve().is_relative_to(params.parent.resolve())):
                raise ValueError("Asset outside isolated stage")
    scene = bpy.context.scene
    select_engine(scene, spec["engine"])
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    settings = scene.render
    settings.resolution_x, settings.resolution_y = spec["width"], spec["height"]
    settings.resolution_percentage = 100
    settings.fps = spec["fps"]
    settings.fps_base = 1
    settings.image_settings.file_format = "PNG"
    settings.image_settings.color_mode = "RGB"
    settings.image_settings.color_depth = "8"
    settings.use_file_extension = True
    settings.use_overwrite = False
    scene.frame_start, scene.frame_end = 1, spec["frames"]
    stage = Stage(scene, spec)
    animate = build(stage)
    # Never overwrite a frame. A failed render never publishes a partial PNG.
    with tempfile.TemporaryDirectory(dir=params.parent) as tmp:
        for i in range(1, spec["frames"] + 1):
            scene.frame_set(i)
            animate((i-1)/(spec["frames"]-1) if spec["frames"] > 1 else 1.0)
            frame = Path(tmp) / f"{i:04d}.png"
            settings.filepath = str(frame)
            if "FINISHED" not in bpy.ops.render.render(write_still=True):
                raise RuntimeError("Rendering interrupted")
            os.link(frame, output / frame.name)
            frame.unlink()
    actual = configured_engine(bpy.context.scene)
    if actual != spec["engine"]:
        raise RuntimeError("Render engine mismatch")
    print("\nWUYONG_ENGINE=" + actual, flush=True)
