# Facial and hand reconstruction

Choose **Rebuild faces & hands** in the Director, or ask for “Neural facial and hand reconstruction S01 take 12, Anime-Realistic”. The take number selects a source draft. Omit it for the latest eligible draft.

- Use **Preview details** or add “preview” to inspect five frames without changing the cut or saving a take.
- Use **Reconstruct draft** to create a silent clip and matching opening. Keeping the pair is a separate action.
- Select **Eyes & expression** or **Hands & fingers** independently. The agent accepts “faces only” and “hands only”. Add “without blink” or “without gaze” to disable those cues. Blinks respect the character’s blink switch.
- Open **Compare motion frame by frame**. Scrub the Blender source, H3 input and reconstructed output together. Click a face or hand to zoom. Frame numbers are zero-based. The report lists each feature’s skipped frames. A redraw count measures coverage, not accuracy.

## How it works

The local Grounding DINO Tiny model detects facial features, hands and watches on each frame. Blender joint projections help assign detections to actors. Studio smooths facial landmarks, then draws anime details with the character’s eye colour, expression and partner direction. The hand renderer estimates a wrist axis from visible skin and projects a tapered, articulated thumb and four fingers. It uses the opening or the empty environment behind the hand and protects detected watches. Uncertain detections may be skipped. This is a hybrid of neural tracking and procedural drawing. No model is trained on the footage.

## Suitable shots

Use an Anime-Realistic guided or timing-preserved H3 draft with a kept Blender source and its matching opening, a locked camera, one or two stationary actors, no audio, up to 8 seconds at 24 fps and up to 1080p. Grounding DINO Tiny must be installed locally. Use unobstructed faces and empty hands. Avoid crossed arms, overlapping actors, speech and grasped props. The face pass skips characters marked as wearing glasses. Inspect wrist seams, hand scale, partial occlusions, eye direction and changes of expression before keeping any draft.

