"""Blender integration layer for the low-poly optimizer."""

from __future__ import annotations

import sys

import bpy

# Development imports use the source folder name "addon". Release packages use
# the collision-resistant module name "volulithe" and expose this alias
# before importing the existing integration modules.
sys.modules.setdefault("addon", sys.modules[__name__])

# Release ZIPs bundle the Blender-independent package as core/ inside the add-on
# package, so Preferences sees one module. Development checkouts keep core/
# beside addon/, where the normal top-level import remains available.
try:
    from . import core as _bundled_core
except ImportError:
    _bundled_core = None
else:
    sys.modules.setdefault("core", _bundled_core)

from addon.operator import VOLULITHE_OT_optimize
from addon.settings import VOLULITHE_PG_report, VOLULITHE_PG_settings
from addon.ui import VOLULITHE_PT_main, VOLULITHE_PT_open_mesh, VOLULITHE_PT_result


bl_info = {
    "name": "VoluLithe",
    "author": "Osman",
    "version": (0, 5, 0),
    "blender": (5, 0, 0),
    "location": "View3D > Sidebar > VoluLithe",
    "description": "Volume-aware simplification for triangular meshes, closed or open, by vertex removal or fusing",
    "category": "Object",
}


CLASSES = (
    VOLULITHE_PG_settings,
    VOLULITHE_PG_report,
    VOLULITHE_OT_optimize,
    VOLULITHE_PT_main,
    VOLULITHE_PT_open_mesh,
    VOLULITHE_PT_result,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.volulithe_settings = bpy.props.PointerProperty(type=VOLULITHE_PG_settings)
    bpy.types.Scene.volulithe_report = bpy.props.PointerProperty(type=VOLULITHE_PG_report)


def unregister() -> None:
    if hasattr(bpy.types.Scene, "volulithe_report"):
        del bpy.types.Scene.volulithe_report
    if hasattr(bpy.types.Scene, "volulithe_settings"):
        del bpy.types.Scene.volulithe_settings
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
