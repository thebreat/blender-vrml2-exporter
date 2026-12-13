# SPDX-License-Identifier: GPL-3.0-or-later
#
# Original VRML2 exporter by Campbell Barton.
# Current extension packaging and compatibility maintenance are provided by
# thebreat.

"""VRML 2.0 mesh writer used by the Blender export operator."""

import gzip
import hashlib
import io
import math
import os
import stat
import tempfile
from array import array
from contextlib import contextmanager

import bmesh
import bpy
import bpy_extras


_VRML2_MATERIAL_KEYS = {
    "initialized": "vrml2_initialized",
    "enabled": "vrml2_enabled",
    "diffuse_color": "vrml2_diffuseColor",
    "emissive_color": "vrml2_emissiveColor",
    "specular_color": "vrml2_specularColor",
    "ambient_intensity": "vrml2_ambientIntensity",
    "shininess": "vrml2_shininess",
    "transparency": "vrml2_transparency",
}

_VRML2_MATERIAL_DEFAULTS = {
    "diffuse_color": (0.8, 0.8, 0.8),
    "emissive_color": (0.0, 0.0, 0.0),
    "specular_color": (0.0, 0.0, 0.0),
    "ambient_intensity": 0.2,
    "shininess": 0.2,
    "transparency": 0.0,
}

_VRML2_MATERIAL_POINTER_NAME = "vrml2_material"

_VRML2_ANIMATED_COLOR_FIELDS = (
    ("diffuse_color", "DiffuseColor", "diffuseColor"),
    ("emissive_color", "EmissiveColor", "emissiveColor"),
    ("specular_color", "SpecularColor", "specularColor"),
)

_VRML2_ANIMATED_SCALAR_FIELDS = (
    ("ambient_intensity", "AmbientIntensity", "ambientIntensity"),
    ("shininess", "Shininess", "shininess"),
    ("transparency", "Transparency", "transparency"),
)


def _clamp_material_value(value, default):
    """Return one finite VRML material value in the required 0..1 range."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = float(default)
    if not math.isfinite(number):
        number = float(default)
    return min(1.0, max(0.0, number))


def _clamp_material_color(value, default):
    """Return three finite VRML material color values in the 0..1 range."""
    try:
        components = tuple(value)
    except TypeError:
        components = ()
    if len(components) < 3:
        components = default
    return tuple(
        _clamp_material_value(component, fallback)
        for component, fallback in zip(components[:3], default)
    )


def _material_studio_settings(material):
    """Read VRML2 Material Studio data without importing or requiring that add-on."""
    if material is None:
        return None


    # When Material Studio is enabled, its RNA PropertyGroup is the live source
    # Blender evaluates for keyframes. The ID properties below are a portable
    # static-export snapshot and may not be refreshed during frame evaluation.
    live_properties = getattr(material, _VRML2_MATERIAL_POINTER_NAME, None)
    if (
        live_properties is not None
        and bool(getattr(live_properties, "initialized", False))
        and bool(getattr(live_properties, "enabled", False))
    ):
        settings = {}
        for field in ("diffuse_color", "emissive_color", "specular_color"):
            default = _VRML2_MATERIAL_DEFAULTS[field]
            settings[field] = _clamp_material_color(
                getattr(live_properties, field, default),
                default,
            )
        for field in ("ambient_intensity", "shininess", "transparency"):
            default = _VRML2_MATERIAL_DEFAULTS[field]
            settings[field] = _clamp_material_value(
                getattr(live_properties, field, default),
                default,
            )
        return settings

    try:
        initialized = bool(material.get(_VRML2_MATERIAL_KEYS["initialized"], False))
        enabled = bool(material.get(_VRML2_MATERIAL_KEYS["enabled"], False))
    except (AttributeError, TypeError):
        return None
    if not initialized or not enabled:
        return None

    settings = {}
    for field in ("diffuse_color", "emissive_color", "specular_color"):
        default = _VRML2_MATERIAL_DEFAULTS[field]
        settings[field] = _clamp_material_color(
            material.get(_VRML2_MATERIAL_KEYS[field], default),
            default,
        )
    for field in ("ambient_intensity", "shininess", "transparency"):
        default = _VRML2_MATERIAL_DEFAULTS[field]
        settings[field] = _clamp_material_value(
            material.get(_VRML2_MATERIAL_KEYS[field], default),
            default,
        )
    return settings


def _material_export_settings(material):
    """Return full Material Studio data or a compatible viewport-color fallback."""
    studio_settings = _material_studio_settings(material)
    if studio_settings is not None:
        return studio_settings

    if material is None:
        diffuse_color = (1.0, 1.0, 1.0)
    else:
        diffuse_color = getattr(material, "diffuse_color", (1.0, 1.0, 1.0))
    return {
        "diffuse_color": _clamp_material_color(
            diffuse_color,
            (1.0, 1.0, 1.0),
        )
    }


def _guess_material_image(material):
    """Return the first usable image texture from one Blender material."""
    if material is None or not material.use_nodes or material.node_tree is None:
        return None

    active_node = getattr(material.node_tree.nodes, "active", None)
    if (
        active_node is not None
        and active_node.type == "TEX_IMAGE"
        and getattr(active_node, "image", None) is not None
    ):
        return active_node.image

    for node in material.node_tree.nodes:
        if node.type == "TEX_IMAGE" and getattr(node, "image", None) is not None:
            return node.image
    return None


def _guess_object_image(obj):
    """Return the first usable image texture from an object's materials."""
    for slot in obj.material_slots:
        image = _guess_material_image(slot.material)
        if image is not None:
            return image

    return None


def _layer_by_name(layer_collection, name):
    """Look up a BMesh custom-data layer without assuming a specific API shape."""
    get_layer = getattr(layer_collection, "get", None)
    if get_layer is not None:
        layer = get_layer(name)
        if layer is not None:
            return layer

    try:
        return layer_collection[name]
    except (KeyError, TypeError):
        return None


def _active_mesh_color_info(mesh):
    """Return (name, domain, data_type) for the active mesh color attribute."""
    color_attributes = getattr(mesh, "color_attributes", None)
    if color_attributes is None:
        return None

    attribute = getattr(color_attributes, "active_color", None)
    if attribute is None:
        attribute = getattr(color_attributes, "active", None)
    if attribute is None:
        return None

    return (
        attribute.name,
        getattr(attribute, "domain", "CORNER"),
        getattr(attribute, "data_type", "BYTE_COLOR"),
    )


def _active_color_layer(bm, mesh=None):
    """Return (domain, layer) for point- or corner-domain mesh colors."""
    color_info = _active_mesh_color_info(mesh) if mesh is not None else None
    if color_info is not None:
        name, domain, data_type = color_info
        elements = bm.verts if domain == "POINT" else bm.loops if domain == "CORNER" else None
        if elements is not None:
            preferred_types = (
                ("float_color", "color")
                if data_type == "FLOAT_COLOR"
                else ("color", "float_color")
            )
            for layer_type in preferred_types:
                collection = getattr(elements.layers, layer_type, None)
                if collection is None:
                    continue
                layer = _layer_by_name(collection, name)
                if layer is not None:
                    return domain, layer

    # Compatibility fallback for meshes where active color metadata is unavailable.
    for domain, elements in (("CORNER", bm.loops), ("POINT", bm.verts)):
        for layer_type in ("float_color", "color"):
            collection = getattr(elements.layers, layer_type, None)
            if collection is None:
                continue
            layer = getattr(collection, "active", None)
            if layer is not None:
                return domain, layer

    return None, None


def _vrml_quote(value):
    """Quote and normalize a path for a VRML string literal."""
    text = os.fspath(value).replace("\\", "/")
    text = text.replace("\r", "").replace("\n", "")
    text = text.replace('"', '\\"')
    return f'"{text}"'


def _unique_strings(values):
    """Return non-empty strings in order, without duplicates."""
    result = []
    seen = set()
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def _format_float(value, decimals):
    """Round a VRML number without trailing zeroes or negative zero."""
    if abs(value) < 0.5 * 10 ** (-decimals):
        value = 0.0

    output = f"{value:.{decimals}f}"
    if "." in output:
        output = output.rstrip("0").rstrip(".")
    if output in {"", "-0"}:
        return "0"
    return output


def _triangle_area_squared(first, second, third):
    """Return four times a triangle's squared area using ordinary sequences."""
    ab = tuple(second[index] - first[index] for index in range(3))
    ac = tuple(third[index] - first[index] for index in range(3))
    cross = (
        ab[1] * ac[2] - ab[2] * ac[1],
        ab[2] * ac[0] - ab[0] * ac[2],
        ab[0] * ac[1] - ab[1] * ac[0],
    )
    return sum(component * component for component in cross)


def _coordinate_decimal_places(bm, requested, maximum=9):
    """Raise coordinate precision only when rounding would collapse a face."""
    for decimals in range(requested, maximum + 1):
        collapsed = False
        for face in bm.faces:
            coordinates = [tuple(loop.vert.co[:3]) for loop in face.loops]
            rounded = [
                tuple(round(value, decimals) for value in coordinate)
                for coordinate in coordinates
            ]
            for index in range(1, len(coordinates) - 1):
                original_area = _triangle_area_squared(
                    coordinates[0],
                    coordinates[index],
                    coordinates[index + 1],
                )
                rounded_area = _triangle_area_squared(
                    rounded[0],
                    rounded[index],
                    rounded[index + 1],
                )
                if original_area > 1.0e-30 and rounded_area <= 1.0e-30:
                    collapsed = True
                    break
            if collapsed:
                break
        if not collapsed:
            return decimals

    return maximum


def _uv_triangle_area(first, second, third):
    """Return twice the absolute area of a triangle in UV space."""
    return abs(
        (second[0] - first[0]) * (third[1] - first[1])
        - (second[1] - first[1]) * (third[0] - first[0])
    )


def _uv_decimal_places(bm, uv_layer, requested, maximum=9):
    """Raise UV precision only when rounding would collapse a mapped face."""
    for decimals in range(requested, maximum + 1):
        collapsed = False
        for face in bm.faces:
            coordinates = [tuple(loop[uv_layer].uv[:2]) for loop in face.loops]
            rounded = [
                tuple(round(value, decimals) for value in coordinate)
                for coordinate in coordinates
            ]
            for index in range(1, len(coordinates) - 1):
                original_area = _uv_triangle_area(
                    coordinates[0],
                    coordinates[index],
                    coordinates[index + 1],
                )
                rounded_area = _uv_triangle_area(
                    rounded[0],
                    rounded[index],
                    rounded[index + 1],
                )
                if original_area > 1.0e-15 and rounded_area <= 1.0e-15:
                    collapsed = True
                    break
            if collapsed:
                break
        if not collapsed:
            return decimals

    return maximum


def _transform_decimal_places(transform, requested, maximum=9):
    """Keep a positive transform scale from rounding down to zero."""
    scale = transform[3]
    for decimals in range(requested, maximum + 1):
        if all(_format_float(value, decimals) != "0" for value in scale):
            return decimals
    return maximum


def _nodes_modifier_input_value(modifier, identifier):
    """Read a Geometry Nodes modifier input across Blender API versions."""
    properties = getattr(modifier, "properties", None)
    inputs = getattr(properties, "inputs", None)
    if inputs is not None:
        input_property = getattr(inputs, identifier, None)
        if input_property is not None:
            value = getattr(input_property, "value", None)
            if value is not None:
                return value

    # Blender 4.2 through 5.1 stored Geometry Nodes inputs as system-defined
    # ID properties. Blender 5.2 exposes them through modifier.properties.
    get_value = getattr(modifier, "get", None)
    if get_value is not None:
        try:
            return get_value(identifier)
        except (KeyError, TypeError):
            pass
    return None


