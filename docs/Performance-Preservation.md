# Neural character performance preservation

Open the Director and choose **Preserve performance** or ask the agent for “Neural character performance preservation S01 take 9, Anime-Realistic, limit 18 frames”. The number is the guided H3 draft. Leave it out to use the newest eligible draft. Keep the corresponding Blender source and opening selected.

## Controls

- **Check timing** runs an audit without writing a take. In chat add “audit”.
- **Save improved draft** runs local DINOv2 Small on the input, adjusts timing and measures the encoded video again. A candidate must improve total measured timing error, avoid more than two frames of regression in any measured region, and pass the brightness change check. Keeping the new opening and take is a separate choice.
- **Head movement** checks the appearance of the head region relative to the projected head turn and pitch. **Waving hand** checks the raised-arm area for the built-in wave. In chat add “head only” or “wave only”.
- **Time separated actors independently** uses a narrow background blend on a locked camera when the actors have a gap and a quiet band between them. Overlap or a moving background can force a shared clock. Ask for “shared timing” to disable separation.
- **Max shift** limits displacement to 1–24 frames. Eighteen frames at 24 fps is 0.75 seconds.
- In **Compare motion frame by frame**, scrub the synchronized videos. Select a region to zoom and a frame to inspect a large change in its features. A large change can be an intentional blink or a fast gesture.

## Scope and limitations

Use one or two stationary Studio characters in a silent guided H3 draft, a locked shot of 16–240 frames at 24 fps and up to 1080p. The original guided draft, projected tracks and referenced assets must remain available. DINOv2 Small must be installed locally. This pass needs no new generation.

The movement estimate is a weighted centre of visible change relative to the opening. It is an approximation, especially for repeated or subtle gestures. Appearance changes from lighting, compression or wardrobe can affect it. A pass can skip or repeat individual video frames. Check for stutter, a visible split in the background, eye direction, expression and finger shape. Retiming cannot create a missing gesture or redraw an incorrect hand.

## The Dry Side test

In Multi-view - The Dry Side Cast, Blender take 1 remains selected. Guided take 9 supplies the original Ideogram portrait and H3 animation. Take 12 contains the revised timing. The measured centre of the father's head movement shifts from frame 77.6 to 65.9 against the rig's target of 59.4. The daughter's source-frame map stays unchanged at all 96 frames. The original project is untouched.

