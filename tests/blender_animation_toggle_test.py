"""Run in background Blender; optionally pass -- NEW_DIRECTORY to keep the cottage."""

import gzip
import importlib.util
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

import bpy
from math import radians
from mathutils import Matrix, Quaternion

sys.dont_write_bytecode = True
source = Path(__file__).resolve().parents[1] / "__init__.py"
spec = importlib.util.spec_from_file_location("vrml_toggle_test", source)
addon = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = addon
spec.loader.exec_module(addon)


def build_cottage():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Snow Cottage"
    scene.frame_start, scene.frame_end = 1, 25
    scene.render.fps = 24
    snow, wood = (0.9, 0.94, 1), (0.32, 0.12, 0.065)
    teal, red, gold = (0.04, 0.5, 0.48), (0.75, 0.04, 0.07), (1, 0.61, 0.07)

    def box(name, xyz, size, color):
        bpy.ops.mesh.primitive_cube_add(size=1, location=xyz)
        obj = bpy.context.object
        obj.name = name
        obj.data.transform(Matrix.Diagonal((*size, 1)))
        material = bpy.data.materials.new(name)
        material.diffuse_color = (*color, 1)
        obj.data.materials.append(material)
        return obj

    box("Snow", (0, 0, 0.05), (4.6, 2.1, 0.1), snow)
    box("Cabin", (0, 0, 1.05), (4, 1.6, 1.9), wood)
    box("Chimney", (1.4, 0, 2.35), (0.36, 0.4, 1.2), red)
    box("Chimney cap", (1.4, 0, 2.96), (0.45, 0.49, 0.1), snow)
    for side in (-1, 1):
        roof = box("Roof", (side * 1.1, 0, 2.38), (2.38, 2, 0.18), snow)
        roof.rotation_euler.y = side * radians(21)
    gable = box("Gable", (0, 0, 2.38), (4, 1.6, 0.76), wood)
    for vertex in gable.data.vertices:
        if vertex.co.z > 0:
            vertex.co.x *= 0.02
    box("Attic frame", (0, -0.83, 2.35), (0.34, 0.08, 0.34), red).rotation_euler.y = radians(45)
    box("Attic light", (0, -0.89, 2.35), (0.23, 0.06, 0.23), gold).rotation_euler.y = radians(45)
    box("Gable trim", (0, -0.84, 2), (4.12, 0.1, 0.13), snow)
    box("Doorway", (-1.12, -0.82, 0.92), (1.12, 0.07, 1.64), gold)
    for x in (-1.74, -0.5):
        box("Door frame", (x, -0.86, 0.93), (0.12, 0.12, 1.66), snow)
    box("Lintel", (-1.12, -0.86, 1.8), (1.4, 0.14, 0.12), snow)
    door = box("Teal door", (-1.65, -0.92, 0.9), (1.06, 0.09, 1.6), teal)
    door.data.transform(Matrix.Translation((0.53, 0, 0)))
    assert not door.vrml_animation_toggle
    door.vrml_animation_toggle = True
    for frame, angle in [(1, 0), (25, -68)]:
        door.rotation_euler.z = radians(angle)
        door.keyframe_insert(data_path="rotation_euler", frame=frame)

    box("Window", (0.82, -0.83, 1.26), (1.04, 0.08, 0.92), gold)
    box("Mullion", (0.82, -0.89, 1.26), (0.06, 0.04, 0.91), wood)
    box("Crossbar", (0.82, -0.89, 1.26), (1.04, 0.04, 0.06), wood)
    box("Sill", (0.82, -0.91, 0.75), (1.3, 0.24, 0.1), snow)
    box("Switch plate", (0.82, -0.85, 0.41), (0.66, 0.11, 0.46), teal)
    button = box("Gold button", (0.82, -0.94, 0.41), (0.52, 0.21, 0.32), gold)
    for side in (-1, 1):
        shutter = box("Shutter", (0, -0.97, 1.26), (0.52, 0.08, 0.91), red)
        shutter.vrml_animation_button = button
        shutter.vrml_animation_toggle = True
        for frame, distance in [(1, 0.265), (25, 0.81)]:
            shutter.location.x = 0.82 + side * distance
            shutter.keyframe_insert(data_path="location", frame=frame)
    scene.frame_set(1)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = door
    door.select_set(True)
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            view = area.spaces.active
            view.shading.color_type = "MATERIAL"
            view.region_3d.view_rotation = Quaternion((1, 0, 0), radians(79))
            view.region_3d.view_location = (0, 0, 1.45)
            view.region_3d.view_distance = 7