def _smooth_by_angle_modifier_angle(obj):
    """Return a visible Smooth by Angle modifier's angle in radians."""
    modifiers = getattr(obj, "modifiers", ())
    for modifier in reversed(modifiers):
        if (
            getattr(modifier, "type", None) != "NODES"
            or not getattr(modifier, "show_viewport", True)
        ):
            continue

        node_group = getattr(modifier, "node_group", None)
        if node_group is None:
            continue

        names = (
            getattr(modifier, "name", ""),
            getattr(node_group, "name", ""),
        )
        normalized_names = (
            name.casefold().replace("_", " ").replace("-", " ")
            for name in names
        )
        if not any("smooth by angle" in name for name in normalized_names):
            continue

        interface = getattr(node_group, "interface", None)
        for socket in getattr(interface, "items_tree", ()):
            if (
                getattr(socket, "item_type", "SOCKET") != "SOCKET"
                or getattr(socket, "in_out", "INPUT") != "INPUT"
                or getattr(socket, "name", "") != "Angle"
            ):
                continue

            identifier = getattr(socket, "identifier", "")
            if not identifier:
                continue
            angle = _nodes_modifier_input_value(modifier, identifier)
            if isinstance(angle, (int, float)):
                return min(math.pi, max(0.0, float(angle)))

    return None


def _crease_angle_for_mesh(obj, bm, use_mesh_modifiers):
    """Map Blender's smooth shading state to a VRML crease angle in radians."""
    if use_mesh_modifiers:
        modifier_angle = _smooth_by_angle_modifier_angle(obj)
        if modifier_angle is not None:
            return modifier_angle

    faces = list(bm.faces)
    if faces and all(getattr(face, "smooth", False) for face in faces):
        return math.pi
    return 0.0


def _sharp_edges_requiring_split(bm, crease_angle):
    """Return marked sharp edges that VRML's crease angle would otherwise smooth."""
    if crease_angle <= 0.0:
        return []

    result = []
    for edge in bm.edges:
        if getattr(edge, "smooth", True):
            continue

        linked_faces = getattr(edge, "link_faces", ())
        if len(linked_faces) < 2:
            # Boundary edges have no adjacent face to smooth across.
            continue
        if len(linked_faces) != 2:
            # Non-manifold adjacency cannot be represented reliably by one
            # crease angle, so preserve the explicit sharp boundary.
            result.append(edge)
            continue

        try:
            face_angle = float(edge.calc_face_angle())
        except (AttributeError, TypeError, ValueError):
            result.append(edge)
            continue

        if not math.isfinite(face_angle) or face_angle < crease_angle - 1.0e-7:
            result.append(edge)
    return result


def _split_sharp_edges_for_crease_angle(bm, crease_angle):
    """Disconnect only explicit sharp boundaries not already handled by VRML."""
    sharp_edges = _sharp_edges_requiring_split(bm, crease_angle)
    if sharp_edges:
        bmesh.ops.split_edges(bm, edges=sharp_edges)
    return len(sharp_edges)


def _write_face_indices(fw, faces, index_for_loop):
    for face in faces:
        for loop in face.loops:
            fw(f"{index_for_loop(loop)} ")
        fw("-1 ")


_NORMAL_LAYERS = ("vrml_normal_x", "vrml_normal_y", "vrml_normal_z")


def _store_corner_normals(bm, mesh):
    """Carry Blender's shading directions through triangulation and material splits."""
    normals = mesh.corner_normals
    float_layers = bm.loops.layers.float
    layers = [float_layers.get(name) or float_layers.new(name) for name in _NORMAL_LAYERS]
    for face in bm.faces:
        indices = {
            mesh.loops[index].vertex_index: index
            for index in mesh.polygons[face.index].loop_indices
        }
        for loop in face.loops:
            for layer, component in zip(layers, normals[indices[loop.vert.index]].vector):
                loop[layer] = component


def _write_corner_normals(fw, bm, normal_transform):
    from mathutils import Vector

    layers = [bm.loops.layers.float[name] for name in _NORMAL_LAYERS]
    by_vertex = {}
    per_vertex = True
    unique = {}
    indices = []
    for face in bm.faces:
        for loop in face.loops:
            normal = normal_transform @ Vector(tuple(loop[layer] for layer in layers))
            if not normal.length_squared:
                normal = face.normal
            if not normal.length_squared:
                normal = Vector((0, 0, 1))
            key = " ".join(_format_float(value, 6) for value in normal.normalized())
            vertex = loop.vert.index
            if by_vertex.setdefault(vertex, key) != key:
                per_vertex = False
            indices.append(unique.setdefault(key, len(unique)))
        indices.append(-1)
    if not indices:
        return
    if per_vertex:
        values = [by_vertex.get(vertex.index, "0 0 1") for vertex in bm.verts]
    else:
        values = unique
    fw("\tnormal Normal { vector [ ")
    fw(" ".join(values))
    fw(" ] }\n")
    if not per_vertex:
        fw("\tnormalIndex [ ")
        fw(" ".join(map(str, indices)))
        fw(" ]\n")


def _write_indexed_face_set(
    fw,
    bm,
    use_color,
    color_type,
    material_colors,
    color_domain,
    color_layer,
    use_uv,
    decimal_places,
    deduplicate_uvs,
    crease_angle,
    two_sided_faces=False,
    coordinate_name=None,
    normal_transform=None,
):
    """Write the reusable geometry portion of a VRML Shape node."""
    coordinate_decimals = _coordinate_decimal_places(bm, decimal_places)
    color_decimals = min(decimal_places, 4)

    fw("IndexedFaceSet {\n")
    if two_sided_faces:
        fw("\tsolid FALSE\n")
    if crease_angle > 0.0:
        angle_decimals = max(decimal_places, 6)
        fw(f"\tcreaseAngle {_format_float(crease_angle, angle_decimals)}\n")
    if coordinate_name is None:
        fw("\tcoord Coordinate {\n")
    else:
        fw(f"\tcoord DEF {coordinate_name} Coordinate {{\n")
    fw("\t\tpoint [ ")
    for vertex in bm.verts:
        fw(
            "%s %s %s "
            % tuple(
                _format_float(value, coordinate_decimals)
                for value in vertex.co[:3]
            )
        )
    fw("]\n")
    fw("\t}\n")
    if normal_transform is not None:
        _write_corner_normals(fw, bm, normal_transform)

    if use_color:
        if color_type == "MATERIAL":
            fw("\tcolorPerVertex FALSE\n")
            fw("\tcolor Color {\n")
            fw("\t\tcolor [ ")
            for color in material_colors:
                fw(
                    "%s %s %s "
                    % tuple(
                        _format_float(value, color_decimals)
                        for value in color
                    )
                )
            fw("]\n")
            fw("\t}\n")

            fw("\tcolorIndex [ ")
            for face in bm.faces:
                material_index = face.material_index
                if material_index >= len(material_colors):
                    material_index = 0
                fw(f"{material_index} ")
            fw("]\n")

        elif color_type == "VERTEX":
            fw("\tcolorPerVertex TRUE\n")
            fw("\tcolor Color {\n")
            fw("\t\tcolor [ ")

            if color_domain == "POINT":
                for vertex in bm.verts:
                    fw(
                        "%s %s %s "
                        % tuple(
                            _format_float(value, color_decimals)
                            for value in vertex[color_layer][:3]
                        )
                    )
            else:
                for face in bm.faces:
                    for loop in face.loops:
                        fw(
                            "%s %s %s "
                            % tuple(
                                _format_float(value, color_decimals)
                                for value in loop[color_layer][:3]
                            )
                        )

            fw("]\n")
            fw("\t}\n")

            if color_domain == "CORNER":
                fw("\tcolorIndex [ ")
                color_index = 0
                for face in bm.faces:
                    for _loop in face.loops:
                        fw(f"{color_index} ")
                        color_index += 1
                    fw("-1 ")
                fw("]\n")

    if use_uv:
        uv_layer = bm.loops.layers.uv.active
        uv_decimals = _uv_decimal_places(bm, uv_layer, decimal_places)
        uv_values = []
        uv_indices_by_face = []
        uv_index_by_value = {}

        for face in bm.faces:
            face_indices = []
            for loop in face.loops:
                uv = tuple(
                    _format_float(value, uv_decimals)
                    for value in loop[uv_layer].uv[:2]
                )
                uv_index = uv_index_by_value.get(uv) if deduplicate_uvs else None
                if uv_index is None:
                    uv_index = len(uv_values)
                    uv_values.append(uv)
                    if deduplicate_uvs:
                        uv_index_by_value[uv] = uv_index
                face_indices.append(uv_index)
            uv_indices_by_face.append(face_indices)

        fw("\ttexCoord TextureCoordinate {\n")
        fw("\t\tpoint [ ")
        for u_value, v_value in uv_values:
            fw(f"{u_value} {v_value} ")
        fw("]\n")
        fw("\t}\n")

        fw("\ttexCoordIndex [ ")
        for face_indices in uv_indices_by_face:
            for texture_index in face_indices:
                fw(f"{texture_index} ")
            fw("-1 ")
        fw("]\n")

    fw("\tcoordIndex [ ")
    _write_face_indices(fw, bm.faces, lambda loop: loop.vert.index)
    fw("]\n")
    fw("}\n")


def _indent_after_first_line(text, indent):
    """Indent a generated VRML block while keeping its first line inline."""
    lines = text.splitlines(keepends=True)
    if not lines:
        return text
    return lines[0] + "".join(indent + line for line in lines[1:])


def _indent_block(text, indent):
    """Indent every line in a generated VRML block."""
    return "".join(indent + line for line in text.splitlines(keepends=True))


def _animation_frames(frame_start, frame_end, frame_step):
    """Return sampled scene frames, always including both range endpoints."""
    if frame_step < 1:
        raise ValueError("Animation frame step must be at least 1")
    if frame_end <= frame_start:
        return (frame_start,)
    frames = list(range(frame_start, frame_end + 1, frame_step))
    if frames[-1] != frame_end:
        frames.append(frame_end)
    return tuple(frames)


def _matrix_translation(matrix):
    """Return a matrix translation without depending on a concrete matrix type."""
    return tuple(float(matrix[row][3]) for row in range(3))


@contextmanager
def _preserve_scene_frame(scene):
    """Restore Blender's current frame after temporary animation sampling."""
    original_frame = scene.frame_current
    original_subframe = getattr(scene, "frame_subframe", 0.0)
    try:
        yield
    finally:
        scene.frame_set(original_frame, subframe=original_subframe)


@contextmanager
def _temporary_scene_frame(scene, frame):
    """Evaluate an export at one frame and restore the user's timeline position."""
    if frame is None:
        yield
        return
    with _preserve_scene_frame(scene):
        scene.frame_set(frame)
        yield


def _quaternion_dot(first, second):
    """Return the dot product of two quaternion-like four-value sequences."""
    return sum(float(a) * float(b) for a, b in zip(first, second))


def _quaternion_axis_angle(rotation):
    """Return a stable VRML axis-angle tuple for a Blender quaternion."""
    axis, angle = rotation.to_axis_angle()
    if abs(angle) < 1.0e-10:
        return (0.0, 0.0, 1.0, 0.0)
    return tuple(float(component) for component in axis) + (float(angle),)


