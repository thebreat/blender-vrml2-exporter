from __future__ import annotations

import gzip
import io
import importlib.util
import math
import os
import stat
import sys
import tempfile
import types
from pathlib import Path

SOURCE = Path(os.environ.get('VRML2_SOURCE', Path(__file__).resolve().parents[1]))

# Importing the exporter would otherwise leave __pycache__ directories in the
# checkout, which has no .gitignore entry for them by design.
sys.dont_write_bytecode = True


# Minimal module stubs for importing the extension outside Blender.
bpy = types.ModuleType('bpy')
bpy.data = types.SimpleNamespace(filepath='/tmp/project/example.blend')
def _stub_abspath(path, start=None, library=None):
    """Resolve Blender's '//' blend-relative prefix the way bpy.path.abspath does."""
    del library
    if path.startswith('//'):
        base = start if start is not None else os.path.dirname(bpy.data.filepath)
        return os.path.join(base, path[2:])
    return path


bpy.path = types.SimpleNamespace(
    abspath=_stub_abspath,
    ensure_ext=lambda path, ext: path if path.endswith(ext) else path + ext,
)
bpy.utils = types.SimpleNamespace(register_class=lambda cls: None, unregister_class=lambda cls: None)

class Operator:
    def report(self, levels, message):
        self.last_report = (levels, message)

class ExportMenu:
    @staticmethod
    def append(callback):
        return None

    @staticmethod
    def remove(callback):
        return None

bpy.types = types.SimpleNamespace(
    Operator=Operator, Panel=object, PropertyGroup=object, Object=object,
    Text=object, TOPBAR_MT_file_export=ExportMenu,
)

bpy_props = types.ModuleType('bpy.props')
for prop_name in (
    'BoolProperty',
    'CollectionProperty',
    'EnumProperty',
    'FloatProperty',
    'IntProperty',
    'PointerProperty',
    'StringProperty',
):
    setattr(bpy_props, prop_name, lambda **kwargs: kwargs)

bpy_extras = types.ModuleType('bpy_extras')
io_utils = types.ModuleType('bpy_extras.io_utils')

class ExportHelper:
    pass

def orientation_helper(**kwargs):
    return lambda cls: cls

class AxisConversion:
    def to_4x4(self):
        return self

io_utils.ExportHelper = ExportHelper
io_utils.orientation_helper = orientation_helper
io_utils.path_reference_mode = object()
io_utils.axis_conversion = lambda **kwargs: AxisConversion()
io_utils.path_reference = lambda *args, **kwargs: args[0]
io_utils.path_reference_copy = lambda copy_set: None
bpy_extras.io_utils = io_utils

bmesh = types.ModuleType('bmesh')

sys.modules.update({
    'bpy': bpy,
    'bpy.props': bpy_props,
    'bpy_extras': bpy_extras,
    'bpy_extras.io_utils': io_utils,
    'bmesh': bmesh,
})

# Import the package entry point.
spec = importlib.util.spec_from_file_location(
    'io_scene_vrml2_export',
    SOURCE / '__init__.py',
    submodule_search_locations=[str(SOURCE)],
)
package = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = package
spec.loader.exec_module(package)
assert package.ExportVRML.bl_idname == 'export_scene.vrml2'
assert package.ExportVRML.filename_ext == '.wrl'
assert package.ExportVRML.__annotations__['geometry_reuse']['default'] == 'LINKED'
assert package.ExportVRML.__annotations__['two_sided_faces']['default'] is False
assert package.ExportVRML.__annotations__['export_static_text_as_mesh']['default'] is False
assert package.ExportVRML.__annotations__['export_animation']['default'] is False
assert package.ExportVRML.__annotations__['animation_loop']['default'] is False
assert package.ExportVRML.__annotations__['animation_play_together']['default'] is False
assert package.ExportVRML.__annotations__['animation_start_automatically']['default'] is False
assert package.ExportVRML.__annotations__['animation_frame_step']['default'] == 1
assert package.ExportVRML.__annotations__['animation_optimization']['default'] == 'OFF'
assert package.ExportVRML.__annotations__['decimal_places']['default'] == 6
assert package.ExportVRML.__annotations__['deduplicate_uvs']['default'] is True
assert package.ExportVRML.__annotations__['include_object_comments']['default'] is True
assert package.ExportVRML.__annotations__['compact_output']['default'] is False
assert package.ExportVRML.__annotations__['create_wrz']['default'] is False

# Import the writer.
writer_spec = importlib.util.spec_from_file_location(
    'io_scene_vrml2_export.export_vrml2',
    SOURCE / 'export_vrml2.py',
)
writer = importlib.util.module_from_spec(writer_spec)
sys.modules[writer_spec.name] = writer
writer_spec.loader.exec_module(writer)
assert writer._vrml_quote(r'C:\textures\a "quoted" file.png') == '"C:/textures/a \\"quoted\\" file.png"'
assert writer._format_float(10.0, 0) == '10'
assert writer._format_float(-0.0001, 3) == '0'
assert writer._format_float(1.23456, 3) == '1.235'
assert writer._animation_frames(1, 25, 12) == (1, 13, 25)
assert writer._animation_frames(1, 24, 10) == (1, 11, 21, 24)

# Printed times can be uneven when the last frame is not a multiple of the step.
assert writer._exact_keys([0, 4, 8, 10], [(0,), (4,), (8,), (10,)]) == [0, 3]
assert writer._exact_keys([0, 4, 8, 10], [(0,), (4,), (8,), (12,)]) == [0, 2, 3]
assert writer._exact_keys([0, 1, 2], [(0,), (1,), (2,)], holds_only=True) == [0, 1, 2]
assert list(writer._exact_keys([0, 0, 1], [(0,), (0,), (0,)])) == [0, 1, 2]


