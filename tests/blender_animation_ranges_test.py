"""Run in background Blender. Pass -- NEW_DIRECTORY to keep the windmill demo."""

import gzip
from math import pi
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_animation_toggle_test import addon, build_cottage, export
sys.path.pop(0)


def clip(obj, start, end, mode):
    obj.vrml_custom_frame_range = True
    obj.vrml_frame_start = start
    obj.vrml_frame_end = end
    obj.vrml_animation_trigger = mode


def build_windmill():
    build_cottage()
    scene = bpy.context.scene
    scene.name = "Windmill Cottage"
    scene.frame_end = 147
    door = scene.objects["Teal door"]
    assert not door.vrml_custom_frame_range
    clip(door, 1, 25, "TOGGLE")
    for obj in (scene.objects["Shutter"], scene.objects["Shutter.001"]):
        clip(obj, 26, 74, "HOVER_TOGGLE")
        obj.animation_data_clear()
        sign = -1 if obj.location.x < 0.82 else 1
        for frame, distance in ((26, 0.265), (74, 0.81)):
            obj.location.x = 0.82 + sign * distance
            obj.keyframe_insert(data_path="location", frame=frame)

    # Four tapered sails, solid on both sides. The hub is a static gold disk.
    vertices, faces = [], []
    for index in range(4):
        rotation = Matrix.Rotation(index * pi / 2, 3, "Y")
        first = len(vertices)
        for x, z in ((-0.035, 0.04), (0.035, 0.04), (0.17, 0.53), (-0.07, 0.62)):
            vertices.append(rotation @ Vector((x, 0, z)))
        faces.append(tuple(range(first, first + 4)))
    mesh = bpy.data.meshes.new("Sails")
    mesh.from_pydata(vertices, [], faces)
    sails = bpy.data.objects.new("Windmill", mesh)
    scene.collection.objects.link(sails)
    sails.location = (0, -1.14, 2.57)
    sails.vrml_two_sided_faces = True
    mesh.materials.append(scene.objects["Shutter"].active_material)
    clip(sails, 75, 147, "LOOP")
    for frame in (75, 147):
        sails.rotation_euler.y = (frame - 75) * pi / 36
        sails.keyframe_insert(data_path="rotation_euler", frame=frame)
    action = sails.animation_data.action
    curves = (action.layers[0].strips[0].channelbags[0].fcurves
              if hasattr(action, "layers") else action.fcurves)
    for curve in curves:
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"
    bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.12, depth=0.24,
                                       rotation=(pi / 2, 0, 0), location=(0, -1.12, 2.57))
    hub = bpy.context.object
    hub.name = "Hub"
    hub.data.materials.append(scene.objects["Gold button"].active_material)
    scene.frame_set(1)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = sails
    sails.select_set(True)


def check(folder, temp):
    build_windmill()
    blend = folder / "Windmill Cottage.blend"
    path = folder / "Windmill Cottage.wrl"
    assert not blend.exists() and not path.exists()
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    bpy.ops.wm.open_mainfile(filepath=str(blend), use_scripts=False)
    scene = bpy.context.scene
    scene.frame_set(43, subframe=0.5)
    door, left, right, sails = (scene.objects[name] for name in
                               ("Teal door", "Shutter", "Shutter.001", "Windmill"))
    assert sails.vrml_animation_trigger == "LOOP" and sails.vrml_frame_start == 75
    result = export(path, export_animation=True, compact_output=True)
    assert scene.frame_current == 43 and scene.frame_subframe == 0.5
    assert result.count("TouchSensor {") == 2
    assert result.count("TimeSensor {") == 3
    assert "cycleInterval 1\nloop FALSE" in result
    assert "cycleInterval 2\nloop TRUE\nstartTime 0\nstopTime 1" in result
    assert "cycleInterval 3\nloop TRUE\n}" in result
    assert result.count("function over(") == 1
    assert [len(keys.split()) for keys in re.findall(r"^key \[([^\]]+)\]", result, re.M)] == [25, 49, 49, 73]
    defs = re.findall(r"\bDEF (\w+)", result)
    assert len(defs) == len(set(defs))
    for src, dst in re.findall(r"ROUTE (\w+)\.\w+ TO (\w+)\.", result):
        assert src in defs and dst in defs

    other = temp / "ranges.wrl"
    # A different pose outside the clip must not leak into the exported geometry.
    left.location.x = -9
    left.keyframe_insert(data_path="location", frame=1)
    left.location.x = 10
    left.keyframe_insert(data_path="location", frame=147)
    assert export(other, export_animation=True, compact_output=True) == result
    assert "TimeSensor" not in export(other, export_animation=False)
    right.vrml_frame_end = 56
    stepped = export(other, export_animation=True, animation_frame_step=13, create_wrz=True)
    assert gzip.decompress(other.with_suffix(".wrz").read_bytes()).decode() == stepped
    assert "key [ 0 0.433333 0.866667 1 ]" in stepped
    assert "cycleInterval 1.25" in stepped
    assert stepped.count("function over(") == 2 and stepped.count(".isOver TO") == 2
    assert stepped.count("TouchSensor {") == 2

    for obj in (door, left, right):
        obj.vrml_animation_trigger = "CLICK"
        obj.vrml_animation_button = None
    together = export(other, export_animation=True, animation_play_together=True,
                      animation_start_automatically=True)
    assert together.count("ROUTE AnimationOnLoad.enterTime TO ") == 3
    assert together.count(".touchTime TO ") == 9
    assert together.count("loop TRUE") == 1
    looping = export(other, export_animation=True, animation_loop=True)
    assert looping.count("loop TRUE") == 4 and "TouchSensor" not in looping
    for start, end, message in [(26, 26, "must be after"), (26, 12, "must be after"),
                                (80, 100, "no animation exported")]:
        clip(right, start, end, "CLICK")
        try:
            export(other, export_animation=True)
        except RuntimeError as error:
            assert message in str(error) and right.name in str(error)
        else:
            raise AssertionError(message)
        assert other.read_text() == looping
        assert scene.frame_current == 43 and scene.frame_subframe == 0.5


if __name__ == "__main__":
    addon.register()
    with TemporaryDirectory() as temporary:
        folder = Path(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv else Path(temporary)
        folder.mkdir(parents=True, exist_ok=True)
        check(folder, Path(temporary))
    print("Independent animation range checks passed.")
