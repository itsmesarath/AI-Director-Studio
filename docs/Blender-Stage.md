# Blender Stage

Use **Ask Director → Tools → Blender Stage** inside a planned film. Change the shot number before sending. Try **Open Blender Stage for S01**. The lightweight command works without a text model.

## Direct a shot

1. Pick a set and light. The forest, city, studio, desert and space sets use a fixed seed. The seed and cast carry into the next shot of the same scene from the previous kept Blender take. A revision starts with the settings on that shot's kept take.
2. Select an actor and set its start and end in metres. Z is height. The robot supports walking and waving. Other movements work on whole objects. An imported GLB keeps its own geometry and materials. Use **Import a 3D model** to add a self-contained GLB with embedded PNG or JPEG textures up to 16 MiB. The import replaces the focused actor in the proposal. The model stays available in that project.
3. Choose a focus actor by number, starting at 0. Adjust distance, lens, angle and elevation. The locked camera stays on the starting point. Follow, orbit, crane, push and pull track the focus actor.
4. Type changes in **Direct the 3D scene** and press **Direct with AI**. The local model can update all scene settings or design a custom Sculta assembly. For example, ask it to build a miniature lighthouse from a vertical stack of red and cream cylinders, a golden lamp and a conical roof. Review each part. Enter part sizes and positions in metres and rotations in degrees. Boxes use XYZ dimensions. Cylinders use X for radius and Z for height. Cones use X and Y for bottom and top radii, Z for height. Spheres use X for radius. Rings use X for major radius and Y for tube radius.
5. Preview the start, middle and end. Render a silent draft when the framing works. Stop a running job on the card or ask **Blender status** to recover the stop control. **Keep both** selects the new opening and take for the cut. Add audio in Studio. The shot must use its own opening and a straight cut, with 24 fps and a maximum duration of 30 seconds.

## Reuse and edit

Open the same shot in Blender Stage and expand **Project files** for a take. The .blend contains the camera and animation. Sculta props also have a .sculta source and .glb model. Studio recreates revisions from the saved scene settings. External edits to .blend files are separate. To reuse a manually edited model, export it as a new self-contained GLB.

## Local setup

This build was tested with Blender 5.3, Cycles OptiX, Sculta 0.4.7 through Node and FFmpeg with ffprobe. On another machine install those runtimes separately. Set BLENDER_BIN to the Blender executable if needed. Set SCULTA_BIN to the native executable or set ADS_SCULTA_JS to the installed sculta-3d/bin/sculta.mjs and put Node on PATH. Restart Studio after changing the environment. The local Director is needed for AI scene changes. The model returns structured parameters and cannot supply executable Blender scripts or arbitrary file paths.
