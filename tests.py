# Run with: blender -b --factory-startup --python-exit-code 1 -P tests.py
import json
import os
import re
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True

import bmesh
import bpy
from mathutils import Matrix, Vector

import __init__ as addon
from build_template import make_mannequin

FOLDER = tempfile.mkdtemp()


def texts(kind, use_pose=False):
    return [text for k, text in addon.export('', use_pose) if k == kind]


def glb(use_pose=False):
    path = os.path.join(FOLDER, 'out.glb')
    lines = addon.export(path, use_pose)
    assert all(kind != 'ERROR' for kind, _text in lines), lines
    with open(path, 'rb') as file:
        data = file.read()
    return json.loads(data[20:20 + struct.unpack_from('<I', data, 12)[0]])


# The mannequin as it would come from a modeling program: no rig, no weights.
def unrigged(place=Matrix()):
    rig, body = make_mannequin()
    loose = addon.bake_mesh(body, 'Body_Tint')
    loose.vertex_groups.clear()
    bpy.context.scene.collection.objects.link(loose)
    loose.matrix_world = place
    addon.remove(body)
    addon.remove(rig)
    bpy.context.view_layer.update()
    return loose


def joint(rig, name):
    return rig.matrix_world @ rig.data.bones[name].head_local


def bone_weight(mesh, vertex, name):
    return sum(g.weight for g in vertex.groups if mesh.vertex_groups[g.group].name == name)


def test_mannequin_has_nothing_to_report():
    make_mannequin()
    lines = addon.export()
    assert [kind for kind, _text in lines] == ['INFO', 'INFO'], lines
    gltf = glb()
    names = {n['name'] for n in gltf['nodes']}
    assert set(addon.BONES) <= names and 'Tint' in names, names


def test_export_leaves_the_scene_alone():
    rig, body = make_mannequin()
    counts = [len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.materials), len(bpy.data.armatures)]
    glb()
    assert counts == [len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.materials), len(bpy.data.armatures)]
    assert (rig.name, body.name) == ('Armature', 'Mannequin_Tint')


def test_markers_rig_a_model_without_dragging():
    body = unrigged()
    mesh = bmesh.new()
    mesh.from_mesh(body.data)
    bmesh.ops.subdivide_edges(mesh, edges=mesh.edges, cuts=1)
    mesh.to_mesh(body.data)
    addon.place_markers([body])
    rig = addon.build_rig()
    for name in addon.MARKERS:
        miss = joint(rig, name) - Vector(addon.JOINTS[name])
        assert miss.length < 0.05, (name, miss)
    assert not bpy.context.scene.surfsup_use_pose
    assert not addon.markers()
    lines = addon.export()
    assert [kind for kind, _text in lines] == ['INFO', 'INFO'], lines
    for name, inside in (('LeftForeArm', lambda p: 0.5 < p.x < 0.65), ('LeftLeg', lambda p: p.x > 0 and 0.2 < p.z < 0.4)):
        weights = [bone_weight(body, v, name) for v in body.data.vertices if inside(v.co)]
        assert weights and min(weights) > 0.8, (name, weights)


def test_markers_fix_an_a_pose_of_the_wrong_size():
    rig, body = make_mannequin()
    for side, turn in (('Left', 0.8), ('Right', -0.8)):
        bone = rig.pose.bones[side + 'Arm']
        pivot = Matrix.Translation(bone.head)
        bone.matrix = pivot @ Matrix.Rotation(turn, 4, 'Y') @ pivot.inverted() @ bone.matrix
        bpy.context.view_layer.update()
    posed = addon.bake_mesh(body, 'Body')
    posed.vertex_groups.clear()
    bpy.context.scene.collection.objects.link(posed)
    posed.matrix_world = Matrix.Translation((300, 200, 500)) @ Matrix.Scale(100, 4)
    addon.remove(body)
    addon.remove(rig)
    bpy.context.view_layer.update()
    addon.place_markers([posed])
    rig = addon.build_rig()
    assert bpy.context.scene.surfsup_use_pose
    assert not texts('ERROR', True) and not texts('WARNING', True), addon.export('', True)
    assert any('T-Pose Arms' in text for text in texts('WARNING', False))
    assert abs(joint(rig, 'Hips').x) < 0.01


def test_mirror_can_be_turned_off():
    addon.place_markers([unrigged()])
    markers = addon.markers()
    left, right = markers['LeftHand'], markers['RightHand']
    left.location.z = 1.0
    bpy.context.view_layer.update()
    mirrored = left.matrix_world.translation * Vector((-1, 1, 1))
    assert (right.matrix_world.translation - mirrored).length < 1e-4
    bpy.context.scene.surfsup_mirror = False
    left.location.z = 1.4
    bpy.context.view_layer.update()
    assert (right.matrix_world.translation - mirrored).length < 1e-4 and not right.hide_select


