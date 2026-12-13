"""Scene bindings and VRML wiring for interactive items."""

import math
import re

EVENT_TYPES = {
    "CLICK": "eventIn SFTime",
    "TIMER": "eventIn SFTime",
    "GLOW": "eventOut SFColor",
    "TEXT": "eventOut MFString",
    "PLAY": "eventOut SFTime",
}
TIMER_OUTPUTS = (
    ("timer_start_event", "eventOut SFTime", "set_startTime"),
    ("timer_stop_event", "eventOut SFTime", "set_stopTime"),
    ("timer_loop_event", "eventOut SFBool", "set_loop"),
)
RESERVED_FIELDS = {"url", "directOutput", "mustEvaluate", "initialize", "shutdown", "eventsProcessed"}

PREFIX = "CTRItem_"


def _declare_event(events, event, declaration, label):
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", event) or event in RESERVED_FIELDS:
        raise ValueError(f"{label} needs a valid, non-reserved script event name")
    if events.setdefault(event, declaration) != declaration:
        raise ValueError(f"CTR script event {event} has conflicting types")


def prepare(scene, mesh_objects, use_selection, use_mesh_modifiers, global_matrix, animations=None):
    """Validate the saved bindings before the exporter opens its output file."""
    import bpy
    from . import export_vrml2 as writer

    settings = scene.vrml_ctr_item
    script = settings.script.as_string() if settings.script else ""
    if not script.strip():
        raise ValueError("Choose a nonempty Game Script in Scene Properties > CTR Interactive Item")
    if script.lstrip().lower().startswith(("javascript:", "ecmascript:", "vrmlscript:")):
        raise ValueError("Enter ECMAScript source without a script URL prefix")
    if not settings.bindings:
        raise ValueError("Add at least one binding in Scene Properties > CTR Interactive Item")

    clicks = {}
    materials = {}
    events = {}
    nodes = []
    depsgraph = bpy.context.evaluated_depsgraph_get() if use_mesh_modifiers else None
    mesh_objects = set(mesh_objects)
    scene_objects = set(scene.objects)
    text_targets = set()
    for index, binding in enumerate(settings.bindings, 1):
        kind = binding.kind
        event = binding.event.strip()
        label = f"CTR binding {index}"
        _declare_event(events, event, EVENT_TYPES[kind], label)
        name = f"{PREFIX}{kind}_{index}"
        obj = binding.target
        transform = None
        nodes.append((binding, name, event, transform))
        if kind == "TIMER":
            if not math.isfinite(binding.interval) or binding.interval <= 0:
                raise ValueError(f"{label} needs a positive timer interval")
            for property_name, declaration, _ in TIMER_OUTPUTS:
                output = getattr(binding, property_name).strip()
                if output:
                    _declare_event(events, output, declaration, label)
            continue
        if kind == "TEXT":
            if obj not in scene_objects or obj.type != "FONT":
                raise ValueError(f"{label} needs a Blender Text object from this scene")
            if use_selection and not obj.select_get():
                raise ValueError(f"{label}: select the Text object to export it")
            if obj in text_targets:
                raise ValueError(f"{label}: assign each Text object to only one display binding")
            text_targets.add(obj)
            transform = writer._decompose_vrml_transform(global_matrix @ obj.matrix_world)
            if transform is None:
                raise ValueError(f"{label}: Text requires positive scale and no shear")
            nodes[-1] = (binding, name, event, transform)
            continue
        if obj not in mesh_objects:
            raise ValueError(f"{label} needs an exported mesh object")
        with writer._control_at_start(scene if animations is not None else None, obj, depsgraph) as mesh_object:
            if not mesh_object.data.polygons:
                raise ValueError(f"{label} needs mesh faces after export modifiers")
            if kind == "GLOW" and (
                len(mesh_object.material_slots) != 1
                or mesh_object.material_slots[0].material is None
            ):
                raise ValueError(f"{label} needs exactly one assigned material")
        if kind == "PLAY":
            if animations is None:
                raise ValueError(f"{label}: turn on Export Animation to use Play Animation")
            animation = animations.get(obj)
            if not animation:
                raise ValueError(
                    f"{label}: no animation exported for {obj.name}. Check the frame range, "
                    "Sample Every and export options"
                )
            if animation.get("trigger") == "SCRIPT":
                raise ValueError(f"{label}: use only one Play Animation binding for {obj.name}")
            if obj.vrml_animation_button:
                raise ValueError(f"{label}: clear Animation Button on {obj.name} to use Play Animation")
            if obj.vrml_animation_toggle:
                raise ValueError(f"{label}: turn off Toggle on Click on {obj.name} to use Play Animation")
            if obj.vrml_animation_trigger in {"HOVER", "HOVER_TOGGLE"}:
                raise ValueError(f"{label}: change {obj.name} from hover to Play on Click to use Play Animation")
            if obj.vrml_animation_trigger == "LOOP":
                raise ValueError(f"{label}: change {obj.name} from Loop to Play on Click to use Play Animation")
            animation["trigger"] = "SCRIPT"
            nodes[-1] = (binding, animation["clock_name"], event, None)
            for prop, declaration, _ in TIMER_OUTPUTS[1:]:
                output = getattr(binding, prop).strip()
                if output:
                    _declare_event(events, output, declaration, label)
            continue
        if kind == "GLOW" and animations and obj in animations:
            animation = animations[obj]
            channels = animation.get("material_channels_by_index", {}).get(0, {})
            if "emissive_color" in channels:
                raise ValueError(
                    f"{label}: {obj.name} has animated glow. Choose either Material Glow "
                    "or Blender emissive color keyframes"
                )
            if channels:
                # Both the interpolators and the script must address the same Material.
                animation["material_names"][0] = name
        targets = clicks if kind == "CLICK" else materials
        if obj in targets:
            raise ValueError(f"{label}: assign each object only once per binding type")
        targets[obj] = name
    return script, events, nodes, clicks, materials