def moving_points(xs):
    return [(x, 0, 0, 10, 0, 0) for x in xs]


for mode in ('EXACT', 'BALANCED', 'SMALL'):
    points = {0: moving_points([0, 1, 2, 3, 4]), 1: moving_points([0, 1, 2, 1, 0])}
    assert writer._mesh_keys(range(5), points, {0: 6, 1: 6}, mode) == [0, 2, 4]
    points = {0: moving_points([0, 1, 1, 1, 2])}
    assert writer._mesh_keys(range(5), points, {0: 6}, mode) == [0, 1, 3, 4]
    points = {0: moving_points([0, .0001, 0])}
    assert writer._mesh_keys(range(3), points, {0: 6}, mode) == [0, 1, 2]

animation_buffer = io.StringIO()
writer._write_transform_animations(
    animation_buffer.write,
    [
        {
            'transform_name': 'AnimatedTransform_1',
            'location_interpolator_name': 'LocationInterpolator_1',
            'rotation_interpolator_name': 'RotationInterpolator_1',
            'scale_interpolator_name': 'ScaleInterpolator_1',
            'touch_name': 'AnimationTouch_1',
            'fractions': (0.0, 0.5, 1.0),
            'translation_deltas': (
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (2.0, 0.0, 0.0),
            ),
            'rotation_deltas': (
                (0.0, 0.0, 1.0, 0.0),
                (0.0, 0.0, 1.0, math.pi / 4.0),
                (0.0, 0.0, 1.0, math.pi / 2.0),
            ),
            'scale_ratios': (
                (1.0, 1.0, 1.0),
                (1.5, 0.75, 1.25),
                (2.0, 0.5, 1.5),
            ),
            'coordinate_name': 'AnimatedCoordinates_1',
            'coordinate_interpolator_name': 'CoordinateInterpolator_1',
            'coordinate_values': (
                (0.0, 0.0, 0.0),
                (0.0, 0.0, 0.5),
                (0.0, 0.0, 1.0),
            ),
            'has_translation': True,
            'has_rotation': True,
            'has_scale': True,
            'has_coordinates': True,
        }
    ],
    1.0,
    False,
    3,
)
animation_content = animation_buffer.getvalue()
assert 'DEF AnimationClock_1 TimeSensor {' in animation_content
assert 'cycleInterval 1' in animation_content
assert '\tloop FALSE' in animation_content
assert '\tstartTime -1' in animation_content
assert '\tkey [ 0 0.5 1 ]' in animation_content
assert '\tkeyValue [ 0 0 0 1 0 0 2 0 0 ]' in animation_content
assert (
    'ROUTE AnimationClock_1.fraction_changed TO LocationInterpolator_1.set_fraction'
    in animation_content
)
assert (
    'ROUTE LocationInterpolator_1.value_changed TO '
    'AnimatedTransform_1.set_translation'
    in animation_content
)
assert 'DEF RotationInterpolator_1 OrientationInterpolator {' in animation_content
assert 'keyValue [ 0 0 1 0 0 0 1 0.785 0 0 1 1.571 ]' in animation_content
assert (
    'ROUTE AnimationClock_1.fraction_changed TO RotationInterpolator_1.set_fraction'
    in animation_content
)
assert (
    'ROUTE RotationInterpolator_1.value_changed TO '
    'AnimatedTransform_1.set_rotation'
    in animation_content
)
assert 'DEF ScaleInterpolator_1 PositionInterpolator {' in animation_content
assert 'keyValue [ 1 1 1 1.5 0.75 1.25 2 0.5 1.5 ]' in animation_content
assert (
    'ROUTE ScaleInterpolator_1.value_changed TO AnimatedTransform_1.set_scale'
    in animation_content
)
assert 'DEF CoordinateInterpolator_1 CoordinateInterpolator {' in animation_content
assert (
    'ROUTE CoordinateInterpolator_1.value_changed TO AnimatedCoordinates_1.set_point'
    in animation_content
)
assert (
    'ROUTE AnimationTouch_1.touchTime TO AnimationClock_1.set_startTime'
    in animation_content
)
assert animation_content.count(
    'ROUTE AnimationTouch_1.touchTime TO AnimationClock_1.set_startTime'
) == 1

# Shared click playback uses one stopped clock. Every animated object's touch
# sensor can start that clock, so the animations remain synchronized.
shared_animations = []
for index in (1, 2):
    shared_animations.append(
        {
            'transform_name': f'AnimatedTransform_{index}',
            'location_interpolator_name': f'LocationInterpolator_{index}',
            'touch_name': f'AnimationTouch_{index}',
            'fractions': (0.0, 1.0),
            'translation_deltas': ((0.0, 0.0, 0.0), (float(index), 0.0, 0.0)),
            'has_translation': True,
            'has_rotation': False,
            'has_scale': False,
            'has_coordinates': False,
        }
    )
shared_animation_buffer = io.StringIO()
writer._write_transform_animations(
    shared_animation_buffer.write,
    shared_animations,
    1.0,
    False,
    3,
    True,
)
shared_animation_content = shared_animation_buffer.getvalue()
assert shared_animation_content.count('DEF AnimationClock TimeSensor {') == 1
assert 'AnimationClock_1' not in shared_animation_content
assert '\tloop FALSE' in shared_animation_content
assert '\tstartTime -1' in shared_animation_content
assert (
    'ROUTE AnimationTouch_1.touchTime TO AnimationClock.set_startTime'
    in shared_animation_content
)
assert (
    'ROUTE AnimationTouch_2.touchTime TO AnimationClock.set_startTime'
    in shared_animation_content
)
assert shared_animation_content.count(
    'ROUTE AnimationClock.fraction_changed TO LocationInterpolator_'
) == 2

