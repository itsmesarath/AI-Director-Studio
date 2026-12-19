# Precision motion transfer

Start with a kept Blender Stage character take and its matching opening. Use a locked camera, Studio character actors and a 24 fps shot. Precision uses Anime-Realistic as the visual style. The film's other shots and global style remain unchanged.

## Ask the Director

> Precision motion transfer S01, Anime-Realistic, seven poses, seed 7391. Direction: A lush mountain cedar forest after rainfall, a misty blue background and a clear damp path across the foreground.

> Precision motion transfer with H3 S01, seven poses, 1080p, seed 7391. Direction: A lush mountain cedar forest after rainfall, a misty blue background and a clear damp path across the foreground.

Enter environment directions after “Direction:”. Keep the camera, blocking, clothing and gesture choices in Blender. Use identical lighting notes and seed across modes to reuse the background. A look test renders just the opening. Run a draft to see the motion.

| Mode | Motion source | Output |
| --- | --- | --- |
| Precision · Exact rig timing | Studio replays the saved 3D rig, including expression, blink, pose and camera timing. Three, five or seven samples are for review. | Native project resolution |
| Precision · Guide H3 | Three, five or seven renders from the same rig guide H3 Preview. Poses are chosen using deviations in joint locations and head pitch. H3 synthesizes the intermediate frames and may reinterpret gestures. | Native H3 size or Real-ESRGAN 1080p |
| Cinematic | Ideogram redraws whole poses, with three or five guides for H3. Use for other styles, moving cameras and prop actors. | Native H3 size or Real-ESRGAN 1080p |

The precision modes use a single Ideogram 4.6 environment and cel shading on the animated 3D characters. The background stays still. Moving scenery, passing behind foreground scenery and interaction with separate prop actors require a different setup. Audio remains separate.

## Review a take

Use **Check progress** on the active shot, or reopen a saved draft using its take number. **Compare motion frame by frame** shows a shared slider for the original performance and the rendered draft. Click a numbered pose to inspect that instant. Frames are numbered from zero.

Motion overlap is a diagnostic for movement timing and location. Both videos are decoded as 192 × 108 grayscale images. Studio compares changes over three-frame intervals across a 16 × 9 grid and measures cosine similarity across space and time. A score of one means the change patterns are proportional. Static footage can have no score. Lighting changes or background motion can affect it. Inspect the actual pose, hands and face before approving any take.

**Leave as draft** preserves the current Blender selection for variations. **Keep opening and take** approves the pair. To create another precision variation after switching, reselect the matching Blender source pair first.

## The Dry Side test

The separate project **Multi-view - The Dry Side Cast** uses the library father and daughter from The Dry Side. The four-second forest study has a 112 cm child waving in a navy pinafore and yellow boots, and her 172 cm father nodding in a pale blue shirt. The seven sampled frames are 0, 18, 37, 53, 61, 77 and 95. Files in the export folder include the rig tracks, source comparison and review poses.

