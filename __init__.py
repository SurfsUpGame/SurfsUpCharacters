# Rigs a character for SurfsUp, checks a character against the game's limits and exports it as a GLB.
import json
import math
import os
import re
import struct
import sys
import tempfile
import textwrap

import blf
import bpy
import gpu
from bpy_extras.io_utils import ExportHelper
from bpy_extras.view3d_utils import location_3d_to_region_2d
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import intersect_point_line

# The same limits as Scripts/workshop_model.gd in the game, a test there compares them.
MAX_BYTES = 20 * 1024 * 1024
MAX_TRIANGLES = 60000
MAX_SURFACES = 8
MAX_IMAGES = 24
MAX_IMAGE_PIXELS = 32 * 1024 * 1024
MAX_IMAGE_SIDE = 2048
MAX_TEXTURE_SIDE = 1024
MIN_HEIGHT = 0.3
MAX_HEIGHT = 3.2
MAX_HIP_HEIGHT = 1.3
MAX_REACH = 1.5
MAX_FOOT_OFFSET = 0.3
LOCAL_NAME_MAX = 40

MAX_ARM_SLOPE = 15
MANNEQUIN_HEIGHT = 1.8
MARKERS = {
    'Head': 'Head', 'LeftArm': 'Shoulder', 'LeftForeArm': 'Elbow', 'LeftHand': 'Wrist',
    'LeftUpLeg': 'Hip', 'LeftLeg': 'Knee', 'LeftFoot': 'Ankle',
}

# Left side and center joints in meters: x left, y back, z up.
JOINTS = {
    'Hips': (0, 0, 1.0), 'Spine': (0, 0, 1.1), 'Spine1': (0, 0, 1.2), 'Spine2': (0, 0, 1.3),
    'Neck': (0, 0.02, 1.48), 'Head': (0, 0, 1.57),
    'LeftShoulder': (0.05, 0.02, 1.42), 'LeftArm': (0.17, 0.03, 1.42),
    'LeftForeArm': (0.44, 0.03, 1.42), 'LeftHand': (0.7, 0.03, 1.42),
    'LeftHandThumb1': (0.73, 0, 1.405), 'LeftHandThumb2': (0.765, -0.02, 1.385),
    'LeftHandThumb3': (0.79, -0.035, 1.37),
    'LeftUpLeg': (0.09, 0, 0.95), 'LeftLeg': (0.09, 0, 0.51),
    'LeftFoot': (0.09, 0.02, 0.09), 'LeftToeBase': (0.09, -0.1, 0.03),
}
for finger, x, y in (('Index', 0.79, 0.0), ('Middle', 0.795, 0.022), ('Ring', 0.79, 0.044), ('Pinky', 0.78, 0.066)):
    for part, offset in enumerate((0, 0.038, 0.066), 1):
        JOINTS[f'LeftHand{finger}{part}'] = (x + offset, y, 1.42)