# Automatic one-shot playback uses the actual world-entry time and retains
# click routes so the animation can be replayed after it finishes.
automatic_animation_buffer = io.StringIO()
writer._write_transform_animations(
    automatic_animation_buffer.write,
    shared_animations,
    1.0,
    False,
    3,
    False,
    True,
)
automatic_animation_content = automatic_animation_buffer.getvalue()
assert automatic_animation_content.count('DEF AnimationOnLoad ProximitySensor {') == 1
assert automatic_animation_content.count('\tstartTime -1') == 2
assert '\tstartTime 0' not in automatic_animation_content
for index in (1, 2):
    assert (
        f'ROUTE AnimationOnLoad.enterTime TO AnimationClock_{index}.set_startTime'
        in automatic_animation_content
    )
assert (
    'ROUTE AnimationTouch_1.touchTime TO AnimationClock_1.set_startTime'
    in automatic_animation_content
)
assert (
    'ROUTE AnimationTouch_2.touchTime TO AnimationClock_2.set_startTime'
    in automatic_animation_content
)
shared_automatic_buffer = io.StringIO()
writer._write_transform_animations(
    shared_automatic_buffer.write,
    shared_animations,
    1.0,
    False,
    3,
    True,
    True,
)
shared_automatic_content = shared_automatic_buffer.getvalue()
assert shared_automatic_content.count('DEF AnimationOnLoad ProximitySensor {') == 1
assert shared_automatic_content.count('DEF AnimationClock TimeSensor {') == 1
assert shared_automatic_content.count(
    'ROUTE AnimationOnLoad.enterTime TO AnimationClock.set_startTime'
) == 1
assert writer._animation_decimal_places(
    ((0.0, 0.0, 0.0), (0.4, 0.0, 0.0), (0.8, 0.0, 0.0)),
    0,
) == 1
assert writer._rotation_animation_decimal_places(
    (
        (0.0, 0.0, 1.0, 0.0),
        (1.0, 0.0, 0.0, 0.004),
        (1.0, 0.0, 0.0, 0.008),
    ),
    0,
) == 3
assert writer._scale_animation_decimal_places(
    ((1.0, 1.0, 1.0), (0.004, 1.0, 1.0), (0.008, 1.0, 1.0)),
    0,
) == 3


class FakeMaterial(dict):
    def __init__(self, diffuse_color, **values):
        super().__init__(values)
        self.diffuse_color = diffuse_color


studio_material = FakeMaterial(
    (0.9, 0.9, 0.9, 1.0),
    vrml2_initialized=True,
    vrml2_enabled=True,
    vrml2_diffuseColor=(0.1, 0.2, 0.3),
    vrml2_emissiveColor=(0.01, 0.02, 0.03),
    vrml2_specularColor=(0.4, 0.5, 0.6),
    vrml2_ambientIntensity=0.25,
    vrml2_shininess=0.7,
    vrml2_transparency=0.4,
)
studio_settings = writer._material_export_settings(studio_material)
assert studio_settings == {
    'diffuse_color': (0.1, 0.2, 0.3),
    'emissive_color': (0.01, 0.02, 0.03),
    'specular_color': (0.4, 0.5, 0.6),
    'ambient_intensity': 0.25,
    'shininess': 0.7,
    'transparency': 0.4,
}

disabled_studio_material = FakeMaterial(
    (0.75, 0.5, 0.25, 1.0),
    vrml2_initialized=True,
    vrml2_enabled=False,
    vrml2_diffuseColor=(0.1, 0.2, 0.3),
)
assert writer._material_export_settings(disabled_studio_material) == {
    'diffuse_color': (0.75, 0.5, 0.25),
}


class NodesModifier(dict):
    def __init__(self, angle, *, show_viewport=True):
        super().__init__(AngleSocket=angle)
        self.type = 'NODES'
        self.name = 'Smooth by Angle'
        self.show_viewport = show_viewport
        angle_socket = types.SimpleNamespace(
            item_type='SOCKET',
            in_out='INPUT',
            name='Angle',
            identifier='AngleSocket',
        )
        self.node_group = types.SimpleNamespace(
            name='Smooth by Angle',
            interface=types.SimpleNamespace(items_tree=[angle_socket]),
        )


class Blender52NodesModifier:
    def __init__(self, angle):
        self.type = 'NODES'
        self.name = 'Smooth by Angle'
        self.show_viewport = True
        angle_socket = types.SimpleNamespace(
            item_type='SOCKET',
            in_out='INPUT',
            name='Angle',
            identifier='Input_1',
        )
        self.node_group = types.SimpleNamespace(
            name='Smooth by Angle',
            interface=types.SimpleNamespace(items_tree=[angle_socket]),
        )
        self.properties = types.SimpleNamespace(
            inputs=types.SimpleNamespace(
                Input_1=types.SimpleNamespace(value=angle)
            )
        )

    def get(self, identifier):
        del identifier
        raise TypeError("this type doesn't support IDProperties")


thirty_degree_modifier = NodesModifier(math.radians(30.0))
forty_five_degree_modifier = NodesModifier(math.radians(45.0))
ninety_degree_modifier = NodesModifier(math.radians(90.0))
assert math.isclose(
    writer._smooth_by_angle_modifier_angle(
        types.SimpleNamespace(modifiers=[thirty_degree_modifier])
    ),
    math.radians(30.0),
)
assert math.isclose(
    writer._smooth_by_angle_modifier_angle(
        types.SimpleNamespace(modifiers=[forty_five_degree_modifier])
    ),
    math.radians(45.0),
)
assert math.isclose(
    writer._smooth_by_angle_modifier_angle(
        types.SimpleNamespace(modifiers=[ninety_degree_modifier])
    ),
    math.radians(90.0),
)
assert math.isclose(
    writer._smooth_by_angle_modifier_angle(
        types.SimpleNamespace(
            modifiers=[Blender52NodesModifier(math.radians(45.0))]
        )
    ),
    math.radians(45.0),
)
assert writer._smooth_by_angle_modifier_angle(
    types.SimpleNamespace(modifiers=[NodesModifier(math.radians(30.0), show_viewport=False)])
) is None


