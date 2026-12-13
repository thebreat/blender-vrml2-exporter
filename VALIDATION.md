# Validation notes

The source archive includes a Blender-free smoke test for package imports and the VRML writer's point-color, corner-color, single- and multiple-material color, VRML2 Material Studio fields, UV, texture-path, texture path-mode handling, textured-Shape lighting, one- and two-sided face output, location-, rotation-, scale-, and coordinate-animation nodes, animation frame sampling, index-output, linked-group separation, unused-DEF cleanup, DEF/USE geometry reuse, shade-smoothing angle conversion, manually marked sharp-edge selection, smoothing-aware geometry separation, mirrored-transform winding correction, safe geometry/UV rounding, UV deduplication, compact output, and WRZ compression branches.

Run it from the project root:

```bash
python3 tests/smoke_test.py
```

This test uses small stand-ins for Blender data structures. It is useful for regression checks, but it does not replace testing inside supported Blender releases.

Run the Material Studio integration check inside Blender with:

```bash
blender --background --factory-startup --python tests/blender_material_integration_test.py
```

Run the manually marked sharp-edge integration check with:

```bash
blender --background --factory-startup --python tests/blender_sharp_edge_integration_test.py
```

Run the texture path-mode, Shape lighting, and mirrored linked-geometry reuse checks inside Blender with:

```bash
blender --background --factory-startup --python tests/blender_export_correctness_test.py
```

Run the transform-animation alpha check inside Blender with:

```bash
blender --background --factory-startup --python tests/blender_location_animation_integration_test.py
```

This check covers object location, rotation, and scale; shape-key and Armature
modifier coordinate animation; all six VRML2 Material Studio animation fields;
independent and synchronized non-looping click clocks for multiple objects;
world-entry sensor routes for optional one-shot playback on load; and discrete
render visibility animation. Automatic playback must also be checked in a VRML
viewer because these tests verify exported nodes and routes, not viewer timing.

Run the button and script playback check in a separate background process:

```bash
blender --background --factory-startup --python-exit-code 1 --python tests/blender_animation_triggers_test.py
```

Pass `-- DIRECTORY` at the end to keep the Bouncing Ornaments Blender and WRL
demo in a new directory. The test saves and reopens the scene, checks routes,
combines click controls with looping and automatic playback, and deliberately
tries invalid settings to verify the last good WRL survives. For a live check,
click each colored base in CTR. Only the matching ornament and cap should
bounce, and they should be replayable after landing.

Run the toggle check in a separate background process:

```bash
blender --background --factory-startup --python-exit-code 1 --python tests/blender_animation_toggle_test.py
```

Pass `-- NEW_DIRECTORY` to keep the Snow Cottage Blender and WRL demo.
In CTR, click the teal door once to open it. Click the gold button under
the window to open both shutters. After the motions finish, click each
control again to close it. Repeat in a different order and check that
extra clicks during motion do not change the next direction.

Run the hover check in a separate background process:

```bash
blender --background --factory-startup --python-exit-code 1 --python tests/blender_animation_hover_test.py
```

Pass `-- NEW_DIRECTORY` to keep Hover Cottage. In CTR, hover over the
teal door and move away. It should open and close once. Hover over the gold
button for two seconds to open both shutters. They should stay open until
you leave. Move away and back mid-motion to check smooth reversal.

Run the custom frame range check in a separate background process:

```bash
blender --background --factory-startup --python-exit-code 1 --python tests/blender_animation_ranges_test.py
```

Pass `-- NEW_DIRECTORY` to keep Windmill Cottage. In CTR the sails should
turn once every three seconds, even while the one-second door toggle and
two-second shutter hover are active. Check that the motions start as soon
as triggered. The test also checks shared controls with unequal durations,
sample steps, out-of-range keys, timeline restoration and invalid ranges.

Run the playback speed and start delay check in a separate background process:

```bash
blender --background --factory-startup --python-exit-code 1 --python tests/blender_animation_timing_test.py
```

Pass `-- NEW_DIRECTORY` to keep Clockwork Cottage. In CTR, the windmill
should wait two seconds, then turn every 1.5 seconds without further pauses.
Each door click should wait half a second before a two-second motion. Hover
over the gold button for two seconds: the left shutter opens first, the
right one second later. Both close immediately when leaving. Check a short
hover too: the right shutter should stay closed.

Run the IK animation check inside Blender with:

```bash
blender --background --factory-startup --python tests/blender_ik_animation_integration_test.py
```

This creates a real two bone IK chain, animates its target, and checks that both
material regions receive coordinate animation on the same click clock. Pass a
Blender file path after `--` to save the test scene as a reusable example.

The same check also subdivides the mesh, exports all four optimization modes
and reconstructs each original sample from the WRL to measure the maximum
vertex error. Pass a second argument after the example file path to keep
the denser Blender scene and comparison WRLs in a new directory. In CTR,
click the red or yellow section to bend and click again to return. Compare
the join, tip and turnaround in Off, Balanced and Smaller File.

The coordinate-animation coverage also combines an animated Displace modifier
with Material Studio animation on the same object.

Material animation coverage includes two independently animated Material Studio
slots assigned to different faces of one object.

The export-correctness check needs Blender because it exercises the real
`bpy_extras.io_utils.path_reference` resolution for every path mode, against an
absolute texture outside the export directory, an absolute texture inside it, and
a Blender-relative `//` texture path. `Match` in particular can only be tested
here, because it reads the `//` prefix that exists only on real Blender image
data. The Blender-free smoke test can only use a stand-in for that function.

The smoke, Material Studio, and export-correctness tests do not write
`__pycache__` directories into the checkout; each
disables bytecode writing before importing the exporter, because Blender enables
it regardless of `PYTHONDONTWRITEBYTECODE`.

For a Blender-side release check, run:

```bash
blender --command extension validate .
blender --command extension build
```

Then install the generated ZIP in a clean Blender profile and export representative `.blend` files.
