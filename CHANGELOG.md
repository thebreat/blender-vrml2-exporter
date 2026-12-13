# Changelog

All notable changes to this maintained fork are recorded here.

## 0.7.0-alpha.23 - 2026-12-13

- Added optional Animation Optimization. Exact removes redundant samples; Balanced and Smaller File can also simplify deformation, including IK.
- Preserved endpoints and shared sample times across material regions. Off keeps the previous sampling behavior.

## 0.7.0-alpha.22 - 2026-12-13

- Added per-mesh **Playback Speed** and **Start Delay (Seconds)**. Existing projects default to normal speed with no wait.
- Allowed parts on one control to start at different times. Delayed loops wait only at startup; reversible hover cancels the wait when the pointer leaves.
- Applied timing to movement, deformation, material changes and visibility without duplicating sampled keys.

## 0.7.0-alpha.21 - 2026-12-13

- Added optional **Custom Frame Range** in Object Properties > VRML2 Export. Each mesh starts at its chosen first pose, with movement, deformation, materials and visibility sampled over that range.
- Added **Loop** to the object's trigger menu so one decoration can repeat while other objects wait for clicks, hover or script events.
- Preserved individual durations for motions sharing a trigger or starting together.

## 0.7.0-alpha.20 - 2026-12-13

- Added **Play on Hover** and **Toggle on Hover**. The latter reverses from the current position when the pointer leaves or returns.
- Combined click and hover choices in **Animation Trigger**, keeping existing click settings. Multiple parts can share a hover target, including one already used for clicks.

## 0.7.0-alpha.19 - 2026-12-13

- Added **Toggle on Click** under Object Properties > VRML2 Export. Animate a door opening once; the next click plays the motion backward.
- Let multiple toggled parts share one button, clock and playback direction without duplicating animation data.
- Added checks for missing motion, direct clicks on objects hidden at either endpoint, and conflicting scripted playback.

## 0.7.0-alpha.18 - 2026-12-13

- Added an optional Animation Button on animated meshes. One button can start several moving parts without a script.
- Enabled timeline animation and CTR interactive export together. Play Animation bindings accept start, stop and loop signals from the editable game script.
- Kept explicitly triggered parts independent from background loops and automatic playback. Added checks for missing buttons, missing animation and conflicting controls.

## 0.7.0-alpha.17.7 - 2026-12-10

- Added optional explicit normals for viewers that do not render crease-angle smoothing correctly.

## 0.7.0-alpha.17.6 - 2026-11-30

- Simplified text export to one option for fixed lettering. CTR game-controlled text stays live.

## 0.7.0-alpha.17.5 - 2026-11-30

- Added an object-level **Two-Sided Faces** setting for flat artwork and other meshes that need back faces visible without making the whole export two-sided.

## 0.7.0-alpha.17.4 - 2026-11-30

- Added **Bake Bound Text Too** so static lettering can be exported as meshes even when the scene still contains CTR Text Display bindings.

## 0.7.0-alpha.17.3 - 2026-11-30

- Added **Export Static Text as Mesh** to preserve Blender lettering as geometry at export time. CTR Text Display bindings still output live VRML text.

## 0.7.0-alpha.17.2 - 2026-11-30

- Added optional per-timer script outputs for starting, stopping, and changing loop behavior. Timers with a start output wait for the script before running.

## 0.7.0-alpha.17.1 - 2026-11-28

- Added opt-in CTR interactive export with a Blender Text script and configurable click, timer, material glow, and text display bindings.

## 0.7.0-alpha.16.2 - 2026-11-18

- Reused linked mirrored geometry by baking one canonical reflection per mesh instead of baking each reflected object's full transform.
- Kept VRML97 transform scales positive and corrected reflected face winding.

## 0.7.0-alpha.16.1 - 2026-10-09

- Fixed **Start Automatically** for non-looping animation by routing the world's entry time to each animation clock.
- Kept click-to-replay available after automatic playback, including synchronized animations.

## 0.7.0-alpha.16 - 2026-10-08

- Exported baked deformation from inverse kinematics rigs with multiple Material Studio regions.
- Added a Blender integration scene with a two bone IK chain and animated target, checking both material regions and their VRML coordinate routes.
- Kept armature controls in Blender while exporting the evaluated mesh movement to VRML.

## 0.7.0-alpha.15 - 2026-10-07

- Added an optional **Start Automatically** setting for non-looping animation.
- Allowed one-shot animations to play when the WRL opens and remain replayable by clicking afterward.
- Preserved stopped-until-clicked playback as the default.

## 0.7.0-alpha.14 - 2026-10-06