def _sample_transform_animations(
    scene,
    mesh_objects,
    global_matrix,
    frame_start,
    frame_end,
    frame_step,
):
    """Sample changing exported world locations, rotations, and positive scales."""
    frames = _animation_frames(frame_start, frame_end, frame_step)
    if len(frames) < 2:
        return frames, []

    position_samples = [[] for _obj in mesh_objects]
    rotation_samples = [[] for _obj in mesh_objects]
    scale_samples = [[] for _obj in mesh_objects]
    with _preserve_scene_frame(scene):
        for frame in frames:
            scene.frame_set(frame)
            for index, obj in enumerate(mesh_objects):
                export_matrix = global_matrix @ obj.matrix_world
                position_samples[index].append(_matrix_translation(export_matrix))
                _translation, rotation, scale = export_matrix.decompose()
                rotation.normalize()
                rotation_samples[index].append(rotation)
                scale_samples[index].append(tuple(float(value) for value in scale))

    duration = float(frame_end - frame_start)
    fractions = tuple((frame - frame_start) / duration for frame in frames)
    animations = []
    for obj, positions, rotations, scales in zip(
        mesh_objects,
        position_samples,
        rotation_samples,
        scale_samples,
    ):
        start_position = positions[0]
        translation_deltas = tuple(
            tuple(position[axis] - start_position[axis] for axis in range(3))
            for position in positions
        )
        has_translation = any(
            abs(component) > 1.0e-9
            for delta in translation_deltas[1:]
            for component in delta
        )

        start_rotation = rotations[0]
        has_rotation = any(
            1.0 - abs(_quaternion_dot(start_rotation, rotation)) > 1.0e-10
            for rotation in rotations[1:]
        )

        start_scale = scales[0]
        scale_supported = all(
            component > 1.0e-9
            for scale in scales
            for component in scale
        )
        if scale_supported:
            scale_ratios = tuple(
                tuple(scale[axis] / start_scale[axis] for axis in range(3))
                for scale in scales
            )
            has_scale = any(
                abs(component - 1.0) > 1.0e-6
                for ratio in scale_ratios[1:]
                for component in ratio
            )
        else:
            scale_ratios = tuple((1.0, 1.0, 1.0) for _scale in scales)
            has_scale = False

        if not has_translation and not has_rotation and not has_scale:
            continue

        rotation_deltas = []
        previous_delta = None
        for rotation in rotations:
            delta = rotation @ start_rotation.conjugated()
            delta.normalize()
            if previous_delta is not None:
                delta.make_compatible(previous_delta)
            rotation_deltas.append(_quaternion_axis_angle(delta))
            previous_delta = delta

        index = len(animations) + 1
        animations.append(
            {
                "object": obj,
                "transform_name": f"AnimatedTransform_{index}",
                "location_interpolator_name": f"LocationInterpolator_{index}",
                "rotation_interpolator_name": f"RotationInterpolator_{index}",
                "scale_interpolator_name": f"ScaleInterpolator_{index}",
                "touch_name": f"AnimationTouch_{index}",
                "fractions": fractions,
                "center": start_position,
                "translation_deltas": translation_deltas,
                "rotation_deltas": tuple(rotation_deltas),
                "scale_orientation": _quaternion_axis_angle(start_rotation),
                "scale_ratios": scale_ratios,
                "has_translation": has_translation,
                "has_rotation": has_rotation,
                "has_scale": has_scale,
            }
        )
    return frames, animations


def _object_needs_split_material_shapes(obj, use_color, color_type):
    """Return whether full per-material settings require multiple Shapes."""
    if not use_color or color_type != "MATERIAL":
        return False
    materials = [slot.material for slot in obj.material_slots]
    if len(materials) < 2:
        return False
    settings = [_material_export_settings(material) for material in materials]
    used_indices = {
        min(max(int(polygon.material_index), 0), len(settings) - 1)
        for polygon in obj.data.polygons
    }
    return any(len(settings[index]) > 1 for index in used_indices)