# Bone: (parent, rest rotation as w, x, y, z). The game's shared animations rely on these rotations.
BONES = {
    'Hips': (None, (0.70253, 0.71166, 0.00000, 0.00000)),
    'Spine': ('Hips', (0.75731, 0.65306, 0.00000, 0.00000)),
    'Spine1': ('Spine', (0.75731, 0.65306, 0.00000, 0.00000)),
    'Spine2': ('Spine1', (0.74883, 0.66276, 0.00000, 0.00000)),
    'Neck': ('Spine2', (0.74883, 0.66276, 0.00000, 0.00000)),
    'Head': ('Neck', (0.74883, 0.66276, 0.00000, 0.00000)),
    'RightShoulder': ('Spine2', (0.01922, -0.62991, 0.77628, -0.01559)),
    'RightArm': ('RightShoulder', (0.00000, -0.70711, 0.70711, 0.00000)),
    'RightForeArm': ('RightArm', (0.00000, -0.70711, 0.70711, 0.00000)),
    'RightHand': ('RightForeArm', (0.00000, -0.70711, 0.70711, 0.00000)),
    'RightHandThumb1': ('RightHand', (0.13553, -0.82468, 0.50194, -0.22267)),
    'RightHandThumb2': ('RightHandThumb1', (0.13627, -0.82055, 0.50995, -0.21927)),
    'RightHandThumb3': ('RightHandThumb2', (0.13683, -0.81740, 0.51587, -0.21681)),
    'RightHandIndex1': ('RightHand', (0.00000, -0.70722, 0.70699, 0.00000)),
    'RightHandIndex2': ('RightHandIndex1', (0.00000, 0.70704, -0.70717, 0.00000)),
    'RightHandIndex3': ('RightHandIndex2', (0.00000, -0.70710, 0.70711, 0.00000)),
    'RightHandMiddle1': ('RightHand', (0.00000, -0.70746, 0.70675, 0.00000)),
    'RightHandMiddle2': ('RightHandMiddle1', (0.00000, 0.70686, -0.70735, 0.00000)),
    'RightHandMiddle3': ('RightHandMiddle2', (0.00000, -0.70709, 0.70713, 0.00000)),
    'RightHandRing1': ('RightHand', (0.00000, 0.70700, -0.70722, 0.00000)),
    'RightHandRing2': ('RightHandRing1', (0.00000, 0.70715, -0.70706, 0.00000)),
    'RightHandRing3': ('RightHandRing2', (0.00000, 0.70723, -0.70698, 0.00000)),
    'RightHandPinky1': ('RightHand', (0.00000, -0.70674, 0.70747, 0.00000)),
    'RightHandPinky2': ('RightHandPinky1', (0.00000, -0.70614, 0.70807, 0.00000)),
    'RightHandPinky3': ('RightHandPinky2', (0.00001, -0.70649, 0.70772, 0.00000)),
    'LeftShoulder': ('Spine2', (0.01921, -0.62990, -0.77628, 0.01559)),
    'LeftArm': ('LeftShoulder', (0.00000, -0.70711, -0.70711, 0.00000)),
    'LeftForeArm': ('LeftArm', (0.00000, -0.70711, -0.70711, 0.00000)),
    'LeftHand': ('LeftForeArm', (0.00000, -0.70711, -0.70711, 0.00000)),
    'LeftHandThumb1': ('LeftHand', (0.13560, -0.82427, -0.50275, 0.22233)),
    'LeftHandThumb2': ('LeftHandThumb1', (0.13625, -0.82063, -0.50982, 0.21931)),
    'LeftHandThumb3': ('LeftHandThumb2', (0.13670, -0.81789, -0.51503, 0.21708)),
    'LeftHandIndex1': ('LeftHand', (0.00000, -0.70708, -0.70714, 0.00000)),
    'LeftHandIndex2': ('LeftHandIndex1', (0.00000, -0.70715, -0.70706, 0.00000)),
    'LeftHandIndex3': ('LeftHandIndex2', (0.00000, -0.70710, -0.70711, 0.00000)),
    'LeftHandMiddle1': ('LeftHand', (0.00000, -0.70708, -0.70713, 0.00000)),
    'LeftHandMiddle2': ('LeftHandMiddle1', (0.00000, -0.70710, -0.70711, 0.00000)),
    'LeftHandMiddle3': ('LeftHandMiddle2', (0.00000, 0.70711, 0.70710, 0.00000)),
    'LeftHandRing1': ('LeftHand', (0.00000, -0.70711, -0.70710, 0.00000)),
    'LeftHandRing2': ('LeftHandRing1', (0.00000, -0.70711, -0.70710, 0.00000)),
    'LeftHandRing3': ('LeftHandRing2', (0.00000, 0.70711, 0.70710, 0.00000)),
    'LeftHandPinky1': ('LeftHand', (0.00000, 0.70855, 0.70566, 0.00000)),
    'LeftHandPinky2': ('LeftHandPinky1', (0.00001, 0.70840, 0.70581, 0.00001)),
    'LeftHandPinky3': ('LeftHandPinky2', (0.00000, -0.70836, -0.70586, 0.00000)),
    'RightUpLeg': ('Hips', (0.00000, 0.00000, 0.70434, -0.70986)),
    'RightLeg': ('RightUpLeg', (0.00000, 0.00000, 0.73087, -0.68251)),
    'RightFoot': ('RightLeg', (0.00000, 0.00000, -0.33528, 0.94212)),
    'RightToeBase': ('RightFoot', (0.00000, 0.00000, -0.00004, 1.00000)),
    'LeftUpLeg': ('Hips', (0.00000, 0.00000, -0.70434, 0.70987)),
    'LeftLeg': ('LeftUpLeg', (0.00000, 0.00000, 0.73088, -0.68251)),
    'LeftFoot': ('LeftLeg', (0.00000, 0.00000, 0.33528, -0.94212)),
    'LeftToeBase': ('LeftFoot', (0.00000, 0.00000, -0.00004, 1.00000)),
}


# Unreal style names, also used by Quaternius and KayKit. Side endings such as _l and .L are read separately.
ALIASES = {
    'pelvis': 'Hips', 'hips': 'Hips', 'spine': 'Spine', 'spine01': 'Spine', 'spine02': 'Spine1', 'spine03': 'Spine2',
    'chest': 'Spine2', 'neck': 'Neck', 'neck01': 'Neck', 'head': 'Head', 'clavicle': 'Shoulder', 'shoulder': 'Shoulder',
    'upperarm': 'Arm', 'lowerarm': 'ForeArm', 'forearm': 'ForeArm', 'hand': 'Hand',
    'thigh': 'UpLeg', 'upperleg': 'UpLeg', 'calf': 'Leg', 'lowerleg': 'Leg', 'shin': 'Leg',
    'foot': 'Foot', 'ball': 'ToeBase', 'toe': 'ToeBase', 'toes': 'ToeBase',
}
for _finger in ('Thumb', 'Index', 'Middle', 'Ring', 'Pinky'):
    for _part in '123':
        ALIASES[f'{_finger.lower()}0{_part}'] = f'Hand{_finger}{_part}'


class Problem(Exception):
    pass


def find_rig():
    active = bpy.context.view_layer.objects.active
    if active and active.type == 'ARMATURE':
        return active
    if active and active.type == 'MESH' and rig_of(active):
        return rig_of(active)
    rigs = [o for o in bpy.context.view_layer.objects if o.type == 'ARMATURE' and o.visible_get()]
    if len(rigs) != 1:
        raise Problem(f"Found {len(rigs)} visible armatures. Click the one to export, then try again."
                      if rigs else "There is no armature. Add the SurfsUp rig and skin your model to it.")
    return rigs[0]


def rig_of(mesh):
    skinned = next((m.object for m in mesh.modifiers if m.type == 'ARMATURE' and m.object), None)
    return skinned or (mesh.parent if mesh.parent_type == 'BONE' else None)


# The template's name for a bone, or the bone's own name when the game has no such bone.
def short(name):
    plain = re.sub(r'^mixamorig\d*:', '', name)
    if plain in BONES:
        return plain
    side = re.search(r'[._]([lr])$', plain, re.IGNORECASE)
    stem = re.sub(r'[._ ]', '', plain[:side.start()] if side else plain).lower()
    part = ALIASES.get(stem, '')
    full = ('Left' if side[1] in 'lL' else 'Right') + part if side else part
    return full if full in BONES else name


# Maps every bone to the game bone that takes its weights, and every game bone to the bone that stands for it.
def map_bones(source):
    hosts, names = {}, {}
    for bone in source.data.bones:
        host = short(bone.name)
        if host in BONES and host not in names:
            names[host] = bone.name
        else:
            host = hosts[bone.parent.name] if bone.parent else 'Hips'
        hosts[bone.name] = host
    return hosts, names


