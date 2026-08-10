from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import bpy


def _after_double_dash() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--zip", required=True)
    args = parser.parse_args(_after_double_dash())
    archive = Path(args.zip).resolve()
    assert archive.is_file()

    assert set(bpy.ops.preferences.addon_install(filepath=str(archive), overwrite=True)) == {"FINISHED"}
    assert set(bpy.ops.preferences.addon_enable(module="blender_lowpoly")) == {"FINISHED"}
    assert "blender_lowpoly" in bpy.context.preferences.addons
    assert hasattr(bpy.ops.object, "low_poly_optimize")

    import blender_lowpoly as addon
    import core

    addon_path = Path(addon.__file__).resolve()
    core_path = Path(core.__file__).resolve()
    assert addon_path.parent.name == "blender_lowpoly"
    assert core_path.parent.name == "core"
    assert core_path.parent.parent == addon_path.parent
    assert set(bpy.ops.preferences.addon_disable(module="blender_lowpoly")) == {"FINISHED"}
    assert "blender_lowpoly" not in bpy.context.preferences.addons
    assert not hasattr(bpy.types.Scene, "low_poly_settings")
    print(
        json.dumps(
            {
                "status": "passed",
                "tests": 1,
                "cases": ["install_enable_disable_packaged_addon"],
                "addon_path": str(addon_path),
                "core_path": str(core_path),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
