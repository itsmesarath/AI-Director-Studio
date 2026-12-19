# Depth-aware shot reconstruction

17 December 2026 · The Dry Side · Local desktop evaluation

## Using Studio

Open **Spatial edit → Match earlier shot**. Select an earlier approved reference and a shared character. Enter **shirt** or **yellow boots**, then choose **Find match**. For footwear, confirm the view in each shot. These pairs show toes in both frames. Set both to front.

You can also ask the agent to open the corresponding comparison.

- **Reconstruct S07 Young Father shirt from S06**
- **Reconstruct S05 Little Girl yellow boots from S02**
- **Reconstruct S09 Little Girl yellow boots from S05**

Under **Scene depth**, switch from **Matching points** to **Relative depth** or **3D point cloud**. Gold is close to the camera. Blue is farther away. Dark gaps in the point cloud represent missing or low-confidence surfaces. Use the orbit slider to inspect each surface. Each camera has its own relative scale. Return to **Matching points** before drawing locks or reviewing an edit. A conflicting shoulder direction still pauses the edit.

The new Model Center package is [Depth Anything 3 Small](https://huggingface.co/depth-anything/DA3-SMALL). It is installed here. Matching can still use appearance if the package is absent. The older single-plate Set Studio depth tool remains available.

## What was measured

Both [Depth Anything 3](https://github.com/ByteDance-Seed/Depth-Anything-3) and [VGGT](https://github.com/facebookresearch/vggt) estimated depth, camera intrinsics and camera poses for the same pairs. The model input was 294 × 518 per view. The Studio preview uses a 147 × 259 depth grid. Camera rays and predicted Z values reconstruct colored visible points in relative camera coordinates. Confidence filtering excludes the lowest confidence band where scores differ. A single view cannot reveal hidden geometry.

| Earlier → approved target | Measurement on target | DA3 Small | VGGT 1B |
|---|---|---:|---:|
| S06 → S07 | Upper shirt depth divided by adjacent surroundings | 0.835 | 0.810 |
| S02 → S05 | Screen-left boot depth divided by screen-right boot depth | 1.020 | 1.006 |
| S05 → S09 | Screen-left boot depth divided by screen-right boot depth | 1.012 | 1.038 |

A ratio near one suggests similar depth. Lower values mean the first region appears closer. The shirt comparison samples an outer ring near the upper garment. It cannot identify the precise umbrella edge. The boot measurement uses median depth within the separate confirmed masks. These values do not measure real-world distance, height or age. Similar numbers across two models do not establish ground truth.

**S07** shows a foreground shirt. The separate face and collar check suggests the actor's right shoulder is visible despite the script asking for his left. The agent kept the clothing transfer paused. Compare the earlier mirrored insert in the viewer. Depth alone cannot verify anatomical side.

**S05 and S09** show boots at similar estimated depths. The cross-shot workflow can incorporate this relationship in the edit instruction while preserving the original shot's perspective and locks. The earlier, independently rendered drafts are included for inspection. This test performed reconstruction and plan checks without regenerating or approving stills.

## Why the views were kept separate

Studio compares textured background features in both directions, excludes the matched subject and checks projected locations and depths. A shared camera estimate requires at least 12 consistent matches, 70 percent support and coverage of five of nine image cells in both frames. These are conservative engineering thresholds. They need validation on other films. None of the three cuts provided sufficient background support. No camera coordinates were transferred across them.

On an identical S06 control, DA3 accepted 473 of 474 eligible patch matches and VGGT accepted 503 of 503. A synthetic translated-camera test also verified the projection direction. The repeated frame tests registration consistency only. An independently illustrated film does not provide calibrated multi-view ground truth.

## Runtime choice

One local CUDA run on this RTX 5080 laptop used approximately 0.33 GB of peak PyTorch allocation for DA3 and 5.56 GB for VGGT. Warm two-frame inference took about 0.03 seconds and 0.17–0.20 seconds respectively. These measurements omit process startup, segmentation, matching, UI and file I/O. They are separate from total system GPU usage. DA3 ran at full precision. VGGT used mixed precision. Neither result is a general speed or accuracy ranking.

DA3 is integrated into the desktop build. VGGT was evaluated separately with the official [VGGT-1B weights](https://huggingface.co/facebook/VGGT-1B). No VGGT runtime is required to use the offline report or Studio. The diagram and comparison controls display previously computed predictions from the approved frames and existing drafts.

## Files

**Compare.html** contains all three comparisons, both model predictions, prior draft previews and orbit controls. **Point clouds.zip** contains six binary PLY files for the two DA3 takes per shot. X points right, Y down and Z forward. Each file has an independent camera coordinate system. The files are colored point samples with no surfaces inferred behind the characters.