# Copies a mesh as it looks now, with its modifiers applied.
def bake_mesh(source, name):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    data = bpy.data.meshes.new_from_object(
        source.evaluated_get(depsgraph), preserve_all_data_layers=True, depsgraph=depsgraph)
    data.transform(source.matrix_world)
    if source.matrix_world.determinant() < 0:
        data.flip_normals()
    copy = bpy.data.objects.new(name, data)
    for group in source.vertex_groups[len(copy.vertex_groups):]:
        copy.vertex_groups.new(name=group.name)
    if source.parent_type == 'BONE':
        copy.vertex_groups.clear()
        copy.vertex_groups.new(name=source.parent_bone).add(range(len(data.vertices)), 1.0, 'REPLACE')
    return copy


# Moves every weight onto the game's bones and returns how many vertices have none.
def fold_weights(mesh, hosts):
    target = [hosts.get(g.name) for g in mesh.vertex_groups]
    weights = {}
    loose = 0
    for vertex in mesh.data.vertices:
        total = 0.0
        for g in vertex.groups:
            if g.group < len(target) and target[g.group] and g.weight > 0.0:
                bone = weights.setdefault(target[g.group], {})
                bone[vertex.index] = bone.get(vertex.index, 0.0) + g.weight
                total += g.weight
        loose += total == 0.0
    mesh.vertex_groups.clear()
    for name, values in weights.items():
        group = mesh.vertex_groups.new(name=name)
        for index, weight in values.items():
            group.add([index], weight, 'REPLACE')
    return loose


# The game never shows more than 1024 pixels, so larger textures would only slow the download.
def shrink_textures(mesh, copies):
    for index, material in enumerate(mesh.data.materials):
        if material is None or not material.node_tree:
            continue
        if material not in copies:
            copies[material] = material.copy()
            for node in copies[material].node_tree.nodes:
                image = node.image if node.type == 'TEX_IMAGE' else None
                if image and max(image.size) > MAX_TEXTURE_SIDE:
                    if image not in copies:
                        scale = MAX_TEXTURE_SIDE / max(image.size)
                        copies[image] = image.copy()
                        copies[image].scale(*(max(1, round(side * scale)) for side in image.size))
                    node.image = copies[image]
        mesh.data.materials[index] = copies[material]


# Fewer objects draw faster in the game, and only the word Tint in a name matters there.
def join_parts(parts):
    groups = {}
    for part in parts:
        layers = part.data.uv_layers
        for name in [layer.name for layer in layers if layer != layers.active]:
            layers.remove(layers[name])
        if layers:
            layers[0].name = 'UVMap'
        tint = 'tint' in part.name.lower()
        groups.setdefault((tint, len(layers), *sorted(c.name for c in part.data.color_attributes)), []).append(part)
    for (tint, *_layers), group in groups.items():
        select(group)
        if len(group) > 1:
            bpy.ops.object.join()
        group[0].name = 'Tint' if tint else 'Body'
    return [group[0] for group in groups.values()]


# Gives every bone the template's name, parent and rotation, with its head on the model's own joint.
def straighten(rig, names, joints):
    bpy.ops.object.mode_set(mode='EDIT')
    bones = rig.data.edit_bones
    # The mark keeps a new name from colliding with another bone's old one.
    for new, old in names.items():
        bones[old].name = '#' + new
    for bone in list(bones):
        bone.use_connect = False
        if bone.name.startswith('#'):
            bone.name = bone.name[1:]
        else:
            bones.remove(bone)
    for name, (parent, rotation) in BONES.items():
        if name not in bones:
            continue
        while parent and parent not in bones:
            parent = BONES[parent][0]
        bone = bones[name]
        bone.parent = bones[parent] if parent else None
        length = max(bone.length, 0.01)
        bone.matrix = Matrix.Translation(joints[name]) @ Quaternion(rotation).to_matrix().to_4x4()
        bone.length = length
    bpy.ops.object.mode_set(mode='OBJECT')


# What the game would say about this file, read the same way the game reads it.
def check_glb(path):
    with open(path, 'rb') as file:
        data = file.read()
    json_size = struct.unpack_from('<I', data, 12)[0]
    gltf = json.loads(data[20:20 + json_size])
    binary = 28 + json_size
    surfaces = [p for m in gltf.get('meshes', []) for p in m['primitives']]
    triangles = sum(gltf['accessors'][p['indices']]['count'] for p in surfaces) // 3
    errors = []
    if len(data) > MAX_BYTES:
        errors.append(f"The file is {len(data) / 1024 / 1024:.1f} MB, the limit is {MAX_BYTES // 1024 // 1024} MB.")
    if triangles > MAX_TRIANGLES:
        errors.append(f"{triangles} triangles, the limit is {MAX_TRIANGLES}. A Decimate modifier can lower them.")
    if len(surfaces) > MAX_SURFACES:
        errors.append(f"{len(surfaces)} materials, the limit is {MAX_SURFACES}. Put several textures on one image, or "
                      "remove materials you do not need.")
    images = gltf.get('images', [])
    if len(images) > MAX_IMAGES:
        errors.append(f"{len(images)} textures, the limit is {MAX_IMAGES}.")
    pixels = 0
    for image in images:
        view = gltf['bufferViews'][image['bufferView']]
        start = binary + view.get('byteOffset', 0)
        width, height = image_size(data[start:start + view['byteLength']])
        name = image.get('name', 'A texture')
        if not width or not height:
            errors.append(f"{name} must be a PNG or JPEG.")
        elif max(width, height) > MAX_IMAGE_SIDE:
            errors.append(f"{name} is {width} x {height}, the limit is {MAX_IMAGE_SIDE} pixels.")
        pixels += width * height
    if pixels > MAX_IMAGE_PIXELS:
        errors.append("The textures are too large together, make some of them smaller.")
    return errors, f"{triangles} triangles, {len(surfaces)} materials, {len(images)} textures, {len(data) / 1048576:.1f} MB"


