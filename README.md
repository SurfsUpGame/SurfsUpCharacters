# SurfsUp Characters

A Blender add-on that rigs, checks and exports player characters for [SurfsUp](https://store.steampowered.com/app/3454830/SurfsUp/).
See the [full guide with pictures](https://surfsup.website/workshop/characters).

## Install

Needs Blender 4.2 or newer.
Download `surfsup_characters.zip` from the [latest release](https://github.com/SurfsUpGame/SurfsUpCharacters/releases/latest) and drag it into Blender.
Everything is in the SurfsUp tab of the 3D viewport sidebar (press N).

## Use

1. Stand the model up in a T-pose or A-pose, facing the front view (numpad 1).
2. Select all of its parts and press **Place Markers**.
3. Drag each marker onto its joint, then press **Build Rig**.
4. Press **Check** and fix anything it lists.
5. Press **Export**.
6. In SurfsUp, open Workshop, then My Characters, and press Refresh.

If the model is already rigged with Mixamo, Unreal, Quaternius or KayKit bone names, skip to step 4, and press **T-Pose Arms** first if the arms are not level.

For moving fingers, use **Add Full Rig** instead of markers, fit its bones in Edit Mode, then parent the model to it with Ctrl+P, With Automatic Weights.

## Limits

- 20 MB, 60000 triangles, 8 materials and 24 textures.
- Textures over 1024 pixels are shrunk on export.
- 0.3 to 3.2 meters tall, hips no higher than 1.3 meters, and no more than 1.5 meters from the center in any direction.
- Shape keys do not move in the game, and extra bones such as hair and tails follow the nearest body bone.

The player's color tints the whole character.
To tint only some parts, put Tint in the names of those objects.

Only upload models and textures that you have the right to share.
Mixamo characters may not be shared as model files.

## Build

`./build.sh` runs the tests and writes the add-on and template to `dist/`.
Set `BLENDER` to use another Blender.

To release, raise `version` in `blender_manifest.toml` and push a matching tag, such as `v1.0.0`.

## License

MIT.
The template and its mannequin are free to use for anything.
