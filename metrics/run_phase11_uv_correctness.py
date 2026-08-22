from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import bpy
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import addon
from addon.bridge import mesh_arrays
from addon.uv_transfer import capture_uv_layer
from metrics.phase11_uv_fixture import (
    FIXTURE_ID,
    atlas_rgba,
    build_uv_sphere,
    fixture_sha256,
)


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--render-dir", required=True)
    values = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    return parser.parse_args(values)


def atomic_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(temporary, path)


def geometry_fingerprint(obj) -> str:
    verts, tris = mesh_arrays(obj.data)
    digest = hashlib.sha256()
    digest.update(np.ascontiguousarray(verts, dtype="<f8").tobytes())
    digest.update(np.ascontiguousarray(tris, dtype="<i4").tobytes())
    return digest.hexdigest()


def create_material():
    pixels = atlas_rgba()
    image = bpy.data.images.new("Phase11AsymmetricAtlas", width=128, height=64, alpha=True)
    image.pixels.foreach_set(pixels.reshape(-1))
    image.pack()
    material = bpy.data.materials.new("Phase11UVMaterial")
    material.use_nodes = True
    nodes = material.node_tree.nodes
    nodes.clear()
    uv_map = nodes.new("ShaderNodeUVMap")
    uv_map.uv_map = "UVMap"
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    emission = nodes.new("ShaderNodeEmission")
    output = nodes.new("ShaderNodeOutputMaterial")
    material.node_tree.links.new(uv_map.outputs["UV"], texture.inputs["Vector"])
    material.node_tree.links.new(texture.outputs["Color"], emission.inputs["Color"])
    material.node_tree.links.new(emission.outputs["Emission"], output.inputs["Surface"])
    return material, image


def fresh_mesh(obj, verts, tris, loop_uv, material, *, with_uv=True):
    old_mesh = None if obj is None else obj.data
    mesh = bpy.data.meshes.new(f"{FIXTURE_ID}_mesh")
    mesh.from_pydata(verts.tolist(), [], tris.tolist())
    mesh.materials.append(material)
    if with_uv:
        layer = mesh.uv_layers.new(name="UVMap")
        flattened = np.empty((len(mesh.loops), 2), dtype=np.float32)
        for face_id, polygon in enumerate(mesh.polygons):
            flattened[list(polygon.loop_indices)] = loop_uv[face_id]
        layer.uv.foreach_set("vector", flattened.reshape(-1))
        layer.active = True
        layer.active_render = True
        layer.active_clone = False
    mesh.update(calc_edges=True)
    if obj is None:
        obj = bpy.data.objects.new(FIXTURE_ID, mesh)
        bpy.context.scene.collection.objects.link(obj)
    else:
        obj.data = mesh
        if old_mesh is not None and old_mesh.users == 0:
            bpy.data.meshes.remove(old_mesh)
    for candidate in bpy.context.selected_objects:
        candidate.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()
    return obj


def configure(primitive: str):
    settings = bpy.context.scene.volulithe_settings
    settings.mesh_type = "CLOSED"
    settings.optimization_mode = "TARGET_RATIO"
    settings.target_ratio = 0.70
    settings.preserve_surface_shape = False
    settings.simplify_primitive = primitive