def image_size(data):
    if data[:4] == b'\x89PNG':
        return struct.unpack_from('>II', data, 16)
    at = 2
    while data[:2] == b'\xff\xd8' and at + 9 <= len(data) and data[at] == 0xFF:
        if 0xC0 <= data[at + 1] <= 0xC2:
            return struct.unpack_from('>HH', data, at + 5)[::-1]
        at += 2 + struct.unpack_from('>H', data, at + 2)[0]
    return 0, 0


def check_shape(meshes, joints):
    points = [v.co for o in meshes for v in o.data.vertices]
    low, high = (Vector(side(p[axis] for p in points) for axis in range(3)) for side in (min, max))
    height = high.z - low.z
    errors = []
    if not MIN_HEIGHT <= height <= MAX_HEIGHT:
        errors.append(f"The model is {height:.2f} m tall, it must be {MIN_HEIGHT} to {MAX_HEIGHT} m. Scale the "
                      "armature, the model follows.")
    if joints['Hips'].z > MAX_HIP_HEIGHT:
        errors.append(f"The hips are {joints['Hips'].z:.2f} m high, the limit is {MAX_HIP_HEIGHT} m. Make the body smaller.")
    if abs(low.z) > MAX_FOOT_OFFSET:
        errors.append(f"The feet are at {low.z:.2f} m, move the model so they stand at height 0.")
    reach = max(abs(side[axis]) for side in (low, high) for axis in (0, 1))
    if reach > MAX_REACH:
        errors.append(f"The model reaches {reach:.2f} m from the center, the limit is {MAX_REACH} m.")
    return errors, f"{height:.2f} m tall, hips at {joints['Hips'].z:.2f} m"


def arm_slope(joints):
    slopes = [0.0]
    for side in ('Left', 'Right'):
        if side + 'Arm' in joints and side + 'Hand' in joints:
            arm = joints[side + 'Hand'] - joints[side + 'Arm']
            slopes.append(math.degrees(math.atan2(math.hypot(arm.y, arm.z), abs(arm.x))))
    return max(slopes)


# Lost when a material has more in it than the image and plain values that a GLB can hold.
def lost_colors(materials):
    names = []
    for material in materials:
        nodes = material.node_tree.nodes if material and material.node_tree else []
        shader = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'), None)
        color = shader and shader.inputs['Base Color']
        if nodes and not shader or color and color.is_linked \
                and color.links[0].from_node.type not in ('TEX_IMAGE', 'MIX', 'VERTEX_COLOR', 'ATTRIBUTE', 'GROUP'):
            names.append(material.name)
    return names


# Builds the GLB in a temporary folder and moves it to path when nothing is wrong. Returns (kind, text) lines.
def export(path='', use_pose=False):
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    source = find_rig()
    visible = [o for o in bpy.context.view_layer.objects if o.type == 'MESH' and o.visible_get()]
    meshes = [o for o in visible if rig_of(o) == source]
    if not meshes:
        raise Problem(f"No visible mesh is skinned to {source.name}. Select your model, then the armature, press "
                      "Ctrl+P and pick With Automatic Weights.")
    hosts, names = map_bones(source)
    if 'Hips' not in names:
        raise Problem("The armature has no Hips bone. Use the SurfsUp rig, or rename the bones to match it.")
    joints = {new: source.matrix_world @ (source.pose.bones[old].head if use_pose else source.data.bones[old].head_local)
              for new, old in names.items()}
    for side in ('UpLeg', 'Arm'):
        if {'Left' + side, 'Right' + side} <= names.keys() and joints['Left' + side].x <= joints['Right' + side].x:
            raise Problem("The model must face the front view (numpad 1), with its left side on +X.")

    pose_position = source.data.pose_position
    source.data.pose_position = 'POSE' if use_pose else 'REST'
    bpy.context.view_layer.update()
    selected, active = list(bpy.context.selected_objects), bpy.context.view_layer.objects.active
    # Steps the originals aside, so the copies keep clean names in the GLB.
    titles = {item: item.name for item in [source, *meshes]}
    for item, title in titles.items():
        item.name = '_' + title
    rig = bpy.data.objects.new('Armature', source.data.copy())
    made = [rig]
    copies = {}
    errors = []
    try:
        rig.data.pose_position = 'REST'
        rig.data.transform(source.matrix_world)
        bpy.context.scene.collection.objects.link(rig)
        for mesh in meshes:
            copy = bake_mesh(mesh, titles[mesh])
            made.append(copy)
            loose = fold_weights(copy, hosts)
            if loose:
                errors.append(f"{titles[mesh]} has {loose} vertices with no bone weight. Weight paint them, or parent "
                              "it to the armature again With Automatic Weights.")
            shrink_textures(copy, copies)
            bpy.context.scene.collection.objects.link(copy)
            copy.parent = rig
            copy.modifiers.new('Armature', 'ARMATURE').object = rig
        if not any(o.data.polygons for o in made[1:]):
            raise Problem("The skinned meshes have no faces.")
        made[1:] = join_parts(made[1:])
        select(made)
        straighten(rig, names, joints)
        shape_errors, size = check_shape(made[1:], joints)
        with tempfile.TemporaryDirectory() as folder:
            built = os.path.join(folder, 'character.glb')
            bpy.ops.export_scene.gltf(
                filepath=built, export_format='GLB', use_selection=True, export_animations=False,
                export_rest_position_armature=True, export_yup=True, export_skins=True, export_morph=False)
            file_errors, contents = check_glb(built)
            errors += shape_errors + file_errors
            if path and not errors:
                with open(built, 'rb') as file, open(path, 'wb') as target:
                    target.write(file.read())
    finally:
        if bpy.context.object and bpy.context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        for item in made:
            remove(item)
        for copy in copies.values():
            (bpy.data.images if isinstance(copy, bpy.types.Image) else bpy.data.materials).remove(copy)
        for item, title in titles.items():
            item.name = title
        source.data.pose_position = pose_position
        bpy.ops.object.select_all(action='DESELECT')
        for item in selected:
            item.select_set(True)
        bpy.context.view_layer.objects.active = active

    notes = []
    slope = arm_slope(joints)
    if slope > MAX_ARM_SLOPE:
        notes.append(f"The arms are {slope:.0f} degrees away from a T-pose, so they will look bent in the game. "
                     "Press T-Pose Arms.")
    for mesh in visible:
        if rig_of(mesh) != source:
            notes.append(f"{mesh.name} is not skinned to the armature, so it is left out.")
    for name in lost_colors({m for o in meshes for m in o.data.materials}):
        notes.append(f"The color of {name} comes from nodes a GLB cannot hold. Bake it to an image texture.")
    facts = [size, contents]
    if not any('tint' in o.name.lower() for o in meshes):
        facts.append("No object has Tint in its name, so the player's color will not show on this character.")
    missing = [b for b in BONES if b not in names and not re.search(r'Hand.+\d', b)]
    if missing:
        facts.append("Bones not in this rig: " + ", ".join(missing))
    return [(kind, text) for kind, texts in (('ERROR', errors), ('WARNING', notes), ('INFO', facts)) for text in texts]


