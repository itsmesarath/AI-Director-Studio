# Multi-view cast and Blender-guided video

## Reconstruct an actor or a group

Approve a full-length image for each person in Library. Enter their heights in centimetres and link them to the shot. Use a turnaround sheet made from the approved version, or approve views in Character Identity. Approving a new base image requires new supporting views. Crops of the original do not count as another angle.

Open **Ask Director → 3D Character Studio** and pick the character. **Auto** uses supporting views when available. **Multi-view** requires a rear or profile view, and **Single view** uses only the approved base. Press **Reconstruct from image** for a fresh fit. Check the report before previewing. The local vision model locates the drawings and SAM 2.1 extracts their silhouettes. A missing side profile leaves the torso depth estimated.

Try these requests with your own shot ID and Library names.

> Reconstruct both approved characters for S01 using multi-view. Little Girl waves and Young Father nods. Forest in daylight, locked camera, distance 4.8.

> Reconstruct both characters for S01 as a multi-view turntable.

> Reconstruct Young Father for S01 using multi-view. Set torso depth to 1.06, jaw width to 1.02 and shoulder span to 1.04.

In **Face, fit and accessories** refine the jaw, shoulder width, torso depth, hair at the nape and backpack size. Check the side silhouette and contact in motion. Choose **Preview frames**, **Render draft** and **Keep both** to save the selected opening and performance. The Director can reuse the cast when the approved images match. Ask for a fresh reconstruction to remeasure.

## Guide H3 with the Blender performance

> Use the Blender animation as an H3 video reference for S01.

Review the clip settings and start generation. The same choice is available in **Make the clip → Blender performance → Opening + four timed poses**. Use an independent shot with a kept Blender take and its matching opening. Guided mode selects H3 Preview. Changing quality clears the guides. The default pi-H3 workflow still uses the first frame.

H3 receives the opening plus poses from one quarter, halfway, three quarters and the last visible frame. It synthesizes the intervening movement. Keep the original Blender take when exact timing and contact matter. Check the new draft before changing the cut.

## Test results

The demo project **Multi-view - The Dry Side Cast** uses copies of the approved father and daughter references and matching sheets. Both have front, rear and portrait drawings. The side views in the turntable are inferred. This is a stylized rig fitted from neural measurements, with editable garment geometry and a 22-bone skeleton per actor. It does not recover an exact scanned surface.

The Blender clip is 1920 × 1080. The H3 draft was generated at 960 × 544 and retains its native length in the Studio. The comparison uses the first 96 frames of both videos, with the H3 copy resized to 960 × 540 and muted. Blender remains selected.
