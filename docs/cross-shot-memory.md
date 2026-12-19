# Cross-shot spatial memory for AI Director Studio

17 December 2026 · Research, implementation and field test · The Dry Side

## What to try

Ask the Studio agent **Match S07 Young Father shirt from S06**. Open the refinement plan. Alternatively choose **Spatial edit → Match earlier shot**, select S06, Young Father and type **shirt**. Choose **Find match**. Check the target mask, the character's own left and right, and the instruction. Draw locks over details to preserve, then choose **Review matched edit**. Confirm the draft budget only when ready. Approval stays manual.

This works best for a visible garment or object that should retain its design across a cut. A different shot size needs separate camera direction. A change to a character's age, outfit or a prop's physical configuration needs the correct Library version.

## What shipped

1. Restrict candidates to earlier approved stills with the same visible Library ID. Recheck the approved design, planned state, source and target versions, file hashes and story cues. Refuse a stale match if the recorded context changes.
2. Locate the requested detail independently in both frames with [Grounding DINO Tiny](https://huggingface.co/IDEA-Research/grounding-dino-tiny). Use [SAM 2.1 Hiera Small](https://huggingface.co/facebook/sam2.1-hiera-small) to estimate the silhouette. Compare local [DINOv2 Small](https://huggingface.co/facebook/dinov2-small) features inside it. Retain spatially separated points that match each other in both directions. These are existing local models. No extra weights were downloaded.
3. Reject weak or ambiguous evidence. Current minimums include seven links, 0.56 pooled cosine similarity, 0.52 median reciprocal similarity and a 0.075 margin over a second candidate. Intersect the target mask with supported patches and a second segmentation prompted by matched points. Remove small speckles and stop if coverage falls below 35%. These are initial screening thresholds, uncalibrated on other films.
4. Save the evidence, masks and crop. Feed the current shot to Ideogram 4.6 as image one and the approved earlier crop as image two. Preserve the target's pose, camera and story state in the instruction. The compositor locks pixels outside the editable region. A user can exclude additional areas. A mask cannot guarantee correct anatomy or identity inside the edit.
5. Check the result, record its dependencies and leave it for review. A camera problem outside the selected area should stop the repair loop. The crop may include surrounding context. Inspect it carefully if the frame contains several similar actors.

## Field results

Local matching on approved stills from The Dry Side. A proposed match is a candidate for inspection. Cosine similarity is a numeric comparison of features, never a probability of correctness.

| Earlier → target | Detail | Links | Similarity | Decision |
|---|---|---:|---:|---|
| S06 → S07 | Young Father's shirt | 36 | 0.9098 | Rendered one final test draft in an isolated copy |
| S06 → S07 | Navy umbrella | 31 | 0.8387 | Preview only |
| S06 → S08 | Navy umbrella | 41 | 0.9706 | Preview only |
| S07 → S19 | Shirt | 33 | 0.6046 | Weaker candidate, inspect manually |
| S05 → S09 | Yellow boots | — | — | Withheld because two regions looked too similar |
| S18 → S19 | Old Father | — | — | No unique shared character for that request |

**S07 result.** The first mask leaked into the street between the sleeve and torso. The second segmentation and speckle filter addressed that failure. In the final 1536 × 2688 draft, 1,507,758 of 1,508,004 editable pixels changed. All 2,620,764 protected pixels were identical. Independent rectangular checks inside the underarm gap, belt and umbrella canopy also found zero changes. This demonstrates pixel containment for this shot. It does not establish semantic accuracy on every pixel.

The local reviewer marked moisture, lighting and prop as matches, detail as unclear, and the camera as a discrepancy. S07 v2 already showed the waist and alley. The script calls for a tight shoulder insert. Retain the approved still until a separate camera pass has been reviewed. The new draft remains outside the production project.

Validation included 283 Python tests, 801 interface tests, desktop and narrow browser previews using saved match evidence, and a live desktop verification with 24 shots and no reported startup faults. The installed agent reproduced 36 matches in a plan-only check. All 14 original project manifest hashes matched their baseline.

## What the research changes

### 1 · Deal with the most expensive error first, choosing the wrong side

[Google Research's ASIC](https://research.google/pubs/asic-aligning-sparse-in-the-wild-image-collections/) learns a shared representation from noisy pairwise matches across sparse images. Studio uses a smaller idea from that line of work, checking agreement between local features in both directions. It does not train a canonical atlas. [Google Research's COTR](https://research.google/pubs/cotr-correspondence-transformer-for-matching-across-images/) addresses point queries across two images. That is a useful interaction model when a user clicks the correct boot or shoulder.

[The CVPR 2024 geometry study](https://telling-left-from-right.github.io/) and [GeoAware-SC code](https://github.com/Junyi42/GeoAware-SC) document how even strong semantic matchers confuse symmetric parts. For the next release, compare original and flipped hypotheses, label anatomical left and right separately from screen position, and ask for one point when the evidence conflicts. The boots example shows why choosing the top score alone would be risky. The current matcher only abstains on ambiguous evidence.

### 2 · Keep appearance matching separate from geometry

[DINOv2 paper](https://arxiv.org/abs/2304.07193) and [implementation](https://github.com/facebookresearch/dinov2) provide a practical local feature baseline. [SAM 2](https://arxiv.org/abs/2408.00714) and its [implementation](https://github.com/facebookresearch/sam2) support prompting with points or boxes. The second pass here uses the same model with different prompts, so both masks can share errors.

[A Tale of Two Features](https://arxiv.org/abs/2305.15347) and [SD-DINO](https://github.com/Junyi42/sd-dino) explore complementary diffusion and DINO features. [DIFT](https://arxiv.org/abs/2306.03881) and its [code](https://github.com/Tsingularity/dift) extract diffusion features for correspondence. Benchmark these on the hard cases only if the existing features fail. The Studio workflow does not assume access to internal Ideogram activations. Another diffusion backbone would add memory and load time.

[RoMaV2](https://github.com/Parskatt/RoMaV2) provides dense matches with overlap and precision estimates. Test on repeated views of fixed locations with genuine overlap, such as a porch or doorway. A folding umbrella or moving sleeve violates the static-scene assumption. Check access conditions for [DINOv3 weights](https://huggingface.co/facebook/dinov3-vits16-pretrain-lvd1689m) before considering installer integration.

### 3 · Reconstruct the set only when the views agree

[Depth Anything 3 Small](https://huggingface.co/depth-anything/DA3-SMALL) is the first candidate for a lightweight multi-view test of camera pose and relative depth. Compare with [VGGT](https://arxiv.org/abs/2503.11651), [code](https://github.com/facebookresearch/vggt) and [weights](https://huggingface.co/facebook/VGGT-1B), which jointly estimates camera and scene geometry and can track points. Start with fixed architecture and mask out moving people. Test whether a doorway projects consistently into another view before using it as a scale reference. Relative depth alone cannot establish metric height from independently drawn frames.

### 4 · Reset tracking at cuts

[Google DeepMind's TAPIR](https://deepmind.google/research/publications/26336/) and [TAPNet](https://github.com/google-deepmind/tapnet) combine point localization with temporal refinement. Use them inside an uninterrupted clip to follow the wrist, shaft, rim or shoulder through movement and occlusion. At a cut, re-detect the object and check identity again. A point carried directly into a reverse angle can land on the wrong side of the actor.

### 5 · Keep changing story state separate from persistent design

[StoryDiffusion](https://arxiv.org/abs/2405.01434) and [its repository](https://github.com/HVision-NKU/StoryDiffusion) pursue consistency through shared attention during generation. That approach would need explicit support from the image generator. [MosaicMem](https://arxiv.org/abs/2603.17117) and [Totem](https://arxiv.org/abs/2610.15807) are research preprints on spatial and object-centric memory for video generation. Their useful design implication here is to keep separate records for the set, each object's appearance and each shot's changing state. A shirt can retain its cut and color while the shoulder gets wetter. None of these research systems was installed or benchmarked in this pass.

## Recommended next experiment

Build a small hand-labelled evaluation set before adding another model. Include reverse angles, mirror images, nearly identical clothing, two similar boots, an occluded hand, a changed outfit, an absent object, the same character at different ages, open and closed umbrellas, and wide-to-insert cuts. Keep held-out scenes and a second art style away from threshold tuning.

- Compare the current matcher with a left/right check and optional one-click evidence. Track wrong-person and wrong-side acceptance first, then coverage, point error and mask overlap. Count abstentions separately.
- Test static geometry separately on repeated locations. Measure reprojection error at labelled landmarks, depth ordering and relative character scale at comparable ground positions.
- For final edits, require zero changed protected pixels. Check the inside of the mask for leaks, missing fingers, changing cuff design and unintended story-state changes. Record latency and peak GPU memory alongside quality.
- Only then compare a dense matcher, a depth model or a tracker on the cases each is designed to solve. Keep model downloads optional and review distribution terms before shipping weights.
