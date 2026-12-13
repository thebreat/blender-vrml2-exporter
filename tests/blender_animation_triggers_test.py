"""Test the public export operator. Optionally pass -- DIRECTORY to keep the demo."""

import gzip
import importlib.util
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

import bpy

sys.dont_write_bytecode = True
source = Path(__file__).resolve().parents[1] / "__init__.py"
spec = importlib.util.spec_from_file_location("vrml_trigger_test", source)
addon = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = addon
spec.loader.exec_module(addon)
addon.register()


def build_demo():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = "Bouncing Ornaments"
    scene.frame_start, scene.frame_end = 1, 37
    scene.render.fps = 24
    settings = scene.vrml_ctr_item
    settings.script = bpy.data.texts.new("Bounce.js")
    settings.script.write("function pressBlue(t) { bounce = t; }\n")

    def bind(kind, event, target):
        row = settings.bindings.add()
        row.kind, row.event, row.target = kind, event, target

    def finish(name, color):
        obj = bpy.context.object
        obj.name = name
        mat = bpy.data.materials.new(name)
        mat.diffuse_color = (*color, 1)
        obj.data.materials.append(mat)
        return obj

    for x, label, color in [(-0.55, "Red", (0.85, 0.04, 0.03)), (0.55, "Blue", (0.03, 0.3, 0.95))]:
        bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.43, depth=0.18,
                                           location=(x, 0, 0.09))
        button = finish(label + " button", color)
        bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=12, radius=0.33,
                                            location=(x, 0, 0.55))
        ball = finish(label + " ornament", color)
        bpy.ops.object.shade_smooth()
        bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.095, depth=0.09,
                                           location=(x, 0, 0.91))
        cap = finish(label + " cap", (1.0, 0.72, 0.2))
        if x > 0:
            bind("CLICK", "pressBlue", button)
        for obj in (ball, cap):
            if x < 0:
                obj.vrml_animation_button = button
            else:
                bind("PLAY", "bounce", obj)
            base = obj.location.z
            for frame, height in [(1, 0), (14, 0.85), (26, 0), (31, 0.17), (37, 0)]:
                obj.location.z = base + height
                obj.keyframe_insert(data_path="location", frame=frame)
    scene.frame_set(1)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = scene.objects["Red ornament"]
    bpy.context.object.select_set(True)
    for area in bpy.context.screen.areas:
        if area.type == "VIEW_3D":
            area.spaces.active.shading.color_type = "MATERIAL"
            area.spaces.active.region_3d.view_distance = 4
            area.spaces.active.region_3d.view_location = (0, 0, 0.8)


def export(path, interactive=True, animation=True, **options):
    assert bpy.ops.export_scene.vrml2(
        filepath=str(path), export_animation=animation, export_interactive=interactive,
        color_type="MATERIAL", axis_forward="-Z", export_normals=True, **options,
    ) == {"FINISHED"}
    wrl = path.read_text()
    names = re.findall(r"\bDEF (\w+)", wrl)
    assert len(names) == len(set(names))
    for src, dst in re.findall(r"ROUTE (\w+)\.\w+ TO (\w+)\.", wrl):
        assert src in names and dst in names, (src, dst)
    return wrl