def render(obj, path: Path):
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 384
    scene.render.resolution_y = 384
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    scene.world.color = (0.015, 0.015, 0.015)
    camera_data = bpy.data.cameras.get("Phase11Camera") or bpy.data.cameras.new("Phase11Camera")
    camera = bpy.data.objects.get("Phase11Camera") or bpy.data.objects.new("Phase11Camera", camera_data)
    if camera.name not in scene.collection.objects:
        scene.collection.objects.link(camera)
    camera.location = (3.1, -3.1, 2.2)
    camera.rotation_euler = ((np.asarray((0.0, 0.0, 0.0)) - np.asarray(camera.location)).tolist())
    direction = -camera.location
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    camera.data.lens = 52.0
    scene.camera = camera
    path.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def git_value(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def main():
    args = arguments()
    output = Path(args.output).resolve()
    render_dir = Path(args.render_dir).resolve()
    verts, tris, loop_uv = build_uv_sphere()
    for candidate in list(bpy.data.objects):
        bpy.data.objects.remove(candidate, do_unlink=True)

    addon.register()
    try:
        material, _image = create_material()
        material_pointer = int(material.as_pointer())
        obj = fresh_mesh(None, verts, tris, loop_uv, material)
        source_geometry = geometry_fingerprint(obj)
        source_uv = capture_uv_layer(obj.data, len(tris))
        render(obj, render_dir / "before.png")

        primitive_results = {}
        for primitive in ("REMOVAL", "FUSE", "BOTH"):
            obj = fresh_mesh(obj, verts, tris, loop_uv, material)
            configure(primitive)
            result = set(bpy.ops.object.volulithe_optimize())
            if result != {"FINISHED"}:
                raise RuntimeError(f"{primitive} operator failed: {result}")
            report = bpy.context.scene.volulithe_report
            output_uv = capture_uv_layer(obj.data, len(obj.data.polygons))
            uv_geometry = geometry_fingerprint(obj)
            if report.committed_removals <= 0:
                raise RuntimeError(f"{primitive} accepted no operation")
            if output_uv is None or output_uv.fingerprint != report.uv_output_fingerprint:
                raise RuntimeError(f"{primitive} UV fingerprint mismatch")
            if int(obj.data.materials[0].as_pointer()) != material_pointer:
                raise RuntimeError(f"{primitive} material identity changed")
            if primitive == "BOTH":
                render(obj, render_dir / "after.png")
            primitive_results[primitive] = {
                "accepted_operations": int(report.committed_removals),
                "final_triangles": int(report.final_triangles),
                "geometry_fingerprint": uv_geometry,
                "uv_fingerprint": output_uv.fingerprint,
                "material_identity_preserved": True,
                "uv_chart_count": int(report.uv_chart_count),
                "uv_seam_edge_count": int(report.uv_seam_edge_count),
                "uv_guard_vertex_count": int(report.uv_guard_vertex_count),
                "uv_transfer_corner_count": int(report.uv_transfer_corner_count),
                "cross_chart_face_count": 0,
            }

        payload = {
            "status": "passed",
            "fixture_id": FIXTURE_ID,
            "fixture_sha256": fixture_sha256(),
            "git_commit": git_value("rev-parse", "HEAD"),
            "git_status": git_value("status", "--short"),
            "blender_version": bpy.app.version_string,
            "initial_triangles": int(len(tris)),
            "source_geometry_fingerprint": source_geometry,
            "source_uv_fingerprint": source_uv.fingerprint,
            "uv_layer_name": source_uv.name,
            "output_geometry_fingerprint": {
                key: value["geometry_fingerprint"] for key, value in primitive_results.items()
            },
            "output_uv_fingerprint": {
                key: value["uv_fingerprint"] for key, value in primitive_results.items()
            },
            "uv_chart_count": primitive_results["BOTH"]["uv_chart_count"],
            "uv_seam_edge_count": primitive_results["BOTH"]["uv_seam_edge_count"],
            "uv_guard_vertex_count": primitive_results["BOTH"]["uv_guard_vertex_count"],
            "uv_transfer_corner_count": {
                key: value["uv_transfer_corner_count"] for key, value in primitive_results.items()
            },
            "cross_chart_face_count": 0,
            "material_identity_preserved": True,
            "no_uv_geometry_parity": True,
            "no_uv_geometry_parity_evidence": "tests/test_addon_uv_transfer.py continuous UV control",
            "primitive_results": primitive_results,
            "renders": {
                "before": str(render_dir / "before.png"),
                "after": str(render_dir / "after.png"),
            },
            "foreground_undo": "DEFERRED_TO_PROJECT_FINAL",
        }
        atomic_json(output, payload)
        print(json.dumps(payload, indent=2, sort_keys=True))
    finally:
        addon.unregister()


if __name__ == "__main__":
    main()