class LayerSet:
    def __init__(self, active=None):
        self.active = active


class LoopLayers:
    def __init__(self):
        self.uv = LayerSet(None)


class LoopsContainer:
    def __init__(self):
        self.layers = LoopLayers()


class Vertex:
    def __init__(self, index, co, color):
        self.index = index
        self.co = co
        self._color = color

    def __getitem__(self, layer):
        assert layer == 'point_color'
        return self._color


class Loop:
    def __init__(self, vertex, color, uv=(0.0, 0.0)):
        self.vert = vertex
        self._color = color
        self._uv = uv

    def __getitem__(self, layer):
        if layer == 'corner_color':
            return self._color
        if layer == 'uv_layer':
            return types.SimpleNamespace(uv=self._uv)
        raise AssertionError(f'Unexpected loop layer: {layer!r}')


class Face:
    def __init__(self, loops, material_index=0):
        self.loops = loops
        self.material_index = material_index


class BMesh:
    def __init__(self):
        self.verts = [
            Vertex(0, (0.0, 0.0, 0.0), (1.0, 0.0, 0.0, 1.0)),
            Vertex(1, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0, 1.0)),
            Vertex(2, (0.0, 1.0, 0.0), (0.0, 0.0, 1.0, 1.0)),
        ]
        loops = [
            Loop(self.verts[0], (1.0, 0.0, 0.0, 1.0), (0.0, 0.0)),
            Loop(self.verts[1], (0.0, 1.0, 0.0, 1.0), (1.0, 0.0)),
            Loop(self.verts[2], (0.0, 0.0, 1.0, 1.0), (0.0, 1.0)),
        ]
        self.faces = [Face(loops)]
        self.loops = LoopsContainer()


bm = BMesh()
assert writer._crease_angle_for_mesh(
    types.SimpleNamespace(modifiers=[thirty_degree_modifier]), bm, True
) == math.radians(30.0)
assert writer._crease_angle_for_mesh(types.SimpleNamespace(modifiers=[]), bm, True) == 0.0
for face in bm.faces:
    face.smooth = True
assert writer._crease_angle_for_mesh(
    types.SimpleNamespace(modifiers=[]), bm, True
) == math.pi


class SmoothingEdge:
    def __init__(self, *, smooth, angle, face_count=2):
        self.smooth = smooth
        self._angle = angle
        self.link_faces = [object() for _index in range(face_count)]

    def calc_face_angle(self):
        return self._angle


manual_sharp_edge = SmoothingEdge(smooth=False, angle=math.radians(10.0))
angle_sharp_edge = SmoothingEdge(smooth=False, angle=math.radians(60.0))
ordinary_smooth_edge = SmoothingEdge(smooth=True, angle=math.radians(10.0))
sharp_boundary_edge = SmoothingEdge(
    smooth=False,
    angle=math.radians(10.0),
    face_count=1,
)
sharp_non_manifold_edge = SmoothingEdge(
    smooth=False,
    angle=math.radians(10.0),
    face_count=3,
)
sharp_test_bm = types.SimpleNamespace(
    edges=[
        manual_sharp_edge,
        angle_sharp_edge,
        ordinary_smooth_edge,
        sharp_boundary_edge,
        sharp_non_manifold_edge,
    ]
)
assert writer._sharp_edges_requiring_split(
    sharp_test_bm,
    math.radians(45.0),
) == [manual_sharp_edge, sharp_non_manifold_edge]
assert writer._sharp_edges_requiring_split(sharp_test_bm, 0.0) == []

with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    writer.save_bmesh(
        handle.write,
        bm,
        '/tmp',
        True,
        'VERTEX',
        [],
        'CORNER',
        'corner_color',
        False,
        None,
        'AUTO',
        set(),
    )
    handle.flush()
    content = Path(handle.name).read_text(encoding='utf-8')

assert 'colorPerVertex TRUE' in content
assert 'colorIndex [ 0 1 2 -1 ]' in content
assert 'coordIndex [ 0 1 2 -1 ]' in content
assert 'color [ 1 0 0 0 1 0 0 0 1 ]' in content
assert 'solid FALSE' not in content

# Two-sided export is opt-in and writes the VRML flag on the geometry node.
two_sided_buffer = io.StringIO()
writer.save_bmesh(
    two_sided_buffer.write,
    bm,
    '/tmp',
    False,
    'MATERIAL',
    [],
    None,
    None,
    False,
    None,
    'AUTO',
    set(),
    two_sided_faces=True,
)
two_sided_content = two_sided_buffer.getvalue()
assert two_sided_content.count('solid FALSE') == 1

# Blender smoothing angles are exported as VRML radians. Crease angle is part
# of reusable geometry, so otherwise-identical meshes with different shading
# thresholds remain independent.
smoothing_cache = {}
with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    writer.save_bmesh(
        handle.write,
        bm,
        '/tmp',
        False,
        'MATERIAL',
        [],
        None,
        None,
        False,
        None,
        'AUTO',
        set(),
        smoothing_cache,
        ('LINKED', 3003),
        decimal_places=0,
        crease_angle=math.radians(30.0),
    )
    writer.save_bmesh(
        handle.write,
        bm,
        '/tmp',
        False,
        'MATERIAL',
        [],
        None,
        None,
        False,
        None,
        'AUTO',
        set(),
        smoothing_cache,
        ('LINKED', 3003),
        crease_angle=math.radians(45.0),
    )
    handle.flush()
    smoothing_content = Path(handle.name).read_text(encoding='utf-8')