def _evaluated_animation_points(obj, base_matrix, split_material_shapes=False):
    """Return export-space points in the same Shape order as save_object."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    obj_eval = obj.evaluated_get(depsgraph)
    mesh = obj_eval.to_mesh(
        preserve_all_data_layers=True,
        depsgraph=depsgraph,
    )
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        crease_angle = _crease_angle_for_mesh(obj, bm, True)
        _split_sharp_edges_for_crease_angle(bm, crease_angle)
        _apply_baked_transform(bm, base_matrix)
        bm.verts.index_update()
        bm.faces.index_update()
        if not split_material_shapes:
            return {
                0: tuple(
                    tuple(float(value) for value in vertex.co[:3])
                    for vertex in bm.verts
                )
            }

        material_count = len(obj.material_slots)
        points_by_index = {}
        for material_index in sorted(
            {_face_material_index(face, material_count) for face in bm.faces}
        ):
            subset = _material_bmesh_subset(bm, material_index, material_count)
            try:
                points_by_index[material_index] = tuple(
                    tuple(float(value) for value in vertex.co[:3])
                    for vertex in subset.verts
                )
            finally:
                subset.free()
        return points_by_index
    finally:
        bm.free()
        obj_eval.to_mesh_clear()


def _has_enabled_mesh_modifier(obj):
    """Return whether an object has a modifier enabled for evaluation."""
    return any(modifier.show_viewport for modifier in obj.modifiers)


def _sample_coordinate_animations(
    scene,
    mesh_objects,
    global_matrix,
    frames,
    use_mesh_modifiers,
    use_color,
    color_type,
):
    """Sample supported deformation when evaluated vertex counts stay fixed."""
    if len(frames) < 2 or not use_mesh_modifiers:
        return {}

    candidates = [
        (obj, _object_needs_split_material_shapes(obj, use_color, color_type))
        for obj in mesh_objects
        if (
            getattr(obj.data, "shape_keys", None) is not None
            or _has_enabled_mesh_modifier(obj)
        )
    ]
    if not candidates:
        return {}

    samples = {id(obj): {} for obj, _split in candidates}
    valid = {id(obj): True for obj, _split in candidates}
    base_matrices = {}
    with _preserve_scene_frame(scene):
        scene.frame_set(frames[0])
        for obj, _split in candidates:
            base_matrices[id(obj)] = global_matrix @ obj.matrix_world.copy()

        for frame in frames:
            scene.frame_set(frame)
            for obj, split_material_shapes in candidates:
                object_id = id(obj)
                if not valid[object_id]:
                    continue
                points_by_index = _evaluated_animation_points(
                    obj,
                    base_matrices[object_id],
                    split_material_shapes,
                )
                object_samples = samples[object_id]
                if not object_samples:
                    object_samples.update(
                        (material_index, [])
                        for material_index in points_by_index
                    )
                if set(points_by_index) != set(object_samples) or any(
                    len(points) != len(object_samples[material_index][0])
                    for material_index, points in points_by_index.items()
                    if object_samples[material_index]
                ):
                    valid[object_id] = False
                    object_samples.clear()
                    continue
                for material_index, points in points_by_index.items():
                    object_samples[material_index].append(points)

    animations = {}
    for obj, _split in candidates:
        object_id = id(obj)
        if not valid[object_id]:
            continue
        changing_shapes = {}
        for material_index, point_frames in samples[object_id].items():
            if len(point_frames) != len(frames):
                continue
            baseline = point_frames[0]
            if any(
                abs(value - baseline[vertex_index][axis]) > 1.0e-9
                for points in point_frames[1:]
                for vertex_index, point in enumerate(points)
                for axis, value in enumerate(point)
            ):
                changing_shapes[material_index] = tuple(
                    tuple(component for point in points for component in point)
                    for points in point_frames
                )
        if changing_shapes:
            animations[object_id] = changing_shapes
    return animations


def _sample_material_animations(
    scene,
    mesh_objects,
    frames,
    use_color,
    color_type,
):
    """Sample changing fields for exported Material nodes by material slot."""
    if len(frames) < 2 or not use_color or color_type != "MATERIAL":
        return {}

    candidates = []
    for obj in mesh_objects:
        materials = [slot.material for slot in obj.material_slots]
        if not materials:
            continue
        used_indices = sorted(
            {
                min(max(int(polygon.material_index), 0), len(materials) - 1)
                for polygon in obj.data.polygons
            }
        )
        if len(materials) > 1 and not _object_needs_split_material_shapes(
            obj,
            use_color,
            color_type,
        ):
            continue
        used_materials = [
            (index, materials[index])
            for index in used_indices
            if materials[index] is not None
        ]
        if used_materials:
            candidates.append((obj, used_materials))
    if not candidates:
        return {}

    samples = {
        id(obj): {
            material_index: {field: [] for field in _VRML2_MATERIAL_DEFAULTS}
            for material_index, _material in used_materials
        }
        for obj, used_materials in candidates
    }
    with _preserve_scene_frame(scene):
        for frame in frames:
            scene.frame_set(frame)
            for obj, used_materials in candidates:
                for material_index, material in used_materials:
                    settings = _material_export_settings(material)
                    for field, value in settings.items():
                        samples[id(obj)][material_index][field].append(value)

    animations = {}
    for obj, used_materials in candidates:
        changing_materials = {}
        for material_index, _material in used_materials:
            changing_fields = {}
            material_samples = samples[id(obj)][material_index]
            for field, values in material_samples.items():
                if len(values) != len(frames):
                    continue
                baseline = values[0]
                if isinstance(baseline, tuple):
                    changed = any(
                        abs(component - baseline[axis]) > 1.0e-9
                        for value in values[1:]
                        for axis, component in enumerate(value)
                    )
                else:
                    changed = any(
                        abs(value - baseline) > 1.0e-9
                        for value in values[1:]
                    )
                if changed:
                    changing_fields[field] = tuple(values)
            if changing_fields:
                changing_materials[material_index] = changing_fields
        if changing_materials:
            animations[id(obj)] = changing_materials
    return animations


def _sample_visibility_animations(scene, mesh_objects, frames):
    """Sample Blender render visibility as discrete visible/hidden states."""
    if len(frames) < 2:
        return {}

    samples = {id(obj): [] for obj in mesh_objects}
    with _preserve_scene_frame(scene):
        for frame in frames:
            scene.frame_set(frame)
            for obj in mesh_objects:
                samples[id(obj)].append(not bool(obj.hide_render))

    return {
        object_id: tuple(values)
        for object_id, values in samples.items()
        if any(value != values[0] for value in values[1:])
    }


def _sample_animation_range(scene, objects, matrix, start, end, step,
                            use_modifiers, use_color, color_type):
    """Sample a group with the same endpoints. All channels use local time."""
    frames, animations = _sample_transform_animations(scene, objects, matrix, start, end, step)
    if len(frames) < 2:
        return animations
    fractions = tuple((frame - start) / (end - start) for frame in frames)
    by_id = {id(a["object"]): a for a in animations}
    coordinates = _sample_coordinate_animations(
        scene, objects, matrix, frames, use_modifiers, use_color, color_type
    )
    materials = _sample_material_animations(scene, objects, frames, use_color, color_type)
    visibility = _sample_visibility_animations(scene, objects, frames)
    for samples, flag, field in (
        (coordinates, "has_coordinates", "coordinate_values_by_index"),
        (materials, "has_material", "material_channels_by_index"),
        (visibility, "has_visibility", "visibility_values"),
    ):
        for obj in objects:
            key = id(obj)
            if key not in samples:
                continue
            if key not in by_id:
                by_id[key] = _empty_object_animation(obj, fractions, frames)
                animations.append(by_id[key])
            by_id[key][flag] = True
            by_id[key][field] = samples[key]
    return animations


def _empty_object_animation(obj, fractions, frames):
    """Create a neutral animation record for non-transform animation channels."""
    return {
        "object": obj,
        "fractions": fractions,
        "center": (0.0, 0.0, 0.0),
        "translation_deltas": tuple((0.0, 0.0, 0.0) for _frame in frames),
        "rotation_deltas": tuple((0.0, 0.0, 1.0, 0.0) for _frame in frames),
        "scale_orientation": (0.0, 0.0, 1.0, 0.0),
        "scale_ratios": tuple((1.0, 1.0, 1.0) for _frame in frames),
        "has_translation": False,
        "has_rotation": False,
        "has_scale": False,
    }


def _animation_decimal_places(deltas, requested, maximum=9):
    """Retain enough precision that sampled numeric changes do not disappear."""
    component_count = len(deltas[0]) if deltas else 0
    for decimals in range(requested, maximum + 1):
        formatted = [
            tuple(_format_float(component, decimals) for component in delta)
            for delta in deltas
        ]
        collapsed_change = any(
            any(
                abs(current[axis] - previous[axis]) > 1.0e-9
                for axis in range(component_count)
            )
            and formatted[index] == formatted[index - 1]
            for index, (previous, current) in enumerate(
                zip(deltas, deltas[1:]),
                start=1,
            )
        )
        if not collapsed_change:
            return decimals
    return maximum


def _axis_angle_quaternion(rotation):
    """Convert an axis-angle tuple to a normalized quaternion tuple."""
    x, y, z, angle = (float(value) for value in rotation)
    magnitude = math.sqrt(x * x + y * y + z * z)
    if magnitude <= 1.0e-12 or abs(angle) <= 1.0e-12:
        return (1.0, 0.0, 0.0, 0.0)
    half_angle = angle * 0.5
    sine = math.sin(half_angle) / magnitude
    return (
        math.cos(half_angle),
        x * sine,
        y * sine,
        z * sine,
    )


def _orientations_differ(first, second, tolerance=1.0e-10):
    """Return whether two axis-angle values represent different orientations."""
    first_quaternion = _axis_angle_quaternion(first)
    second_quaternion = _axis_angle_quaternion(second)
    return (
        1.0 - abs(_quaternion_dot(first_quaternion, second_quaternion))
        > tolerance
    )


def _rotation_animation_decimal_places(rotations, requested, maximum=9):
    """Retain enough precision that sampled orientation changes remain visible."""
    for decimals in range(requested, maximum + 1):
        rounded = [
            tuple(
                float(_format_float(component, decimals))
                for component in rotation
            )
            for rotation in rotations
        ]
        collapsed_change = any(
            _orientations_differ(previous, current)
            and not _orientations_differ(
                rounded[index - 1],
                rounded[index],
            )
            for index, (previous, current) in enumerate(
                zip(rotations, rotations[1:]),
                start=1,
            )
        )
        if not collapsed_change:
            return decimals
    return maximum


def _scale_animation_decimal_places(scales, requested, maximum=9):
    """Keep animated positive scale values non-zero and visibly distinct."""
    for decimals in range(requested, maximum + 1):
        formatted = [
            tuple(_format_float(component, decimals) for component in scale)
            for scale in scales
        ]
        if any("0" in scale for scale in formatted):
            continue
        collapsed_change = any(
            any(
                abs(current[axis] - previous[axis]) > 1.0e-9
                for axis in range(3)
            )
            and formatted[index] == formatted[index - 1]
            for index, (previous, current) in enumerate(
                zip(scales, scales[1:]),
                start=1,
            )
        )
        if not collapsed_change:
            return decimals
    return maximum


def _coordinate_animation_decimal_places(point_frames, requested, maximum=9):
    """Keep every genuinely changing animated coordinate from rounding away."""
    for decimals in range(requested, maximum + 1):
        unit = 10 ** -decimals
        collapsed_change = any(
            1.0e-9 < abs(b - a) <= unit and _format_float(a, decimals) == _format_float(b, decimals)
            for previous, current in zip(point_frames, point_frames[1:])
            for a, b in zip(previous, current)
        )
        if not collapsed_change:
            return decimals
    return maximum


def _units(value, decimals):
    """Integer units of the printed decimal, avoiding approximate slope comparisons."""
    return int(f"{value:.{decimals}f}".replace(".", ""))


def _exact_keys(times, rows, holds_only=False):
    """Keep direction/speed changes. Stream large coordinate rows three at a time."""
    if len(times) < 3 or any(a >= b for a, b in zip(times, times[1:])):
        return range(len(times))
    rows = iter(rows)
    a, b = next(rows), next(rows)
    keep = [0]
    for i, c in enumerate(rows, 1):
        if holds_only:
            redundant = a == b == c
        else:
            left, right = times[i] - times[i - 1], times[i + 1] - times[i]
            redundant = all((y - x) * right == (z - y) * left for x, y, z in zip(a, b, c))
        if not redundant:
            keep.append(i)
        a, b = b, c
    keep.append(len(times) - 1)
    return keep


def _mesh_keys(times, channels, precision, mode):
    """Choose common frames for every material so a shared seam stays together."""
    if mode == "OFF" or len(times) < 3 or not channels:
        return range(len(times))
    if any(a >= b for a, b in zip(times, times[1:])):
        return range(len(times))
    if mode == "EXACT":
        return _exact_keys(times, (
            tuple(_units(v, precision[slot]) for slot, values in channels.items() for v in values[i])
            for i in range(len(times))
        ))

    # Compare against the actual WRL samples, including coordinate and time rounding.
    frames = [
        array("d", (round(v, precision[slot]) for slot, values in channels.items() for v in values[i]))
        for i in range(len(times))
    ]
    first = frames[0]
    if not first:
        return range(len(times))
    size = max(max(first[axis::3]) - min(first[axis::3]) for axis in range(3))
    # Cap the tolerance for tiny movements on a much larger object.
    motion = max(abs(x - y) for row in frames for x, y in zip(row, first))
    limit = min(size * (0.0025 if mode == "BALANCED" else 0.005), motion * 0.01)
    keep = {0, len(times) - 1}
    for i in range(1, len(times) - 1):
        if (frames[i - 1] == frames[i]) != (frames[i] == frames[i + 1]):
            keep.add(i)  # Both ends of every pause.
    anchors = sorted(keep)
    pending = list(zip(anchors, anchors[1:]))
    while pending:
        lo, hi = pending.pop()
        if hi - lo < 2:
            continue
        start, end = frames[lo], frames[hi]
        worst, split = limit * limit, None
        for i in range(lo + 1, hi):
            weight = (times[i] - times[lo]) / (times[hi] - times[lo])
            row = frames[i]
            for j in range(0, len(row), 3):
                dx = row[j] - (start[j] + weight * (end[j] - start[j]))
                dy = row[j + 1] - (start[j + 1] + weight * (end[j + 1] - start[j + 1]))
                dz = row[j + 2] - (start[j + 2] + weight * (end[j + 2] - start[j + 2]))
                error = dx * dx + dy * dy + dz * dz
                if error > worst:
                    worst, split = error, i
        if split is not None:
            # Avoid quadratic rescanning of long, alternating tracks. Both
            # halves are checked again, so the same error bound still holds.
            if hi - lo > 64 and min(split - lo, hi - split) < (hi - lo) // 8:
                split = (lo + hi) // 2
            keep.add(split)
            pending.extend(((lo, split), (split, hi)))
    return sorted(keep)


@contextmanager
def _control_at_start(scene, obj, depsgraph):
    """Check button and binding geometry at its exported pose."""
    start = None
    if scene is not None and getattr(obj, "vrml_custom_frame_range", False):
        start = obj.vrml_frame_start
    with _temporary_scene_frame(scene, start):
        yield obj.evaluated_get(depsgraph) if depsgraph is not None else obj


def _animation_sensors(scene, animations, mesh_objects, clicks, loop, use_mesh_modifiers):
    """Share one TouchSensor per clickable mesh, even for several actions."""
    sensors = clicks.copy()
    buttons = set()
    visibility = {
        a["object"]: a["visibility_values"] for a in animations if a.get("has_visibility")
    }
    for animation in animations:
        if animation.get("trigger") == "SCRIPT":
            continue
        obj = animation["object"]
        button = getattr(obj, "vrml_animation_button", None)
        if button is not None:
            buttons.add(button)
        trigger = getattr(obj, "vrml_animation_trigger", "CLICK")
        if trigger == "LOOP":
            if button is not None:
                raise ValueError(f"{obj.name}: clear Animation Button to use Loop")
            animation["trigger"] = "LOOP"
            continue
        if trigger in {"HOVER", "HOVER_TOGGLE"}:
            target = button if button is not None else obj
            if not all(visibility.get(target, ())):
                raise ValueError(
                    f"{target.name} disappears during playback. Choose a visible Animation Button "
                    "as the hover target"
                )
            animation["trigger"] = trigger
        elif trigger == "TOGGLE":
            visible = animation.get("visibility_values", (True,))
            if button is None and not (visible[0] and visible[-1]):
                raise ValueError(
                    f"{obj.name} is hidden at one end of its animation. "
                    "Choose a visible Animation Button so you can click it both ways"
                )
            animation["trigger"] = "TOGGLE"
        elif button is not None:
            animation["trigger"] = "BUTTON"
        elif loop:
            continue
        animation["touch_name"] = sensors.setdefault(
            button if button is not None else obj, animation["touch_name"]
        )
    if buttons:
        exported = set(mesh_objects)
        depsgraph = bpy.context.evaluated_depsgraph_get() if use_mesh_modifiers else None
        for button in buttons:
            if button not in exported:
                raise ValueError(f"Include Animation Button '{button.name}' in your export")
            with _control_at_start(scene, button, depsgraph) as mesh:
                if not mesh.data.polygons:
                    raise ValueError(f"Animation Button '{button.name}' needs mesh faces")
    return sensors


def _write_delay(fw, clock_name, delay, scripted=False):
    """Return the SFTime input for this clock, optionally via a one-shot wait."""
    if not delay:
        return f"{clock_name}.set_startTime"
    gate = clock_name + "Delay"
    timer = clock_name + "Wait"
    fw(f"DEF {timer} TimeSensor {{ cycleInterval {delay:.9g} loop FALSE startTime -1 }}\n")
    fw(f"DEF {gate} Script {{\n")
    fw("\teventIn SFTime request\n\teventIn SFBool waitingChanged\n")
    fw("\teventIn SFBool playingChanged\n")
    fw("\teventOut SFTime waitFrom\n\teventOut SFTime beginMotion\n")
    fw("\tfield SFBool pending FALSE\n\tfield SFBool playing FALSE\n")
    # A wait is separate from playback: the last pose is held, not reset,
    # and a repeating animation never includes the wait in its cycle.
    script = (
        "javascript:function request(t) { "
        "if (!pending && !playing) { pending = true; waitFrom = t; } } "
        "function waitingChanged(active, t) { "
        "if (!active && pending) { pending = false; beginMotion = t; } } "
        "function playingChanged(active) { playing = active; }"
    )
    if scripted:
        fw("\teventIn SFTime cancel\n\teventOut SFTime cancelWait\n")
        script += " function cancel(t) { if (pending) { pending = false; cancelWait = t; } }"
    fw(f"\turl [ {_vrml_quote(script)} ]\n}}\n")
    fw(f"ROUTE {gate}.waitFrom TO {timer}.set_startTime\n")
    fw(f"ROUTE {timer}.isActive TO {gate}.waitingChanged\n")
    fw(f"ROUTE {gate}.beginMotion TO {clock_name}.set_startTime\n")
    fw(f"ROUTE {clock_name}.isActive TO {gate}.playingChanged\n")
    if scripted:
        fw(f"ROUTE {gate}.cancelWait TO {timer}.set_stopTime\n")
    return f"{gate}.request"


def _write_toggle(fw, clock_name, touch_name, index, start_input):
    """Reverse progress, not the key arrays. Only a completed run flips direction."""
    name = f"AnimationToggle_{index}"
    # The TimeSensor ignores start requests while active. Don't count clicks
    # here: an extra click mid-motion must not change the next direction.
    script = (
        "javascript:function tick(f) { "
        "if (finished && f >= 1) return; "
        "fraction_changed = backwards ? 1 - f : f; "
        "finished = f >= 1; "
        "if (finished) backwards = !backwards; }"
    )
    fw(f"DEF {name} Script {{\n")
    fw("\teventIn SFFloat tick\n")
    fw("\teventOut SFFloat fraction_changed\n")
    fw("\tfield SFBool backwards FALSE\n")
    fw("\tfield SFBool finished FALSE\n")
    fw(f"\turl [ {_vrml_quote(script)} ]\n}}\n")
    fw(f"ROUTE {touch_name}.touchTime TO {start_input}\n")
    fw(f"ROUTE {clock_name}.fraction_changed TO {name}.tick\n")
    return name


def _write_hover(fw, clock_name, sensor, index, duration, reversible, start_input, delay):
    """Use the pointer event time to start a clock, with optional mid-run reversal."""
    name = f"AnimationHover_{index}"
    fw(f"DEF {name} Script {{\n")
    fw("\teventIn SFBool over\n")
    fw("\teventOut SFTime beginMotion\n")
    if reversible:
        fw("\teventIn SFTime tick\n")
        fw("\teventOut SFTime endMotion\n")
        fw("\teventOut SFFloat fraction_changed\n")
        fw("\tfield SFBool inside FALSE\n")
        fw("\tfield SFBool running FALSE\n")
        fw("\tfield SFTime changedAt 0\n")
        fw("\tfield SFFloat origin 0\n")
        # Measure from the last pointer change, not the last viewer tick.
        # An exit between ticks therefore retraces only the distance covered.
        # A brief pass over the target must not open it after the pointer
        # has left. Only wait when entering from the fully closed position.
        start = f"(value && origin == 0 ? t + {delay:.9g} : t)" if delay else "t"
        script = (
            "javascript:function sample(t) { "
            f"var delta = Math.max(0, t - changedAt) * {1.0 / duration:.12g}; "
            "return inside ? Math.min(1, origin + delta) : Math.max(0, origin - delta); } "
            "function over(value, t) { "
            "if (inside == value) return; "
            "if (running) origin = sample(t); "
            f"inside = value; changedAt = {start}; fraction_changed = origin; "
            "if (!running) { running = true; beginMotion = t; } } "
            "function tick(t) { "
            "if (!running || t <= changedAt) return; "
            "var p = sample(t); fraction_changed = p; "
            "if (inside ? p >= 1 : p <= 0) { "
            "origin = p; running = false; endMotion = t; } }"
        )
    else:
        script = "javascript:function over(value, t) { if (value) beginMotion = t; }"
    fw(f"\turl [ {_vrml_quote(script)} ]\n}}\n")
    fw(f"ROUTE {sensor}.isOver TO {name}.over\n")
    fw(f"ROUTE {name}.beginMotion TO {start_input}\n")
    if reversible:
        fw(f"ROUTE {clock_name}.time TO {name}.tick\n")
        fw(f"ROUTE {name}.endMotion TO {clock_name}.set_stopTime\n")
        return name
    return clock_name


def _write_transform_animations(
    fw,
    animations,
    cycle_interval,
    loop,
    decimal_places,
    play_together=False,
    start_automatically=False,
    optimization="OFF",
):
    """Write looping, shared-click, or independent animation clocks."""
    if not animations:
        return

    timing_decimals = max(decimal_places, 6)
    fw("\n# Transform animation\n")
    # Explicit buttons and game events always have their own stopped clocks.
    has_default = any(not a.get("trigger") for a in animations)
    delayed_loop = any(
        a.get("start_delay") and (a.get("trigger") == "LOOP" or (loop and not a.get("trigger")))
        for a in animations
    )
    if delayed_loop or (has_default and start_automatically and not loop):
        # Use actual viewer entry time for one-shots and delayed loops.
        fw("DEF AnimationOnLoad ProximitySensor {\n")
        fw("\tsize 1000000000 1000000000 1000000000\n")
        fw("}\n")
    # One synchronized click triggers all timing groups. Share a clock only
    # when both the duration and wait match.
    shared_clocks = {}
    if loop or play_together:
        for animation in animations:
            if not animation.get("trigger"):
                timing = (animation.get("cycle_interval", cycle_interval), animation.get("start_delay", 0))
                if timing not in shared_clocks:
                    suffix = f"Group_{len(shared_clocks) + 1}" if shared_clocks else ""
                    shared_clocks[timing] = "AnimationClock" + suffix
    shared_inputs = []
    for (interval, delay), name in shared_clocks.items():
        fw(f"DEF {name} TimeSensor {{\n")
        fw(f"\tcycleInterval {_format_float(interval, timing_decimals)}\n")
        fw(f"\tloop {'TRUE' if loop else 'FALSE'}\n")
        if not loop:
            fw("\tstartTime -1\n")
        elif delay:
            fw("\tstartTime 0\n\tstopTime 1\n")
        fw("}\n")
        start_input = _write_delay(fw, name, delay)
        shared_inputs.append(start_input)
        if (start_automatically and not loop) or (loop and delay):
            fw(f"ROUTE AnimationOnLoad.enterTime TO {start_input}\n")

    progress_by_control = {}
    for animation_index, animation in enumerate(animations, start=1):
        trigger = animation.get("trigger")
        interval = animation.get("cycle_interval", cycle_interval)
        delay = animation.get("start_delay", 0)
        control = (
            (animation["touch_name"], trigger, interval, delay)
            if trigger in {"TOGGLE", "HOVER", "HOVER_TOGGLE"} else None
        )
        shared_clock = (loop or play_together) and not trigger
        clock_name = (
            shared_clocks[interval, delay]
            if shared_clock
            else animation.get("clock_name", f"AnimationClock_{animation_index}")
        )
        progress_source = clock_name
        if control in progress_by_control:
            # One button can drive several parts or have distinct click and hover actions.
            progress_source = progress_by_control[control]
        elif not shared_clock:
            fw(f"\nDEF {clock_name} TimeSensor {{\n")
            fw(
                "\tcycleInterval %s\n"
                % _format_float(interval, timing_decimals)
            )
            if trigger == "LOOP" and not delay:
                fw("\tloop TRUE\n")
            elif trigger in {"HOVER_TOGGLE", "LOOP"}:
                # Expired on load until the pointer or startup delay triggers it.
                fw("\tloop TRUE\n\tstartTime 0\n\tstopTime 1\n")
            else:
                fw("\tloop FALSE\n\tstartTime -1\n")
            fw("}\n")
            start_input = _write_delay(
                fw, clock_name, 0 if trigger == "HOVER_TOGGLE" else delay, trigger == "SCRIPT"
            )
            if control:
                sensor = animation["touch_name"]
                if trigger == "TOGGLE":
                    progress_source = _write_toggle(fw, clock_name, sensor, animation_index, start_input)
                else:
                    progress_source = _write_hover(
                        fw, clock_name, sensor, animation_index, interval, trigger == "HOVER_TOGGLE",
                        start_input, delay,
                    )
                progress_by_control[control] = progress_source
            elif (start_automatically and not trigger) or (trigger == "LOOP" and delay):
                fw(f"ROUTE AnimationOnLoad.enterTime TO {start_input}\n")

        fractions = animation["fractions"]
        times = fractions if optimization == "OFF" else [_units(f, timing_decimals) for f in fractions]

        def write_keys(values, decimals, holds_only=False, indices=None):
            if indices is None:
                indices = range(len(times))
                if optimization != "OFF":
                    rows = (tuple(_units(v, decimals) for v in row) for row in values)
                    indices = _exact_keys(times, rows, holds_only)
            fw("\tkey [ ")
            for i in indices:
                fw(f"{_format_float(fractions[i], timing_decimals)} ")
            fw("]\n")
            return indices

        if animation["has_translation"]:
            value_decimals = _animation_decimal_places(
                animation["translation_deltas"],
                decimal_places,
            )
            fw(
                f"\nDEF {animation['location_interpolator_name']} "
                "PositionInterpolator {\n"
            )
            indices = write_keys(animation["translation_deltas"], value_decimals)
            fw("\tkeyValue [ ")
            for i in indices:
                delta = animation["translation_deltas"][i]
                fw(
                    "%s %s %s "
                    % tuple(
                        _format_float(component, value_decimals)
                        for component in delta
                    )
                )
            fw("]\n")
            fw("}\n")
            fw(
                f"ROUTE {progress_source}.fraction_changed TO "
                f"{animation['location_interpolator_name']}.set_fraction\n"
            )
            fw(
                f"ROUTE {animation['location_interpolator_name']}.value_changed TO "
                f"{animation['transform_name']}.set_translation\n"
            )

        if animation["has_rotation"]:
            rotation_decimals = _rotation_animation_decimal_places(
                animation["rotation_deltas"],
                decimal_places,
            )
            fw(
                f"\nDEF {animation['rotation_interpolator_name']} "
                "OrientationInterpolator {\n"
            )
            indices = write_keys(animation["rotation_deltas"], rotation_decimals, holds_only=True)
            fw("\tkeyValue [ ")
            for i in indices:
                rotation = animation["rotation_deltas"][i]
                fw(
                    "%s %s %s %s "
                    % tuple(
                        _format_float(component, rotation_decimals)
                        for component in rotation
                    )
                )
            fw("]\n")
            fw("}\n")
            fw(
                f"ROUTE {progress_source}.fraction_changed TO "
                f"{animation['rotation_interpolator_name']}.set_fraction\n"
            )
            fw(
                f"ROUTE {animation['rotation_interpolator_name']}.value_changed TO "
                f"{animation['transform_name']}.set_rotation\n"
            )

        if animation["has_scale"]:
            scale_decimals = _scale_animation_decimal_places(
                animation["scale_ratios"],
                decimal_places,
            )
            fw(
                f"\nDEF {animation['scale_interpolator_name']} "
                "PositionInterpolator {\n"
            )
            indices = write_keys(animation["scale_ratios"], scale_decimals)
            fw("\tkeyValue [ ")
            for i in indices:
                scale = animation["scale_ratios"][i]
                fw(
                    "%s %s %s "
                    % tuple(
                        _format_float(component, scale_decimals)
                        for component in scale
                    )
                )
            fw("]\n")
            fw("}\n")
            fw(
                f"ROUTE {progress_source}.fraction_changed TO "
                f"{animation['scale_interpolator_name']}.set_fraction\n"
            )
            fw(
                f"ROUTE {animation['scale_interpolator_name']}.value_changed TO "
                f"{animation['transform_name']}.set_scale\n"
            )

        coordinate_channels = animation.get("coordinate_values_by_index")
        if coordinate_channels is None and animation.get("has_coordinates", False):
            coordinate_channels = {0: animation["coordinate_values"]}
        precision = {
            slot: _coordinate_animation_decimal_places(values, decimal_places)
            for slot, values in (coordinate_channels or {}).items()
        }
        mesh_indices = _mesh_keys(times, coordinate_channels, precision, optimization)
        for material_index, coordinate_values in (coordinate_channels or {}).items():
            coordinate_name = animation.get("coordinate_names", {}).get(
                material_index,
                animation.get("coordinate_name"),
            )
            interpolator_name = animation.get(
                "coordinate_interpolator_names", {}
            ).get(material_index, animation.get("coordinate_interpolator_name"))
            coordinate_decimals = precision[material_index]
            fw(
                f"\nDEF {interpolator_name} "
                "CoordinateInterpolator {\n"
            )
            write_keys(coordinate_values, coordinate_decimals, indices=mesh_indices)
            fw("\tkeyValue [ ")
            for i in mesh_indices:
                for component in coordinate_values[i]:
                    fw(f"{_format_float(component, coordinate_decimals)} ")
            fw("]\n")
            fw("}\n")
            fw(
                f"ROUTE {progress_source}.fraction_changed TO "
                f"{interpolator_name}.set_fraction\n"
            )
            fw(
                f"ROUTE {interpolator_name}.value_changed TO "
                f"{coordinate_name}.set_point\n"
            )

        for material_index, channels in animation.get(
            "material_channels_by_index",
            {},
        ).items():
            material_name = animation["material_names"][material_index]
            interpolator_names = animation["material_interpolator_names"][material_index]
            for field, _label, vrml_field in _VRML2_ANIMATED_COLOR_FIELDS:
                values = channels.get(field)
                if values is None:
                    continue
                color_decimals = _animation_decimal_places(values, decimal_places)
                interpolator_name = interpolator_names[field]
                fw(f"\nDEF {interpolator_name} ColorInterpolator {{\n")
                indices = write_keys(values, color_decimals, holds_only=True)
                fw("\tkeyValue [ ")
                for i in indices:
                    color = values[i]
                    fw(
                        "%s %s %s "
                        % tuple(
                            _format_float(component, color_decimals)
                            for component in color
                        )
                    )
                fw("]\n")
                fw("}\n")
                fw(
                    f"ROUTE {progress_source}.fraction_changed TO "
                    f"{interpolator_name}.set_fraction\n"
                )
                fw(
                    f"ROUTE {interpolator_name}.value_changed TO "
                    f"{material_name}.set_{vrml_field}\n"
                )

            for field, _label, vrml_field in _VRML2_ANIMATED_SCALAR_FIELDS:
                values = channels.get(field)
                if values is None:
                    continue
                scalar_frames = tuple((value,) for value in values)
                value_decimals = _animation_decimal_places(
                    scalar_frames,
                    decimal_places,
                )
                interpolator_name = interpolator_names[field]
                fw(f"\nDEF {interpolator_name} ScalarInterpolator {{\n")
                indices = write_keys(scalar_frames, value_decimals)
                fw("\tkeyValue [ ")
                for i in indices:
                    fw(f"{_format_float(values[i], value_decimals)} ")
                fw("]\n")
                fw("}\n")
                fw(
                    f"ROUTE {progress_source}.fraction_changed TO "
                    f"{interpolator_name}.set_fraction\n"
                )
                fw(
                    f"ROUTE {interpolator_name}.value_changed TO "
                    f"{material_name}.set_{vrml_field}\n"
                )

        if animation.get("has_visibility", False):
            fw(f"\nDEF {animation['visibility_script_name']} Script {{\n")
            fw("\teventIn SFFloat set_fraction\n")
            fw("\teventOut SFInt32 choice_changed\n")
            fw("\tfield MFFloat key [ ")
            visible = animation["visibility_values"]
            indices = [
                i for i in range(len(times)) if optimization == "OFF"
                or i in (0, len(times) - 1) or visible[i] != visible[i - 1]
            ]
            for i in indices:
                fw(f"{_format_float(fractions[i], timing_decimals)} ")
            fw("]\n")
            fw("\tfield MFInt32 keyValue [ ")
            for i in indices:
                fw("0 " if visible[i] else "-1 ")
            fw("]\n")
            script = (
                "javascript:function set_fraction(value) { "
                "var selected = keyValue[0]; "
                "for (var i = 1; i < key.length; i++) { "
                "if (value < key[i]) break; selected = keyValue[i]; } "
                "choice_changed = selected; }"
            )
            fw(f"\turl [ {_vrml_quote(script)} ]\n")
            fw("}\n")
            fw(
                f"ROUTE {progress_source}.fraction_changed TO "
                f"{animation['visibility_script_name']}.set_fraction\n"
            )
            fw(
                f"ROUTE {animation['visibility_script_name']}.choice_changed TO "
                f"{animation['visibility_switch_name']}.set_whichChoice\n"
            )

        if trigger == "BUTTON" or (not loop and not trigger):
            targets = shared_inputs if shared_clock else (start_input,)
            for target in targets:
                fw(f"ROUTE {animation['touch_name']}.touchTime TO {target}\n")


def _decompose_vrml_transform(matrix):
    """Return a VRML-compatible transform, or None for shear/reflection cases."""
    translation, rotation, scale = matrix.decompose()
    if any(component <= 0.0 for component in scale):
        return None

    rotation_matrix = rotation.to_matrix()
    magnitude = max(1.0, *(abs(value) for row in matrix for value in row))
    tolerance = 1.0e-5 * magnitude
    for row in range(4):
        for column in range(4):
            if row < 3 and column < 3:
                expected = rotation_matrix[row][column] * scale[column]
            elif row < 3 and column == 3:
                expected = translation[row]
            else:
                expected = 1.0 if row == column else 0.0
            if abs(matrix[row][column] - expected) > tolerance:
                return None

    axis, angle = rotation.to_axis_angle()
    if abs(angle) < 1.0e-10:
        axis = (0.0, 0.0, 1.0)
        angle = 0.0

    return tuple(translation), tuple(axis), angle, tuple(scale)


def _matrix_flips_winding(matrix):
    """Return whether the matrix reverses triangle winding."""
    determinant = (
        matrix[0][0]
        * (matrix[1][1] * matrix[2][2] - matrix[1][2] * matrix[2][1])
        - matrix[0][1]
        * (matrix[1][0] * matrix[2][2] - matrix[1][2] * matrix[2][0])
        + matrix[0][2]
        * (matrix[1][0] * matrix[2][1] - matrix[1][1] * matrix[2][0])
    )
    return determinant < 0.0


def _apply_baked_transform(bm, matrix):
    """Transform geometry and preserve outward winding across reflections."""
    bm.transform(matrix)
    if _matrix_flips_winding(matrix):
        bmesh.ops.reverse_faces(bm, faces=list(bm.faces))


def _write_transform_start(fw, transform, decimal_places):
    translation, axis, angle, scale = transform
    decimals = _transform_decimal_places(transform, decimal_places)
    fw("Transform {\n")
    fw(
        "\ttranslation %s %s %s\n"
        % tuple(_format_float(value, decimals) for value in translation)
    )
    fw(
        "\trotation %s %s %s %s\n"
        % tuple(_format_float(value, decimals) for value in (*axis, angle))
    )
    fw(
        "\tscale %s %s %s\n"
        % tuple(_format_float(value, decimals) for value in scale)
    )
    fw("\tchildren [\n")


def _remove_unused_geometry_defs(filepath, geometry_cache):
    """Remove DEF names that were never referenced by a USE statement."""
    unused_names = {
        entry["name"]
        for entry in geometry_cache.values()
        if entry["occurrences"] == 1
    }
    if not unused_names:
        return

    original_mode = stat.S_IMODE(os.stat(filepath).st_mode)
    output_directory = os.path.dirname(os.path.abspath(filepath)) or os.getcwd()
    fd, temporary_path = tempfile.mkstemp(
        prefix=".vrml2-export-",
        suffix=".wrl",
        dir=output_directory,
        text=True,
    )
    try:
        with open(filepath, "r", encoding="utf-8", newline="") as source_file:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as output_file:
                for line in source_file:
                    stripped_line = line.lstrip(" \t")
                    if stripped_line.startswith("geometry DEF "):
                        indentation = line[:len(line) - len(stripped_line)]
                        definition = stripped_line[len("geometry DEF "):]
                        geometry_name, separator, geometry_text = definition.partition(" ")
                        if separator and geometry_name in unused_names:
                            line = f"{indentation}geometry {geometry_text}"
                    output_file.write(line)
        os.chmod(temporary_path, original_mode)
        os.replace(temporary_path, filepath)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.unlink(temporary_path)
        except OSError:
            pass
        raise


def _compact_wrl_file(filepath):
    """Remove indentation and blank lines without loading a large WRL at once."""
    original_mode = stat.S_IMODE(os.stat(filepath).st_mode)
    output_directory = os.path.dirname(os.path.abspath(filepath)) or os.getcwd()
    fd, temporary_path = tempfile.mkstemp(
        prefix=".vrml2-compact-",
        suffix=".wrl",
        dir=output_directory,
        text=True,
    )
    try:
        with open(filepath, "r", encoding="utf-8", newline="") as source_file:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as output_file:
                for line in source_file:
                    compacted = line.lstrip()
                    if compacted.strip():
                        output_file.write(compacted.rstrip("\r\n") + "\n")
        os.chmod(temporary_path, original_mode)
        os.replace(temporary_path, filepath)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.unlink(temporary_path)
        except OSError:
            pass
        raise


def _write_wrz_copy(filepath):
    """Create a deterministic gzip-compressed WRZ copy beside the WRL."""
    output_directory = os.path.dirname(os.path.abspath(filepath)) or os.getcwd()
    wrz_path = os.path.splitext(filepath)[0] + ".wrz"
    original_mode = stat.S_IMODE(os.stat(filepath).st_mode)
    fd, temporary_path = tempfile.mkstemp(
        prefix=".vrml2-compress-",
        suffix=".wrz",
        dir=output_directory,
    )
    try:
        with open(filepath, "rb") as source_file:
            with os.fdopen(fd, "wb") as raw_output:
                with gzip.GzipFile(
                    filename="",
                    mode="wb",
                    fileobj=raw_output,
                    compresslevel=9,
                    mtime=0,
                ) as compressed_output:
                    while True:
                        chunk = source_file.read(1024 * 1024)
                        if not chunk:
                            break
                        compressed_output.write(chunk)
        os.chmod(temporary_path, original_mode)
        os.replace(temporary_path, wrz_path)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.unlink(temporary_path)
        except OSError:
            pass
        raise
    return wrz_path


def _mesh_data_identity(obj):
    """Return an export-session identity for an object's original mesh data."""
    mesh = obj.data
    as_pointer = getattr(mesh, "as_pointer", None)
    return as_pointer() if as_pointer is not None else id(mesh)


