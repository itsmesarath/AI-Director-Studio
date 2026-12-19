# Cinematic rendering in AI Director Studio

## Ask the Director

Keep the Blender performance and its matching opening on one independent shot. Open the Director and try the following request.

> Cinematic render S01, hand-painted anime, three poses, 1080p, seed 7391. Direction: After rain, soft afternoon light through cedars. Keep the daughter on the left in yellow boots and her father on the right in a blue shirt. Hold both full figures in frame.

The Director resolves the shot in the open project. The render card lets you inspect the source, adjust the style, seed, pose count, output size and lighting notes. Choose **Look test** to check only the opening. Use **Render cinematic draft** for the animated version. These actions run on the local Studio services. Ask for the same shot again and select **Check progress** if the card was closed.

## How to get a useful take

1. Put the motion, blocking and lens choices in Blender. The render uses the approved Blender opening and poses from the matching 24 fps take. If the timing changes, render that performance again.
2. Use three poses for simple movement. Five adds quarter and three-quarter poses for more intricate motion. The middle sample is at half duration. A quick gesture between samples may be missed. Ideogram 4.6 styles one pose per request with the same seed, cast and direction. Matching guides are reused. Locked shots use movement in the source to protect unchanged areas of the opening artwork. Moving cameras use full redraws.
3. Inspect the painted frames, particularly hands, eyes, wardrobe, scale and changes in silhouette. The local vision check can miss problems or flag correct poses. On a warning that blocks H3, adjust direction or seed, or confirm the exact poses after inspecting them. Continuing only works for the reviewed guide hashes. If vision is unavailable the draft is marked unchecked.
4. H3 Preview animates the guides. Choose native output or Real-ESRGAN for the project’s 1080p format. The clip is silent so the film mix stays separate. The Studio verifies frame count and requested HD dimensions and samples five moments for continuity. Review the complete clip for transient changes.
5. The opening and take are saved as a draft pair. **Keep opening and take** switches the selection. **Leave as draft** preserves the previous choice. Keep the original Blender pair selected for further variations. **Stop after this step** lets the in-flight model job finish.

## Test scene

The separate project **Multi-view - The Dry Side Cast** uses the father and daughter from The Dry Side. The test uses a locked forest camera with the daughter waving and her father nodding. The Blender performance lasts four seconds. This is a cast and motion study, separate from the film edit.