def export(path, **options):
    assert bpy.ops.export_scene.vrml2(
        filepath=str(path), axis_forward="-Z", color_type="MATERIAL", **options
    ) == {"FINISHED"}
    return path.read_text()


def check(folder, temp):
    build_cottage()
    blend = folder / "Snow Cottage.blend"
    path = folder / "Snow Cottage.wrl"
    assert not blend.exists() and not path.exists()
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    bpy.ops.wm.open_mainfile(filepath=str(blend), use_scripts=False)
    scene = bpy.context.scene
    door = scene.objects["Teal door"]
    assert door.vrml_animation_toggle
    assert door.vrml_animation_trigger == "TOGGLE"
    scene.frame_set(12, subframe=0.25)
    wrl = export(path, export_animation=True, compact_output=True)
    assert scene.frame_current == 12 and scene.frame_subframe == 0.25
    assert wrl.count("TouchSensor {") == wrl.count("TimeSensor {") == 2
    assert wrl.count("startTime -1") == wrl.count("loop FALSE") == 2
    assert "CTRItem_" not in wrl and "WorldInfo" in wrl
    assert wrl.count("PositionInterpolator {") == 2
    assert wrl.count("OrientationInterpolator {") == 1
    assert wrl.count("function tick(") == 2
    defs = re.findall(r"\bDEF (\w+)", wrl)
    assert len(defs) == len(set(defs))
    for src, dst in re.findall(r"ROUTE (\w+)\.\w+ TO (\w+)\.", wrl):
        assert src in defs and dst in defs
    for label, channel, count in [("Teal door", "Rotation", 1), ("Gold button", "Location", 2)]:
        block = wrl.split(f"# Object: '{label}'")[1].split("# Object:")[0]
        sensor = re.search(r"DEF (\w+) TouchSensor", block)[1]
        clock = re.search(rf"ROUTE {sensor}\.touchTime TO (\w+)\.set_startTime", wrl)[1]
        toggle = re.search(rf"ROUTE {clock}\.fraction_changed TO (\w+)\.tick", wrl)[1]
        assert wrl.count(f"ROUTE {clock}.fraction_changed TO ") == 1
        assert wrl.count(f"ROUTE {toggle}.fraction_changed TO {channel}Interpolator_") == count

    other = temp / "test.wrl"
    assert "TouchSensor" not in export(other, export_animation=False)
    door.vrml_animation_toggle = False
    mixed = export(other, export_animation=True, animation_loop=True, create_wrz=True)
    assert gzip.decompress(other.with_suffix(".wrz").read_bytes()).decode() == mixed
    assert mixed.count("loop TRUE") == mixed.count("loop FALSE") == 1
    assert "AnimationClock.fraction_changed TO RotationInterpolator_" in mixed
    assert mixed.count("TouchSensor {") == 1
    together = export(other, export_animation=True, animation_play_together=True,
                      animation_start_automatically=True)
    assert together.count("ROUTE AnimationOnLoad.enterTime TO ") == 1
    assert together.count("function tick(") == 1
    door.vrml_animation_toggle = True
    door.hide_render = False
    door.keyframe_insert(data_path="hide_render", frame=1)
    door.hide_render = True
    door.keyframe_insert(data_path="hide_render", frame=25)
    try:
        export(other, export_animation=True)
    except RuntimeError as error:
        assert "visible Animation Button" in str(error)
    else:
        raise AssertionError("A hidden door cannot be clicked to close it")
    assert other.read_text() == together
    door.vrml_animation_button = scene.objects["Gold button"]
    shared = export(other, export_animation=True)
    assert shared.count("function tick(") == 1
    assert re.search(r"AnimationToggle_\d+\.fraction_changed TO VisibilityScript_", shared)


if __name__ == "__main__":
    addon.register()
    with TemporaryDirectory() as temporary:
        folder = Path(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv else Path(temporary)
        folder.mkdir(parents=True, exist_ok=True)
        check(folder, Path(temporary))
    print("Toggle animation checks passed.")