def _write_material_node(
    fw,
    settings,
    indent,
    decimal_places,
    material_name=None,
):
    """Write one VRML Material node from normalized export settings."""
    material_decimals = min(decimal_places, 4)
    material_def = f"DEF {material_name} " if material_name else ""
    fw(f"{indent}material {material_def}Material {{\n")
    for field, vrml_name in (
        ("diffuse_color", "diffuseColor"),
        ("emissive_color", "emissiveColor"),
        ("specular_color", "specularColor"),
    ):
        if field not in settings:
            continue
        color_text = " ".join(
            _format_float(value, material_decimals)
            for value in settings[field]
        )
        fw(f"{indent}\t{vrml_name} {color_text}\n")
    for field, vrml_name in (
        ("ambient_intensity", "ambientIntensity"),
        ("shininess", "shininess"),
        ("transparency", "transparency"),
    ):
        if field not in settings:
            continue
        value_text = _format_float(settings[field], material_decimals)
        fw(f"{indent}\t{vrml_name} {value_text}\n")
    fw(f"{indent}}}\n")


def save_bmesh(
    fw,
    bm,
    base_dst,
    use_color,
    color_type,
    material_colors,
    color_domain,
    color_layer,
    use_uv,
    uv_image,
    path_mode,
    copy_set,
    geometry_cache=None,
    geometry_group=None,
    indent="",
    decimal_places=6,
    deduplicate_uvs=True,
    crease_angle=0.0,
    material_settings=None,
    two_sided_faces=False,
    coordinate_name=None,
    material_name=None,
    normal_transform=None,
):
    """Write one triangulated BMesh as a VRML Shape node."""
    base_src = os.path.dirname(bpy.data.filepath) or os.getcwd()
    single_material_color = (
        use_color
        and color_type == "MATERIAL"
        and len(material_colors) == 1
    )
    if material_settings is None:
        material_settings = [
            {"diffuse_color": tuple(color)}
            for color in material_colors
        ]

    fw(f"{indent}Shape {{\n")
    fw(f"{indent}\tappearance Appearance {{\n")
    if single_material_color:
        settings = (
            material_settings[0]
            if material_settings
            else {"diffuse_color": tuple(material_colors[0])}
        )
        _write_material_node(
            fw,
            settings,
            f"{indent}\t\t",
            decimal_places,
            material_name,
        )
    else:
        # A Shape whose Appearance has no material field is unlit, and an RGB
        # texture is then drawn flat at full brightness instead of being shaded
        # (VRML97 4.14.2 and table 4.5). Writing an empty Material keeps every
        # exported Shape lit using the VRML97 material defaults.
        fw(f"{indent}\t\tmaterial Material {{\n")
        fw(f"{indent}\t\t}}\n")

    if use_uv:
        filepath = uv_image.filepath
        filepath_full = os.path.normpath(
            bpy.path.abspath(filepath, library=uv_image.library)
        )
        # path_reference() decides Match from the Blender-relative "//" prefix
        # and resolves the path itself, so it needs the stored filepath rather
        # than an already-absolute one. Passing an absolute path here made Match
        # behave like Absolute for every image. The normalized absolute path is
        # still used below for the file name.
        filepath_ref = bpy_extras.io_utils.path_reference(
            filepath,
            base_src,
            base_dst,
            path_mode,
            "textures",
            copy_set,
            uv_image.library,
        )
        filepath_base = os.path.basename(filepath_full)

        # path_reference() has already applied the selected path mode, so its
        # result is the reference the user asked for. Appending the absolute
        # source path on top of it defeated Strip Path and Copy, and wrote
        # machine-local directory names into the exported file. The bare file
        # name stays as an additional VRML url alternative for viewers that
        # resolve textures beside the exported .wrl.
        image_urls = _unique_strings([filepath_ref, filepath_base])

        fw(f"{indent}\t\ttexture ImageTexture {{\n")
        fw(
            f"{indent}\t\t\turl [ %s ]\n"
            % " ".join(_vrml_quote(url) for url in image_urls)
        )
        fw(f"{indent}\t\t}}\n")
    fw(f"{indent}\t}}\n")

    geometry_buffer = io.StringIO()
    _write_indexed_face_set(
        geometry_buffer.write,
        bm,
        use_color and not single_material_color,
        color_type,
        material_colors,
        color_domain,
        color_layer,
        use_uv,
        decimal_places,
        deduplicate_uvs,
        crease_angle,
        two_sided_faces,
        coordinate_name,
        normal_transform,
    )
    geometry_text = geometry_buffer.getvalue()
    geometry_indent = f"{indent}\t"
    reused = False

    if geometry_cache is None:
        fw(f"{geometry_indent}geometry ")
        fw(_indent_after_first_line(geometry_text, geometry_indent))
    else:
        geometry_digest = hashlib.sha256(geometry_text.encode("utf-8")).digest()
        cache_key = (geometry_group, geometry_digest)
        cache_entry = geometry_cache.get(cache_key)
        if cache_entry is None:
            geometry_name = f"Geometry_{len(geometry_cache) + 1}"
            geometry_cache[cache_key] = {
                "name": geometry_name,
                "occurrences": 1,
            }
            fw(f"{geometry_indent}geometry DEF {geometry_name} ")
            fw(_indent_after_first_line(geometry_text, geometry_indent))
        else:
            geometry_name = cache_entry["name"]
            cache_entry["occurrences"] += 1
            fw(f"{geometry_indent}geometry USE {geometry_name}\n")
            reused = True

    fw(f"{indent}}}\n")
    return reused


