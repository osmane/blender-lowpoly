from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import addon_utils
import bpy
import numpy as np


def _arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("prepare", "verify"), required=True)
    values = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(values)


def _open_grid(columns=4, rows=3):
    points = []
    for x in range(columns + 1):
        for y in range(rows + 1):
            points.append((float(x), float(y), 0.1 * float((x + y) % 2)))

    def vertex(x, y):
        return x * (rows + 1) + y

    faces = []
    for x in range(columns):
        for y in range(rows):
            a, b = vertex(x, y), vertex(x + 1, y)
            c, d = vertex(x + 1, y + 1), vertex(x, y + 1)
            faces.extend(((a, b, c), (a, c, d)))
    assert len(faces) == 24 < 10_000
    return np.asarray(points, dtype=np.float64), np.asarray(faces, dtype=np.int32)


def _legacy_alias_absent() -> None:
    _default, enabled = addon_utils.check("blender_lowpoly")
    assert not enabled
    addons_root = Path(bpy.utils.user_resource("SCRIPTS", path="addons"))
    assert not (addons_root / "blender_lowpoly").exists()
    assert not (addons_root / "blender_lowpoly.py").exists()


def _operator_smoke() -> dict[str, int]:
    verts, tris = _open_grid()
    mesh = bpy.data.meshes.new("phase8_clean_start_mesh")
    mesh.from_pydata(verts.tolist(), [], tris.tolist())
    mesh.update(calc_edges=True)
    obj = bpy.data.objects.new("phase8_clean_start", mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    settings = bpy.context.scene.volulithe_settings
    settings.mesh_type = "OPEN"
    settings.open_goal = "TARGET_RATIO"
    settings.target_ratio = 0.75
    settings.simplify_primitive = "FUSE"
    settings.boundary_mode = "PRESERVE"
    settings.max_open_local_displacement_ratio = 0.20
    settings.max_open_total_volume_ratio = 0.20
    settings.max_surface_distance_ratio = 0.20
    settings.max_normal_deviation_deg = 90.0
    assert set(bpy.ops.object.volulithe_optimize()) == {"FINISHED"}
    report = bpy.context.scene.volulithe_report
    assert report.simplify_primitive == "FUSE"
    assert report.accepted_fuses > 0
    return {
        "initial_triangles": report.initial_triangles,
        "final_triangles": report.final_triangles,
        "accepted_fuses": report.accepted_fuses,
    }


def main() -> None:
    args = _arguments()
    _legacy_alias_absent()
    if args.mode == "prepare":
        assert set(bpy.ops.preferences.addon_enable(module="volulithe")) == {"FINISHED"}
        assert "volulithe" in bpy.context.preferences.addons
        bpy.ops.wm.save_userpref()
        result = {"status": "passed", "mode": "prepare", "enabled": True}
    else:
        assert "volulithe" in bpy.context.preferences.addons
        import volulithe

        assert tuple(volulithe.bl_info["version"]) == (0, 6, 0)
        addon_path = Path(volulithe.__file__).resolve()
        assert addon_path.parent.name == "volulithe"
        smoke = _operator_smoke()
        assert set(bpy.ops.preferences.addon_disable(module="volulithe")) == {"FINISHED"}
        assert set(bpy.ops.preferences.addon_enable(module="volulithe")) == {"FINISHED"}
        bpy.ops.wm.save_userpref()
        result = {
            "status": "passed",
            "mode": "verify",
            "version": "0.6.0",
            "addon_path": str(addon_path),
            "smoke": smoke,
        }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
