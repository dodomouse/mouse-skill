"""Read pinned CC0 camera tracks as literals. Never load the Blender add-on."""
import ast
import hashlib
import os
from pathlib import Path


COMMIT = "a59d9f91dd899dd5e8539dec1e7d5d2c69516920"
SHA256 = "d1bc7b454694401a82c92cc2cf00f9677f403538fd5f77defcd3db2d8fff40a7"


def _tracks():
    home = Path(os.environ.get("MOUSE_MEDIA_HOME", "~/.local/share/mouse-skill/media")).expanduser()
    path = home / "camera_shakify" / "shake_data.py"
    if (not home.is_absolute() or path.resolve() != path or not path.is_file()
            or path.stat().st_size > 512 * 1024):
        raise ValueError("Missing or unsafe Camera Shakify data. Run external-projects/media.py setup --repo camera_shakify")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Camera Shakify shake_data.py digest mismatch")
    return ast.literal_eval(ast.parse(data).body[0].value)


def sample(config, frames, fps):
    """The pinned tracks have contiguous keys with a shared origin, sometimes negative."""
    name = config["preset"]
    strength = config.get("strength", 0.1)
    _, rate, tracks = _tracks()[name]
    channels = [tracks.get((key, axis), [(0, 0.0)]) for key in ("location", "rotation_euler")
                for axis in range(3)]
    offsets = []
    for i in range(frames):
        left, remainder = divmod(i * int(rate), fps)
        blend = remainder / fps
        offsets.append([strength * ((1-blend) * keys[left % len(keys)][1]
                                    + blend * keys[(left+1) % len(keys)][1]) for keys in channels])
    source = dict(repository="https://github.com/EatTheFuture/camera_shakify", commit=COMMIT,
                  license="CC0-1.0", preset=name, strength=strength, source_fps=rate)
    return offsets, source
