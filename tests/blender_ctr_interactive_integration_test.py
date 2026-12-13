"""Run with Blender --background --python-exit-code 1 --python this_file.

After --, supply the North Pole Signal prototype ZIP and an output directory.
"""

import importlib.util
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import bpy


source = Path(__file__).resolve().parents[1] / "__init__.py"
spec = importlib.util.spec_from_file_location("vrml_ctr_test", source)
addon = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = addon
spec.loader.exec_module(addon)
addon.register()

archive, destination = map(Path, sys.argv[sys.argv.index("--") + 1:])
destination.mkdir(parents=True, exist_ok=True)

with ZipFile(archive) as prototype, TemporaryDirectory() as temporary:
    starter = prototype.extract("north-pole-signal-starter.blend", temporary)
    playable = prototype.read("north-pole-signal.edit.wrl").decode("utf-8")
    bpy.ops.wm.open_mainfile(filepath=starter, use_scripts=False)

scene = bpy.context.scene
scene.name = "North Pole Signal"
settings = scene.vrml_ctr_item


def find_object(prefix):
    return next(obj for obj in scene.objects if obj.name.startswith(prefix))


def bind(kind, event, target=None):
    binding = settings.bindings.add()
    binding.kind = kind
    binding.event = event
    binding.target = target
    return binding


bind("CLICK", "startGame", find_object("START BUTTON"))
for color in ("Red", "Green", "Blue", "Gold"):
    ornament = find_object(color.upper())
    bind("CLICK", "press" + color, ornament)
    bind("GLOW", color.lower() + "Glow", ornament)
bind("TIMER", "pulse")
status = find_object("STATUS PLACEHOLDER")
status.name = "STATUS - CTR readout"
bind("TEXT", "message", status).width = 1.75
settings.script = bpy.data.texts.new("North Pole Signal.js")
settings.script.use_fake_user = True

# The prototype declares these values as VRML Script fields. Put the game
# state in ECMAScript so authors can edit both state and rules in Blender.
state = """var mode = 0;
var roundLength = 2;
var showIndex = 0;
var guessIndex = 0;
var pauseTicks = 0;
var showingLight = false;
var pattern = [0, 1, 2, 3, 0, 1];

"""
script = re.search(r'url "javascript:(.*?)"\s*\}', playable, re.S)[1].strip()
settings.script.write(state + script + "\n")

bpy.ops.object.select_all(action="DESELECT")
bpy.context.view_layer.update()
if bpy.context.screen:
    for area in bpy.context.screen.areas:
        if area.type == "PROPERTIES":
            area.spaces.active.context = "SCENE"

blend = destination / "north-pole-signal-interactive.blend"
bpy.context.preferences.filepaths.save_version = 0
assert bpy.ops.wm.save_as_mainfile(filepath=str(blend)) == {"FINISHED"}
assert bpy.ops.wm.open_mainfile(filepath=str(blend), use_scripts=False) == {"FINISHED"}
settings = bpy.context.scene.vrml_ctr_item
assert settings.script.as_string().startswith(state)
assert len(settings.bindings) == 11
red = settings.bindings[1].target
status = settings.bindings[10].target
assert red.type == "MESH" and status.type == "FONT"


def export(path, interactive, **options):
    assert bpy.ops.export_scene.vrml2(
        filepath=str(path), export_interactive=interactive, compact_output=True,
        use_color=True, color_type="MATERIAL", axis_forward="-Z", **options
    ) == {"FINISHED"}
    return path.read_text()


static_labels = [obj for obj in bpy.context.scene.objects if obj.type == "FONT" and obj != status]
assert len(static_labels) == 3
result = export(
    destination / "north-pole-signal-playable.wrl", True,
    create_wrz=True, export_static_text_as_mesh=True,
)
assert result.count("TouchSensor {") == 5
assert result.count("ROUTE ") == 11
assert "TimeSensor { cycleInterval 0.699999988 loop TRUE }" in result
assert result.count("DEF CTRItem_TEXT_11 Text") == 1
assert f"# Object: {status.name!r}" not in result
for label in static_labels:
    block = result.split(f"# Object: {label.name!r}\n", 1)[1].split("# Object:", 1)[0]
    assert "IndexedFaceSet {" in block and label.type == "FONT"
for index, binding in enumerate(settings.bindings, 1):
    name = f"CTRItem_{binding.kind}_{index}"
    if binding.kind == "CLICK":
        assert f"ROUTE {name}.touchTime TO CTRItem_Game.{binding.event}" in result
    elif binding.kind == "GLOW":
        assert f"material DEF {name} Material" in result
        assert f"ROUTE CTRItem_Game.{binding.event} TO {name}.set_emissiveColor" in result
