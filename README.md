# SurfsUp Characters

A Blender add-on that rigs, checks and exports player characters for [SurfsUp](https://store.steampowered.com/app/3454830/SurfsUp/).
The full guide with pictures is at [surfsup.website/workshop/characters](https://surfsup.website/workshop/characters).

## Install

1. Download `surfsup_characters.zip` from the [latest release](https://github.com/SurfsUpGame/SurfsUpCharacters/releases/latest).
2. Drag it into Blender, or use Edit > Preferences > Add-ons > Install from Disk.

Needs Blender 4.2 or newer.
Everything is in the SurfsUp tab of the 3D viewport sidebar (press N).

## Rig a model

1. Select every part of your model and press Place Markers.
   With nothing selected, it uses every mesh in the scene.
   The model must stand up and face the front view (numpad 1), in a T-pose or an A-pose.
2. In the front view, drag each marker onto its joint: head, shoulders, elbows, wrists, hips, knees and ankles.
   The right side follows the left while Mirror is on, and the depth is found for you.
3. Press Build Rig.
   This makes the armature, skins the model to it, raises A-pose arms to a T-pose and stands the model at height 0.

The hands move as one piece.
For moving fingers, press Add Full Rig instead, fit its bones in Edit Mode, then select the model and the armature and use Ctrl+P, With Automatic Weights.

A model that is already rigged can skip all of this when its bones use Mixamo, Unreal, Quaternius or KayKit names.
If its arms are not level, press T-Pose Arms.

## Export

1. Press Check to test the model against every limit in the game.
2. Press Export.
   The file goes to the game's Models folder when SurfsUp is on the same computer.
3. In SurfsUp, open Workshop, then My Characters, and press Refresh.

## Limits

- 20 MB, 60000 triangles, 8 materials and 24 textures.
- Textures over 1024 pixels are made smaller on export, because the game shows them at 1024.
- 0.3 to 3.2 meters tall including wings and hats, with the hips no higher than 1.3 meters.
- No more than 1.5 meters from the center in any direction.

## Rules

- Put Tint in an object's name to let the player's color tint it. Objects without it keep their own colors.
- Extra bones such as hair, tails and capes give their weights to the nearest bone the game has.
- Shape keys are saved as they look now, they do not move in the game.
- Only upload models and textures that you have the right to share. Mixamo characters may not be shared as model files.

## Build

`./build.sh` runs the tests and puts the add-on and the template file in `dist/`.
Set `BLENDER` to use another Blender.

To release, raise `version` in `blender_manifest.toml`, then push a tag with the same number, such as `v1.0.0`.
A GitHub Action builds it and attaches both files to the release.

The limits at the top of `__init__.py` are the ones in the game's `Scripts/workshop_model.gd`.

## License

MIT.
The template and its mannequin are free to use for anything.
