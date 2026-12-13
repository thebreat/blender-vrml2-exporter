# SPDX-License-Identifier: GPL-3.0-or-later
#
# Original VRML2 exporter by Campbell Barton.
# Current extension packaging and compatibility maintenance are provided by
# the maintainer identified in blender_manifest.toml.

"""Blender Extension entry point for the VRML2 exporter."""

_needs_reload = "bpy" in locals()

import importlib
import traceback

import bpy
from bpy.props import (
    BoolProperty,
    CollectionProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy_extras.io_utils import (
    ExportHelper,
    axis_conversion,
    orientation_helper,
    path_reference_mode,
)

from . import export_vrml2, interactive

if _needs_reload:
    export_vrml2 = importlib.reload(export_vrml2)
    interactive = importlib.reload(interactive)


@orientation_helper(axis_forward="Z", axis_up="Y")
class ExportVRML(bpy.types.Operator, ExportHelper):
    """Export mesh objects to a VRML 2.0 file."""

    bl_idname = "export_scene.vrml2"
    bl_label = "Export VRML2"
    bl_description = "Export mesh objects as VRML 2.0 with colors and textures"
    bl_options = {"PRESET"}

    filename_ext = ".wrl"
    filter_glob: StringProperty(default="*.wrl", options={"HIDDEN"})
    export_interactive: BoolProperty(
        name="Export CTR Interactive Item",
        description="Add the click targets, game script, and status text from Scene Properties",
        default=False,
    )

    use_selection: BoolProperty(
        name="Selection Only",
        description="Export selected objects only",
        default=False,
    )

    use_mesh_modifiers: BoolProperty(
        name="Apply Modifiers",
        description="Export the evaluated mesh with modifiers applied",
        default=True,
    )

    export_static_text_as_mesh: BoolProperty(
        name="Export Static Text as Mesh",
        description=(
            "Export Blender lettering as geometry while keeping the source text editable. "
            "CTR Text Display bindings still export as live text"
        ),
        default=False,
    )
    export_normals: BoolProperty(
        name="Export Explicit Normals",
        description="Include Blender shading directions for viewers that render crease angles as flat faces",
        default=False,
    )

    two_sided_faces: BoolProperty(
        name="Two-Sided Faces",
        description=(
            "Show both sides of exported faces; useful for thin or open meshes, "
            "but does not add thickness or repair mesh topology"
        ),
        default=False,
    )

    export_animation: BoolProperty(
        name="Export Animation",
        description=(
            "Export mesh transforms, deformation, materials, and visibility "
            "over the scene range or each mesh's custom frame range"
        ),
        default=False,
    )

    animation_loop: BoolProperty(
        name="Loop Animation",
        description=(
            "Repeat continuously and begin when the WRL opens; when disabled, "
            "click to play once. Buttons, toggles, hover and script triggers override this setting"
        ),
        default=False,
    )

    animation_play_together: BoolProperty(
        name="Play Animations Together",
        description=(
            "Use one shared click-controlled clock so clicking any animated "
            "object starts every exported animation together"
        ),
        default=False,
    )

    animation_start_automatically: BoolProperty(
        name="Start Automatically",
        description=(
            "Play a non-looping animation once when the WRL opens; it can "
            "still be replayed by clicking afterward"
        ),
        default=False,
    )

    animation_frame_step: IntProperty(
        name="Sample Every",
        description="Sample animated location, rotation, and scale every this many Blender frames",
        min=1,
        max=120,
        default=1,
    )

    animation_optimization: EnumProperty(
        name="Animation Optimization",
        description="Reduce animation data in the exported file without editing Blender keyframes",
        items=(
            ("OFF", "Off", "Keep every sample, as in previous versions"),
            ("EXACT", "Exact", "Remove redundant samples without changing the motion described by the exported numbers"),
            ("BALANCED", "Balanced", "Also simplify mesh bending, including IK, within 0.25% of the mesh size"),
            ("SMALL", "Smaller File", "Allow up to 0.5% for mesh bending. Check small details and contact points"),
        ),
        default="OFF",
    )

    geometry_reuse: EnumProperty(
        name="Geometry Reuse",
        description="Choose which mesh objects may share VRML DEF/USE geometry",
        items=(
            (
                "LINKED",
                "Linked Objects Only",
                "Reuse geometry only when Blender objects intentionally share mesh data",
            ),
            (
                "IDENTICAL",
                "All Identical Geometry",
                "Also reuse independent objects whose exported geometry is identical",
            ),
            (
                "OFF",
                "Off",
                "Write every object's geometry separately",
            ),
        ),
        default="LINKED",
    )

    use_color: BoolProperty(
        name="Colors / Materials",
        description="Export the active color attribute or Blender and VRML2 material settings",
        default=True,
    )

    color_type: EnumProperty(
        name="Color Source",
        items=(
            ("VERTEX", "Color Attribute", "Use the active mesh color attribute"),
            (
                "MATERIAL",
                "Material Settings",
                "Use VRML2 Material Studio settings when available, otherwise use material viewport colors",
            ),
        ),
        default="VERTEX",
    )

    use_uv: BoolProperty(
        name="Texture and UVs",
        description="Export the active UV map and a referenced image texture",
        default=True,
    )

    decimal_places: IntProperty(
        name="Decimal Places",
        description=(
            "Round exported numbers to this many decimal places; coordinate "
            "precision is raised automatically when needed to avoid collapsing faces"
        ),
        min=0,
        max=9,
        default=6,
    )

    deduplicate_uvs: BoolProperty(
        name="Deduplicate UV Coordinates",
        description="Write each rounded UV coordinate once and reuse its index",
        default=True,
    )

    include_object_comments: BoolProperty(
        name="Include Object Name Comments",
        description="Write object names as comments to make the WRL easier to inspect",
        default=True,
    )

    compact_output: BoolProperty(
        name="Compact Output",
        description="Remove indentation and blank lines to reduce WRL file size",
        default=False,
    )

    create_wrz: BoolProperty(
        name="Create Compressed WRZ Copy",
        description="Also create a gzip-compressed .wrz file beside the .wrl file",
        default=False,
    )

    global_scale: FloatProperty(
        name="Scale",
        description="Scale exported coordinates",
        min=0.01,
        max=1000.0,
        default=1.0,
    )

    path_mode: path_reference_mode

    @classmethod
    def poll(cls, context):
        scene = getattr(context, "scene", None)
        return scene is not None and any(obj.type in {"MESH", "FONT"} for obj in scene.objects)

    def execute(self, context):
        from mathutils import Matrix

        keywords = self.as_keywords(
            ignore=(
                "axis_forward",
                "axis_up",
                "global_scale",
                "check_existing",
                "filter_glob",
            )
        )

        global_matrix = (
            axis_conversion(
                to_forward=self.axis_forward,
                to_up=self.axis_up,
            ).to_4x4()
            @ Matrix.Scale(self.global_scale, 4)
        )
        keywords["global_matrix"] = global_matrix

        self.filepath = bpy.path.ensure_ext(self.filepath, self.filename_ext)

        try:
            return export_vrml2.save(self, context, **keywords)
        except Exception as exc:  # Blender should show a useful error instead of failing silently.
            self.report({"ERROR"}, f"VRML2 export failed: {exc}")
            traceback.print_exc()
            return {"CANCELLED"}

    def draw(self, context):
        del context
        layout = self.layout

        layout.prop(self, "use_selection")
        layout.prop(self, "use_mesh_modifiers")
        layout.prop(self, "export_static_text_as_mesh")
        layout.prop(self, "two_sided_faces")
        layout.prop(self, "export_normals")
        layout.prop(self, "geometry_reuse")

        row = layout.row(align=True)
        row.prop(self, "use_uv")
        row.prop(self, "use_color")

        uv_row = layout.row()
        uv_row.active = self.use_uv
        uv_row.prop(self, "deduplicate_uvs")

        row = layout.row()
        row.active = self.use_color
        row.prop(self, "color_type")

        layout.separator()
        layout.label(text="Animation (Alpha)")
        layout.prop(self, "export_animation")

        animation_row = layout.row(align=True)
        animation_row.active = self.export_animation
        animation_row.prop(self, "animation_loop")
        animation_row.prop(self, "animation_frame_step")
        if self.export_animation:
            layout.prop(self, "animation_optimization")

        together_row = layout.row()
        together_row.active = self.export_animation and not self.animation_loop
        together_row.prop(self, "animation_play_together")

        automatic_row = layout.row()
        automatic_row.active = self.export_animation and not self.animation_loop
        automatic_row.prop(self, "animation_start_automatically")

        frame_range_row = layout.row()
        frame_range_row.active = self.export_animation
        frame_range_row.label(text="Uses scene frames unless overridden per mesh")
        if self.export_animation:
            layout.label(text="Triggers and ranges: Object Properties > VRML2 Export")

        layout.separator()
        layout.prop(self, "export_interactive")
        if self.export_interactive:
            layout.label(text="Set up bindings in Scene Properties")

        layout.separator()
        layout.prop(self, "axis_forward")
        layout.prop(self, "axis_up")
        layout.prop(self, "global_scale")
        layout.prop(self, "path_mode")

        layout.separator()
        layout.label(text="File Size")
        layout.prop(self, "decimal_places")
        layout.prop(self, "include_object_comments")
        layout.prop(self, "compact_output")
        layout.prop(self, "create_wrz")


def menu_func_export(self, context):
    del context
    self.layout.operator(ExportVRML.bl_idname, text="VRML2 (.wrl)")


class VRMLCTRBinding(bpy.types.PropertyGroup):
    def _target(self, obj):
        return obj.type == ("FONT" if self.kind == "TEXT" else "MESH")

    kind: EnumProperty(name="Binding Type", items=(
        ("CLICK", "Click Target", "Send the object's click time to a script function"),
        ("TIMER", "Timer", "Send each clock cycle time to a script function"),
        ("GLOW", "Material Glow", "Drive a mesh material's emissive color from the script"),
        ("TEXT", "Text Display", "Drive a Blender Text object's display string from the script"),
        ("PLAY", "Play Animation", "Send a time from the script to start this mesh's Blender animation"),
    ))
    event: StringProperty(name="Script Event", description="Name of the script function or output")
    target: PointerProperty(name="Object", type=bpy.types.Object, poll=_target)
    interval: FloatProperty(name="Interval (Seconds)", default=0.7, min=0.001)
    timer_loop: BoolProperty(
        name="Loop",
        description="Repeat each cycle until the timer stops",
        default=True,
    )
    timer_start_event: StringProperty(
        name="Start Output",
        description="Optional SFTime script output for starting this timer. Leave blank for normal VRML startup",
    )
    timer_stop_event: StringProperty(
        name="Stop Output",
        description="Optional script output: send a later time to stop the timer or animation",
    )
    timer_loop_event: StringProperty(
        name="Loop Output",
        description="Optional script output: send true or false to change whether playback repeats",
    )
    width: FloatProperty(name="Maximum Width", default=0.0, min=0.0,
                         description="Maximum width in text-local units (0 means unlimited)")


class VRMLCTRItemSettings(bpy.types.PropertyGroup):
    script: PointerProperty(name="Game Script", type=bpy.types.Text)
    bindings: CollectionProperty(type=VRMLCTRBinding)


class VRML_OT_ctr_binding(bpy.types.Operator):
    bl_idname = "scene.vrml_ctr_binding"
    bl_label = "Edit CTR Bindings"
    bl_options = {"UNDO", "INTERNAL"}

    index: IntProperty(default=-1, options={"HIDDEN"})

    def execute(self, context):
        bindings = context.scene.vrml_ctr_item.bindings
        if self.index == -1:
            bindings.add()
        elif 0 <= self.index < len(bindings):
            bindings.remove(self.index)
        else:
            return {"CANCELLED"}
        return {"FINISHED"}


class VRML_PT_ctr_item(bpy.types.Panel):
    bl_label = "CTR Interactive Item"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "scene"

    def draw(self, context):
        settings = context.scene.vrml_ctr_item
        self.layout.prop(settings, "script")
        for index, binding in enumerate(settings.bindings):
            box = self.layout.box()
            row = box.row(align=True)
            row.prop(binding, "kind", text="")
            row.operator("scene.vrml_ctr_binding", text="", icon="X").index = index
            box.prop(binding, "event", text="Start Output" if binding.kind == "PLAY" else "Script Event")
            if binding.kind == "TIMER":
                box.prop(binding, "interval")
                box.prop(binding, "timer_loop")
                box.prop(binding, "timer_start_event")
                box.prop(binding, "timer_stop_event")
                box.prop(binding, "timer_loop_event")
            else:
                box.prop(binding, "target")
                if binding.kind == "TEXT":
                    box.prop(binding, "width")
                elif binding.kind == "PLAY":
                    box.prop(binding, "timer_stop_event")
                    box.prop(binding, "timer_loop_event")
                    box.label(text="Enable Export Animation and CTR on export")
        self.layout.operator("scene.vrml_ctr_binding", text="Add Binding", icon="ADD").index = -1


class VRML_PT_object_export(bpy.types.Panel):
    bl_label = "VRML2 Export"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "object"

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.type in {"MESH", "FONT"}

    def draw(self, context):
        self.layout.prop(context.object, "vrml_two_sided_faces")
        if context.object.type == "MESH":
            self.layout.prop(context.object, "vrml_animation_trigger")
            if context.object.vrml_animation_trigger != "LOOP" or context.object.vrml_animation_button:
                self.layout.prop(context.object, "vrml_animation_button")
            self.layout.prop(context.object, "vrml_animation_speed")
            self.layout.prop(context.object, "vrml_animation_delay")
            self.layout.prop(context.object, "vrml_custom_frame_range")
            if context.object.vrml_custom_frame_range:
                row = self.layout.row(align=True)
                row.prop(context.object, "vrml_frame_start")
                row.prop(context.object, "vrml_frame_end")
                if context.object.vrml_frame_end <= context.object.vrml_frame_start:
                    self.layout.label(text="End must be after Start", icon="ERROR")


# Keep reading the original toggle property so existing .blend files work
# without a load handler, file migration or resave. Enum callbacks use numbers.
_TRIGGERS = (
    ("CLICK", "Play on Click", "Normal playback: click to play once unless the export settings start it automatically", 0),
    ("TOGGLE", "Toggle on Click", "Click to play forward, then click again after it finishes to play backward", 1),
    ("HOVER", "Play on Hover", "Play once when the pointer enters. Leaving does not interrupt playback", 2),
    ("HOVER_TOGGLE", "Toggle on Hover", "Play forward while pointing at the target and reverse when the pointer leaves", 3),
    ("LOOP", "Loop", "Start on load and repeat this mesh's animation independently of the export settings", 4),
)


def _get_animation_trigger(obj):
    return 1 if obj.vrml_animation_toggle else obj.vrml_trigger_mode


def _set_animation_trigger(obj, value):
    obj.vrml_animation_toggle = value == 1
    obj.vrml_trigger_mode = 0 if value == 1 else value


classes = (
    ExportVRML, VRMLCTRBinding, VRMLCTRItemSettings, VRML_OT_ctr_binding,
    VRML_PT_ctr_item, VRML_PT_object_export,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.vrml_ctr_item = PointerProperty(type=VRMLCTRItemSettings)
    bpy.types.Object.vrml_animation_button = PointerProperty(
        name="Animation Button",
        description=(
            "Optional: pick a separate mesh to click or hover over. "
            "This overrides automatic, loop and play-together settings for this mesh. "
            "Leave empty to use the animated mesh itself"
        ),
        type=bpy.types.Object,
        poll=lambda obj, target: target.type == "MESH" and target != obj,
    )
    bpy.types.Object.vrml_animation_toggle = BoolProperty(
        name="Toggle on Click",
        default=False, options={"HIDDEN"},
    )
    bpy.types.Object.vrml_trigger_mode = IntProperty(
        min=0, max=4, default=0, options={"HIDDEN"},
    )
    bpy.types.Object.vrml_animation_trigger = EnumProperty(
        name="Animation Trigger", items=_TRIGGERS, options=set(),
        get=_get_animation_trigger, set=_set_animation_trigger,
    )
    bpy.types.Object.vrml_custom_frame_range = BoolProperty(
        name="Custom Frame Range", default=False, options=set(),
        description="Export just this mesh's chosen frames, beginning at the Start pose",
    )
    bpy.types.Object.vrml_animation_speed = FloatProperty(
        name="Playback Speed", default=1.0, min=0.01, max=100.0,
        soft_min=0.1, soft_max=4.0, precision=2, options=set(),
        description="1 matches Blender, 2 plays twice as fast, 0.5 plays at half speed. Does not change keyframes",
    )
    bpy.types.Object.vrml_animation_delay = FloatProperty(
        name="Start Delay (Seconds)", default=0.0, min=0.0, max=3600.0,
        soft_max=10.0, precision=3, options=set(),
        description="Wait after the trigger before moving. Loops wait only once. Toggle on Hover waits for the pointer to stay over the target",
    )
    bpy.types.Object.vrml_frame_start = IntProperty(
        name="Start", default=1, min=0, max=1048574, options=set(),
        description="First frame and initial pose in the viewer",
    )
    bpy.types.Object.vrml_frame_end = IntProperty(
        name="End", default=25, min=0, max=1048574, options=set(),
        description="Last frame to include, even when sampling every few frames",
    )
    bpy.types.Object.vrml_two_sided_faces = BoolProperty(
        name="Two-Sided Faces",
        description=(
            "Show both sides of this object's exported geometry, even when "
            "the scene-wide Two-Sided Faces export option is off"
        ),
        default=False,
    )
    bpy.types.TOPBAR_MT_file_export.append(menu_func_export)


def unregister():
    bpy.types.TOPBAR_MT_file_export.remove(menu_func_export)
    del bpy.types.Scene.vrml_ctr_item
    del bpy.types.Object.vrml_animation_button
    del bpy.types.Object.vrml_animation_trigger
    del bpy.types.Object.vrml_animation_speed
    del bpy.types.Object.vrml_animation_delay
    del bpy.types.Object.vrml_custom_frame_range
    del bpy.types.Object.vrml_frame_start
    del bpy.types.Object.vrml_frame_end
    del bpy.types.Object.vrml_trigger_mode
    del bpy.types.Object.vrml_animation_toggle
    del bpy.types.Object.vrml_two_sided_faces
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