assert 'creaseAngle 0.523599' in smoothing_content
assert 'creaseAngle 0.785398' in smoothing_content
assert smoothing_content.count('geometry DEF ') == 2
assert 'geometry USE ' not in smoothing_content

with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    writer.save_bmesh(
        handle.write,
        bm,
        '/tmp',
        False,
        'MATERIAL',
        [],
        None,
        None,
        False,
        None,
        'AUTO',
        set(),
        crease_angle=math.pi,
    )
    handle.flush()
    fully_smooth_content = Path(handle.name).read_text(encoding='utf-8')

assert 'creaseAngle 3.141593' in fully_smooth_content

# Requested coordinate rounding automatically retains enough precision to
# prevent a valid thin triangle from collapsing.
thin_bm = BMesh()
thin_bm.verts[1].co = (0.004, 0.0, 0.0)
thin_bm.verts[2].co = (0.0, 0.004, 0.0)
assert writer._coordinate_decimal_places(thin_bm, 2) == 3
with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    writer.save_bmesh(
        handle.write,
        thin_bm,
        '/tmp',
        False,
        'MATERIAL',
        [],
        None,
        None,
        False,
        None,
        'AUTO',
        set(),
        decimal_places=2,
    )
    handle.flush()
    thin_content = Path(handle.name).read_text(encoding='utf-8')

assert 'point [ 0 0 0 0.004 0 0 0 0.004 0 ]' in thin_content

# Identical geometry in the same reuse group is written once and then referenced.
geometry_cache = {}
with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    first_reused = writer.save_bmesh(
        handle.write,
        bm,
        '/tmp',
        False,
        'MATERIAL',
        [],
        None,
        None,
        False,
        None,
        'AUTO',
        set(),
        geometry_cache,
        ('LINKED', 1001),
    )
    second_reused = writer.save_bmesh(
        handle.write,
        bm,
        '/tmp',
        False,
        'MATERIAL',
        [],
        None,
        None,
        False,
        None,
        'AUTO',
        set(),
        geometry_cache,
        ('LINKED', 1001),
    )
    handle.flush()
    reused_content = Path(handle.name).read_text(encoding='utf-8')

assert first_reused is False
assert second_reused is True
assert reused_content.count('geometry DEF Geometry_1 IndexedFaceSet') == 1
assert reused_content.count('geometry USE Geometry_1') == 1
assert reused_content.count('point [ ') == 1

# Two-sided geometry is written once in a DEF and retained by its USE reference.
two_sided_reuse_cache = {}
two_sided_reuse_buffer = io.StringIO()
for _ in range(2):
    writer.save_bmesh(
        two_sided_reuse_buffer.write,
        bm,
        '/tmp',
        False,
        'MATERIAL',
        [],
        None,
        None,
        False,
        None,
        'AUTO',
        set(),
        two_sided_reuse_cache,
        ('LINKED', 1002),
        two_sided_faces=True,
    )
two_sided_reuse_content = two_sided_reuse_buffer.getvalue()
assert two_sided_reuse_content.count('geometry DEF Geometry_1 IndexedFaceSet') == 1
assert two_sided_reuse_content.count('geometry USE Geometry_1') == 1
assert two_sided_reuse_content.count('solid FALSE') == 1

# The same geometry in a different linked-mesh group remains independent.
with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    writer.save_bmesh(
        handle.write,
        bm,
        '/tmp',
        False,
        'MATERIAL',
        [],
        None,
        None,
        False,
        None,
        'AUTO',
        set(),
        geometry_cache,
        ('LINKED', 2002),
    )
    handle.flush()
    independent_content = Path(handle.name).read_text(encoding='utf-8')

assert 'geometry DEF Geometry_2 IndexedFaceSet' in independent_content
assert 'geometry USE Geometry_1' not in independent_content
assert 'geometry DEF' not in content

with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    handle.write(reused_content)
    handle.write(independent_content)
    handle.write('# geometry DEF Geometry_2 IndexedFaceSet should remain in comments\n')
    cleanup_path = handle.name

if os.name != 'nt':
    os.chmod(cleanup_path, 0o640)
    cleanup_mode = stat.S_IMODE(os.stat(cleanup_path).st_mode)

writer._remove_unused_geometry_defs(cleanup_path, geometry_cache)
cleaned_content = Path(cleanup_path).read_text(encoding='utf-8')
assert 'geometry DEF Geometry_1 IndexedFaceSet' in cleaned_content
assert 'geometry USE Geometry_1' in cleaned_content
assert 'geometry DEF Geometry_2 IndexedFaceSet\n' not in cleaned_content
assert '# geometry DEF Geometry_2 IndexedFaceSet should remain in comments' in cleaned_content
assert cleaned_content.count('geometry IndexedFaceSet') == 1
if os.name != 'nt':
    assert stat.S_IMODE(os.stat(cleanup_path).st_mode) == cleanup_mode


class Rotation:
    def __init__(self, rows, axis=(0.0, 0.0, 1.0), angle=0.0):
        self.rows = rows
        self.axis = axis
        self.angle = angle

    def to_matrix(self):
        return self.rows

    def to_axis_angle(self):
        return self.axis, self.angle


class TransformMatrix(list):
    def __init__(self, rows, translation, rotation, scale):
        super().__init__(rows)
        self.parts = (translation, rotation, scale)

    def decompose(self):
        return self.parts


identity_rotation = Rotation(
    (
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (0.0, 0.0, 1.0),
    )
)
positive_non_uniform = TransformMatrix(
    (
        (2.0, 0.0, 0.0, 4.0),
        (0.0, 1.0, 0.0, 5.0),
        (0.0, 0.0, 0.5, 6.0),
        (0.0, 0.0, 0.0, 1.0),
    ),
    (4.0, 5.0, 6.0),
    identity_rotation,
    (2.0, 1.0, 0.5),
)
assert writer._decompose_vrml_transform(positive_non_uniform) == (
    (4.0, 5.0, 6.0),
    (0.0, 0.0, 1.0),
    0.0,
    (2.0, 1.0, 0.5),
)

