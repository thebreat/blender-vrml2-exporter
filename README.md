# VRML2 Exporter for Blender

A maintained Blender Extension for exporting mesh objects to **VRML 2.0 (`.wrl`)**. This package modernizes the extension metadata and packaging while retaining the original export workflow.

## Project status and attribution

- **Original VRML2 exporter:** Campbell Barton
- **Current maintainer:** thebreat
- **Source code:** [GitHub repository](https://github.com/thebreat/blender-vrml2-exporter)
- **Bug reports and feature requests:** [GitHub Issues](https://github.com/thebreat/blender-vrml2-exporter/issues)
- **License:** GNU General Public License, version 3 or any later version (`GPL-3.0-or-later`)
- **Extension ID:** `io_scene_vrml2_export`
- **Current package version:** `0.7.0-alpha.23`
- **Minimum Blender version:** `4.2.0`

## Features

- Exports Blender mesh objects to VRML 2.0 (`.wrl`).
- Exports every mesh in the scene or selected objects only.
- Applies evaluated modifiers when **Apply Modifiers** is enabled.
- Applies object transforms, axis conversion, and a configurable global scale.
- Exports sampled mesh-object location, rotation, positive scale, compatible modifier deformation, all six VRML2 Material Studio fields, and render visibility through VRML animation nodes when the alpha animation option is enabled.
- Lets a separate button or an editable CTR script play one or more Blender animations.
- Plays an opening motion backward on the next click with **Toggle on Click**.
- Plays a motion once on hover or reverses it when the pointer leaves.
- Lets each mesh use its own section of the timeline and repeat independently.
- Changes playback speed and staggers start times per mesh without moving Blender keyframes.
- Converts Blender shade smoothing to VRML `creaseAngle` values in radians.
- Preserves Smooth by Angle thresholds such as 30°, 45°, and 90° per reusable geometry.
- Preserves manually marked sharp edges alongside `creaseAngle` smoothing without changing the visible mesh shape.
- Reuses linked mesh geometry with VRML `DEF`/`USE` nodes to reduce file size.
- Preserves separate object locations, rotations, and positive non-uniform scales while reusing geometry.
- Reuses mirrored linked meshes through a shared reflected geometry while keeping VRML transform scales positive and face winding outward.
- Offers an optional maximum-optimization mode that also finds independent but identical geometry.
- Omits `DEF` names from geometry that is not referenced by any `USE` statement.
- Offers configurable decimal rounding without trailing zeroes.
- Automatically retains extra coordinate or UV precision when rounding would collapse a thin face or mapped UV triangle.
- Deduplicates rounded UV coordinates and remaps `texCoordIndex` values.
- Stores a single material color in `Appearance` instead of repeating a color index for every face.
- Reads enabled VRML2 Material Studio data directly from Blender materials and exports all six VRML97 Material fields without requiring the Studio add-on to be running.
- Preserves full Material Studio settings on multi-material meshes by creating the separate VRML Shapes required for per-material appearances.
- Can omit object-name comments and compact whitespace for smaller WRL files.
- Can create a gzip-compressed `.wrz` copy beside the exported `.wrl` file.
- Triangulates exported geometry for predictable VRML output.
- Exports the active mesh color attribute.
  - Supports point-domain colors.
  - Supports corner-domain colors with an explicit VRML `colorIndex`.
  - Falls back to material viewport colors when no active color attribute is available.
- Exports the active UV map and the first usable image texture found in the object's node-based materials.
- Supports Blender's path modes and can copy referenced textures when the selected path mode requires it.
- Writes texture URLs using the selected path mode, so a mode that asks for a relative, stripped, or copied reference does not also record the original texture location from the exporting machine.
- Honours **Match** by keeping a Blender-relative texture path relative and an absolute one absolute.
- Writes a `Material` node in every exported `Appearance`, so textured shapes stay lit instead of rendering unshaded.
- Reports export failures in Blender instead of failing silently.

## Install the packaged extension

Use the included distributable archive named `io_scene_vrml2_export-0.7.0-alpha.23.zip`. **Do not extract it first.**

1. Open Blender 4.2 or newer.
2. Open **Edit > Preferences**.
3. Open **Get Extensions** or **Extensions**, depending on the Blender release.
4. Open the menu in the upper-right corner and choose **Install from Disk**.
5. Select `io_scene_vrml2_export-0.7.0-alpha.23.zip`.
6. Confirm the installation and enable **VRML2 Exporter** if Blender does not enable it automatically.
7. Close Preferences.

The same archive works on Windows, macOS, and Linux; Blender installs it into the appropriate user extension repository for the current operating system.

### Windows

- Download and keep the file as a `.zip`; do not open or extract it in File Explorer.
- Install it through Blender's **Install from Disk** command.
- When exporting with copied textures, choose an output directory where your Windows account has write access.

### macOS

- Safari may automatically extract downloaded ZIP files when **Open “safe” files after downloading** is enabled. Install the original ZIP, or compress the extracted extension files back into a ZIP with `blender_manifest.toml` and `__init__.py` at the archive root.
- Do not copy the extension into the Blender application bundle. Use **Install from Disk** so Blender can manage it in your user profile.
- If macOS quarantines a downloaded archive, confirm that you trust the source before allowing Blender to install it.

### Linux

- Install the unchanged ZIP through Blender's **Install from Disk** command.
- Flatpak, Snap, or other sandboxed Blender builds may only be able to write to locations exposed to the sandbox. Export to your home or project directory, or grant the application access to the required folder.
- No system-wide installation or root access is required.

## Use the exporter

1. Open a `.blend` file containing a mesh or a Blender Text object you want to export.
2. Choose **File > Export > VRML2 (.wrl)**.
3. Choose the destination and configure the export options.
4. Select **Export VRML2**.

### Shade smoothing

The exporter converts Blender shading to the VRML `IndexedFaceSet.creaseAngle`
field automatically:

| Blender shading | VRML output |
| --- | --- |
| **Shade Flat** | Omits `creaseAngle`, using VRML's flat default of `0`. |
| **Smooth by Angle** | Converts the modifier angle from degrees to radians. For example, 30° becomes `0.523599`, 45° becomes `0.785398`, and 90° becomes `1.570796`. |
| **Shade Smooth** | Writes `creaseAngle 3.141593` to smooth essentially every adjoining face. |
| **Mark Sharp** | Keeps explicitly marked boundaries sharp by disconnecting only the affected exported coordinate references. |

The crease angle is stored inside reusable geometry. Objects with identical
coordinates but different smoothing angles therefore remain separate instead
of incorrectly sharing one `DEF`/`USE` geometry definition.

To preserve a specific sharp boundary, enter **Edit Mode**, select the desired
edges, and choose **Edge > Mark Sharp**. The exporter keeps `creaseAngle` for
the rest of the mesh and duplicates coordinate references only where the marked
edge would otherwise be smoothed. Edges already kept sharp by the selected
crease angle do not need to be duplicated.

### Inverse kinematics animation

Animate the IK target in Blender over the scene frame range. The mesh needs
vertex weights and an enabled Armature modifier so Blender's evaluated mesh
follows the rig. In the exporter, enable **Apply Modifiers** and **Export
Animation**. For meshes with multiple Material Studio regions, select
**Material Settings** as the color source. The WRL stores the visible mesh
movement sampled from the rig; the IK target and bones remain in the Blender
project. **Sample Every** controls the tradeoff between motion detail and file
size. Start with 1 for the closest match to Blender.

### Make an animated file smaller

If a bending arm or IK rig makes your WRL large, try **Export Animation → Animation Optimization → Balanced**. Keep **Sample Every** at **1** first. The exporter checks the sampled motion, keeping more poses where the movement changes quickly. Your Blender keyframes stay editable.

| Choice | When to use it |
| --- | --- |
| **Off** | Default. Keep every sampled pose, including pauses. Use this as your comparison file. |
| **Exact** | Remove redundant holds and straight-line changes the viewer can reproduce from the written numbers. A bend that changes every frame may stay the same size. |
| **Balanced** | Also simplify bending, shape keys and other mesh deformation. Allow up to 0.25% of the mesh's starting size. |
| **Smaller File** | Allow up to 0.5% for deformation. Check hands touching objects, feet on the ground and other tight fits in the viewer. |

Those percentages measure the largest vertex difference at sampled times compared with **Off** at the same export settings. Size means the longest side of the first exported pose's bounding box, before any separate animated transform. Frames skipped by **Sample Every** aren't measured. All material regions on a deforming mesh keep the same sample times. The first and last poses are always kept.

### Export options

#### What gets exported

| Option | When to use it |
| --- | --- |
| **Selection Only** | Turn it on to export just the objects you've selected. For an item with hidden cutters or construction meshes, select the finished pieces first. A whole-scene export can include meshes hidden in the viewport. |
| **Apply Modifiers** | Leave it on to export the shape you see after modifiers such as Mirror and Bevel. Turn it off if you want the base mesh. This setting works on the export and leaves your Blender modifiers editable. |
| **Export Static Text as Mesh** | Turn it on for a title, label, or logo that should keep its Blender font and spacing. The letters become shapes in the WRL and remain editable text in Blender. With CTR interactive export enabled, signs assigned to a **Text Display** stay live so the game can change their words. |
| **Geometry Reuse** | Start with **Linked Objects Only**. Copies made with **Alt+D** can share one written shape. Try **All Identical Geometry** to also share independent copies whose exported shapes match. Use **Off** when troubleshooting and you want every object's shape written separately. Each reused copy keeps its own placement. |

#### How it looks in the viewer

| Option | When to use it |
| --- | --- |
| **Export Explicit Normals** | Try it if a shiny ornament looks smooth in Blender but you can see lit triangles across its surface in CTR. It saves Blender's shading directions and can make the WRL larger. If the *outline* is angular, add geometry to the model. This setting affects shading. Meshes that change shape during animation still use the viewer's smoothing so lighting can follow the shape. |
| **Two-Sided Faces** | Use it when a flat leaf, decal, or outline disappears when seen from one side. The export-panel checkbox applies to the whole export. For one object, use **Object Properties > VRML2 Export > Two-Sided Faces**. That choice is saved in the .blend. The surface stays the same thickness. |
| **Texture and UVs** | Leave it on if an image gives the object its design or color. The active UV map tells the viewer where the image goes on the mesh. The exporter uses a supported image reference from the material. Complex Blender shader effects need to be baked into an image first. |
| **Deduplicate UV Coordinates** | Leave it on to write fewer repeated image-placement coordinates. It helps keep textured WRLs smaller. Turn it off if you need to compare against an older export while troubleshooting. |
| **Colors / Materials** | Leave it on to export painted colors or material settings. Turn it off if you want to leave those colors out of the export. |
| **Color Source** | Pick **Color Attribute** if you painted colors directly onto the mesh. If it has no active color attribute, the exporter uses materials. Pick **Material Settings** for material colors or to include settings from VRML2 Material Studio, such as glow, shine, and transparency. Regular Blender materials use their viewport color as a fallback. |

#### Animation and interactive items

| Option | When to use it |
| --- | --- |
| **Export Animation** | Use it for changes you set up on the timeline. Each mesh uses the scene range unless you set its own frames. Keep **Apply Modifiers** on for bending or deformation. |
| **Loop Animation** | Turn it on to repeat animations that use the default playback settings. To repeat just one decoration, leave this off and choose **Loop** on that mesh. |
| **Play Animations Together** | With looping off, start the default click animations together. Shorter ones finish first. Wait until the longest finishes before replaying the group. |
| **Start Automatically** | With looping off, turn it on if the animation should play once when the WRL opens. A click can replay it afterward. |
| **Sample Every** | Start at **1** for one sample per Blender frame. Try **2** or **3** if the export is large, then check quick moves or bends for lost detail. Each range includes its first and last frames. |
| **Animation Optimization** | Try **Exact** to remove redundant samples, or **Balanced** for a large IK export. [Compare the choices](#make-an-animated-file-smaller). |
| **Animation Trigger** (Object Properties) | Choose click, hover or continuous playback. [Compare the choices](#choose-an-animation-trigger). |
| **Custom Frame Range** (Object Properties) | Use **Start** and **End** to skip unrelated parts of the timeline. Leave it off to use the whole scene range. [See the windmill example](#give-each-part-its-own-frames). |
| **Animation Button** (Object Properties) | Pick another mesh to click or hover over. Leave it empty to use the animated mesh itself. [Set up a button](#play-an-animation-with-a-button). |
| **Playback Speed** (Object Properties) | Leave at **1** to match Blender. Use **2** to play twice as fast or **0.5** to take twice as long. This changes the WRL only. |
| **Start Delay (Seconds)** (Object Properties) | Use **0** to start immediately. Try **0.5** for a half-second pause after the trigger. [Stagger several moving parts](#change-speed-and-stagger-starts). |
| **Export CTR Interactive Item** | Use it for a script with buttons, timers, changing lights or words. Turn on **Export Animation** too if your item uses Blender keyframes. [Set up an interactive item](#author-a-ctr-interactive-item). |

#### Placement and texture files

| Option | When to use it |
| --- | --- |
| **Forward / Up** | These tell the exporter which way your model should face and stand in the viewer. Start with the defaults (**Z** forward, **Y** up). Adjust them if your destination shows the item sideways or facing the wrong way. |
| **Scale** | Use **1** to keep the same size. Use **0.5** for half size or **2** for double. This changes the exported item only. |
| **Path Mode** | Choose how the viewer should find your texture files. **Auto** lets Blender choose. **Relative** points to the image from the WRL's folder. **Absolute** uses the full location on your computer. **Match** follows how the image path is stored in Blender. **Strip Path** gives the viewer just the filename, useful when you're putting the image beside the WRL yourself. **Copy** gathers referenced images in a `textures` folder beside the WRL. Share the images along with the WRL if the item uses them. |

#### File size and troubleshooting

| Option | When to use it |
| --- | --- |
| **Decimal Places** | Leave it at **6** to start. Lower values round coordinates and other numbers more for a smaller file. Check fine details and texture placement after lowering it. The exporter can keep extra digits to protect very small faces, UV triangles, or scales. |
| **Include Object Name Comments** | Leave it on if you might open the WRL in a text editor to find a specific Blender object. Turn it off for a small size saving. |
| **Compact Output** | Turn it on to remove formatting whitespace from the WRL. The model looks the same, and the file is harder to skim by hand. |
| **Create Compressed WRZ Copy** | Turn it on when your viewer or upload workflow supports compressed VRML. You get a smaller `.wrz` beside the readable `.wrl`. |

**Quick checks.** If a sign uses the wrong font, turn on **Export Static Text as Mesh** and check that the sign is only assigned to a **Text Display** if the game changes it. If an outline vanishes from one side, try the object's **Two-Sided Faces** setting. If you see triangles across an ornament's *surface*, try **Export Explicit Normals**.

## Choose an animation trigger

Select the **animated mesh**. Open **Object Properties > VRML2 Export > Animation Trigger**. The dropdown replaces the old **Toggle on Click** checkbox and reads that setting from existing files.

| Trigger | What happens in the viewer |
| --- | --- |
| **Play on Click** | Click to play once. The next click after it finishes replays from the beginning. This is the default and follows your export playback settings. |
| **Toggle on Click** | Click to open a door. It stays open until you click again to close it. |
| **Play on Hover** | Move the pointer onto the target to play once. Moving away won't stop the motion. To replay, leave and come back after it finishes. Keyframe a return trip if you want it to end where it started. |
| **Toggle on Hover** | Point at the target to open the shutters. Keep pointing to hold them open. Move away to reverse, even halfway through. Keyframe only the opening motion. |
| **Loop** | Start automatically and repeat this mesh's motion. Leave its **Animation Button** empty. Other meshes can still wait for a click or hover. |

For hover, use **Export Animation**. No **Export CTR Interactive Item** or hand-written code is needed. The viewer must support VRML scripts and pointer hover. Choose a click option if your audience uses touchscreens.

**Example: shutters.** Animate both shutters from closed to open. On each shutter, choose **Toggle on Hover** and set **Animation Button** to the same stationary switch. That way the target stays under the pointer as the shutters move. Parts with the same trigger and button share playback. Hover and toggle triggers wait for input even if other objects start automatically or loop.

## Change speed and stagger starts

Select the **moving mesh** and open **Object Properties > VRML2 Export**. Change **Playback Speed** or **Start Delay (Seconds)**, then export with **Export Animation** on. You can use either control with or without a custom frame range. Preview the result in the WRL viewer. Your Blender timeline and keyframes stay the same.

For example, two shutters take two seconds to open in Blender. Give both the same **Animation Button** and **Toggle on Hover**. Set **Playback Speed** to **2** on both, then give just the right shutter a **Start Delay** of **1**. The left shutter opens in one second, then the right opens in one second. To move both together, give them matching times.

| Trigger | When the delay applies |
| --- | --- |
| Play on Click, Animation Button or Play on Hover | Wait after each trigger. Extra triggers during the wait or motion don't queue more plays. Moving away doesn't cancel **Play on Hover**. |
| Toggle on Click | Wait before opening and again before closing. |
| Toggle on Hover | Hold the pointer over the target for the delay to open. Leaving early cancels the wait. Once moving, the part reverses immediately when you leave. |
| Loop | Wait once after loading, then repeat without pauses. |
| Start Automatically or Play Animations Together | Each part counts its own delay from the shared start signal. |
| CTR Play Animation | Wait after the script sends the start signal. A stop signal during the wait cancels that start. |

Speed changes the motion only. A one-second delay is always one second. Speed alone changes the clock without adding animation samples. Delays use viewer scripting, so check the result in your destination viewer.

## Give each part its own frames

You can put several motions on one Blender timeline and export them together. For example, set the scene to **24 fps** and frames **1–147**. Keyframe these parts:

| Moving mesh | Start | End | Animation Trigger | Result |
| --- | ---: | ---: | --- | --- |
| Door | 1 | 25 | Toggle on Click | Click to open or close in one second. |
| Both shutters | 26 | 74 | Toggle on Hover | Hover over their shared button to open them in two seconds. |
| Windmill sails | 75 | 147 | Loop | Repeat one full turn every three seconds. |

1. Select a moving mesh. Open **Object Properties > VRML2 Export**, choose **Animation Trigger**, then turn on **Custom Frame Range** and enter **Start** and **End**.
2. Repeat for each moving mesh. For the two shutters, choose the same gold switch as **Animation Button** on both. The stationary switch doesn't need its own range.
3. Save the .blend. Choose **File > Export > VRML2 (.wrl)**. Turn on **Export Animation** and leave the export-wide **Loop Animation** off.

**Start is a pose, not a delay.** The windmill starts turning as soon as the item loads. The shutters wait in their frame 26 pose until you hover. Blender still plays the original timeline. The ranges only change what the exporter writes.

If nothing moves, check that **End** is later than **Start**, that the selected mesh changes within those frames and that **Sample Every** is set to **1**. For a rig, put the range on the mesh that bends. Turning off **Custom Frame Range** restores the scene range without removing any keyframes.

## Play an animation with a button

For a simple switch, you don't need a script.

1. Animate the gate and check it moves when you play the Blender timeline.
2. Select the **gate** (the part that moves). In **Object Properties > VRML2 Export > Animation Button**, pick the switch mesh (the part you click).
3. If the gate has several moving parts, give each animated mesh the same button. They will start together. You can give a second gate its own switch.
4. Export with **Export Animation** on. Include the switch and the moving parts if using **Selection Only**. Leave **Export CTR Interactive Item** off unless you also use a script.
5. In the viewer, click the switch. The gate plays once through its exported frame range. Click again after it finishes to replay from the start. To return smoothly to the starting position, key that pose again on the last frame.

Meshes assigned to a button or **Play Animation** wait for their trigger. **Loop Animation**, **Start Automatically** and **Play Animations Together** still apply to the other animated meshes. For example, snow can keep falling while the gate waits. Clear **Animation Button** with the X to restore normal playback.

## Open and close a door

1. Set the timeline to frames **1–25**. Keyframe the door closed at frame **1** and open at **25**. Stop there. If you keyframe it closed again, it will close on the first click.
2. Select the **moving door mesh**. In **Object Properties > VRML2 Export > Animation Trigger**, choose **Toggle on Click**. Leave **Animation Button** empty to click the door itself. If the door moves out of reach or disappears, pick a visible switch as its button.
3. Save the .blend. Choose **File > Export > VRML2 (.wrl)** and turn on **Export Animation**. No Game Script or **Export CTR Interactive Item** is needed for this door.
4. In the viewer, click to open. Wait for the motion to finish, then click to close. Clicks during motion are ignored. The Blender timeline still shows just the opening motion.

For a pair of shutters, enable **Toggle on Click** on both moving parts and pick the same **Animation Button** on each. They share one clock and reverse together. Use different buttons for independent controls.

For a scripted **Play Animation** binding, leave the mesh on **Play on Click** with **Animation Button** empty. The game script then decides when to play it. The exporter generates a short script to reverse playback for toggles, so the viewer must allow VRML scripts.

## Author a CTR interactive item

1. In Blender's **Text Editor**, create a datablock with your ECMAScript. Select it under **Scene Properties > CTR Interactive Item > Game Script**.
2. Click **Add Binding** for each connection. Choose a type, enter the **Script Event** name from your code, and choose an object or timer interval. Add the bindings your scene needs.
3. Save the .blend. In **File > Export > VRML2 (.wrl)**, enable **Export CTR Interactive Item**. Enable **Export Animation** too for keyed motion or material changes. Glow bindings need **Colors / Materials** with **Color Source** set to **Material Settings**. For selection-only exports, include each bound object. North Pole Signal uses **Forward: -Z**, **Up: Y**.
4. Edit your model or script and re-export. Saved references follow object renames.

| Scene option | What it does |
| --- | --- |
| **Game Script** | Pick the text you saved in Blender's Text Editor. This is the code that decides what your item does. |
| **Add Binding** | Add a row for each connection between your scene and the game script. Use the **X** on a row to remove that connection. |
| **Script Event** | Enter the name that this row uses in the script. On a click or timer row it's a function name. On a light or text row it's the name the script sends its update to. |
| **Click Target** | Pick a mesh that people can click, such as a Start button or an ornament. |
| **Play Animation** | Pick an animated mesh and name its **Start Output**. Use this instead of **Animation Button** when the game decides whether to play, such as opening a gate only after a correct answer. |
| **Timer** | Use it for actions that happen at intervals, such as flashing one ornament at a time. Set **Interval (Seconds)** to the time between pulses and **Loop** if it should keep repeating once active. |
| **Material Glow** | Pick a mesh whose glow should change during play, such as an ornament that lights up when it's your turn. It needs one assigned material. |
| **Text Display** | Pick a Blender Text object whose words should change, such as a scoreboard that goes from “Press Start” to “You Win.” Blender supplies its placement, size, alignment, and initial wording. **Maximum Width** caps how wide the live display can get; use **0** for no cap. |

For script authors, **Click Target** and **Timer** pass a time value (`SFTime`) to your named functions. **Material Glow** uses an `SFColor`. For **Text Display**, assign an `MFString`, such as `counterChanged = new MFString("Ready")`.

The exporter declares event types and writes routes. Compatible bindings may share an event name, for example to drive two displays at once. An optional `initialize()` can set initial outputs. Enter ECMAScript source without a VRML Script wrapper or URL prefix.

On a **Timer** binding, **Script Event** is the function that receives clock pulses. **Loop** sets the timer's initial repeat behavior. The three optional output names let the script control that particular timer.

- **Start Output** makes the timer wait for the script. Assign the click timestamp to the named output to start it. VRML97 ignores another start while the timer is already active.
- **Stop Output** stops a running timer when the script assigns a later timestamp, such as the Stop button's click time.
- **Loop Output** changes repeat behavior when the script assigns `true` or `false`.

### Start an animation from a script

Add a **Click Target** for the blue button with **Script Event** set to `pressBlue`. Add **Play Animation** for the blue ornament with **Start Output** set to `bounce`. Use this Blender Text as the **Game Script**:

```js
function pressBlue(t) { bounce = t; }
```

Here `t` is the time of the click. Sending it to `bounce` starts the ornament's animation. To move its cap at the same time, add another **Play Animation** row for the cap with the same **Start Output**. Leave **Stop Output** and **Loop Output** blank to play once, or use them as described for timers above. Use one **Play Animation** row per animated mesh.

You can combine a scripted **Material Glow** with keyframed color or movement. If you keyframed the glow itself, remove that glow binding so only one source controls it.

## Known limitations

- The extension exports meshes and supported text. Cameras, lights, bones, IK targets, and the Blender scene hierarchy do not become controls in the WRL. For IK, keyframe the target in Blender and export the resulting mesh motion.
- Animation covers mesh movement, rotation, positive scale, shape keys, compatible modifiers, all six Material Studio fields and render visibility. Deformation requires stable mesh topology. Scale that reaches zero or becomes negative, and topology changes are not supported. Each mesh has one exported range for all of its changes. You cannot yet choose between several clips on the same mesh.
- Visibility animation uses a standard VRML97 `Script` and `Switch`. The target viewer must permit ECMAScript execution. An object that ends hidden cannot be clicked again because it has no visible surface; animate it back to visible by the final frame or use looping mode.
- Geometry is triangulated during export.
- Mirrored (negative-scale) linked objects can reuse a separate reflected geometry when the remaining transform has no shear. A mesh used both normally and mirrored needs two geometry definitions because VRML97 `Transform` scale values must be positive. Sheared transforms are still baked per object. Reflected geometry has its triangle winding corrected for one-sided VRML viewers.
- Linked objects whose evaluated geometry differs because of modifiers, colors, or UV data are not combined.
- Enable **Export Explicit Normals** to include Blender's corner normals, including evaluated normal modifiers when **Apply Modifiers** is enabled.
- Blender shader node graphs are not converted to VRML materials. VRML2 Material Studio's stored VRML values are supported directly.
- The exporter uses the first usable image texture found in an object's node-based materials; it does not reproduce complex multi-texture shading.
- Color alpha values are ignored because the current writer outputs RGB values.
- Rounding is decimal-place based rather than significant-digit based. Inspect highly precise engineering or medical geometry before choosing very low values.
- VRML viewers differ in their support for texture paths, color indexing, and material behavior. Test representative files in the target viewer.

## Development layout

```text
blender_manifest.toml  Extension identity, version, compatibility, license, and permissions
__init__.py            Blender operator, user interface, registration, and menu entry
export_vrml2.py        Mesh conversion and VRML writer
interactive.py         CTR script connections and live text
README.md              User, installation, support, and development documentation
CHANGELOG.md           Version history
LICENSE                GNU GPL version 3 license text
```

## Build and validate a release

Run Blender's extension commands from the source directory:

```bash
blender --command extension validate .
blender --command extension build
```

Before every release:

1. Update `version` in `blender_manifest.toml` using semantic versioning.
2. Add the release notes to `CHANGELOG.md`.
3. Confirm the public `maintainer` and optional `website` values.
4. Validate the extension.
5. Build a fresh ZIP and confirm that `blender_manifest.toml` and `__init__.py` are at the ZIP root.
6. Test installation in a clean Blender user profile.
7. Export representative files covering modifiers, materials, point colors, corner colors, UVs, textures, selection-only mode, and path modes.

## Support request checklist

A useful bug report should include:

- Blender version and operating system.
- Extension version from `blender_manifest.toml`.
- Exact export settings.
- The complete error shown in Blender or the system console.
- A minimal `.blend` file that reproduces the issue, when licensing and privacy permit.
- The VRML viewer or downstream application used to open the exported file.

## License

This extension is free software under `GPL-3.0-or-later`. See [LICENSE](LICENSE). Modified distributions must preserve the applicable copyright and license notices and provide source code under compatible GPL terms.
