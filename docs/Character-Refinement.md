# Cinematic character refinement

Choose **Refine characters** in the Studio agent or ask for character refinement on a shot. The shot needs a kept Blender Stage take and its matching opening, a locked camera and character actors. Use the existing Precision Motion card to apply the same controls. The original film style is unchanged.

## Try these requests

- “Cinematic character refinement S01, Anime-Realistic, seven poses, seed 7391. Direction: A forest path after rain.”
- “Refine the cast S01, only hands and hair, opening only.”
- “Character refinement S01 with H3, without lighting, five poses.”

Choose **Look test** to check the opening, or **Render cinematic draft** to see movement. The direction field describes the environment. Keep the seed and environment wording the same when comparing refinements. Choose **Exact rig timing** for precise movement or **Guide H3** to let H3 interpret the rendered poses. The latter can change details between samples.

## Cast controls

| Switch | What it changes |
| --- | --- |
| Expression & eyes | Lid lines, iris highlights, brow movement, eye movement, smile shape and staggered blinks |
| Finger movement | Tapered fingers, a separately modeled thumb, relaxed curl and spread during a wave |
| Hair movement | Layered fringe, highlights and movement of the fringe, braids and ribbons where present |
| Costume details | Shirt seams, pocket, cuffs, watch dial, pinafore stitching and rain boot trim where applicable |
| Match environment light | Estimates the direction and color of light from the static background and adjusts the cel shading for the whole shot |

The controls apply to all cast members. Hair movement and hand poses use procedural animation. Clothing details depend on the outfit. The lighting estimate does not simulate moving lights or reflections. Review hand contact with props separately.

## Check the result

In **Compare motion frame by frame**, use the shared slider to compare the original Blender performance with the draft. The motion overlap score measures changes in image regions over time. Inspect fingers and eyes visually. **Keep opening and take** selects the new pair. **Leave as draft** preserves the current cut.

The Dry Side test uses the separate project **Multi-view - The Dry Side Cast**, shot S01. The comparison pairs the earlier Anime-Realistic take 5 with refined take 7. Both use the same forest and identical tracked rig positions. The side-by-side video crops both views to the cast. The full-width video preserves the original framing.