mirrored = TransformMatrix(
    (
        (-2.0, 0.0, 0.0, 4.0),
        (0.0, 1.0, 0.0, 5.0),
        (0.0, 0.0, 0.5, 6.0),
        (0.0, 0.0, 0.0, 1.0),
    ),
    (4.0, 5.0, 6.0),
    identity_rotation,
    (-2.0, 1.0, 0.5),
)
assert writer._decompose_vrml_transform(mirrored) is None
assert writer._matrix_flips_winding(mirrored) is True
assert writer._matrix_flips_winding(positive_non_uniform) is False

sheared = TransformMatrix(
    (
        (2.0, 0.25, 0.0, 4.0),
        (0.0, 1.0, 0.0, 5.0),
        (0.0, 0.0, 0.5, 6.0),
        (0.0, 0.0, 0.0, 1.0),
    ),
    (4.0, 5.0, 6.0),
    identity_rotation,
    (2.0, 1.0, 0.5),
)
assert writer._decompose_vrml_transform(sheared) is None
assert writer._matrix_flips_winding(sheared) is False


class TransformCapture:
    def __init__(self):
        self.faces = [object(), object()]
        self.transformed_with = None
        self.reversed_faces = None

    def transform(self, matrix):
        self.transformed_with = matrix


def reverse_faces(bm_value, *, faces):
    bm_value.reversed_faces = faces


bmesh.ops = types.SimpleNamespace(reverse_faces=reverse_faces)
positive_capture = TransformCapture()
writer._apply_baked_transform(positive_capture, positive_non_uniform)
assert positive_capture.transformed_with is positive_non_uniform
assert positive_capture.reversed_faces is None

mirrored_capture = TransformCapture()
writer._apply_baked_transform(mirrored_capture, mirrored)
assert mirrored_capture.transformed_with is mirrored
assert mirrored_capture.reversed_faces == mirrored_capture.faces

# The export coordinator distinguishes intentional Blender links from
# independent objects before the heavier Blender mesh conversion begins.
shared_mesh = object()
linked_a = types.SimpleNamespace(type='MESH', name='Linked A', data=shared_mesh)
linked_b = types.SimpleNamespace(type='MESH', name='Linked B', data=shared_mesh)
independent = types.SimpleNamespace(type='MESH', name='Independent', data=object())
context = types.SimpleNamespace(
    scene=types.SimpleNamespace(objects=[linked_a, linked_b, independent]),
    selected_objects=[],
)
operator = Operator()
original_save_object = writer.save_object


def capture_reuse(*args, **kwargs):
    assert kwargs.get('two_sided_faces') is False
    capture_reuse.calls.append((args[2].name, args[-2], args[-1]))
    return False


writer.save_object = capture_reuse
try:
    for reuse_mode in ('LINKED', 'IDENTICAL', 'OFF'):
        capture_reuse.calls = []
        with tempfile.NamedTemporaryFile(suffix='.wrl', delete=False) as handle:
            export_path = handle.name
        assert writer.save(
            operator,
            context,
            filepath=export_path,
            global_matrix=object(),
            geometry_reuse=reuse_mode,
        ) == {'FINISHED'}

        linked_a_call, linked_b_call, independent_call = capture_reuse.calls
        if reuse_mode == 'LINKED':
            assert linked_a_call[1] is linked_b_call[1]
            assert linked_a_call[1] is not None
            assert linked_a_call[2] == linked_b_call[2]
            assert independent_call[1:] == (None, None)
        elif reuse_mode == 'IDENTICAL':
            assert linked_a_call[1] is linked_b_call[1] is independent_call[1]
            assert {call[2] for call in capture_reuse.calls} == {'IDENTICAL'}
        else:
            assert all(call[1:] == (None, None) for call in capture_reuse.calls)
finally:
    writer.save_object = original_save_object

with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    writer.save_bmesh(
        handle.write,
        bm,
        '/tmp',
        True,
        'VERTEX',
        [],
        'POINT',
        'point_color',
        False,
        None,
        'AUTO',
        set(),
    )
    handle.flush()
    point_content = Path(handle.name).read_text(encoding='utf-8')

assert 'colorPerVertex TRUE' in point_content
assert 'colorIndex [' not in point_content
assert 'coordIndex [ 0 1 2 -1 ]' in point_content

print('Extension import and VRML writer smoke tests passed.')

# Material colors and texture paths exercise the remaining writer branches.
with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    writer.save_bmesh(
        handle.write,
        bm,
        '/tmp/export destination',
        True,
        'MATERIAL',
        [(0.25, 0.5, 0.75)],
        None,
        None,
        False,
        None,
        'AUTO',
        set(),
    )
    handle.flush()
    material_content = Path(handle.name).read_text(encoding='utf-8')

assert 'diffuseColor 0.25 0.5 0.75' in material_content
assert 'colorPerVertex' not in material_content
assert 'colorIndex [' not in material_content

# VRML2 Material Studio's stored values become a complete VRML Material node.
with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    writer.save_bmesh(
        handle.write,
        bm,
        '/tmp/export destination',
        True,
        'MATERIAL',
        [studio_settings['diffuse_color']],
        None,
        None,
        False,
        None,
        'AUTO',
        set(),
        material_settings=[studio_settings],
    )
    handle.flush()
    material_studio_content = Path(handle.name).read_text(encoding='utf-8')

assert 'diffuseColor 0.1 0.2 0.3' in material_studio_content
assert 'emissiveColor 0.01 0.02 0.03' in material_studio_content
assert 'specularColor 0.4 0.5 0.6' in material_studio_content
assert 'ambientIntensity 0.25' in material_studio_content
assert 'shininess 0.7' in material_studio_content
assert 'transparency 0.4' in material_studio_content