def template_joints(height):
    joints = {n: Vector(p) * height / MANNEQUIN_HEIGHT for n, p in JOINTS.items()}
    joints.update({n.replace('Left', 'Right'): Vector((-p.x, p.y, p.z)) for n, p in joints.items() if 'Left' in n})
    return joints


def add_rig(joints):
    scale = (joints['Head'].z - joints['LeftFoot'].z) / (JOINTS['Head'][2] - JOINTS['LeftFoot'][2])
    rig = bpy.data.objects.new('Armature', bpy.data.armatures.new('SurfsUpRig'))
    rig.show_in_front = True
    bpy.context.collection.objects.link(rig)
    select([rig])
    bpy.ops.object.mode_set(mode='EDIT')
    for name, (parent, rotation) in BONES.items():
        if name not in joints:
            continue
        bone = rig.data.edit_bones.new(name)
        bone.length = 0.1
        bone.matrix = Matrix.Translation(joints[name]) @ Quaternion(rotation).to_matrix().to_4x4()
        children = [(joints[c] - joints[name]).length for c, (p, _r) in BONES.items() if p == name and c in joints]
        end = 0.2 if name == 'Head' else 0.07 if 'Toe' in name else 0.1 if name.endswith('Hand') else 0.022
        bone.length = max(min(children, default=end * scale), 0.001)
        bone.parent = rig.data.edit_bones[parent] if parent else None
    bpy.ops.object.mode_set(mode='OBJECT')
    return rig


def select(objects):
    bpy.ops.object.select_all(action='DESELECT')
    for item in objects:
        item.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]


def joined(meshes):
    copies = [bake_mesh(mesh, 'Proxy') for mesh in meshes]
    for copy in copies:
        copy.vertex_groups.clear()
        copy.data.materials.clear()
        bpy.context.scene.collection.objects.link(copy)
    select(copies)
    if len(copies) > 1:
        bpy.ops.object.join()
    return copies[0]


def markers():
    return {o['surfsup_joint']: o for o in bpy.context.scene.objects if 'surfsup_joint' in o}


# Guesses each joint from the model's height and its left fingertip. Works for a T-pose and an A-pose.
def guess_markers(points):
    low, high = (Vector(side(p[axis] for p in points) for axis in range(3)) for side in (min, max))
    height = high.z - low.z
    center = Vector(((low.x + high.x) / 2, (low.y + high.y) / 2, low.z))
    places = {n: Vector(JOINTS[n]) * height / MANNEQUIN_HEIGHT for n in MARKERS}
    tip = max((p for p in points if p.z - low.z > height * 0.3), key=lambda p: p.x) - center
    shoulder = places['LeftArm']
    shoulder.x = min(shoulder.x, tip.x * 0.45)
    for name in ('LeftForeArm', 'LeftHand'):
        along = (JOINTS[name][0] - JOINTS['LeftArm'][0]) / (0.88 - JOINTS['LeftArm'][0])
        places[name] = shoulder.lerp(tip, along)
    return center, height, places


def place_markers(meshes):
    for marker in markers().values():
        bpy.data.objects.remove(marker)
    mirrored = [m.name for m in meshes if any(d.type == 'MIRROR' for d in m.modifiers)]
    if mirrored:
        raise Problem(f"Apply the Mirror modifier on {', '.join(mirrored)} first, or both sides follow one arm.")
    proxy = joined(meshes)
    center, height, places = guess_markers([v.co.copy() for v in proxy.data.vertices])
    remove(proxy)
    for name, place in places.items():
        left = add_marker(name, MARKERS[name], center + place, height)
        if name == 'Head':
            left.lock_location[0] = True
            head = left
            continue
        right = add_marker(name.replace('Left', 'Right'), MARKERS[name] + ' Right', left.location, height)
        for axis, driver in enumerate(right.driver_add('location')):
            source = driver.driver.variables.new()
            source.name = 'left'
            source.targets[0].id = left
            source.targets[0].data_path = f'location[{axis}]'
            driver.driver.expression = f'{2 * center.x!r} - left' if axis == 0 else 'left + 0'
    for index, mesh in enumerate(meshes):
        head[f'mesh{index}'] = mesh
    set_mirror(bpy.context.scene, None)
    select([head])


def add_marker(joint, label, place, height):
    marker = bpy.data.objects.new(label, None)
    marker['surfsup_joint'] = joint
    marker.empty_display_type = 'SPHERE'
    marker.empty_display_size = height * 0.02
    marker.show_in_front = True
    marker.location = place
    bpy.context.collection.objects.link(marker)
    return marker