def _face_material_index(face, material_count):
    """Return a valid material index for one face, matching Blender's fallback."""
    material_index = getattr(face, "material_index", 0)
    if material_index < 0 or material_index >= material_count:
        return 0
    return material_index


def _material_bmesh_subset(bm, material_index, material_count):
    """Copy only the faces assigned to one material into a compact BMesh."""
    subset = bm.copy()
    other_faces = [
        face
        for face in subset.faces
        if _face_material_index(face, material_count) != material_index
    ]
    if other_faces:
        bmesh.ops.delete(subset, geom=other_faces, context="FACES")
    subset.verts.index_update()
    subset.faces.index_update()
    return subset


def save_object(
    fw,
    global_matrix,
    obj,
    base_dst,
    use_mesh_modifiers,
    use_color,
    color_type,
    use_uv,
    path_mode,
    copy_set,
    decimal_places,
    deduplicate_uvs,
    geometry_cache,
    geometry_group,
    two_sided_faces=False,
    coordinate_name=None,
    material_name=None,
    material_names=None,
    coordinate_names=None,
    export_normals=False,
):
    """Evaluate and export one mesh or static Blender Text object."""
    if obj.type not in {"MESH", "FONT"}:
        raise TypeError(f"Expected a mesh or text object, got {obj.type!r}")

    two_sided_faces = two_sided_faces or getattr(obj, "vrml_two_sided_faces", False)
    obj_eval = None
    mesh_owner = None
    bm = None
    try:
        if use_mesh_modifiers:
            if obj.mode == "EDIT":
                obj.update_from_editmode()

            depsgraph = bpy.context.evaluated_depsgraph_get()
            obj_eval = obj.evaluated_get(depsgraph)
            mesh_owner = obj_eval
            mesh = obj_eval.to_mesh(
                preserve_all_data_layers=True,
                depsgraph=depsgraph,
            )
        elif obj.type == "FONT":
            mesh_owner = obj
            mesh = obj.to_mesh()
        else:
            if export_normals and obj.mode == "EDIT":
                obj.update_from_editmode()
            mesh = obj.data

        if obj.type == "FONT" and (mesh is None or not mesh.polygons):
            return 0
        if mesh_owner is None and obj.mode == "EDIT" and not export_normals:
            bm = bmesh.from_edit_mesh(mesh).copy()
        else:
            bm = bmesh.new()
            bm.from_mesh(mesh)

        normal_transform = None
        if export_normals and len(mesh.corner_normals):
            from mathutils import Matrix

            _store_corner_normals(bm, mesh)
            normal_transform = Matrix.Identity(3)
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        crease_angle = _crease_angle_for_mesh(obj, bm, use_mesh_modifiers)
        if normal_transform is None:
            _split_sharp_edges_for_crease_angle(bm, crease_angle)
        object_matrix = obj_eval.matrix_world if obj_eval is not None else obj.matrix_world
        export_matrix = global_matrix @ object_matrix
        transform = (
            _decompose_vrml_transform(export_matrix)
            if geometry_cache is not None
            else None
        )
        if (
            transform is None
            and geometry_cache is not None
            and _matrix_flips_winding(export_matrix)
        ):
            # VRML97 Transform.scale must be positive. Move one fixed local
            # reflection into the mesh so all mirrored linked copies can USE
            # the same geometry, while their remaining transforms stay legal.
            from mathutils import Matrix

            reflection = Matrix.Identity(4)
            reflection[0][0] = -1.0
            mirrored_transform = _decompose_vrml_transform(
                export_matrix @ reflection
            )
            if mirrored_transform is not None:
                _apply_baked_transform(bm, reflection)
                if normal_transform is not None:
                    normal_transform = reflection.to_3x3()
                transform = mirrored_transform
        if transform is None:
            _apply_baked_transform(bm, export_matrix)
            if normal_transform is not None:
                normal_transform = export_matrix.to_3x3().inverted_safe().transposed()
        if normal_transform is not None:
            bm.normal_update()
        bm.verts.index_update()
        bm.faces.index_update()

        materials = []
        material_colors = []
        material_settings = []
        color_domain = None
        color_layer = None
        uv_image = None

        if use_color:
            if color_type == "VERTEX":
                color_domain, color_layer = _active_color_layer(bm, mesh)
                if color_layer is None:
                    color_type = "MATERIAL"

            if color_type == "MATERIAL":
                material_object = obj_eval if obj_eval is not None else obj
                materials = [slot.material for slot in material_object.material_slots]
                if not materials:
                    materials = list(mesh.materials)
                if not materials:
                    use_color = False
                else:
                    material_settings = [
                        _material_export_settings(material)
                        for material in materials
                    ]
                    material_colors = [
                        settings["diffuse_color"]
                        for settings in material_settings
                    ]

        if use_uv:
            if bm.loops.layers.uv.active is None:
                use_uv = False

        material_count = len(material_settings)
        used_material_indices = (
            sorted(
                {
                    _face_material_index(face, material_count)
                    for face in bm.faces
                }
            )
            if material_count
            else []
        )
        split_material_shapes = (
            use_color
            and color_type == "MATERIAL"
            and material_count > 1
            and bool(used_material_indices)
            and any(
                len(material_settings[index]) > 1
                for index in used_material_indices
            )
        )

        if use_uv and not split_material_shapes:
            uv_image = _guess_object_image(obj)
            if uv_image is None or not getattr(uv_image, "filepath", ""):
                use_uv = False

        if transform is not None:
            _write_transform_start(fw, transform, decimal_places)

        reusable_geometry_cache = geometry_cache if transform is not None else None
        reused = 0
        if split_material_shapes:
            for material_index in used_material_indices:
                subset = _material_bmesh_subset(bm, material_index, material_count)
                try:
                    subset_image = (
                        _guess_material_image(materials[material_index])
                        if use_uv
                        else None
                    )
                    subset_use_uv = bool(
                        subset_image is not None
                        and getattr(subset_image, "filepath", "")
                    )
                    reused += save_bmesh(
                        fw,
                        subset,
                        base_dst,
                        True,
                        "MATERIAL",
                        [material_colors[material_index]],
                        None,
                        None,
                        subset_use_uv,
                        subset_image,
                        path_mode,
                        copy_set,
                        reusable_geometry_cache,
                        geometry_group if reusable_geometry_cache is not None else None,
                        "\t\t" if transform is not None else "",
                        decimal_places,
                        deduplicate_uvs,
                        crease_angle,
                        [material_settings[material_index]],
                        two_sided_faces,
                        (
                            coordinate_names.get(material_index)
                            if coordinate_names
                            else None
                        ),
                        material_names.get(material_index) if material_names else None,
                        normal_transform,
                    )
                finally:
                    subset.free()
        else:
            reused = save_bmesh(
                fw,
                bm,
                base_dst,
                use_color,
                color_type,
                material_colors,
                color_domain,
                color_layer,
                use_uv,
                uv_image,
                path_mode,
                copy_set,
                reusable_geometry_cache,
                geometry_group if reusable_geometry_cache is not None else None,
                "\t\t" if transform is not None else "",
                decimal_places,
                deduplicate_uvs,
                crease_angle,
                material_settings,
                two_sided_faces,
                coordinate_name,
                (
                    material_name
                    or (material_names.get(0) if material_names else None)
                ),
                normal_transform,
            )
        if transform is not None:
            fw("\t]\n")
            fw("}\n")
        return reused
    finally:
        if bm is not None:
            bm.free()
        if mesh_owner is not None:
            mesh_owner.to_mesh_clear()


