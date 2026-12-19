# Spatial edit

In Studio, select a still and open **Edit image → Spatial edit**. You can also ask the Director to **Reframe S07** or specify a version with **Spatial edit S07 v2**.

## Let the agent plan the edit

Ask **Fix the father's wet shoulder and umbrella placement in S07** and choose **Plan spatial edit**. For other details, try **Auto reframe S05**. In the editor, **Auto direct** uses the opening and optional correction, even if you have no saved guide. It replaces the current crop and outline in the preview. Undo restores your previous guide and instructions.

The local vision model chooses a visible target. Grounding DINO finds candidates and SAM 2 traces the image. For a shoulder insert the planner uses the collar and shirt contour, camera direction and scripted anatomical side. It can suggest mirroring, mark an exposed shoulder, move the canopy toward the sheltered side and indicate wet fabric. Check the preview for asymmetric details. Other visible subjects get a fitted boundary and framing. Ambiguous detections may need a manual outline.

Planning alone cannot render or approve a still. Review the instruction, placement and optional reference, then confirm a draft or choose automatic refinement. A flat guide color warning means a large region may have retained the placement block. Inspect that region and adjust or remove the guide as needed.

## Autonomous visual refinement

Ask **Refine S07, fix the father's wet shoulder and umbrella placement** or enable **Auto refine** in Spatial edit. Prepare an outline manually or with Auto direct. Review the crop and choose a cap of one to four drafts. Two is the default. The first render counts. The crop, outer boundary, optional design and seed stay fixed. The Director can adjust the instruction or placement colors and canopy shape within the selected area.

After each render the Studio compares the protected pixels against the clean reframed source and asks the local reviewer to check the opening and requested change. For an automatically marked wet seam, the Studio measures how much the fabric darkened compared with the original and the initial guide. A script that calls for the first signs of rain gets a lighter target than soaked fabric. This brightness check is a heuristic. A shadow or a fold can also darken a shirt.

If the latest draft contains a flat guide color, comparison opens on the last draft that passed the guide and protected area checks, when available.

## Spatial memory and region locking

On a draft with a saved spatial guide, choose **Edit a saved region**. The framing is already baked into the image. Select the fabric, umbrella, background or numbered guide to change only that area. The other pixels are copied from this exact version. Overlapping guides follow their original drawing order. The topmost shape owns the overlap.

You can also ask **Refine S07 v4, soften only the wet patch and keep the umbrella**. Substitute the version shown in your project. The agent opens the outline for confirmation. If the region is missing or ambiguous, choose it manually. To protect details by hand, draw an edit boundary, select **Lock region**, then draw up to six additional outlines. Amber marks show protected areas. Undo restores the previous selection.

When a fabric patch is too dark or light, the Director can lock the current draft and retry just the fabric. It uses the original pre-edit crop to recover some of the clean fabric when softening a stain. Further retries use the same locked draft. The review shows the source version and number of unchanged pixels. A concern about a locked prop or framing still needs manual review. Memory is specific to the selected still and its saved coordinates. A different shot or a new camera angle needs its own guide.

An identified mismatch can trigger another draft. The loop stops on a complete match, an inconclusive review with no actionable problem, repeated output, a changed source, a blocked review or the budget limit. Stop after current step leaves completed drafts available. If checks remain unresolved, compare the versions manually. No pass modifies the approved opening or the film timeline.

## Manual adjustments

1. Drag the source or use the arrow keys to position the crop. Adjust its width with the slider. The source aspect ratio stays fixed. Use Mirror only after checking screen direction, text, costume and other asymmetric details.
2. Draw one closed outline on the opening to limit the edit. The darker area is protected. Without an outline Ideogram can edit the full crop. Use Undo or Clear marks to change a selection before reframing.
3. For difficult placements, choose Color guide, pick a color and draw a filled shape. Up to six shapes can overlap, with the newest on top. Describe each in the instruction. A solid color covers the underlying shape completely, so leave important details uncovered. A guide that ends in the middle of a continuous surface may leave a seam.
4. Choose an optional supporting design. The cropped opening is image one. The Studio uses the linked detail crop for the supporting design when available. It also checks the draft against the shot's approved references.
5. Review the guide and confirm the draft limit. Compare the returned version with its parent. Inspect the mask edge, prop placement, garment and direction even if the local reviewer reports a match. To revise the original with the same placement, choose Refine guide from the result, or reopen Spatial edit on the source and reuse the latest guide.

## What stays fixed

The crop and optional mirror define a new opening canvas. The Studio sends the guide to Ideogram 4.6 Dev as an image edit. The model renders the complete guide. Studio blends the result inside the outline against the clean reframed canvas and saves a separate draft at the source dimensions. Pixels outside the outline match that reframed canvas. Zooming into a small source cannot recover original detail. The review covers the opening still only.

Each draft records its parent version and hash, crop, mirror setting, outline, color shapes, engine size, guide hash, prompt, seed and optional reference. Changing the selection after preview requires a new confirmation. The Studio leaves approval and the edit timeline alone.