def set_mirror(scene, _context):
    for marker in markers().values():
        if marker.animation_data:
            for driver in marker.animation_data.drivers:
                driver.mute = not scene.surfsup_mirror
            marker.hide_select = scene.surfsup_mirror


# Draws the markers as a stick figure over the model.
def draw_markers():
    found = markers()
    region, view = bpy.context.region, bpy.context.region_data
    spots = {n: location_3d_to_region_2d(region, view, m.matrix_world.translation) for n, m in found.items()}
    if len(spots) < 13 or None in spots.values():
        return
    chest, pelvis = ((spots['Left' + n] + spots['Right' + n]) / 2 for n in ('Arm', 'UpLeg'))
    lines = [spots['Head'], chest, chest, pelvis]
    for side in ('Left', 'Right'):
        arm, leg = ([spots[side + n] for n in names] for names in (('Arm', 'ForeArm', 'Hand'), ('UpLeg', 'Leg', 'Foot')))
        lines += [chest, arm[0], arm[0], arm[1], arm[1], arm[2], pelvis, leg[0], leg[0], leg[1], leg[1], leg[2]]
    scale = bpy.context.preferences.system.ui_scale
    gpu.state.blend_set('ALPHA')
    shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
    shader.uniform_float('viewportSize', gpu.state.viewport_get()[2:])
    shader.uniform_float('lineWidth', 3 * scale)
    shader.uniform_float('color', (0.31, 0.89, 0.88, 0.7))
    batch_for_shader(shader, 'LINES', {'pos': [(*p, 0) for p in lines]}).draw(shader)
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    for name, spot in spots.items():
        follows = found[name].hide_select
        for radius, color in ((8, (0.02, 0.07, 0.12, 1)), (6, (1, 0.82, 0.4, 1) if found[name].select_get()
                                                           else (0.31, 0.89, 0.88, 0.5 if follows else 1))):
            rim = [spot + Vector((math.cos(a), math.sin(a))) * radius * scale for a in (i * math.pi / 8 for i in range(17))]
            shader.uniform_float('color', color)
            corners = [p for i in range(16) for p in (spot, rim[i], rim[i + 1])]
            batch_for_shader(shader, 'TRIS', {'pos': [(*p, 0) for p in corners]}).draw(shader)
        if not follows:
            blf.size(0, 12 * scale)
            blf.color(0, 1, 1, 1, 1)
            blf.enable(0, blf.SHADOW)
            blf.shadow(0, 5, 0, 0, 0, 1)
            blf.position(0, spot.x + 12 * scale, spot.y + 8 * scale, 0)
            blf.draw(0, MARKERS.get(name, found[name].name))
            blf.disable(0, blf.SHADOW)
    gpu.state.blend_set('NONE')


# Moves a point to the middle of the body part it is over, as seen from the front. A gap wider than max_gap ends the part.
def center_depth(tree, point, front, max_gap):
    start = Vector((point.x, front - 1.0, point.z))
    first = last = None
    inside = 0
    while True:
        hit, normal, _face, _distance = tree.ray_cast(start, Vector((0, 1, 0)))
        if hit is None or last and inside <= 0 and hit.y - last.y > max_gap:
            break
        first = first or hit
        last = hit
        inside = max(0, inside + (1 if normal.y < 0 else -1))
        start = hit + Vector((0, 1e-4, 0))
    return Vector((point.x, (first.y + last.y) / 2, point.z)) if first else point


def joints_from_markers(proxy):
    points = [v.co for v in proxy.data.vertices]
    front, floor = min(p.y for p in points), min(p.z for p in points)
    tree = BVHTree.FromPolygons(points, [tuple(p.vertices) for p in proxy.data.polygons])
    bpy.context.view_layer.update()
    max_gap = (max(p.z for p in points) - floor) * 0.03
    joints = {n: center_depth(tree, m.matrix_world.translation, front, max_gap) for n, m in markers().items()}
    legs = (joints['LeftUpLeg'] + joints['RightUpLeg']) / 2
    scale = (joints['Head'].z - legs.z) / (JOINTS['Head'][2] - JOINTS['LeftUpLeg'][2])
    if scale <= 0:
        raise Problem("The Head marker must be above the Hip markers.")
    hips = center_depth(tree, legs + Vector((0, 0, 0.05 * scale)), front, max_gap)
    joints['Hips'] = hips
    for name in ('Spine', 'Spine1', 'Spine2', 'Neck'):
        along = (JOINTS[name][2] - JOINTS['Hips'][2]) / (JOINTS['Head'][2] - JOINTS['Hips'][2])
        joints[name] = hips.lerp(joints['Head'], along)
    for side in ('Left', 'Right'):
        arm, foot = joints[side + 'Arm'], joints[side + 'Foot']
        joints[side + 'Shoulder'] = Vector((joints['Spine2'].x, arm.y, arm.z)).lerp(arm, 0.3)
        reach = 0.08 * scale
        toes = min((p.y for p in points if abs(p.x - foot.x) < reach and p.z < foot.z), default=foot.y - reach)
        joints[side + 'ToeBase'] = Vector((foot.x, foot.y + (toes - foot.y) * 0.7, floor + (foot.z - floor) / 3))
    return joints


