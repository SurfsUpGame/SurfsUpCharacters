# Builds dist/surfsup_character_template.blend, the rig with a mannequin on it, and the mannequin's own export.
import os
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
DIST = os.path.join(HERE, 'dist')
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import __init__ as addon
from __init__ import BONES, add_rig, export, template_joints

# Bone: (end point, start radius, end radius, width, depth). Bones not listed are fingers.
SHAPES = {
    'Hips': ((0, 0, 1.07), 0.1, 0.095, 1.45, 1.0),
    'Spine': ((0, 0, 1.18), 0.09, 0.09, 1.35, 1.0),
    'Spine1': ((0, 0, 1.28), 0.092, 0.098, 1.4, 1.0),
    'Spine2': ((0, 0, 1.4), 0.1, 0.085, 1.6, 1.0),
    'Neck': ((0, 0, 1.56), 0.05, 0.05, 1, 1),
    'Head': ((0, -0.01, 1.7), 0.075, 0.1, 0.9, 1.05),
    'LeftShoulder': ((0.15, 0.03, 1.42), 0.055, 0.06, 1, 1),
    'LeftArm': ((0.44, 0.03, 1.42), 0.055, 0.042, 1, 1),
    'LeftForeArm': ((0.69, 0.03, 1.42), 0.042, 0.03, 1, 1),
    'LeftHand': ((0.775, 0.03, 1.42), 0.026, 0.026, 1, 1.6),
    'LeftUpLeg': ((0.09, 0, 0.51), 0.085, 0.06, 1, 1),
    'LeftLeg': ((0.09, 0.02, 0.09), 0.06, 0.04, 1, 1),
    'LeftFoot': ((0.09, -0.09, 0.04), 0.045, 0.036, 1.1, 1),
    'LeftToeBase': ((0.09, -0.15, 0.03), 0.034, 0.03, 1.2, 1),
}


def mirrored(point):
    return Vector((-point[0], point[1], point[2]))


def is_finger(name):
    return 'Hand' in name and not name.endswith('Hand')


def add_capsule(mesh, layer, group, start, end, r1, r2, width, depth, material=0):
    points = []
    for center, radius in ((start, r1), (end, r2)):
        points += bmesh.ops.create_uvsphere(
            mesh, u_segments=12, v_segments=8, radius=radius,
            matrix=Matrix.Translation(center) @ Matrix.Diagonal((width, depth, 1, 1)))['verts']
    hull = bmesh.ops.convex_hull(mesh, input=points)
    inner = {v for key in ('geom_interior', 'geom_unused') for v in hull[key] if isinstance(v, bmesh.types.BMVert)}
    bmesh.ops.delete(mesh, geom=[v for v in inner if v.is_valid], context='VERTS')
    # The spheres' own faces stay behind inside the hull.
    outer = {f for f in hull['geom'] if isinstance(f, bmesh.types.BMFace) and f.is_valid}
    kept = [v for v in points if v.is_valid]
    bmesh.ops.delete(mesh, geom=[f for f in {f for v in kept for f in v.link_faces} if f not in outer], context='FACES')
    for vertex in kept:
        if vertex.is_valid:
            vertex[layer][group] = 1.0
            for face in vertex.link_faces:
                face.smooth = True
                face.material_index = material


# Fills an empty scene with the rig and a mannequin skinned to it.
def make_mannequin():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if not hasattr(bpy.types.Scene, 'surfsup_mirror'):
        addon.register()
    scene = bpy.context.scene
    scene.unit_settings.system = 'METRIC'
    joints = template_joints(1.8)
    rig = add_rig(joints)
    rig_group = bpy.data.collections.new('Rig')
    body_group = bpy.data.collections.new('Mannequin (delete or hide)')
    for group in (rig_group, body_group):
        scene.collection.children.link(group)
    scene.collection.objects.unlink(rig)
    rig_group.objects.link(rig)

    data = bpy.data.meshes.new('Mannequin')
    body = bpy.data.objects.new('Mannequin_Tint', data)
    for name, color in (('Body', (0.75, 0.75, 0.78, 1)), ('Visor', (0.05, 0.45, 0.8, 1))):
        material = bpy.data.materials.new(name)
        material.diffuse_color = color
        if material.node_tree is None:
            material.use_nodes = True
        material.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value = color
        data.materials.append(material)
    mesh = bmesh.new()
    layer = mesh.verts.layers.deform.verify()
    for index, name in enumerate(BONES):
        body.vertex_groups.new(name=name)
        left = name.replace('Right', 'Left')
        flip = mirrored if name != left else Vector
        if is_finger(name):
            follower = joints.get(name[:-1] + str(int(name[-1]) + 1))
            end = follower or joints[name] + rig.data.bones[name].y_axis * 0.022
            add_capsule(mesh, layer, index, joints[name], end, 0.0105, 0.0095, 1, 1)
        else:
            end, r1, r2, width, depth = SHAPES[left]
            add_capsule(mesh, layer, index, joints[name], flip(end), r1, r2, width, depth)
    add_capsule(mesh, layer, list(BONES).index('Head'), Vector((-0.045, -0.09, 1.7)), Vector((0.045, -0.09, 1.7)), 0.028, 0.028, 1, 1, 1)
    bmesh.ops.recalc_face_normals(mesh, faces=mesh.faces)
    mesh.to_mesh(data)
    mesh.free()
    body_group.objects.link(body)
    body.parent = rig
    body.modifiers.new('Armature', 'ARMATURE').object = rig
    return rig, body


def main():
    make_mannequin()
    with open(os.path.join(HERE, 'README.md')) as guide:
        bpy.data.texts.new('README').write(guide.read())
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(DIST, 'surfsup_character_template.blend'), compress=True)
    for kind, text in export(os.path.join(DIST, 'mannequin.glb')):
        print(kind, text)
        assert kind == 'INFO', text


if __name__ == '__main__':
    main()