def save(
    operator,
    context,
    filepath="",
    global_matrix=None,
    use_selection=False,
    use_mesh_modifiers=True,
    use_color=True,
    color_type="MATERIAL",
    use_uv=True,
    path_mode="AUTO",
    geometry_reuse="LINKED",
    decimal_places=6,
    deduplicate_uvs=True,
    include_object_comments=True,
    compact_output=False,
    create_wrz=False,
    two_sided_faces=False,
    export_animation=False,
    animation_loop=False,
    animation_frame_step=1,
    animation_play_together=False,
    animation_start_automatically=False,
    export_interactive=False,
    export_static_text_as_mesh=False,
    export_normals=False,
    animation_optimization="OFF",
):
    """Export objects from the current context to a VRML 2.0 file."""
    if global_matrix is None:
        from mathutils import Matrix

        global_matrix = Matrix.Identity(4)

    scene = context.scene
    source_objects = context.selected_objects if use_selection else scene.objects
    mesh_objects = [obj for obj in source_objects if obj.type == "MESH"]
    static_text_objects = [
        obj for obj in source_objects if obj.type == "FONT" and obj.data.body.strip()
    ] if export_static_text_as_mesh else []

    copy_set = set()
    if geometry_reuse not in {"LINKED", "IDENTICAL", "OFF"}:
        raise ValueError(f"Unknown geometry reuse mode: {geometry_reuse!r}")
    if not 0 <= decimal_places <= 9:
        raise ValueError("Decimal places must be between 0 and 9")
    if animation_frame_step < 1:
        raise ValueError("Animation frame step must be at least 1")
    if animation_optimization not in {"OFF", "EXACT", "BALANCED", "SMALL"}:
        raise ValueError("Unknown animation optimization mode")

    if not mesh_objects and not static_text_objects and not export_interactive:
        operator.report({"WARNING"}, "No mesh objects or enabled static text were available to export")
        return {"CANCELLED"}

    animation_frame = None
    transform_animations = []
    animation_cycle_interval = 0.0
    if export_animation:
        animation_frame = scene.frame_start
        fps_base = float(scene.render.fps_base)
        if fps_base <= 0 or scene.render.fps <= 0:
            raise ValueError("Scene frame rate must be greater than zero")
        fps = float(scene.render.fps) / fps_base
        animation_cycle_interval = (scene.frame_end - scene.frame_start) / fps
        groups = {}
        for obj in mesh_objects:
            start, end = scene.frame_start, scene.frame_end
            if getattr(obj, "vrml_custom_frame_range", False):
                start, end = obj.vrml_frame_start, obj.vrml_frame_end
                if end <= start:
                    raise ValueError(
                        f"{obj.name}: Custom Frame Range End ({end}) must be after Start ({start})"
                    )
            groups.setdefault((start, end), []).append(obj)

        for (start, end), objects in groups.items():
            with _temporary_scene_frame(scene, start if start != scene.frame_start else None):
                group = _sample_animation_range(
                    scene, objects, global_matrix, start, end, animation_frame_step,
                    use_mesh_modifiers, use_color, color_type,
                )
            for animation in group:
                obj = animation["object"]
                speed = getattr(obj, "vrml_animation_speed", 1.0)
                delay = getattr(obj, "vrml_animation_delay", 0.0)
                if not math.isfinite(speed) or speed <= 0 or not math.isfinite(delay) or delay < 0:
                    raise ValueError(f"{obj.name}: check Playback Speed and Start Delay")
                animation["start_frame"] = start
                animation["cycle_interval"] = (end - start) / fps / speed
                animation["start_delay"] = delay
            transform_animations.extend(group)

        for index, animation in enumerate(transform_animations, start=1):
            animation["transform_name"] = f"AnimatedTransform_{index}"
            animation["location_interpolator_name"] = f"LocationInterpolator_{index}"
            animation["rotation_interpolator_name"] = f"RotationInterpolator_{index}"
            animation["scale_interpolator_name"] = f"ScaleInterpolator_{index}"
            coordinate_indices = sorted(
                animation.get("coordinate_values_by_index", {})
            )
            multiple_coordinate_shapes = len(coordinate_indices) > 1
            animation["coordinate_names"] = {}
            animation["coordinate_interpolator_names"] = {}
            for material_index in coordinate_indices:
                suffix = (
                    f"_{material_index + 1}" if multiple_coordinate_shapes else ""
                )
                animation["coordinate_names"][material_index] = (
                    f"AnimatedCoordinates_{index}{suffix}"
                )
                animation["coordinate_interpolator_names"][material_index] = (
                    f"CoordinateInterpolator_{index}{suffix}"
                )
            material_indices = sorted(
                animation.get("material_channels_by_index", {})
            )
            multiple_materials = len(material_indices) > 1
            animation["material_names"] = {}
            animation["material_interpolator_names"] = {}
            for material_index in material_indices:
                suffix = f"_{material_index + 1}" if multiple_materials else ""
                animation["material_names"][material_index] = (
                    f"AnimatedMaterial_{index}{suffix}"
                )
                animation["material_interpolator_names"][material_index] = {
                    field: (
                        f"ColorInterpolator_{index}{suffix}"
                        if field == "diffuse_color"
                        else f"{label}Interpolator_{index}{suffix}"
                    )
                    for field, label, _vrml_field in (
                        _VRML2_ANIMATED_COLOR_FIELDS
                        + _VRML2_ANIMATED_SCALAR_FIELDS
                    )
                }
            animation["clock_name"] = f"AnimationClock_{index}"
            animation["touch_name"] = f"AnimationTouch_{index}"
            animation["visibility_switch_name"] = f"VisibilitySwitch_{index}"
            animation["visibility_script_name"] = f"VisibilityScript_{index}"
            animation.setdefault("has_coordinates", False)
            animation.setdefault("has_material", False)
            animation.setdefault("has_visibility", False)
    # Object pointers in the saved settings can have different Python wrappers.
    animations_by_object = {a["object"]: a for a in transform_animations}
    if export_animation:
        for obj in mesh_objects:
            if obj in animations_by_object:
                continue
            if getattr(obj, "vrml_custom_frame_range", False):
                raise ValueError(
                    f"{obj.name}: no animation exported in frames {obj.vrml_frame_start}–"
                    f"{obj.vrml_frame_end}. Check keyframes, Sample Every and export options"
                )
            if getattr(obj, "vrml_animation_trigger", "CLICK") == "LOOP":
                raise ValueError(f"{obj.name}: Loop needs an exported animation")
            if getattr(obj, "vrml_animation_trigger", "CLICK") in {"HOVER", "HOVER_TOGGLE"}:
                raise ValueError(
                    f"{obj.name} has a hover trigger but no exported animation. "
                    "Choose the trigger on the moving mesh and check the scene frame range"
                )
            if getattr(obj, "vrml_animation_toggle", False):
                raise ValueError(
                    f"{obj.name} has Toggle on Click but no exported animation. "
                    "Enable it on the moving mesh and check the scene frame range"
                )
            if getattr(obj, "vrml_animation_button", None):
                raise ValueError(
                    f"{obj.name} has an Animation Button but no exported animation. "
                    "Check the frame range, Sample Every and export options"
                )

    ctr_clicks = {}
    ctr_materials = {}
    ctr_rig = None
    kept_live_text = []
    # Resolve targets after sampling, before opening the destination. Check
    # evaluated faces and place live text at the same frame as the mesh export.
    with _temporary_scene_frame(scene, animation_frame):
        if export_interactive:
            from . import interactive

            script, events, nodes, ctr_clicks, ctr_materials = interactive.prepare(
                scene, mesh_objects, use_selection, use_mesh_modifiers, global_matrix,
                animations_by_object if export_animation else None,
            )
            if ctr_materials and (not use_color or color_type != "MATERIAL"):
                raise ValueError("CTR glow bindings require Colors / Materials and Material Settings")
            ctr_rig = io.StringIO()
            interactive.write_rig(ctr_rig.write, script, events, nodes, decimal_places)
            live_text = {binding.target for binding, _, _, _ in nodes if binding.kind == "TEXT"}
            kept_live_text = [obj.name for obj in static_text_objects if obj in live_text]
            static_text_objects = [obj for obj in static_text_objects if obj not in live_text]
        sensors = _animation_sensors(
            scene, transform_animations, mesh_objects, ctr_clicks, animation_loop, use_mesh_modifiers
        )
    export_objects = mesh_objects + static_text_objects

    geometry_cache = {} if geometry_reuse != "OFF" else None
    mesh_data_counts = {}
    if geometry_reuse == "LINKED":
        for obj in export_objects:
            mesh_key = _mesh_data_identity(obj)
            mesh_data_counts[mesh_key] = mesh_data_counts.get(mesh_key, 0) + 1
    reused_geometry_count = 0
    base_dst = os.path.dirname(os.path.abspath(filepath)) or os.getcwd()

    with _temporary_scene_frame(scene, animation_frame), open(
        filepath, "w", encoding="utf-8", newline="\n"
    ) as file:
        fw = file.write
        fw("#VRML V2.0 utf8\n")
        fw("# Exported from Blender with the VRML2 Exporter extension\n")
        if ctr_rig is not None or any(
            a.get("trigger") or a["start_delay"] or getattr(a["object"], "vrml_custom_frame_range", False)
            or getattr(a["object"], "vrml_animation_speed", 1.0) != 1.0
            for a in transform_animations
        ):
            from . import interactive

            interactive.write_world_info(fw, scene.name)

        for obj in export_objects:
            if include_object_comments:
                fw("\n# Object: %r\n" % obj.name)
            else:
                fw("\n")
            object_geometry_cache = geometry_cache
            geometry_group = "IDENTICAL" if geometry_reuse == "IDENTICAL" else None
            if geometry_reuse == "LINKED":
                mesh_key = _mesh_data_identity(obj)
                if mesh_data_counts[mesh_key] < 2:
                    object_geometry_cache = None
                    geometry_group = None
                else:
                    geometry_group = ("LINKED", mesh_key)
            animation = animations_by_object.get(obj) if animations_by_object else None
            # Transform deltas, deformation and material keys all assume this
            # exact base pose. The outer context restores the user's timeline.
            base_frame = animation["start_frame"] if animation else animation_frame
            if base_frame is not None and scene.frame_current != base_frame:
                scene.frame_set(base_frame)
            sensor = sensors.get(obj) if sensors else None
            ctr_material = ctr_materials.get(obj) if ctr_rig is not None else None
            if sensor and animation is None:
                fw(f"Group {{\n\tchildren [\n\t\tDEF {sensor} TouchSensor {{ }}\n")
            if animation is not None and animation["has_coordinates"]:
                object_geometry_cache = None
                geometry_group = None
            object_buffer = io.StringIO() if animation is not None else None
            object_writer = object_buffer.write if object_buffer is not None else fw
            reused_geometry_count += save_object(
                object_writer,
                global_matrix,
                obj,
                base_dst,
                use_mesh_modifiers,
                use_color,
                color_type,
                use_uv,
                path_mode,
                copy_set,
                decimal_places,
                deduplicate_uvs,
                object_geometry_cache,
                geometry_group,
                two_sided_faces=two_sided_faces,
                coordinate_name=(
                    animation["coordinate_names"].get(0)
                    if animation is not None and animation["has_coordinates"]
                    else None
                ),
                coordinate_names=(
                    animation["coordinate_names"]
                    if animation is not None and animation["has_coordinates"]
                    else None
                ),
                material_names=(
                    animation["material_names"]
                    if animation is not None and animation["has_material"]
                    else None
                ),
                material_name=ctr_material,
                **({"export_normals": True} if export_normals and not (
                    animation is not None and animation["has_coordinates"]
                ) else {}),
            )
            if sensor and animation is None:
                fw("\t]\n}\n")
            if animation is not None:
                fw(f"DEF {animation['transform_name']} Transform {{\n")
                if animation["has_rotation"] or animation["has_scale"]:
                    fw(
                        "\tcenter %s %s %s\n"
                        % tuple(
                            _format_float(component, decimal_places)
                            for component in animation["center"]
                        )
                    )
                if animation["has_scale"]:
                    fw(
                        "\tscaleOrientation %s %s %s %s\n"
                        % tuple(
                            _format_float(component, decimal_places)
                            for component in animation["scale_orientation"]
                        )
                    )
                fw("\tchildren [\n")
                if animation["has_visibility"]:
                    initial_choice = 0 if animation["visibility_values"][0] else -1
                    fw(
                        f"\t\tDEF {animation['visibility_switch_name']} Switch {{\n"
                    )
                    fw(f"\t\t\twhichChoice {initial_choice}\n")
                    fw("\t\t\tchoice [\n")
                    fw(_indent_block(object_buffer.getvalue(), "\t\t\t\t"))
                    fw("\t\t\t]\n")
                    fw("\t\t}\n")
                else:
                    fw(_indent_block(object_buffer.getvalue(), "\t\t"))
                if sensor:
                    fw(f"\t\tDEF {sensor} TouchSensor {{ }}\n")
                fw("\t]\n")
                fw("}\n")

        _write_transform_animations(
            fw,
            transform_animations,
            animation_cycle_interval,
            animation_loop,
            decimal_places,
            animation_play_together,
            animation_start_automatically,
            animation_optimization,
        )

    if geometry_cache is not None:
        _remove_unused_geometry_defs(filepath, geometry_cache)

    if compact_output:
        _compact_wrl_file(filepath)

    if ctr_rig is not None:
        # Compact output trims whitespace line by line. Preserve the script's
        # multiline string exactly, including whitespace inside JS literals.
        with open(filepath, "a", encoding="utf-8", newline="\n") as file:
            file.write(ctr_rig.getvalue())

    wrz_path = _write_wrz_copy(filepath) if create_wrz else None

    bpy_extras.io_utils.path_reference_copy(copy_set)
    message = f"Exported {len(mesh_objects)} mesh object(s) to VRML2"
    if static_text_objects:
        message += f"; included {len(static_text_objects)} static text object(s)"
    if reused_geometry_count:
        message += f"; reused {reused_geometry_count} geometries with DEF/USE"
    if transform_animations:
        location_count = sum(
            animation["has_translation"] for animation in transform_animations
        )
        rotation_count = sum(
            animation["has_rotation"] for animation in transform_animations
        )
        scale_count = sum(
            animation["has_scale"] for animation in transform_animations
        )
        deformation_count = sum(
            animation.get("has_coordinates", False)
            for animation in transform_animations
        )
        material_count = sum(
            animation.get("has_material", False)
            for animation in transform_animations
        )
        visibility_count = sum(
            animation.get("has_visibility", False)
            for animation in transform_animations
        )
        message += (
            f"; animated {len(transform_animations)} object transform(s)"
            f" ({location_count} location, {rotation_count} rotation, "
            f"{scale_count} scale, {deformation_count} deformation, "
            f"{material_count} material, {visibility_count} visibility)"
        )
    if wrz_path is not None:
        message += f"; created {os.path.basename(wrz_path)}"
    if kept_live_text:
        labels = ", ".join(kept_live_text[:3])
        if len(kept_live_text) > 3:
            labels += f" and {len(kept_live_text) - 3} more"
        message += f"; kept game-controlled text live ({labels})"
    operator.report({"INFO"}, message)
    return {"FINISHED"}