# Blender's automatic weights fail on open or overlapping meshes, so they run on a closed copy and are transferred.
def skin(meshes, rig, proxy):
    height = max(v.co.z for v in proxy.data.vertices) - min(v.co.z for v in proxy.data.vertices)
    select([proxy])
    remesh = proxy.modifiers.new('Remesh', 'REMESH')
    remesh.mode = 'VOXEL'
    remesh.voxel_size = height / 150
    bpy.ops.object.modifier_apply(modifier=remesh.name)
    select([rig, proxy])
    bpy.ops.object.parent_set(type='ARMATURE_AUTO')
    weigh_loose(proxy, rig)
    for mesh in meshes:
        for name in BONES:
            if name in mesh.vertex_groups:
                mesh.vertex_groups.remove(mesh.vertex_groups[name])
        for old in [m for m in mesh.modifiers if m.type == 'ARMATURE']:
            mesh.modifiers.remove(old)
    select([proxy, *meshes])
    bpy.ops.object.data_transfer(
        data_type='VGROUP_WEIGHTS', vert_mapping='POLYINTERP_NEAREST', layers_select_src='ALL',
        layers_select_dst='NAME', mix_mode='REPLACE')
    for mesh in meshes:
        place = mesh.matrix_world.copy()
        mesh.parent = rig
        mesh.matrix_world = place
        mesh.modifiers.new('Armature', 'ARMATURE').object = rig


# Ties vertices that automatic weights left out to their nearest bone.
def weigh_loose(mesh, rig):
    for vertex in mesh.data.vertices:
        if sum(g.weight for g in vertex.groups) > 0.0:
            continue
        nearest = min(rig.data.bones, key=lambda b: distance_to_bone(vertex.co, b))
        group = mesh.vertex_groups.get(nearest.name) or mesh.vertex_groups.new(name=nearest.name)
        group.add([vertex.index], 1.0, 'REPLACE')


def distance_to_bone(point, bone):
    near, along = intersect_point_line(point, bone.head_local, bone.tail_local)
    near = bone.head_local if along < 0 else bone.tail_local if along > 1 else near
    return (point - near).length


def remove(item):
    data = item.data
    bpy.data.objects.remove(item)
    if data:
        (bpy.data.meshes if isinstance(data, bpy.types.Mesh) else bpy.data.armatures).remove(data)


# Builds and skins a rig from the markers, then stands the model where the game expects it.
def build_rig():
    placed = markers()
    head = placed.get('Head', {})
    meshes = [head[key] for key in head.keys() if key.startswith('mesh') and head[key]]
    if not meshes or len(placed) < 13:
        raise Problem("Press Place Markers first.")
    proxy = joined(meshes)
    try:
        low, high = (Vector(side(v.co[axis] for v in proxy.data.vertices) for axis in range(3)) for side in (min, max))
        joints = joints_from_markers(proxy)
        rig = add_rig(joints)
        skin(meshes, rig, proxy)
    finally:
        remove(proxy)
    height = high.z - low.z
    scale = 1.0 if MIN_HEIGHT <= height <= MAX_HEIGHT else MANNEQUIN_HEIGHT / height
    center = Vector((joints['Hips'].x, joints['Hips'].y, low.z))
    rig.matrix_world = Matrix.Scale(scale, 4) @ Matrix.Translation(-center)
    for marker in placed.values():
        bpy.data.objects.remove(marker)
    select([rig])
    if arm_slope(joints) > MAX_ARM_SLOPE:
        level_arms(rig)
    return rig


# Poses the arms straight out to the sides, which is how the game's animations expect them.
def level_arms(rig):
    _hosts, names = map_bones(rig)
    turn = rig.matrix_world.to_quaternion()
    for side, out in (('Left', 1), ('Right', -1)):
        for start, end in (('Arm', 'ForeArm'), ('ForeArm', 'Hand')):
            if side + start not in names or side + end not in names:
                continue
            bpy.context.view_layer.update()
            bone, child = rig.pose.bones[names[side + start]], rig.pose.bones[names[side + end]]
            aim = turn.inverted() @ Vector((out, 0, 0))
            swing = (child.head - bone.head).rotation_difference(aim).to_matrix().to_4x4()
            pivot = Matrix.Translation(bone.head)
            bone.matrix = pivot @ swing @ pivot.inverted() @ bone.matrix
    bpy.context.view_layer.update()
    bpy.context.scene.surfsup_use_pose = True


# Where the game looks for characters that are not on the Workshop yet.
def models_folder():
    home = os.path.expanduser('~')
    root = {
        'win32': os.environ.get('APPDATA', home),
        'darwin': os.path.join(home, 'Library', 'Application Support'),
    }.get(sys.platform, os.environ.get('XDG_DATA_HOME') or os.path.join(home, '.local', 'share'))
    game = os.path.join(root, 'SurfsUp')
    return os.path.join(game, 'Models') if os.path.isdir(game) else ''


def file_name_error(name):
    if len(name) > LOCAL_NAME_MAX or not re.fullmatch(r'[A-Za-z0-9 _-]+', name):
        return f"Use up to {LOCAL_NAME_MAX} letters, digits, spaces, - and _ in the file name."
    return ''


# The last check, drawn by the panel.
results = []
ICONS = {'DONE': 'CHECKMARK', 'ERROR': 'CANCEL', 'WARNING': 'ERROR', 'INFO': 'INFO'}


def object_mode(context):
    if context.object and context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')


class SURFSUP_OT_place_markers(bpy.types.Operator):
    """Put a marker on each joint of the selected objects, or of the whole scene when nothing is selected"""
    bl_idname = 'surfsup.place_markers'
    bl_label = "Place Markers"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        object_mode(context)
        meshes = [o for o in context.selected_objects if o.type == 'MESH' and o.data.vertices] or \
            [o for o in context.visible_objects if o.type == 'MESH' and o.data.vertices and not rig_of(o)]
        if not meshes:
            self.report({'ERROR'}, "Bring in your model first.")
            return {'CANCELLED'}
        try:
            place_markers(meshes)
        except Problem as problem:
            self.report({'ERROR'}, str(problem))
            return {'CANCELLED'}
        window = next((r for r in context.area.regions if r.type == 'WINDOW'), None) if context.area else None
        if window:
            with context.temp_override(region=window):
                bpy.ops.view3d.view_axis(type='FRONT')
                bpy.ops.wm.tool_set_by_id(name='builtin.select')
        return {'FINISHED'}


