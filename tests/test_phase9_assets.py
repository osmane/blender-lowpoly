from __future__ import annotations

import json
import sys
import tempfile
from copy import deepcopy
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from metrics.phase9_assets import (
    AssetValidationError,
    summarize_obj,
    validate_entry,
    validate_manifest,
)


def _write_obj(path: Path, vertices, faces) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for x, y, z in vertices:
            handle.write(f"v {x} {y} {z}\n")
        for face in faces:
            handle.write("f " + " ".join(str(index + 1) for index in face) + "\n")


def _expect_error(prefix: str, callable_) -> None:
    try:
        callable_()
    except AssetValidationError as exc:
        assert str(exc).startswith(prefix), str(exc)
    else:
        raise AssertionError(f"Expected {prefix}")


def main() -> None:
    cases = []
    with tempfile.TemporaryDirectory(prefix="phase9-assets-") as raw_temp:
        temp = Path(raw_temp)
        closed_path = temp / "closed.obj"
        closed_vertices = (
            (0.0, 0.0, 0.0),
            (1.0, 0.0, 0.0),
            (0.0, 1.0, 0.0),
            (0.0, 0.0, 1.0),
        )
        closed_faces = ((0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3))
        _write_obj(closed_path, closed_vertices, closed_faces)
        closed = summarize_obj(closed_path, "CLOSED")
        assert closed["connected_components"] == 1
        assert closed["boundary_loops"] == 0 and closed["boundary_edges"] == 0
        assert closed["signed_volume"] is not None
        cases.append("closed_summary_records_hash_geometry_topology_and_volume")

        open_path = temp / "open.obj"
        open_vertices = ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0), (0.0, 1.0, 0.0))
        open_faces = ((0, 1, 2), (0, 2, 3))
        _write_obj(open_path, open_vertices, open_faces)
        opened = summarize_obj(open_path, "OPEN")
        assert opened["connected_components"] == 1
        assert opened["boundary_loops"] == 1
        assert opened["boundary_loop_lengths"] == [4] and opened["boundary_edges"] == 4
        assert opened["signed_volume"] is None
        cases.append("open_summary_records_the_manifold_boundary_loop")

        family = {
            "id": "fixture_closed",
            "mesh_type": "CLOSED",
            "expected_connected_components": 1,
            "source": {
                "title": "fixture",
                "provider": "test",
                "author": "test",
                "source_url": "https://example.invalid/fixture",
                "license_label": "test-only",
                "license_url": "https://example.invalid/license",
                "redistribution_allowed": False,
                "usage_scope": "test fixture",
                "local_path": str(closed_path),
                "sha256": closed["sha256"],
                "bytes": closed["bytes"],
            },
        }
        entry = {
            "lod": "10k",
            "path": str(closed_path),
            "artifact": closed,
        }
        validated = validate_entry(temp / "manifest.json", family, entry, enforce_lod_band=False)
        assert validated["sha256"] == closed["sha256"]
        cases.append("manifest_entry_matches_every_deterministic_asset_field")

        mismatched = deepcopy(entry)
        mismatched["artifact"]["sha256"] = "0" * 64
        _expect_error(
            "MANIFEST_MISMATCH:fixture_closed:10k:sha256",
            lambda: validate_entry(
                temp / "manifest.json", family, mismatched, enforce_lod_band=False
            ),
        )
        cases.append("hash_mismatch_fails_fast")

        count_mismatch = deepcopy(entry)
        count_mismatch["artifact"]["triangles"] += 1
        _expect_error(
            "MANIFEST_MISMATCH:fixture_closed:10k:triangles",
            lambda: validate_entry(
                temp / "manifest.json",
                family,
                count_mismatch,
                enforce_lod_band=False,
            ),
        )
        cases.append("triangle_count_mismatch_fails_fast")

        missing = deepcopy(entry)
        missing["path"] = str(temp / "missing.obj")
        _expect_error(
            "ASSET_MISSING:fixture_closed:10k",
            lambda: validate_entry(
                temp / "manifest.json", family, missing, enforce_lod_band=False
            ),
        )
        cases.append("missing_asset_has_a_stable_status")

        quad_path = temp / "quad.obj"
        _write_obj(quad_path, open_vertices, ((0, 1, 2, 3),))
        _expect_error("NOT_TRIANGULATED:", lambda: summarize_obj(quad_path, "OPEN"))
        duplicate_path = temp / "duplicate.obj"
        _write_obj(duplicate_path, closed_vertices, closed_faces + (closed_faces[0],))
        _expect_error(
            "DEGENERATE_OR_DUPLICATE:",
            lambda: summarize_obj(duplicate_path, "CLOSED"),
        )
        cases.append("non_triangular_and_duplicate_inputs_are_rejected")

        manifest_path = temp / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "families": [
                        {
                            **family,
                            "lods": [
                                {"lod": "10k", "path": str(closed_path), "artifact": closed}
                            ],
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        _expect_error(
            "INCOMPLETE_LOD_LADDER:fixture_closed",
            lambda: validate_manifest(manifest_path),
        )
        cases.append("manifest_requires_the_complete_10k_20k_50k_ladder")

    print(json.dumps({"status": "passed", "tests": len(cases), "cases": cases}, indent=2))


if __name__ == "__main__":
    main()
