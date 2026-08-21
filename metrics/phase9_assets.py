from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.mesh_validation import boundary_loops, edge_faces, topology_preflight
from core.volume import bbox_diagonal, signed_volume


LOD_BANDS = {
    "10k": (9_900, 10_100),
    "20k": (19_800, 20_200),
    "50k": (49_500, 50_500),
}


class AssetValidationError(ValueError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def load_obj(path: Path) -> tuple[np.ndarray, np.ndarray]:
    vertices: list[tuple[float, float, float]] = []
    triangles: list[tuple[int, int, int]] = []
    with path.open("r", encoding="utf-8", errors="strict") as handle:
        for line_number, line in enumerate(handle, 1):
            if line.startswith("v "):
                fields = line.split()
                if len(fields) < 4:
                    raise AssetValidationError(f"INVALID_VERTEX:{path}:{line_number}")
                vertices.append(tuple(map(float, fields[1:4])))
            elif line.startswith("f "):
                fields = line.split()[1:]
                if len(fields) != 3:
                    raise AssetValidationError(
                        f"NOT_TRIANGULATED:{path}:{line_number}:{len(fields)}"
                    )
                face: list[int] = []
                for field in fields:
                    raw_index = int(field.split("/", 1)[0])
                    if raw_index == 0:
                        raise AssetValidationError(
                            f"INVALID_FACE_INDEX:{path}:{line_number}"
                        )
                    index = raw_index - 1 if raw_index > 0 else len(vertices) + raw_index
                    face.append(index)
                triangles.append(tuple(face))
    verts = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(triangles, dtype=np.int32)
    if verts.ndim != 2 or verts.shape[1:] != (3,) or len(verts) == 0:
        raise AssetValidationError(f"INVALID_VERTEX_ARRAY:{path}")
    if tris.ndim != 2 or tris.shape[1:] != (3,) or len(tris) == 0:
        raise AssetValidationError(f"INVALID_TRIANGLE_ARRAY:{path}")
    if not np.all(np.isfinite(verts)):
        raise AssetValidationError(f"NON_FINITE_VERTEX:{path}")
    if int(tris.min()) < 0 or int(tris.max()) >= len(verts):
        raise AssetValidationError(f"FACE_INDEX_OUT_OF_RANGE:{path}")
    return verts, tris


def _component_count(tris: np.ndarray, vertex_count: int) -> int:
    parent = list(range(vertex_count))
    rank = [0] * vertex_count

    def find(vertex: int) -> int:
        while parent[vertex] != vertex:
            parent[vertex] = parent[parent[vertex]]
            vertex = parent[vertex]
        return vertex

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root == right_root:
            return
        if rank[left_root] < rank[right_root]:
            left_root, right_root = right_root, left_root
        parent[right_root] = left_root
        if rank[left_root] == rank[right_root]:
            rank[left_root] += 1

    used: set[int] = set()
    for tri in tris:
        a, b, c = map(int, tri)
        used.update((a, b, c))
        union(a, b)
        union(b, c)
    return len({find(vertex) for vertex in used})


def summarize_obj(path: Path, mesh_type: str) -> dict:
    mesh_type = str(mesh_type).upper()
    if mesh_type not in {"CLOSED", "OPEN"}:
        raise AssetValidationError(f"INVALID_MESH_TYPE:{mesh_type}")
    verts, tris = load_obj(path)

    repeated_indices = int(sum(len(set(map(int, tri))) != 3 for tri in tris))
    duplicate_triangles = len(tris) - len({tuple(sorted(map(int, tri))) for tri in tris})
    points = verts[tris]
    crosses = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    diagonal = bbox_diagonal(verts)
    area_threshold_squared = max(diagonal**4, 1.0) * 1e-28
    zero_area_triangles = int(
        np.count_nonzero(np.einsum("ij,ij->i", crosses, crosses) <= area_threshold_squared)
    )
    if repeated_indices or duplicate_triangles or zero_area_triangles:
        raise AssetValidationError(
            "DEGENERATE_OR_DUPLICATE:"
            f"{path}:repeated={repeated_indices}:duplicate={duplicate_triangles}:"
            f"zero_area={zero_area_triangles}"
        )

    allow_boundary = mesh_type == "OPEN"
    topology_reason = topology_preflight(tris, allow_boundary=allow_boundary)
    if topology_reason is not None:
        raise AssetValidationError(f"INVALID_TOPOLOGY:{path}:{topology_reason}")
    loops = boundary_loops(tris)
    if mesh_type == "OPEN" and not loops:
        raise AssetValidationError(f"OPEN_WITHOUT_BOUNDARY:{path}")
    if mesh_type == "CLOSED" and loops:
        raise AssetValidationError(f"CLOSED_WITH_BOUNDARY:{path}")

    edge_map = edge_faces(tris)
    edge_incidence = Counter(len(faces) for faces in edge_map.values())
    volume = signed_volume(verts, tris, verts.mean(axis=0)) if mesh_type == "CLOSED" else None
    if mesh_type == "CLOSED":
        epsilon = 1e-12 * max(diagonal**3, 1.0)
        if volume is None or not math.isfinite(volume) or abs(volume) <= epsilon:
            raise AssetValidationError(f"INVALID_SIGNED_VOLUME:{path}:{volume}")

    return {
        "sha256": sha256_file(path),
        "bytes": path.stat().st_size,
        "vertices": len(verts),
        "triangles": len(tris),
        "connected_components": _component_count(tris, len(verts)),
        "boundary_loops": len(loops),
        "boundary_loop_lengths": [len(loop) for loop in loops],
        "boundary_edges": edge_incidence.get(1, 0),
        "non_manifold_edges": sum(
            count for incidence, count in edge_incidence.items() if incidence > 2
        ),
        "bbox_min": [float(value) for value in verts.min(axis=0)],
        "bbox_max": [float(value) for value in verts.max(axis=0)],
        "bbox_diagonal": diagonal,
        "signed_volume": volume,
    }


def _resolve_manifest_path(manifest_path: Path, raw_path: str) -> Path:
    path = Path(raw_path)
    if path.is_absolute():
        return path.resolve()
    return (ROOT / path).resolve()


def validate_entry(
    manifest_path: Path,
    family: dict,
    entry: dict,
    *,
    enforce_lod_band: bool = True,
) -> dict:
    path = _resolve_manifest_path(manifest_path, entry["path"])
    if not path.is_file():
        raise AssetValidationError(f"ASSET_MISSING:{family['id']}:{entry['lod']}:{path}")
    summary = summarize_obj(path, family["mesh_type"])
    if enforce_lod_band:
        lower, upper = LOD_BANDS[entry["lod"]]
        if not lower <= summary["triangles"] <= upper:
            raise AssetValidationError(
                f"LOD_COUNT_OUT_OF_RANGE:{family['id']}:{entry['lod']}:"
                f"{summary['triangles']}:{lower}-{upper}"
            )
    expected = entry["artifact"]
    for key in (
        "sha256",
        "bytes",
        "vertices",
        "triangles",
        "connected_components",
        "boundary_loops",
        "boundary_loop_lengths",
        "boundary_edges",
        "non_manifold_edges",
        "bbox_min",
        "bbox_max",
        "bbox_diagonal",
        "signed_volume",
    ):
        if expected.get(key) != summary.get(key):
            raise AssetValidationError(
                f"MANIFEST_MISMATCH:{family['id']}:{entry['lod']}:{key}:"
                f"expected={expected.get(key)!r}:actual={summary.get(key)!r}"
            )
    if summary["connected_components"] != family["expected_connected_components"]:
        raise AssetValidationError(
            f"COMPONENT_COUNT_MISMATCH:{family['id']}:{entry['lod']}"
        )
    return {"family": family["id"], "lod": entry["lod"], "path": str(path), **summary}


def validate_manifest(
    manifest_path: Path,
    families: set[str] | None = None,
    lods: set[str] | None = None,
) -> dict:
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1:
        raise AssetValidationError("UNSUPPORTED_MANIFEST_SCHEMA")
    records = []
    selected_families = []
    for family in payload.get("families", []):
        if families is not None and family["id"] not in families:
            continue
        source = family.get("source", {})
        required_source_fields = (
            "title",
            "provider",
            "author",
            "source_url",
            "license_label",
            "license_url",
            "redistribution_allowed",
            "usage_scope",
            "local_path",
            "sha256",
            "bytes",
        )
        missing_source_fields = [
            field for field in required_source_fields if field not in source
        ]
        if missing_source_fields:
            raise AssetValidationError(
                f"INCOMPLETE_PROVENANCE:{family['id']}:{missing_source_fields}"
            )
        selected_families.append(family["id"])
        entry_lods = {entry["lod"] for entry in family["lods"]}
        if entry_lods != set(LOD_BANDS):
            raise AssetValidationError(
                f"INCOMPLETE_LOD_LADDER:{family['id']}:{sorted(entry_lods)}"
            )
        family_records = []
        for entry in family["lods"]:
            if lods is not None and entry["lod"] not in lods:
                continue
            family_records.append(validate_entry(manifest_path, family, entry))
        records.extend(family_records)
        if len(family_records) > 1:
            ordered = sorted(family_records, key=lambda record: record["triangles"])
            if any(
                left["triangles"] >= right["triangles"]
                for left, right in zip(ordered, ordered[1:])
            ):
                raise AssetValidationError(f"NON_MONOTONIC_LOD_LADDER:{family['id']}")
            reference = family_records[-1]
            reference_min = np.asarray(reference["bbox_min"], dtype=np.float64)
            reference_max = np.asarray(reference["bbox_max"], dtype=np.float64)
            reference_extent = reference_max - reference_min
            reference_center = (reference_max + reference_min) * 0.5
            scale = max(float(np.linalg.norm(reference_extent)), 1e-12)
            for record in family_records[:-1]:
                bbox_min = np.asarray(record["bbox_min"], dtype=np.float64)
                bbox_max = np.asarray(record["bbox_max"], dtype=np.float64)
                extent_error = float(
                    np.linalg.norm((bbox_max - bbox_min) - reference_extent) / scale
                )
                center_error = float(
                    np.linalg.norm((bbox_max + bbox_min) * 0.5 - reference_center) / scale
                )
                if extent_error > 0.02 or center_error > 0.02:
                    raise AssetValidationError(
                        f"FAMILY_SCALE_AXIS_DRIFT:{family['id']}:{record['lod']}:"
                        f"extent={extent_error}:center={center_error}"
                    )
            if family["mesh_type"] == "OPEN":
                loop_counts = {record["boundary_loops"] for record in family_records}
                if len(loop_counts) != 1:
                    raise AssetValidationError(f"BOUNDARY_LOOP_COUNT_DRIFT:{family['id']}")
            else:
                volumes = [float(record["signed_volume"]) for record in family_records]
                if any(math.copysign(1.0, volume) != math.copysign(1.0, volumes[0]) for volume in volumes):
                    raise AssetValidationError(f"SIGNED_VOLUME_ORIENTATION_DRIFT:{family['id']}")
                if max(map(abs, volumes)) / min(map(abs, volumes)) > 1.05:
                    raise AssetValidationError(f"SIGNED_VOLUME_SCALE_DRIFT:{family['id']}")
    if families is not None and set(selected_families) != families:
        missing = sorted(families - set(selected_families))
        raise AssetValidationError(f"UNKNOWN_FAMILY:{missing}")
    return {"status": "passed", "manifest": str(manifest_path), "records": records}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--family", action="append")
    parser.add_argument("--lod", action="append", choices=tuple(LOD_BANDS))
    args = parser.parse_args()
    manifest_path = Path(args.manifest).resolve()
    try:
        result = validate_manifest(
            manifest_path,
            set(args.family) if args.family else None,
            set(args.lod) if args.lod else None,
        )
    except (AssetValidationError, FileNotFoundError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, indent=2))
        raise SystemExit(2) from exc
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