def run(folder, temp):
    build_demo()
    blend = folder / "Bouncing Ornaments.blend"
    assert bpy.ops.wm.save_as_mainfile(filepath=str(blend)) == {"FINISHED"}
    assert bpy.ops.wm.open_mainfile(filepath=str(blend), use_scripts=False) == {"FINISHED"}
    scene = bpy.context.scene
    scene.frame_set(9, subframe=0.5)
    red = scene.objects["Red ornament"]
    button = scene.objects["Red button"]
    assert red.vrml_animation_button == button
    settings = scene.vrml_ctr_item
    assert settings.bindings[1].kind == "PLAY"
    result = export(folder / "Bouncing Ornaments.wrl", compact_output=True)
    assert scene.frame_current == 9 and scene.frame_subframe == 0.5
    assert result.count("TouchSensor {") == 2
    assert result.count("TimeSensor {") == 4
    assert result.count("startTime -1") == 4
    assert result.count("eventOut SFTime bounce") == 1
    assert result.count("ROUTE CTRItem_Game.bounce TO AnimationClock_") == 2
    assert "ROUTE CTRItem_CLICK_1.touchTime TO CTRItem_Game.pressBlue" in result
    sensor = re.search(r"DEF (AnimationTouch_\d+) TouchSensor", result)[1]
    assert result.count(f"ROUTE {sensor}.touchTime TO AnimationClock_") == 2
    assert len(set(re.findall(r"TO (AnimationClock_\d+)\.set_startTime", result))) == 4
    assert "TouchSensor" in result.split("# Object: 'Red button'")[1].split("# Object:")[0]
    assert "TouchSensor" not in result.split("# Object: 'Blue ornament'")[1].split("# Object:")[0]

    path = temp / "check.wrl"
    button.name = "Renamed"
    plain = export(path, interactive=False, animation_loop=True)
    assert "CTRItem_" not in plain and "Renamed" in plain
    assert plain.count("TouchSensor {") == 1 and plain.count("loop TRUE") == 1
    assert plain.count("loop FALSE") == 2
    assert "TouchSensor" not in export(path, interactive=False, animation=False)

    def reject(message, **kwargs):
        previous = path.read_bytes()
        try:
            export(path, **kwargs)
        except RuntimeError as exc:
            assert message in str(exc), str(exc)
        else:
            raise AssertionError(message)
        assert path.read_bytes() == previous and scene.frame_current == 9

    reject("turn on Export Animation", animation=False)
    reject("Include Animation Button", interactive=False, use_selection=True)
    button.vrml_animation_button = red
    reject("no exported animation", interactive=False)
    button.vrml_animation_button = None
    binding = settings.bindings[1]
    blue = binding.target
    binding.target = button
    reject("no animation exported")
    binding.target = red
    reject("clear Animation Button")
    binding.target = blue
    blue.vrml_animation_toggle = True
    reject("turn off Toggle on Click")
    blue.vrml_animation_trigger = "HOVER"
    reject("change Blue ornament from hover")
    blue.vrml_animation_trigger = "CLICK"
    binding.timer_loop_event = "bounce"
    reject("conflicting types")
    binding.timer_loop_event = ""
    binding.timer_stop_event = "stopBounce"
    binding.timer_loop_event = "repeatBounce"
    controlled = export(path, animation_play_together=True, animation_start_automatically=True)
    assert "AnimationOnLoad" not in controlled and "DEF AnimationClock " not in controlled
    assert re.search(r"CTRItem_Game.stopBounce TO AnimationClock_\d+.set_stopTime", controlled)
    assert re.search(r"CTRItem_Game.repeatBounce TO AnimationClock_\d+.set_loop", controlled)

    blue.vrml_custom_frame_range = True
    blue.vrml_frame_start, blue.vrml_frame_end = 14, 26
    short = export(path)
    assert short.count("cycleInterval 0.5") == 1
    assert short.count("cycleInterval 1.5") == 3
    assert short.count("ROUTE CTRItem_Game.bounce TO ") == 2
    blue.vrml_animation_speed = 2
    blue.vrml_animation_delay = 0.75
    timed = export(path)
    clock = re.search(r"ROUTE CTRItem_Game.bounce TO (AnimationClock_\d+)Delay.request", timed)[1]
    assert re.search(rf"DEF {clock} TimeSensor \{{\s+cycleInterval 0\.25\s", timed)
    assert f"DEF {clock}Wait TimeSensor {{ cycleInterval 0.75" in timed
    assert f"ROUTE CTRItem_Game.stopBounce TO {clock}Delay.cancel" in timed
    assert f"ROUTE CTRItem_Game.stopBounce TO {clock}.set_stopTime" in timed
    assert f"ROUTE CTRItem_Game.repeatBounce TO {clock}.set_loop" in timed
    blue.vrml_animation_speed = 1
    blue.vrml_animation_delay = 0
    blue.vrml_animation_trigger = "LOOP"
    reject("from Loop to Play on Click")
    blue.vrml_animation_trigger = "CLICK"
    blue.vrml_custom_frame_range = False

    # The clickable mesh itself moves, changes color and takes a glow output.
    # Its one sensor should feed the script AND its own normal click clock.
    target = settings.bindings[0].target
    glow = settings.bindings.add()
    glow.kind, glow.target, glow.event = "GLOW", target, "light"
    mat = target.active_material
    for frame, value in [(1, 0), (37, 1)]:
        target.location.x = value
        target.keyframe_insert(data_path="location", frame=frame)
        mat.diffuse_color[0] = value
        mat.keyframe_insert(data_path="diffuse_color", frame=frame)
    mixed = export(path, animation_play_together=True, animation_start_automatically=True,
                   create_wrz=True)
    assert gzip.decompress(path.with_suffix(".wrz").read_bytes()).decode() == mixed
    assert mixed.count("TouchSensor {") == 2
    assert "ROUTE CTRItem_CLICK_1.touchTime TO AnimationClock.set_startTime" in mixed
    assert mixed.count("ROUTE AnimationOnLoad.enterTime TO ") == 1
    assert "TO CTRItem_GLOW_4.set_diffuseColor" in mixed
    assert "TO CTRItem_GLOW_4.set_emissiveColor" in mixed
    assert "DEF CTRItem_GLOW_4 Material" in mixed
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from blender_location_animation_integration_test import TestVRML2MaterialProperties
    sys.path.pop(0)
    bpy.utils.register_class(TestVRML2MaterialProperties)
    bpy.types.Material.vrml2_material = bpy.props.PointerProperty(type=TestVRML2MaterialProperties)
    studio = mat.vrml2_material
    studio.initialized = True
    for frame, value in [(1, 0.0), (37, 1.0)]:
        studio.emissive_color = (value, 0.0, 0.0)
        studio.keyframe_insert(data_path="emissive_color", frame=frame)
    reject("has animated glow")
    del bpy.types.Material.vrml2_material
    bpy.utils.unregister_class(TestVRML2MaterialProperties)


with TemporaryDirectory() as temporary:
    directory = Path(sys.argv[sys.argv.index("--") + 1]) if "--" in sys.argv else Path(temporary)
    directory.mkdir(parents=True, exist_ok=True)
    run(directory, Path(temporary))
print("Animation button and script playback checks passed.")