# Multiple material colors still require per-face color indexing.
with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    writer.save_bmesh(
        handle.write,
        bm,
        '/tmp/export destination',
        True,
        'MATERIAL',
        [(0.25, 0.5, 0.75), (1.0, 0.0, 0.0)],
        None,
        None,
        False,
        None,
        'AUTO',
        set(),
    )
    handle.flush()
    multiple_material_content = Path(handle.name).read_text(encoding='utf-8')

assert 'colorPerVertex FALSE' in multiple_material_content
assert 'color [ 0.25 0.5 0.75 1 0 0 ]' in multiple_material_content
assert 'colorIndex [ 0 ]' in multiple_material_content

bm.loops.layers.uv.active = 'uv_layer'
image = types.SimpleNamespace(
    filepath='/tmp/textures/a "quoted" file.png',
    library=None,
)
with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    writer.save_bmesh(
        handle.write,
        bm,
        '/tmp/export destination',
        False,
        'MATERIAL',
        [],
        None,
        None,
        True,
        image,
        'AUTO',
        set(),
    )
    handle.flush()
    texture_content = Path(handle.name).read_text(encoding='utf-8')

assert 'texCoordIndex [ 0 1 2 -1 ]' in texture_content
assert 'point [ 0 0 1 0 0 1 ]' in texture_content
assert '\"/tmp/textures/a \\"quoted\\" file.png\"' in texture_content

# The exporter must honour Blender's selected path mode instead of appending its
# own machine-local absolute fallback. This stand-in mirrors the documented
# behaviour of bpy_extras.io_utils.path_reference for each supported mode.
SENSITIVE_TEXTURE = '/home/example/Private Project/client/textures/example.png'


def fake_path_reference(
    filepath,
    base_src,
    base_dst,
    mode='AUTO',
    copy_subdir='',
    copy_set=None,
    library=None,
):
    # Blender decides Match from the '//' prefix on the incoming path, before
    # resolving it, so the writer has to pass the stored path rather than an
    # already-absolute one.
    is_relative = filepath.startswith('//')
    filepath_abs = os.path.normpath(
        bpy.path.abspath(filepath, start=base_src, library=library)
    )
    is_subdir = filepath_abs.startswith(os.path.normpath(base_dst) + os.sep)
    if mode == 'MATCH':
        mode = 'RELATIVE' if is_relative else 'ABSOLUTE'
    elif mode == 'AUTO':
        mode = 'RELATIVE' if is_subdir else 'ABSOLUTE'
    elif mode == 'COPY':
        subdir_abs = os.path.normpath(base_dst)
        if copy_subdir:
            subdir_abs = os.path.join(subdir_abs, copy_subdir)
        filepath_cpy = os.path.join(subdir_abs, os.path.basename(filepath_abs))
        copy_set.add((filepath_abs, filepath_cpy))
        filepath_abs = filepath_cpy
        mode = 'RELATIVE'

    if mode == 'ABSOLUTE':
        return filepath_abs
    if mode == 'RELATIVE':
        try:
            return os.path.relpath(filepath_abs, base_dst)
        except ValueError:
            return filepath_abs
    if mode == 'STRIP':
        return os.path.basename(filepath_abs)
    raise AssertionError(f'Unexpected path mode: {mode!r}')


def urls_for_path_mode(
    mode,
    base_dst='/tmp/export destination',
    filepath=None,
):
    """Return the ImageTexture url list the writer produces for one path mode."""
    sensitive_image = types.SimpleNamespace(
        filepath=SENSITIVE_TEXTURE if filepath is None else filepath,
        library=None,
    )
    original_path_reference = io_utils.path_reference
    io_utils.path_reference = fake_path_reference
    try:
        buffer = io.StringIO()
        writer.save_bmesh(
            buffer.write,
            bm,
            base_dst,
            False,
            'MATERIAL',
            [],
            None,
            None,
            True,
            sensitive_image,
            mode,
            set(),
        )
    finally:
        io_utils.path_reference = original_path_reference

    for line in buffer.getvalue().splitlines():
        stripped = line.strip()
        if stripped.startswith('url ['):
            return stripped[len('url ['):].rsplit(']', 1)[0].strip()
    raise AssertionError(f'No url written for path mode {mode!r}')


# Modes that resolve to an absolute reference keep exactly one absolute URL and
# do not repeat it. This is Blender's own resolution, not an exporter addition.
for absolute_mode in ('AUTO', 'ABSOLUTE', 'MATCH'):
    absolute_urls = urls_for_path_mode(absolute_mode)
    assert absolute_urls == f'"{SENSITIVE_TEXTURE}" "example.png"', (
        absolute_mode,
        absolute_urls,
    )

# Relative mode already avoided the machine-local fallback and must stay that way.
# A relative reference may still traverse upwards with '..'; that is Blender's own
# RELATIVE resolution, not an absolute path the exporter added.
relative_urls = urls_for_path_mode('RELATIVE')
assert relative_urls == (
    '"../../home/example/Private Project/client/textures/example.png" "example.png"'
), relative_urls
assert f'"{SENSITIVE_TEXTURE}"' not in relative_urls, relative_urls

# Strip mode means "filename only"; the source directory must not survive.
strip_urls = urls_for_path_mode('STRIP')
assert strip_urls == '"example.png"', strip_urls
assert SENSITIVE_TEXTURE not in strip_urls, strip_urls

# Copy mode points at the copied asset beside the export, never at the original.
copy_urls = urls_for_path_mode('COPY')
assert copy_urls == '"textures/example.png" "example.png"', copy_urls
assert SENSITIVE_TEXTURE not in copy_urls, copy_urls

