"""Foreground-only Phase 10 progress, cancellation, and Undo acceptance.

Launch Blender without ``--background``. The harness prepares the exact Phase 9
50K asset and watches the shipping sidebar operator; the user supplies only the
real button click, ESC, and Undo events described in the on-screen status text.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

import bpy
import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import addon
from addon.bridge import mesh_arrays
from addon.operator import VOLULITHE_OT_optimize
from core.mesh_validation import boundary_loops


SCENARIOS = {
    "smoke": {
        "flow": "success",
        "binding": False,
        "family": "mei_posed_closed",
        "lod": "10k",
        "mesh_type": "CLOSED",
        "primitive": "REMOVAL",
        "artifact": None,
    },
    "success": {
        "flow": "success",
        "binding": True,
        "family": "mei_posed_closed",
        "lod": "50k",
        "mesh_type": "CLOSED",
        "primitive": "BOTH",
        "artifact": "local-assets/phase9-high-poly/evidence/9d6b554/mei_posed_closed/50k/BOTH-PRESERVE/performance.json",
    },
    "cancel": {
        "flow": "cancel",
        "binding": True,
        "family": "baroque_chair_open",
        "lod": "50k",
        "mesh_type": "OPEN",
        "primitive": "BOTH",
        "artifact": "local-assets/phase9-high-poly/evidence/9d6b554/baroque_chair_open/50k/BOTH-PRESERVE/performance.json",
        "restart_artifact": "local-assets/phase9-high-poly/evidence/9d6b554/baroque_chair_open/50k/FUSE-PRESERVE/performance.json",
    },
}


def _after_double_dash() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def _fingerprint(verts: np.ndarray, tris: np.ndarray) -> str:
    verts = np.ascontiguousarray(verts, dtype=np.float64)
    tris = np.ascontiguousarray(tris, dtype=np.int32)
    digest = hashlib.sha256()
    digest.update(str((verts.shape, verts.dtype.str)).encode("ascii"))
    digest.update(verts.tobytes())
    digest.update(str((tris.shape, tris.dtype.str)).encode("ascii"))
    digest.update(tris.tobytes())
    return digest.hexdigest().upper()


def _boundary_fingerprint(verts: np.ndarray, tris: np.ndarray) -> str | None:
    loops = boundary_loops(tris)
    if not loops:
        return None
    digest = hashlib.sha256()
    for loop in loops:
        points = np.ascontiguousarray(verts[np.asarray(loop, dtype=np.int32)], dtype=np.float64)
        digest.update(np.asarray([len(loop)], dtype="<i4").tobytes())
        digest.update(points.astype("<f8", copy=False).tobytes())
    return digest.hexdigest().upper()


def _mesh_state(obj) -> dict:
    verts, tris = mesh_arrays(obj.data)
    return {
        "data_pointer": int(obj.data.as_pointer()),
        "fingerprint": _fingerprint(verts, tris),
        "boundary_fingerprint": _boundary_fingerprint(verts, tris),
        "triangles": len(tris),
        "materials": [material.name if material is not None else None for material in obj.data.materials],
        "attributes": sorted(
            (attribute.name, attribute.data_type, attribute.domain)
            for attribute in obj.data.attributes
            if not attribute.is_internal
        ),
    }


def _git(*args: str) -> str:
    return subprocess.run(
        ("git", *args),
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _manifest_entry(family_id: str, lod_id: str) -> Path:
    manifest = json.loads(
        (ROOT / "benchmarks/phase9/asset-manifest.json").read_text(encoding="utf-8")
    )
    family = next(item for item in manifest["families"] if item["id"] == family_id)
    lod = next(item for item in family["lods"] if item["lod"] == lod_id)
    return (ROOT / lod["path"]).resolve()


def _expected_fingerprint(relative_artifact: str) -> str:
    payload = json.loads((ROOT / relative_artifact).read_text(encoding="utf-8"))
    return payload["output_fingerprint"]


def _clear_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def _activate(obj) -> None:
    for candidate in bpy.context.selected_objects:
        candidate.select_set(False)
    obj.hide_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.context.view_layer.update()


def _configure(mesh_type: str, primitive: str) -> None:
    settings = bpy.context.scene.volulithe_settings
    settings.mesh_type = mesh_type
    settings.target_ratio = 0.50
    settings.simplify_primitive = primitive
    settings.preserve_surface_shape = True
    settings.max_local_volume_drift = 0.005
    settings.max_total_volume_drift = 0.01
    settings.max_surface_distance_ratio = 0.01
    settings.max_normal_deviation_deg = 25.0
    if mesh_type == "OPEN":
        settings.open_goal = "TARGET_RATIO"
        settings.boundary_mode = "PRESERVE"
        settings.temp_hole_fill = False
        settings.max_open_local_displacement_ratio = 0.005
        settings.max_open_total_volume_ratio = 0.005


def _show_sidebar() -> None:
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            area.spaces.active.show_region_ui = True


class AcceptanceMonitor:
    def __init__(self, args, config, active, sibling, undo_baseline):
        self.args = args
        self.config = config
        self.active = active
        self.sibling = sibling
        self.active_name = active.name
        self.sibling_name = sibling.name
        self.undo_baseline = undo_baseline
        self.initial = _mesh_state(active)
        self.sibling_initial = _mesh_state(sibling)
        self.saw_first_job = False
        self.first_job_finished = False
        self.saw_restart_job = False
        self.waiting_for_undo = False
        self.cancel_snapshot = None
        self.cancel_report_has_success = None
        self.output_snapshot = None
        self.first_evidence = None
        self.restart_evidence = None
        self.undo_seen = False
        self._undo_handler = self._on_undo
        self.started_at = time.perf_counter()

    def _on_undo(self, *_args) -> None:
        self.undo_seen = True

    def status(self, text: str) -> None:
        bpy.context.scene["volulithe_phase10_instruction"] = text
        if bpy.context.workspace is not None:
            bpy.context.workspace.status_text_set(text)
        print(f"PHASE10 {text}")

    def write(self, payload: dict) -> None:
        output = Path(self.args.output).resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_name(output.name + ".tmp")
        temporary.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        temporary.replace(output)
        if self._undo_handler in bpy.app.handlers.undo_post:
            bpy.app.handlers.undo_post.remove(self._undo_handler)
        self.status(f"Phase 10 evidence written: {output}")

    def _base_payload(self) -> dict:
        return {
            "phase": "phase10-interactive-progress-cancellation",
            "scenario": self.args.scenario,
            "git_commit": _git("rev-parse", "HEAD"),
            "git_status": _git("status", "--porcelain").splitlines(),
            "blender_version": bpy.app.version_string,
            "asset": str(_manifest_entry(self.config["family"], self.config["lod"])),
            "binding": self.config["binding"],
            "undo_baseline": self.undo_baseline,
            "initial": self.initial,
            "duration_seconds": time.perf_counter() - self.started_at,
        }

    def _cleanup_complete(self) -> bool:
        return VOLULITHE_OT_optimize._active_instance is None

    def _finish_success_after_undo(self) -> None:
        restored_object = bpy.data.objects.get(self.active_name)
        restored_sibling = bpy.data.objects.get(self.sibling_name)
        restored = None if restored_object is None else _mesh_state(restored_object)
        shared_data_restored = (
            restored_object is not None
            and restored_sibling is not None
            and restored_object.data == restored_sibling.data
        )
        expected = (
            None
            if self.config["artifact"] is None
            else _expected_fingerprint(self.config["artifact"])
        )
        fingerprint_match = expected is None or self.output_snapshot["fingerprint"] == expected
        payload = self._base_payload()
        payload.update(
            {
                "status": "passed" if all((
                    fingerprint_match,
                    restored == self.initial,
                    shared_data_restored,
                    self.first_evidence["max_progress_gap_seconds"] <= 1.0,
                    self._cleanup_complete(),
                )) else "failed",
                "success_fingerprint_match": fingerprint_match,
                "success_fingerprint_check_required": expected is not None,
                "undo_calls": 1,
                "undo_restored_initial": restored == self.initial,
                "undo_restored_shared_data": shared_data_restored,
                "restored": restored,
                "max_progress_gap_seconds": self.first_evidence["max_progress_gap_seconds"],
                "progress_event_count": self.first_evidence["progress_event_count"],
                "cleanup_complete": self._cleanup_complete(),
                "output": self.output_snapshot,
            }
        )
        self.write(payload)

    def _finish_cancel_after_restart_undo(self) -> None:
        restored_object = bpy.data.objects.get(self.active_name)
        restored_sibling = bpy.data.objects.get(self.sibling_name)
        restart_restored = None if restored_object is None else _mesh_state(restored_object)
        shared_data_restored = (
            restored_object is not None
            and restored_sibling is not None
            and restored_object.data == restored_sibling.data
        )
        cancel_unchanged = self.cancel_snapshot == self.initial
        sibling_unchanged = _mesh_state(self.sibling) == self.sibling_initial
        payload = self._base_payload()
        payload.update(
            {
                "status": "passed" if all((
                    cancel_unchanged,
                    sibling_unchanged,
                    self.first_evidence["cancel_latency_seconds"] <= 1.0,
                    self.first_evidence["max_progress_gap_seconds"] <= 1.0,
                    not self.cancel_report_has_success,
                    self.restart_evidence["status"] == "FINISHED",
                    restart_restored == self.initial,
                    shared_data_restored,
                    self._cleanup_complete(),
                )) else "failed",
                "cancel_latency_seconds": self.first_evidence["cancel_latency_seconds"],
                "max_progress_gap_seconds": self.first_evidence["max_progress_gap_seconds"],
                "cancel_geometry_unchanged": cancel_unchanged,
                "cancel_shared_data_unchanged": sibling_unchanged,
                "cancel_report_has_success": self.cancel_report_has_success,
                "restart_succeeded": self.restart_evidence["status"] == "FINISHED",
                "restart_undo_calls": 1,
                "restart_undo_restored_initial": restart_restored == self.initial,
                "restart_restored": restart_restored,
                "cleanup_complete": self._cleanup_complete(),
            }
        )
        self.write(payload)

    def tick(self):
        active_job = VOLULITHE_OT_optimize._active_instance
        if not self.saw_first_job:
            if active_job is not None:
                self.saw_first_job = True
                if self.config["flow"] == "cancel":
                    self.status("Progress başladıktan sonra ESC'ye basın")
            return 0.05

        if not self.first_job_finished:
            if active_job is not None:
                return 0.05
            self.first_job_finished = True
            self.first_evidence = dict(VOLULITHE_OT_optimize._last_job_evidence or {})
            if self.config["flow"] == "success":
                if self.first_evidence.get("status") != "FINISHED":
                    self.write({**self._base_payload(), "status": "failed", "job": self.first_evidence})
                    return None
                self.output_snapshot = _mesh_state(self.active)
                self.waiting_for_undo = True
                self.undo_seen = False
                self.status("Başarı tamamlandı; şimdi bir kez Ctrl+Z ile Undo yapın")
                return 0.05

            self.cancel_snapshot = _mesh_state(self.active)
            self.cancel_report_has_success = bool(
                bpy.context.scene.volulithe_report.has_report
            )
            if self.first_evidence.get("status") != "CANCELLED":
                self.write({**self._base_payload(), "status": "failed", "job": self.first_evidence})
                return None
            _configure("OPEN", "FUSE")
            self.status("İptal doğrulandı; aynı butona yeniden basın ve bu kez bitmesini bekleyin")
            return 0.05

        if self.config["flow"] == "success":
            if self.waiting_for_undo and self.undo_seen:
                self._finish_success_after_undo()
                return None
            return 0.05

        if not self.saw_restart_job:
            if active_job is not None:
                self.saw_restart_job = True
            return 0.05
        if not self.waiting_for_undo:
            if active_job is not None:
                return 0.05
            self.restart_evidence = dict(VOLULITHE_OT_optimize._last_job_evidence or {})
            if self.restart_evidence.get("status") != "FINISHED":
                self.write({**self._base_payload(), "status": "failed", "restart": self.restart_evidence})
                return None
            self.waiting_for_undo = True
            self.undo_seen = False
            self.status("Yeniden başlatma tamamlandı; şimdi bir kez Ctrl+Z ile Undo yapın")
            return 0.05
        if self.undo_seen:
            self._finish_cancel_after_restart_undo()
            return None
        return 0.05


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", choices=sorted(SCENARIOS), required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(_after_double_dash())
    config = SCENARIOS[args.scenario]

    addon.register()
    print(f"PHASE10 source checkout: {ROOT}")
    print("PHASE10 the add-on is registered by this harness; do not enable another copy manually")
    _clear_scene()
    asset = _manifest_entry(config["family"], config["lod"])
    if not asset.is_file():
        raise FileNotFoundError(asset)
    result = bpy.ops.wm.obj_import(filepath=str(asset))
    if set(result) != {"FINISHED"}:
        raise RuntimeError(f"OBJ import failed: {sorted(result)}")
    active = bpy.context.active_object
    active.name = f"phase10_{args.scenario}_active"
    sibling = bpy.data.objects.new(f"phase10_{args.scenario}_shared_sibling", active.data)
    bpy.context.scene.collection.objects.link(sibling)
    sibling.hide_set(True)
    _activate(active)
    _configure(config["mesh_type"], config["primitive"])
    _show_sidebar()
    undo_baseline = sorted(
        set(bpy.ops.ed.undo_push(message="Phase 10 foreground acceptance baseline"))
    )

    monitor = AcceptanceMonitor(args, config, active, sibling, undo_baseline)
    bpy.app.handlers.undo_post.append(monitor._undo_handler)
    monitor.status("N-panel > VoluLithe sekmesindeki Optimize with VoluLithe butonuna basın")
    bpy.app.timers.register(monitor.tick, first_interval=0.1, persistent=True)


if __name__ == "__main__":
    main()
