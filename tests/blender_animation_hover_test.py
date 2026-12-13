"""Blender operator and saved-scene checks. Pass -- NEW_DIRECTORY to keep the demo."""

import gzip
from math import radians
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_animation_toggle_test import addon, build_cottage, export
sys.path.pop(0)


def make_hover_scene():
    build_cottage()
    scene = bpy.context.scene
    scene.name = "Hover Cottage"
    scene.frame_end = 49
    door = scene.objects["Teal door"]
    assert door.vrml_animation_trigger == "TOGGLE"
    door.vrml_animation_trigger = "HOVER"
    assert not door.vrml_animation_toggle
    door.rotation_euler.z = 0
    door.keyframe_insert(data_path="rotation_euler", frame=49)
    for shutter in (scene.objects["Shutter"], scene.objects["Shutter.001"]):
        shutter.vrml_animation_trigger = "HOVER_TOGGLE"
        # Stretch the original 1-second slide to 2 seconds for testing reversals.
        scene.frame_set(25)
        shutter.keyframe_delete(data_path="location", frame=25)
        shutter.keyframe_insert(data_path="location", frame=49)
    scene.frame_set(1)
    scene.frame_set(25)
    assert abs(door.rotation_euler.z - radians(-68)) < 1e-5
    scene.frame_set(1)


def check(folder, temp):
    make_hover_scene()
    blend = folder / "Hover Cottage.blend"
    path = folder / "Hover Cottage.wrl"
    assert not blend.exists() and not path.exists()
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    bpy.ops.wm.open_mainfile(filepath=str(blend), use_scripts=False)
    scene = bpy.context.scene
    door, button = scene.objects["Teal door"], scene.objects["Gold button"]
    assert button.vrml_animation_trigger == "CLICK"
    assert door.vrml_animation_trigger == "HOVER"
    assert scene.objects["Shutter"].vrml_animation_trigger == "HOVER_TOGGLE"
    scene.frame_set(11, subframe=0.25)
    wrl = export(path, export_animation=True, compact_output=True)
    assert scene.frame_current == 11 and scene.frame_subframe == 0.25
    assert "WorldInfo" in wrl and "CTRItem_" not in wrl
    assert ".touchTime" not in wrl and "AnimationOnLoad" not in wrl
    assert wrl.count("TouchSensor {") == wrl.count("TimeSensor {") == 2
    assert wrl.count("cycleInterval 2\n") == 2
    assert wrl.count("loop TRUE\nstartTime 0\nstopTime 1") == 1
    assert wrl.count("loop FALSE\nstartTime -1") == 1
    defs = re.findall(r"\bDEF (\w+)", wrl)
    assert len(defs) == len(set(defs))
    for src, dst in re.findall(r"ROUTE (\w+)\.\w+ TO (\w+)\.", wrl):
        assert src in defs and dst in defs
    for label in ("Teal door", "Gold button"):
        block = wrl.split(f"# Object: '{label}'")[1].split("# Object:")[0]
        sensor = re.search(r"DEF (\w+) TouchSensor", block)[1]
        script = re.search(rf"ROUTE {sensor}\.isOver TO (\w+)\.over", wrl)[1]
        clock = re.search(rf"ROUTE {script}\.beginMotion TO (\w+)\.set_startTime", wrl)[1]
        if label == "Gold button":
            assert f"ROUTE {clock}.time TO {script}.tick" in wrl
            assert f"ROUTE {script}.endMotion TO {clock}.set_stopTime" in wrl
            assert wrl.count(f"ROUTE {script}.fraction_changed TO LocationInterpolator_") == 2
        else:
            assert f"ROUTE {clock}.fraction_changed TO RotationInterpolator_" in wrl

    other = temp / "test.wrl"
    assert "TouchSensor" not in export(other, export_animation=False)
    # A shared button must not combine different actions into one controller.
    door.vrml_animation_button = button
    mixed = export(other, export_animation=True, animation_loop=True, create_wrz=True)
    assert gzip.decompress(other.with_suffix(".wrz").read_bytes()).decode() == mixed
    assert mixed.count("TouchSensor {") == 1 and mixed.count(".isOver TO ") == 2
    assert "DEF AnimationClock TimeSensor" not in mixed
    door.vrml_animation_trigger = "TOGGLE"
    assert door.vrml_animation_toggle
    mixed = export(other, export_animation=True, animation_play_together=True,
                   animation_start_automatically=True)
    assert mixed.count(".touchTime TO ") == mixed.count(".isOver TO ") == 1
    assert mixed.count("TouchSensor {") == 1 and "AnimationOnLoad" not in mixed
    door.vrml_animation_trigger = "CLICK"
    assert not door.vrml_animation_toggle
    button.vrml_animation_trigger = "HOVER"
    try:
        export(other, export_animation=True)
    except RuntimeError as error:
        assert "hover trigger but no exported animation" in str(error)
    else:
        raise AssertionError("Hover trigger belongs on the moving mesh")
    assert other.read_text() == mixed
    button.vrml_animation_trigger = "CLICK"
    button.hide_render = False
    button.keyframe_insert(data_path="hide_render", frame=1)
    button.hide_render = True
    button.keyframe_insert(data_path="hide_render", frame=49)
    try:
        export(other, export_animation=True)
    except RuntimeError as error:
        assert "Gold button disappears" in str(error)
    else:
        raise AssertionError("A disappearing button is not a reliable hover target")
    assert other.read_text() == mixed


addon.register()
with TemporaryDirectory() as temporary:
    folder = Path(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv else Path(temporary)
    folder.mkdir(parents=True, exist_ok=True)
    check(folder, Path(temporary))
print("Hover animation checks passed.")