# Auto resolves to a relative reference when the texture already sits under the
# export directory. That case is not Strip or Copy, and it must not gain an
# absolute alternative either.
INSIDE_TEXTURE = '/tmp/export destination/textures/example.png'
inside_urls = urls_for_path_mode('AUTO', filepath=INSIDE_TEXTURE)
assert inside_urls == '"textures/example.png" "example.png"', inside_urls
assert INSIDE_TEXTURE not in inside_urls, inside_urls

# Match follows the stored path: absolute in, absolute out.
match_absolute_urls = urls_for_path_mode('MATCH')
assert match_absolute_urls == f'"{SENSITIVE_TEXTURE}" "example.png"', (
    match_absolute_urls
)

# Match with a Blender-relative '//' path must resolve relative instead. This
# only works if the writer passes the stored path to path_reference; resolving
# it to an absolute path first destroys the '//' marker Match depends on.
RELATIVE_TEXTURE = '//client textures/example.png'
match_relative_urls = urls_for_path_mode('MATCH', filepath=RELATIVE_TEXTURE)
assert match_relative_urls == (
    '"../project/client textures/example.png" "example.png"'
), match_relative_urls
assert '"/tmp/project/client textures/example.png"' not in match_relative_urls, (
    match_relative_urls
)

# Relative and Match agree for a '//' path, because that is what Match matched.
assert urls_for_path_mode('RELATIVE', filepath=RELATIVE_TEXTURE) == (
    match_relative_urls
)

# A textured Shape is still a lit Shape. VRML97 4.14.2 makes a Shape unlit when
# Appearance.material is NULL, and 4.14.2 table 4.5 then renders an RGB texture
# flat at full brightness. Every Appearance the writer emits therefore carries a
# material node, matching the untextured branch that already did so.
lit_texture_bm = BMesh()
lit_texture_bm.loops.layers.uv.active = 'uv_layer'
unlit_checks = (
    ('vertex colours', True, 'VERTEX', 'CORNER', 'corner_color', []),
    ('colours disabled', False, 'MATERIAL', None, None, []),
    ('multiple materials', True, 'MATERIAL', None, None,
     [(0.25, 0.5, 0.75), (1.0, 0.0, 0.0)]),
)
for label, textured_use_color, textured_color_type, domain, layer, colors in unlit_checks:
    buffer = io.StringIO()
    writer.save_bmesh(
        buffer.write,
        lit_texture_bm,
        '/tmp',
        textured_use_color,
        textured_color_type,
        colors,
        domain,
        layer,
        True,
        image,
        'AUTO',
        set(),
    )
    textured_appearance = buffer.getvalue()
    assert 'texture ImageTexture {' in textured_appearance, label
    assert 'material Material {' in textured_appearance, (label, textured_appearance)


# Repeated UV coordinates are written once and referenced by index.
duplicate_uv_bm = BMesh()
duplicate_uv_bm.loops.layers.uv.active = 'uv_layer'
duplicate_uv_bm.faces[0].loops[2]._uv = (0.0, 0.0)
with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    writer.save_bmesh(
        handle.write,
        duplicate_uv_bm,
        '/tmp',
        False,
        'MATERIAL',
        [],
        None,
        None,
        True,
        image,
        'AUTO',
        set(),
        deduplicate_uvs=True,
    )
    handle.flush()
    deduplicated_uv_content = Path(handle.name).read_text(encoding='utf-8')

assert 'point [ 0 0 1 0 ]' in deduplicated_uv_content
assert 'texCoordIndex [ 0 1 0 -1 ]' in deduplicated_uv_content

# Thin, valid UV triangles retain additional precision just like geometry.
thin_uv_bm = BMesh()
thin_uv_bm.loops.layers.uv.active = 'uv_layer'
thin_uv_bm.faces[0].loops[0]._uv = (0.0, 0.0)
thin_uv_bm.faces[0].loops[1]._uv = (0.0004, 0.0)
thin_uv_bm.faces[0].loops[2]._uv = (0.0, 0.0004)
assert writer._uv_decimal_places(thin_uv_bm, 'uv_layer', 3) == 4
with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    writer.save_bmesh(
        handle.write,
        thin_uv_bm,
        '/tmp',
        False,
        'MATERIAL',
        [],
        None,
        None,
        True,
        image,
        'AUTO',
        set(),
        decimal_places=3,
    )
    handle.flush()
    thin_uv_content = Path(handle.name).read_text(encoding='utf-8')

assert 'point [ 0 0 0.0004 0 0 0.0004 ]' in thin_uv_content

# Compact output and deterministic WRZ compression preserve the WRL content.
with tempfile.NamedTemporaryFile('w+', suffix='.wrl', encoding='utf-8', delete=False) as handle:
    handle.write('#VRML V2.0 utf8\n\n\tShape {\n\t\tgeometry IndexedFaceSet {\n\t\t}\n\t}\n')
    compact_path = handle.name

writer._compact_wrl_file(compact_path)
compacted_content = Path(compact_path).read_text(encoding='utf-8')
assert compacted_content == (
    '#VRML V2.0 utf8\n'
    'Shape {\n'
    'geometry IndexedFaceSet {\n'
    '}\n'
    '}\n'
)
wrz_path = writer._write_wrz_copy(compact_path)
with gzip.open(wrz_path, 'rt', encoding='utf-8') as compressed_file:
    assert compressed_file.read() == compacted_content

for generated in (
    content,
    reused_content,
    cleaned_content,
    point_content,
    material_content,
    material_studio_content,
    multiple_material_content,
    texture_content,
    thin_content,
    deduplicated_uv_content,
    thin_uv_content,
    smoothing_content,
    fully_smooth_content,
):
    assert generated.count('{') == generated.count('}')
    assert generated.count('[') == generated.count(']')
    assert 'solid FALSE' not in generated

print('Material, UV, path escaping, and structural checks passed.')
