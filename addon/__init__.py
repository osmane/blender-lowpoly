"""Blender integration layer for the low-poly optimizer."""

from __future__ import annotations

import sys

import bpy

# Development imports use the source folder name "addon". Release packages use
# the collision-resistant module name "blender_lowpoly" and expose this alias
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

from addon.operator import LOWPOLY_OT_optimize
from addon.settings import LOWPOLY_PG_report, LOWPOLY_PG_settings
from addon.ui import LOWPOLY_PT_main


bl_info = {
    "name": "Low-Poly Mesh Optimizer",
    "author": "Osman",
    "version": (0, 2, 0),
    "blender": (5, 0, 0),
    "location": "View3D > Sidebar > Low-Poly",
    "description": "Triangle-targeted or two-stage volume-limited simplification for closed triangular meshes",
    "category": "Object",
}


CLASSES = (
    LOWPOLY_PG_settings,
    LOWPOLY_PG_report,
    LOWPOLY_OT_optimize,
    LOWPOLY_PT_main,
)


def register() -> None:
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.low_poly_settings = bpy.props.PointerProperty(type=LOWPOLY_PG_settings)
    bpy.types.Scene.low_poly_report = bpy.props.PointerProperty(type=LOWPOLY_PG_report)


def unregister() -> None:
    if hasattr(bpy.types.Scene, "low_poly_report"):
        del bpy.types.Scene.low_poly_report
    if hasattr(bpy.types.Scene, "low_poly_settings"):
        del bpy.types.Scene.low_poly_settings
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