- Added an optional **Play Animations Together** export setting for synchronized click-to-play animation.
- Routed every animated object's click sensor to one stopped shared clock when synchronization is enabled.
- Preserved independent click clocks as the default and automatic shared looping when **Loop Animation** is enabled.

## 0.7.0-alpha.13 - 2026-10-06

- Added independent Material Studio animation for multiple material slots on one mesh object.
- Routed every animated material field to the correct per-slot VRML Material while keeping one object clock and click target.
- Added Blender integration coverage for simultaneous diffuse-color and transparency animation on two face regions.

## 0.7.0-alpha.12 - 2026-10-06

- Expanded sampled coordinate animation from shape keys and armatures to any enabled Blender modifier whose evaluated vertex count remains stable.
- Added coverage for simultaneous animated Displace deformation and all six Material Studio fields on one object and one clock.
- Continued skipping incompatible topology-changing deformation instead of exporting mismatched coordinate arrays.

## 0.7.0-alpha.11 - 2026-10-06

- Added sampled Blender render-visibility animation through VRML `Switch` nodes and standard VRML97 ECMAScript routing.
- Kept visibility on each object's independent click clock in non-looping mode and on the shared clock in looping mode.
- Added Blender integration coverage for a visible-to-hidden-to-visible object.

## 0.7.0-alpha.10 - 2026-10-05

- Gave every non-looping animated object its own VRML `TimeSensor` so clicking one object no longer starts every animation in the scene.
- Kept looping exports on one shared clock so synchronized ambient animation still starts automatically and repeats together.
- Added multi-object Blender coverage for independent click clocks and their routes.

## 0.7.0-alpha.9 - 2026-10-05

- Expanded VRML2 Material Studio animation to diffuse, emissive, and specular colors through `ColorInterpolator` nodes.
- Added ambient intensity, shininess, and transparency animation through `ScalarInterpolator` nodes.
- Added Blender integration coverage that independently keys and routes all six Material Studio fields.

## 0.7.0-alpha.8.1 - 2026-10-05

- Fixed diffuse color animation authored in VRML2 Material Studio by sampling its live `vrml2_material.diffuse_color` property instead of its static custom-property snapshot.
- Kept the snapshot fallback for files exported while VRML2 Material Studio is disabled or unavailable.
- Updated the Blender integration test to reproduce Material Studio animation with a deliberately stale snapshot value.

## 0.7.0-alpha.8 - 2026-10-05

- Added sampled diffuse material color animation through VRML `ColorInterpolator` nodes.
- Animated Blender base colors and animated VRML2 Material Studio diffuse colors are supported on objects that export as one Shape with one material.
- Reused the existing loop and click-to-play animation controls for material animation.
- Added Blender integration coverage for a red-to-blue keyed material.

## 0.7.0-alpha.7 - 2026-10-05

- Added sampled Armature modifier deformation through VRML `CoordinateInterpolator` nodes for meshes whose evaluated vertex count remains stable.
- Armature objects and bones remain Blender-side controls; the resulting animated mesh positions are baked into the VRML file.
- Added a Blender integration test with a genuinely animated bone and fully weighted mesh.

## 0.7.0-alpha.6 - 2026-10-05

- Fixed shape-key animation being skipped when Blender changed a quad's triangulation diagonal as the shape deformed.
- Added regression coverage using a deforming quad-based cube.

## 0.7.0-alpha.5 - 2026-10-05

- Added sampled shape-key deformation through VRML `CoordinateInterpolator` nodes for constant-topology, single-Shape meshes.
- Kept animated coordinate geometry independent from DEF/USE geometry reuse so one object's deformation cannot alter another object.
- Added adaptive coordinate-animation precision and Blender-side shape-key coverage.

## 0.7.0-alpha.4 - 2026-10-05

- Added sampled positive object-scale animation through VRML `PositionInterpolator` nodes routed to `Transform.set_scale`.
- Preserved each object's starting rotation as the scale orientation so non-uniform scale animation follows Blender's local axes.
- Added coverage for simultaneous location, rotation, and scale animation.

## 0.7.0-alpha.3 - 2026-10-05

- Made click-to-play one-shot playback the default and explicitly kept the VRML timer inactive until an animated object is clicked.

## 0.7.0-alpha.2 - 2026-10-04

- Added sampled mesh-object rotation animation through VRML `OrientationInterpolator` nodes.
- Combined location and rotation animation around each object's starting world-space pivot, preventing animated objects from orbiting the scene origin.
- Added adaptive rotation precision and Blender-side coverage for simultaneous location and rotation animation.
- Included the 0.6.3 Blender Extensions packaging exclusions in the animation branch.