def test_mirror_modifier_is_refused():
    body = unrigged()
    body.modifiers.new('Mirror', 'MIRROR')
    try:
        addon.place_markers([body])
    except addon.Problem:
        return
    raise AssertionError("A Mirror modifier was accepted")


def test_other_bone_names_are_understood():
    names = {
        'mixamorig:LeftArm': 'LeftArm', 'mixamorig7:Hips': 'Hips', 'pelvis': 'Hips', 'spine_02': 'Spine1',
        'upperarm_l': 'LeftArm', 'lowerarm.r': 'RightForeArm', 'thigh_r': 'RightUpLeg', 'calf_l': 'LeftLeg',
        'ball_l': 'LeftToeBase', 'index_02_r': 'RightHandIndex2', 'upperleg.l': 'LeftUpLeg', 'Head': 'Head',
        'hair_l': 'hair_l', 'root': 'root', 'index_04_leaf_l': 'index_04_leaf_l',
    }
    for name, expected in names.items():
        assert addon.short(name) == expected, (name, addon.short(name))
    rig, body = make_mannequin()
    for old, new in (('Hips', 'pelvis'), ('LeftArm', 'upperarm_l'), ('RightArm', 'upperarm_r')):
        rig.data.bones[old].name = new
    assert 'LeftArm' in {n['name'] for n in glb()['nodes']}


def test_extra_bones_and_bone_props_are_kept():
    rig, body = make_mannequin()
    addon.select([rig])
    bpy.ops.object.mode_set(mode='EDIT')
    tail = rig.data.edit_bones.new('Tail')
    tail.head, tail.tail, tail.parent = (0, 0.1, 1), (0, 0.4, 1), rig.data.edit_bones['Hips']
    bpy.ops.object.mode_set(mode='OBJECT')
    body.vertex_groups['Hips'].name = 'Tail'
    bpy.ops.mesh.primitive_cube_add(size=0.2, location=(0, 0, 1.9))
    hat = bpy.context.object
    place = hat.matrix_world.copy()
    hat.parent, hat.parent_type, hat.parent_bone = rig, 'BONE', 'Head'
    hat.matrix_world = place
    bpy.context.view_layer.update()
    assert not texts('ERROR') and not texts('WARNING'), addon.export()
    assert 'Tail' not in {n['name'] for n in glb()['nodes']}
    assert '2.00 m tall' in texts('INFO')[0], texts('INFO')


def test_every_limit_is_reported():
    def expect(word, change, kind='ERROR'):
        rig, body = make_mannequin()
        change(rig, body)
        bpy.context.view_layer.update()
        found = texts(kind)
        assert any(word in text for text in found), (word, addon.export())

    def materials(_rig, body):
        for index in range(9):
            body.data.materials.append(bpy.data.materials.new(f'M{index}'))
            body.data.polygons[index].material_index = index + 2

    def dense(_rig, body):
        body.modifiers.new('Dense', 'SUBSURF').levels = 2

    def loose(_rig, body):
        body.data.vertices.add(1)

    def wide(_rig, body):
        body.data.vertices[0].co.x = 1.6

    def beside(_rig, _body):
        bpy.ops.mesh.primitive_cube_add()

    def scaled(factor):
        return lambda rig, _body: setattr(rig, 'scale', (factor,) * 3)

    def raised(rig, _body):
        rig.location.z = 0.5

    expect('materials, the limit', materials)
    expect('triangles, the limit', dense)
    expect('no bone weight', loose)
    expect('from the center', wide)
    expect('m tall', scaled(2.0))
    expect('hips are', scaled(1.5))
    expect('feet are', raised)
    expect('left out', beside, 'WARNING')
    assert addon.file_name_error('a' * 41) and addon.file_name_error('a/b') and not addon.file_name_error('My guy-2')


def test_icons_exist_in_this_blender():
    known = bpy.types.UILayout.bl_rna.functions['label'].parameters['icon'].enum_items.keys()
    with open(addon.__file__) as source:
        used = set(re.findall(r"icon='(\w+)'", source.read())) | set(addon.ICONS.values())
    assert used <= set(known), used - set(known)


def test_large_textures_are_shrunk():
    _rig, body = make_mannequin()
    image = bpy.data.images.new('Big', 4096, 2048)
    image.pack()
    material = body.data.materials[0]
    node = material.node_tree.nodes.new('ShaderNodeTexImage')
    node.image = image
    material.node_tree.links.new(
        node.outputs['Color'], material.node_tree.nodes['Principled BSDF'].inputs['Base Color'])
    path = os.path.join(FOLDER, 'textured.glb')
    lines = addon.export(path)
    assert all(kind == 'INFO' for kind, _text in lines), lines
    with open(path, 'rb') as file:
        data = file.read()
    start = data.index(b'\x89PNG')
    assert addon.image_size(data[start:start + 100]) == (1024, 512)
    assert tuple(image.size) == (4096, 2048) and node.image == image


for name, test in list(globals().items()):
    if name.startswith('test_'):
        test()
        print('ok', name)