assert "function startGame(t)" in result

with TemporaryDirectory() as temporary:
    ordinary = export(Path(temporary) / "ordinary.wrl", False)
    assert "CTRItem_" not in ordinary and "TouchSensor" not in ordinary
    assert all(f"# Object: {label.name!r}" not in ordinary for label in static_labels)

    # Selection-only, text-only export also works without Apply Modifiers.
    static_labels[0].select_set(True)
    text_only = export(
        Path(temporary) / "text-only.wrl", False, use_selection=True,
        use_mesh_modifiers=False, export_static_text_as_mesh=True,
    )
    assert text_only.count("IndexedFaceSet {") == 1
    assert f"# Object: {static_labels[0].name!r}" in text_only
    assert static_labels[0].type == "FONT" and static_labels[0].select_get()
    static_labels[0].select_set(False)
    red.name = "Renamed red ornament"
    red.location.x += 0.5
    status.location.z += 0.125
    settings.script.write('function edited() { return "a\\\\b"; }\n')
    bpy.context.view_layer.update()
    edited = export(Path(temporary) / "edited.wrl", True)
    assert "Renamed red ornament" in edited
    from vrml_ctr_test.interactive import _quote

    assert _quote("javascript:\n" + settings.script.as_string() + "\n") in edited
    original_mesh = result.split("DEF CTRItem_CLICK_2", 1)[1].split("DEF CTRItem_CLICK_4", 1)[0]
    edited_mesh = edited.split("DEF CTRItem_CLICK_2", 1)[1].split("DEF CTRItem_CLICK_4", 1)[0]
    assert original_mesh.split("point [", 1)[1] != edited_mesh.split("point [", 1)[1]
    assert "translation 0 0.795 0.223" in edited
    assert edited.count("ROUTE ") == 11

    timer = settings.bindings[9]
    timer.timer_loop = False
    timer.timer_start_event = "playFrom"
    timer.timer_stop_event = "haltAt"
    timer.timer_loop_event = "repeatGame"
    second_timer = bind("TIMER", "otherPulse")
    second_timer.interval = 2.0
    controlled = export(Path(temporary) / "controlled-clock.wrl", True)
    assert "TimeSensor { cycleInterval 0.699999988 loop FALSE startTime 0 stopTime 1 }" in controlled
    for type_name, event, field in (
        ("SFTime", "playFrom", "set_startTime"),
        ("SFTime", "haltAt", "set_stopTime"),
        ("SFBool", "repeatGame", "set_loop"),
    ):
        assert f"eventOut {type_name} {event}" in controlled
        assert f"ROUTE CTRItem_Game.{event} TO CTRItem_TIMER_10.{field}" in controlled
    assert "DEF CTRItem_TIMER_12 TimeSensor { cycleInterval 2 loop TRUE }" in controlled
    assert controlled.count("ROUTE ") == 15

    second_timer.timer_loop_event = "playFrom"
    bad_path = Path(temporary) / "conflicting-events.wrl"
    try:
        export(bad_path, True)
    except RuntimeError as error:
        assert "CTR script event playFrom has conflicting types" in str(error)
    else:
        raise AssertionError("Conflicting Script output types should fail")
    assert not bad_path.exists()

    # A different item has two buttons, its own event names, and no clocks
    # or glow bindings. Drive two independent readouts with the same output.
    second_button = settings.bindings[0].target
    second_status = status.copy()
    bpy.context.scene.collection.objects.link(second_status)
    settings.bindings.clear()
    bind("CLICK", "advance", red)
    bind("CLICK", "resetCounter", second_button)
    bind("TEXT", "counterChanged", status)
    bind("TEXT", "counterChanged", second_status)
    settings.script.clear()
    settings.script.write(
        "var count = 0;\n"
        "function advance(t) { counterChanged = new MFString(String(++count)); }\n"
        "function resetCounter(t) { count = 0; counterChanged = new MFString('0'); }\n"
    )
    counter = export(destination / "two-button-counter.wrl", True)
    assert counter.count("TouchSensor {") == 2 and "TimeSensor {" not in counter
    assert "startGame" not in counter and "pressRed" not in counter
    assert counter.count("eventOut MFString counterChanged") == 1
    assert counter.count("ROUTE CTRItem_Game.counterChanged TO") == 2
    assert counter.count("ROUTE ") == 4

print("CTR interactive Blender export, persistence, and re-export passed.")
