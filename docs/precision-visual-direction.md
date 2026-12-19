# Precision Visual Direction

Ask the Director to **Check framing for S01** or **Improve framing for S01**. The first request runs or reads the shot review. The second opens the draft options for confirmation. Select a version explicitly, for example **Check framing for S01 v2**, to review an alternative.

## How to read the result

On a single-subject medium shot or medium close-up, the Studio uses Grounding DINO when available. It measures head height as a fraction of picture height, using the head, face and principal figure together. This is a framing aid. It cannot verify a person's identity, posture or age. Wide shots, inserts, group shots and manual staging keep their own composition rules. The shot prompt links supported detail references to their owner's design.

| Framing | Working range |
| --- | --- |
| Medium shot | 18–32% |
| Medium close-up with a hand action | 24–40% |
| Medium close-up without a hand action | 28–46% |

These ranges are Studio defaults. In **Visual development**, the label below each newly rendered portrait describes the measurement when available. Compare the pose and action yourself. A good crop can still show a seated character where the brief says standing.

In **Scene continuity**, inspect the proposed rectangle. **Review crop** opens the image loop. The crop uses the same aspect ratio and a maximum 2× enlargement. Studio resamples the original pixels with Lanczos, so a small source can look softer. The new draft records its parent and inherits its reference dependencies.

Automatic cropping requires evidence for a wide shot from both the detector and the separate visual reading. The crop must fit the measured subject and detected contacts. A two-hand action requires two hand detections and a supported held object. Ambiguous detections, conflicting findings and unverified replacements require review. Autonomous production can use the existing retry allowance on a fresh draft when visual repairs are enabled. Recheck before approving. Use **Mark intentional** for deliberate departures from the shot plan.

## Optional H3 Image package

Open **Model Center → Film rendering → MiniMax H3 Image**. Review the files, model terms and available space. Studio reuses the text encoder when the matching H3 video package is present. The image diffusion model and VAE together require 22.15 GB. Downloading requires the user's separate confirmation. Studio checks the pinned file sizes and SHA-256 digests. The download does not replace licence or authorization settings.

Visual development previews and targeted image edits use Ideogram. The existing engine selector can prefer H3 Image for compatible designs and stills when it is installed, authorized and available.

## Notes on the linked projects

The [episode](https://youtu.be/VQX7zeW2gVU) supplied the shortlist. These recommendations use project documentation and the supplied chapters. No third-party program was installed or benchmarked for this review.

| Project | Studio use |
| --- | --- |
| [H3 Character Sheet Designer](https://github.com/ukr8b3g-cmyk/H3-Character-Sheet-Designer) | Keep clothing, hand and footwear detail views associated with the same main design. This informed the owner cues in the Studio caption. A multi-view sheet generator would be a separate feature. |
| [MiniMax H3 Image](https://huggingface.co/MiniMaxAI/MiniMax-H3-Image) · [licence](https://huggingface.co/MiniMaxAI/MiniMax-H3-Image/blob/main/LICENSE) | Optional engine for designs and stills. Compare the same gesture, prop and identity references with Ideogram before selecting it for an entire project. |
| [Paint a Plate](https://github.com/AInVFX/ainvfx-paintaplate) | Highest priority for video repair. Track a correction through a clip, inspect its matte and compare the changed region against the untouched plate. |
| [Panorama Stickers](https://github.com/nomadoor/ComfyUI-Panorama-Stickers) · [SplatKit World](https://github.com/mickmumpitz/ComfyUI-SplatKit-World) | Try a shared location with repeatable viewpoints. Test door, window and lamp placement across a reverse angle. |
| [TRELLIS Studio](https://github.com/yoslo59/TRELLIS-Studio) | Explore clay geometry for rigid props where exact handle or lamp shape matters across camera moves. |
| [RGBMocap](https://github.com/toyxyz/toyxyz_RGBMocap) · [4DAnyone](https://4danyone.github.io/) | Explore guided motion from performance footage when an actor reference is available. Evaluate component licences separately before distributing. |
| [PAN 2](https://github.com/ifm-ai/PAN2) | Explore action-conditioned environment previews after measuring hardware requirements. |
| [ZenTrainer](https://github.com/Nynxz/ZenTrainer) · [inside-llm](https://github.com/manuelgscom/inside-llm) | Later experiments with character training and comparing local model quantizations. Both need a repeatable reference test set. |
| [ZONOS3-Mini](https://github.com/Zyphra/ZONOS3-Mini) | Optional speech candidate for a separate Sound Studio evaluation. |
