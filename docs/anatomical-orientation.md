# Geometric intelligence and anatomical orientation

17 December 2026 · Studio desktop · The Dry Side

## Using the feature

Ask the Studio agent **Match S07 Young Father shirt from S06**, **Match S05 Little Girl yellow boots from S02** or **Match S09 Little Girl yellow boots from S05**. Open the plan. You can also choose **Spatial edit → Match earlier shot**.

- For the shoulder, Studio checks script direction against the detected shirt extent and the neck or collar. The dashed line indicates the estimated torso axis. A visible face and collar suggest a front view. Confirm the view yourself if unclear. If the single visible shoulder conflicts with the script, Studio pauses the match. **Plan shoulder insert** opens a new spatial plan. Check the crop, canopy edge and any mirrored details before rendering.
- For boots, inspect both stills and select the view in each. Choose front for visible toes, back for heels. Pick one anatomical foot or both. The actor’s left is on screen right in a front view. Screen positions reverse in a rear view. For crossed legs, a profile, or several people wearing similar shoes, use manual selection.
- A draft only inherits a missing design link when the approved source records that exact design hash. Changed and unapproved references still block refinement. The original film and the source frame stay unchanged.

## Measurements from the isolated film copy

| Source → target | Evidence | Review |
|---|---|---|
| S06 → S07 | 36 shirt matches. Estimated front view, exposed shoulder at screen left, expected at screen right. | Paused fabric transfer. An independent mirrored and reframed Ideogram draft passed camera and moisture review. Detail remained unclear. Check which shoulder is exposed and how wet it looks. |
| S02 → S05 | 17 left and 16 right links after confirming both views. The middle-distance S04 source gave fewer than seven per foot and was rejected. | 3,494,705 protected pixels identical. 633,378 pixels changed. Detail remained unclear. |
| S05 → S09 | 31 left and 33 right links after confirming both views. Restored the Little Girl design link through approved S05 v3. | 3,849,177 protected pixels identical. 279,590 pixels changed. Automatic review passed. |

The two boot drafts were tested independently with approved sources. The S05 test draft was never used as an approved source. The locked pixels around the boots include socks, legs, the street and existing reflections. A reflection may require its own edit after a major design change. A geometric match is a screening check. The model can still paint incorrect details inside the mask. No automatic approval or film replacement occurred.

## Local model trial

Removed the Ollama weights for Qwen 4 35B A3B while retaining its Studio download entry. Installed [Inkling 2 Mini](https://ollama.com/library/inkling-2-mini) using the IQ4_NL tag on the RTX 5080 laptop. The model is optional in **Settings → Local intelligence**.

The first image request timed out after 140 seconds. With 12 layers assigned to the GPU, two structured trials took approximately 29–37 seconds per image including load and unload. Inkling identified the visible right shoulder in one trial but supplied whitespace or punctuation for evidence. It returned one side for a pair of boots. An unconstrained response exceeded the 320-token test limit. The Studio adapter now checks for placeholder evidence and reserves memory on 16 GB GPUs. Qwen 3.5 9B remains the selected model for local reviews. Ideogram 4.6 generated all three drafts.