## 0.7.0-alpha.1 - 2026-09-10

- Added the first animation alpha with optional mesh-object location animation over Blender's scene frame range.
- Added a shared VRML `TimeSensor`, per-object `PositionInterpolator` nodes, continuous looping or click-to-play one-shot playback, and configurable frame sampling.
- Preserved the user's current Blender timeline frame after animation export.
- Kept animation disabled by default so existing static exports remain unchanged.

## 0.6.3 - 2026-10-02

- Excluded automated tests and development-only validation documentation from distributable extension packages.

## 0.6.2 - 2026-09-14

- Added an optional Two-Sided Faces export setting that writes `solid FALSE` on every exported geometry. The existing one-sided output remains the default.

## 0.6.1 - 2026-09-10

- Fixed exported texture URLs so they follow the selected path mode instead of also recording the absolute location of the texture on the exporting machine.
- Fixed `Match` path mode so it keeps a Blender-relative texture path relative instead of always writing an absolute one.
- Kept textured shapes lit by writing a `Material` node in every exported `Appearance`, because VRML97 renders a shape unlit when its appearance has no material.
- Added regression coverage for every path mode and for the textured-shape lighting cases, including checks that run inside Blender against its own path resolution.
- Updated the extension license declaration and bundled license text to GNU GPL version 3 or later for Blender Extensions platform compatibility.

## 0.6.0 - 2026-09-09

- Preserved Blender edges marked Sharp when exporting meshes with a positive VRML `creaseAngle`.
- Limited sharp-edge coordinate splitting to boundaries that `creaseAngle` would otherwise smooth, avoiding redundant file-size growth on angle-generated sharp edges.

## 0.5.0 - 2026-08-26

- Added automatic conversion of Blender Shade Smooth and Smooth by Angle settings to VRML `creaseAngle` radians.
- Kept otherwise-identical reusable geometry separate when its smoothing angle differs.
- Added Blender 5.2 compatibility for reading Geometry Nodes modifier inputs.
- Corrected triangle winding after baking mirrored or negative-scale transforms so one-sided VRML viewers do not display hollow geometry.
- Added automatic export of VRML2 Material Studio diffuse, emissive, specular, ambient intensity, shininess, and transparency values.
- Split multi-material meshes into separate VRML Shapes only when full per-material Appearance settings require it.

## 0.4.0 - 2026-08-21

- Added configurable decimal rounding for coordinates, transforms, UVs, and colors.
- Removed unnecessary trailing zeroes and normalized negative zero in exported numbers.
- Added automatic precision promotion when low precision would collapse a valid geometry face, collapse a mapped UV triangle, or turn a positive transform scale into zero.
- Added UV-coordinate deduplication with remapped `texCoordIndex` values.
- Moved single material colors into `Appearance` instead of repeating a geometry color index for every face.
- Added options to omit object-name comments, compact WRL whitespace, and create a gzip-compressed WRZ copy.
- Kept `solid FALSE` out of generated `IndexedFaceSet` nodes.

## 0.3.0 - 2026-08-19

- Added geometry reuse modes for linked objects, all identical geometry, or no reuse.
- Made intentional Blender mesh links the default requirement for VRML `DEF`/`USE` instancing.
- Omitted unnecessary `DEF` names when a geometry node has no matching `USE` reference.
- Preserved location, rotation, and positive non-uniform scale through VRML `Transform` nodes so moved copies can share geometry.
- Added safe baked-coordinate fallback for mirrored, zero-scale, or sheared transforms.
- Improved unused-`DEF` cleanup performance and preserved exported file permissions.

## 0.2.0 - 2026-07-17

- Converted the package from Blender's legacy add-on format to the current Blender Extension format.
- Added `blender_manifest.toml` and removed legacy `bl_info` metadata.
- Set the minimum supported Blender version to 4.2, the first release family with the Extensions system.
- Removed the inherited `OFFICIAL` support claim and replaced it with community-maintained metadata.
- Preserved evaluated mesh data layers when exporting with modifiers.
- Added safer handling for point- and corner-domain color attributes.
- Preserved per-corner colors by writing an explicit VRML `colorIndex` where needed.
- Improved texture path normalization, quoting, and duplicate URL removal.
- Added Blender-visible error reporting and a no-mesh warning.
- Added cross-platform installation, usage, maintenance, and release documentation.
- Removed generated cache files and macOS archive metadata from the distributable package.

## 0.1.0

- Earlier community port of the original VRML2 exporter.