class SURFSUP_OT_build_rig(bpy.types.Operator):
    """Make the armature from the markers and skin the model to it"""
    bl_idname = 'surfsup.build_rig'
    bl_label = "Build Rig"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, _context):
        return bool(markers())

    def execute(self, context):
        object_mode(context)
        try:
            build_rig()
        except Problem as problem:
            self.report({'ERROR'}, str(problem))
            return {'CANCELLED'}
        return {'FINISHED'}


class SURFSUP_OT_add_rig(bpy.types.Operator):
    """Add the full armature with fingers, sized to the selected model, to place and skin by hand"""
    bl_idname = 'surfsup.add_rig'
    bl_label = "Add Full Rig"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        object_mode(context)
        corners = [o.matrix_world @ Vector(c) for o in context.selected_objects if o.type == 'MESH' for c in o.bound_box]
        height = max(c.z for c in corners) - min(c.z for c in corners) if corners else 0.0
        add_rig(template_joints(height or MANNEQUIN_HEIGHT))
        return {'FINISHED'}


class SURFSUP_OT_level_arms(bpy.types.Operator):
    """Pose the arms straight out to the sides and export the model that way"""
    bl_idname = 'surfsup.level_arms'
    bl_label = "T-Pose Arms"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        object_mode(context)
        try:
            level_arms(find_rig())
        except Problem as problem:
            self.report({'ERROR'}, str(problem))
            return {'CANCELLED'}
        return {'FINISHED'}


class Runner:
    def run(self, context, path=''):
        try:
            lines = export(path, context.scene.surfsup_use_pose)
        except Problem as problem:
            lines = [('ERROR', str(problem))]
        failed = any(kind == 'ERROR' for kind, _text in lines)
        if not failed:
            lines.insert(0, ('DONE', f"Saved {os.path.basename(path)}" if path else "Ready to export"))
        results[:] = lines
        for area in context.screen.areas if context.screen else []:
            area.tag_redraw()
        if failed:
            self.report({'WARNING'}, "\n".join(text for kind, text in lines if kind == 'ERROR'))
            return {'CANCELLED'}
        self.report({'INFO'}, lines[0][1])
        return {'FINISHED'}


class SURFSUP_OT_check(Runner, bpy.types.Operator):
    """Test the character against every limit in the game, without saving a file"""
    bl_idname = 'surfsup.check'
    bl_label = "Check"

    def execute(self, context):
        return self.run(context)


class SURFSUP_OT_export(Runner, bpy.types.Operator, ExportHelper):
    """Check the character and save it as a GLB the game can load"""
    bl_idname = 'surfsup.export'
    bl_label = "Export"
    filename_ext = '.glb'
    filter_glob: bpy.props.StringProperty(default='*.glb', options={'HIDDEN'})

    def invoke(self, context, event):
        stem = os.path.splitext(os.path.basename(bpy.data.filepath))[0] or 'My Character'
        folder = models_folder()
        if folder:
            os.makedirs(folder, exist_ok=True)
        self.filepath = os.path.join(
            folder or os.path.dirname(bpy.data.filepath),
            re.sub(r'[^A-Za-z0-9 _-]', ' ', stem)[:LOCAL_NAME_MAX] + '.glb')
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        problem = file_name_error(os.path.splitext(os.path.basename(self.filepath))[0])
        if problem:
            self.report({'ERROR'}, problem)
            return {'CANCELLED'}
        return self.run(context, self.filepath)


class SURFSUP_PT_panel(bpy.types.Panel):
    bl_label = "SurfsUp Character"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "SurfsUp"

    def draw(self, context):
        layout = self.layout
        quick = layout.column(align=True)
        quick.operator('surfsup.place_markers', icon='EMPTY_AXIS')
        quick.operator('surfsup.build_rig', icon='ARMATURE_DATA')
        quick.prop(context.scene, 'surfsup_mirror')
        if markers():
            quick.label(text="Drag each marker onto its joint", icon='INFO')
        manual = layout.column(align=True)
        manual.operator('surfsup.add_rig', icon='BONE_DATA')
        manual.operator('surfsup.level_arms', icon='ARROW_LEFTRIGHT')
        manual.prop(context.scene, 'surfsup_use_pose')
        row = layout.row(align=True)
        row.scale_y = 1.4
        row.operator('surfsup.check', icon='VIEWZOOM')
        row.operator('surfsup.export', icon='EXPORT')
        width = max(16, int(context.region.width / context.preferences.system.ui_scale / 6.6) - 9)
        for kind, text in results:
            box = layout.box().column(align=True)
            box.alert = kind == 'ERROR'
            for index, line in enumerate(textwrap.wrap(text, width)):
                box.label(text=line, icon='BLANK1' if index else ICONS[kind])


CLASSES = (
    SURFSUP_OT_place_markers, SURFSUP_OT_build_rig, SURFSUP_OT_add_rig, SURFSUP_OT_level_arms,
    SURFSUP_OT_check, SURFSUP_OT_export, SURFSUP_PT_panel,
)


def register():
    global drawing
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    drawing = bpy.types.SpaceView3D.draw_handler_add(draw_markers, (), 'WINDOW', 'POST_PIXEL')
    bpy.types.Scene.surfsup_use_pose = bpy.props.BoolProperty(
        name="Use Current Pose", description="Export the model as it is posed now, not in its rest pose")
    bpy.types.Scene.surfsup_mirror = bpy.props.BoolProperty(
        name="Mirror", default=True, update=set_mirror, description="The right side follows the left markers")


def unregister():
    bpy.types.SpaceView3D.draw_handler_remove(drawing, 'WINDOW')
    del bpy.types.Scene.surfsup_use_pose, bpy.types.Scene.surfsup_mirror
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