def _quote(value):
    """Escape a VRML string while preserving the script's actual newlines."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _write_text(fw, binding, name, transform, decimal_places):
    from . import export_vrml2 as writer

    status = binding.target.data
    writer._write_transform_start(fw, transform, decimal_places)
    fw("\t\tShape {\n\t\t\tappearance Appearance {\n")
    material = binding.target.active_material
    writer._write_material_node(
        fw,
        writer._material_export_settings(material) if material else {
            "diffuse_color": (0.84, 0.94, 0.99),
            "emissive_color": (0.08, 0.12, 0.16),
        },
        "\t\t\t\t",
        decimal_places,
    )
    fw("\t\t\t}\n")
    fw(f"\t\t\tgeometry DEF {name} Text {{\n")
    lines = " ".join(_quote(line) for line in status.body.split("\n"))
    fw(f"\t\t\t\tstring [ {lines} ]\n")
    horizontal = {"LEFT": "BEGIN", "CENTER": "MIDDLE", "RIGHT": "END"}.get(
        status.align_x, "BEGIN"
    )
    vertical = {
        "TOP_BASELINE": "FIRST", "TOP": "BEGIN", "CENTER": "MIDDLE",
        "BOTTOM": "END", "BOTTOM_BASELINE": "END",
    }.get(status.align_y, "FIRST")
    fw(f'\t\t\t\tfontStyle FontStyle {{ family [ "SANS" ] size {status.size:.9g} '
       f'justify [ "{horizontal}" "{vertical}" ] }}\n')
    if binding.width > 0:
        fw(f"\t\t\t\tmaxExtent {binding.width:.9g}\n")
    fw("\t\t\t}\n\t\t}\n\t]\n}\n")


def write_rig(fw, script, events, nodes, decimal_places):
    for binding, name, _, transform in nodes:
        if binding.kind == "TEXT":
            _write_text(fw, binding, name, transform, decimal_places)
        elif binding.kind == "TIMER":
            loop = "TRUE" if binding.timer_loop else "FALSE"
            # An expired start/stop window keeps the timer idle until a
            # script supplies a new start time. A click timestamp is later
            # than this window, so the same node can start again after a stop.
            initial_times = " startTime 0 stopTime 1" if binding.timer_start_event.strip() else ""
            fw(f"\nDEF {name} TimeSensor {{ cycleInterval {binding.interval:.9g} loop {loop}{initial_times} }}\n")
    game = f"{PREFIX}Game"
    fw(f"\nDEF {game} Script {{\n")
    for event, declaration in events.items():
        fw(f"\t{declaration} {event}\n")
    script_url = _quote("javascript:\n" + script + "\n")
    fw(f"\turl [ {script_url} ]\n}}\n\n")

    for binding, name, event, _ in nodes:
        if binding.kind == "CLICK":
            fw(f"ROUTE {name}.touchTime TO {game}.{event}\n")
        elif binding.kind in {"TIMER", "PLAY"}:
            if binding.kind == "TIMER":
                fw(f"ROUTE {name}.cycleTime TO {game}.{event}\n")
                outputs = TIMER_OUTPUTS
            else:
                if binding.target.vrml_animation_delay:
                    fw(f"ROUTE {game}.{event} TO {name}Delay.request\n")
                    stop = binding.timer_stop_event.strip()
                    if stop:
                        fw(f"ROUTE {game}.{stop} TO {name}Delay.cancel\n")
                else:
                    fw(f"ROUTE {game}.{event} TO {name}.set_startTime\n")
                outputs = TIMER_OUTPUTS[1:]
            for property_name, _, destination in outputs:
                output = getattr(binding, property_name).strip()
                if output:
                    fw(f"ROUTE {game}.{output} TO {name}.{destination}\n")
        elif binding.kind == "GLOW":
            fw(f"ROUTE {game}.{event} TO {name}.set_emissiveColor\n")
        else:
            fw(f"ROUTE {game}.{event} TO {name}.set_string\n")


def write_world_info(fw, title):
    title = _quote(" ".join(title.splitlines()))
    fw(f"\nWorldInfo {{ title {title} }}\n")
