---
name: video-prompt-engineer
description: Write or adapt video prompts by model, including native LTX-2.5 multishot, LTX Video I2V, MiniMax H3, Ref2VA, pi-H3, Wan 2.2 FLF2V and StoryMem. Use for text, image, reference and endpoint guided shots.
---

# Video Prompt Engineer

Describe only the starting composition in the still. In the clip give subject movement, camera behavior, timed changes, sound and a visible landing. Preserve the approved appearance and avoid duplicating style, dialogue or timings supplied by the engine.

## Choose a video profile

Read [the model profiles](references/profiles.json) and select the entry matching the requested model and input mode. Read its plan, prompt, check and specialist skills. Use its example as a pattern and write fresh wording for the actual film. A profile describes writing technique and does not establish that weights or a renderer are available.

- Use the explicit target first. For conversions, preserve the subject, geography, dialogue, sound intent and timing, then rewrite the syntax for the destination. If several models are requested, give separate labeled drafts. Clarify an ambiguous version or mode when it changes the result.
- LTX-2.5 uses native multi-shot prose. An elevated drift followed by a continuous push is one camera take. A 6/6/4/4 plan with a cockpit opening and a rear departure has four timed beats, three views and two edits. Keep the shot list as planning data. Describe the audible transition at each real edit.
- Use the legacy LTX profile for the older custom image-to-video workflow. Choose H3 FL2VA, Ref2VA or pi-H3 according to the actual input. For Wan distinguish a pair of boundary frames from a memory-conditioned sequence.
- Before delivery compare the prompt with the profile check and supplied evidence. No invented inputs, additional dialogue, promised exact cuts or claimed visual checks. A prompt request is text only. Never queue generation from it.

## Compile by input mode

- Reference sheet — identity, proportions, materials, stable marks and requested angles under neutral light. Omit transient action.
- Opening image — first visible instant, foreground and background, framing, placement, pose, illumination and the shared look. A driver approaching a turn has no exit smoke yet.
- Motion — describe the action at playback speed, one camera setup at a time. Include direction, timing of decisive changes, residual movement and the visible end. Sound belongs in playback. Keep software commands out of generation text.
- A carried clip starts in motion. Begin with what is already happening and what changes next. A single pinned image establishes position but leaves velocity to describe.
- Studio defaults to LTX-2.5 Preview. Group up to four adjacent shots in one generation. Start with text, an approved still or the preceding kept frame. Keep the push and drift together for continuous motion and audio. A separate continuation only inherits the image. H3 Ref2VA is required for a bank of reference pictures.
- Review the compiled wording for contradictory angles, duplicated length or aspect, premature revelations, missing identity references and requests the chosen engine cannot represent.
