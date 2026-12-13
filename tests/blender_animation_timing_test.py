"""Run in background Blender. Pass -- NEW_DIRECTORY to keep the timing demo."""

import gzip
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_animation_ranges_test import addon, build_windmill, export
sys.path.pop(0)


def check(folder, temp):
    build_windmill()
    blend = folder / "Clockwork Cottage.blend"
    demo = folder / "Clockwork Cottage.wrl"
    assert not blend.exists() and not demo.exists()
    scene = bpy.context.scene
    scene.name = "Clockwork Cottage"
    other = temp / "timing.wrl"
    baseline = export(other, export_animation=True, compact_output=True)
    assert "Delay.request" not in baseline
    scene.objects["Teal door"].vrml_animation_speed = 0.5
    scene.objects["Teal door"].vrml_animation_delay = 0.5
    scene.objects["Windmill"].vrml_animation_speed = 2
    scene.objects["Windmill"].vrml_animation_delay = 2
    for name in ("Shutter", "Shutter.001"):
        scene.objects[name].vrml_animation_speed = 2
    scene.objects["Shutter.001"].vrml_animation_delay = 1
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    bpy.ops.wm.open_mainfile(filepath=str(blend), use_scripts=False)
    scene = bpy.context.scene
    door, left, right, sails = (scene.objects[name] for name in
                               ("Teal door", "Shutter", "Shutter.001", "Windmill"))
    assert door.vrml_animation_speed == 0.5 and right.vrml_animation_delay == 1
    scene.frame_set(82, subframe=0.25)
    wrl = export(demo, export_animation=True, compact_output=True)
    assert scene.frame_current == 82 and scene.frame_subframe == 0.25
    assert wrl.partition("# Transform animation")[0] == baseline.partition("# Transform animation")[0]
    assert re.findall(r"^key.*", baseline, re.M) == re.findall(r"^key.*", wrl, re.M)
    assert wrl.count("TouchSensor {") == 2
    assert wrl.count("TimeSensor {") == 6  # Four motion clocks, two one-shot waits.
    assert "AnimationClock_1 TimeSensor {\ncycleInterval 2\nloop FALSE" in wrl
    assert "AnimationClock_1Wait TimeSensor { cycleInterval 0.5 " in wrl
    assert "ROUTE AnimationTouch_1.touchTime TO AnimationClock_1Delay.request" in wrl
    assert wrl.count("cycleInterval 1\nloop TRUE") == 2
    assert wrl.count("function over(") == 2 and wrl.count(".isOver TO ") == 2
    assert "AnimationClock_4 TimeSensor {\ncycleInterval 1.5\nloop TRUE\nstartTime 0\nstopTime 1" in wrl
    assert "AnimationClock_4Wait TimeSensor { cycleInterval 2 " in wrl
    assert "ROUTE AnimationOnLoad.enterTime TO AnimationClock_4Delay.request" in wrl
    assert wrl.count("ROUTE AnimationOnLoad.enterTime TO ") == 1
    names = re.findall(r"\bDEF (\w+)", wrl)
    assert len(names) == len(set(names))
    for src, dst in re.findall(r"ROUTE (\w+)\.\w+ TO (\w+)\.", wrl):
        assert src in names and dst in names
    for index in (1, 4):
        clock = f"AnimationClock_{index}"
        assert f"ROUTE {clock}Delay.waitFrom TO {clock}Wait.set_startTime" in wrl
        assert f"ROUTE {clock}Wait.isActive TO {clock}Delay.waitingChanged" in wrl
        assert f"ROUTE {clock}Delay.beginMotion TO {clock}.set_startTime" in wrl
        assert f"ROUTE {clock}.isActive TO {clock}Delay.playingChanged" in wrl

    assert "TimeSensor" not in export(other, export_animation=False)
    right.vrml_animation_delay = 0
    assert export(other, export_animation=True).count("function over(") == 1
    right.vrml_animation_delay = 1
    right.vrml_animation_trigger = "HOVER"
    once = export(other, export_animation=True)
    assert "AnimationHover_3.beginMotion TO AnimationClock_3Delay.request" in once
    right.vrml_animation_trigger = "CLICK"
    button = export(other, export_animation=True)
    assert ".touchTime TO AnimationClock_3Delay.request" in button

    # Equal duration, unequal delays: synchronized playback should still
    # send a click and optional world-entry event to every distinct clock.
    for obj in (door, left, right, sails):
        obj.vrml_animation_button = None
        obj.vrml_animation_trigger = "CLICK"
        obj.vrml_animation_speed = (obj.vrml_frame_end - obj.vrml_frame_start) / 24
    together = export(other, export_animation=True, animation_play_together=True,
                      animation_start_automatically=True, create_wrz=True)
    assert gzip.decompress(other.with_suffix(".wrz").read_bytes()).decode() == together
    assert together.count(".touchTime TO ") == 16
    assert together.count("AnimationOnLoad.enterTime TO ") == 4
    assert together.count("function request(") == 3
    looping = export(other, export_animation=True, animation_loop=True)
    assert looping.count("AnimationOnLoad.enterTime TO ") == 3
    assert looping.count("loop TRUE") == 4 and "TouchSensor" not in looping
    sails.vrml_animation_delay = 1
    assert export(other, export_animation=True, animation_loop=True).count("loop TRUE") == 3


addon.register()
with TemporaryDirectory() as temporary:
    folder = Path(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv else Path(temporary)
    folder.mkdir(parents=True, exist_ok=True)
    check(folder, Path(temporary))
print("Animation timing checks passed.")
