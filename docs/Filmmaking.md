# Plan and direct a sequence

Start with one event. Pick the moments when the viewer needs a different angle. At each change, say where the action has reached and what the next camera should see.

## Try a 20-second mountain drive

Open a new film in **Story** and paste this brief. Choose **Plan locally**, **Plan with AI** or the button naming your selected provider. **Plan shots** is the separate rules-based breakdown. You can also start in [Visual development](visual-development.md).

```text
Make a 20-second film in one scene with four shots, one camera setup per shot.
One white coupe on a Japanese mountain pass at golden hour. A right hairpin,
red chevrons and a cedar just beyond the apex stay fixed. No dialogue.
Look — fine ink lines, two-tone cel shadows, painted blue-green slopes,
warm reflections on white enamel. Keep the engine audible through the cuts.

S01 6s inside the cockpit. The car approaches under grip. The first
chevron reaches the windshield edge. No slide before the cut.
S02 6s cut to an elevated three-quarter side view. Track the coupe as it
turns in. At 2s the rear steps out. End at the cedar, still sliding,
the nose pointing into the bend. Leave room ahead of the car.
S03 4s continue the same motion. Keep the angle and close in smoothly
from the moving wide view to a rear three-quarter medium view.
The rear is already out. Halfway through, the tires grip and the coupe
straightens. The tire sound subsides and the engine climbs.
S04 4s cut to a low fixed rear view on the exit straight. The coupe
accelerates away. Hold the empty road as the engine fades.
```

Expand **Sequence direction** before **Use this plan**. At 24 fps the target is 480 displayed frames before trims. Check the direction of travel, the cedar and the position of the rear wheels on both sides of the push-in.

| Film time | Frames | Incoming transition | Check |
|---|---:|---|---|
| 0–6 s | 144 | Opening | The drift has yet to start. |
| 6–12 s | 144 | Cut | The slide begins once and is still in progress at the end. |
| 12–16 s | 96 | Carry motion | The camera closes in while the car regains grip. |
| 16–20 s | 96 | Cut | The car recedes along the same road. |

After approval, open **Edit the shot → Sequence direction** to adjust the landmark, exit and visual check. For example, change S02's exit to “Rear wheels still sliding past the cedar.” Reopen S03 in Story to see the revised previous exit. Use **Direct every shot** or direct one shot again to draft wording from the revised notes. Review the action, camera and timed moments before generation. Editing a note alone leaves existing prompts and takes intact.

For an angle rehearsal, use [Blender Stage](Blender-Stage.md) on S02. Set elevation, angle and lens and preview the opening, middle and end. Stage takes require a straight cut. For a detailed curved vehicle path, work in the editable Blender scene. A plan describes the shot and cannot guarantee the generated trajectory.

## Specify timing and joins

- Number the entire list consecutively from `S01`. Put the length next, then the transition. A single cut can use 2–8 seconds in half-second steps. When the shot count matches, Studio applies those lengths to single-cut shots. Dialogue can extend them. Review warnings for mismatched counts, timing or skipped beats.
- Use `cut to` for a fresh camera setup. Use `continue the same motion` to preserve movement, or `carry motion and sound` for both. With [LTX-2.5](LTX-2.5.md), include both shots in one generation for continuous movement and sound. Legacy H3 Preview and Final use matching-size takes with 22 or 39 overlap frames respectively.
- For a numbered continuation, add a separate sentence beginning with `Keep the angle` to reuse the preceding cut's planned angle. The framing size can still change. Check the actual camera path if the preceding shot ends with a crane or tilt.
- Use `start from the previous frame` for a single image match. A separate LTX clip can use the last visible frame of a kept take. Describe the ongoing motion separately. H3 Ref2VA can also use reference pictures.
- Keep the opening still at the first instant. Give intermediate actions times strictly inside each cut. The sequence view shows them on the film clock. Put the landing in the exit note and make sure the action describes how to reach it.

## Choose a video prompt profile

Open **Ask Director → Tools → Video profiles**. Pick a model, edit the proposed question and send it. The buttons prepare text only. The profile changes the writing advice for the request. Your renderer and saved shot prompts stay unchanged. You can also ask for a profile by name, or say “Rewrite this H3 prompt for LTX-2.5” and supply the source text.

| Profile | How to direct it |
|---|---|
| LTX-2.5 | Write one sequence in chronological prose. State the view and sound at each real edit. Keep a push or pan within the same take. |
| LTX Video I2V | Animate one supplied opening. Describe the path and landing for the older custom workflow. |
| MiniMax H3 FL2VA | Preserve the structured H3 fields, dialogue and clip-relative cut times. |
| MiniMax H3 Ref2VA | Identify which reference controls appearance, space or the opening. |
| pi-H3 | Start from the shot's own still and describe a single readable movement. |
| Wan 2.2 FLF2V | Describe a plausible route between two provided frames. |
| Wan 2.2 StoryMem | Use consistent details from selected memory images and advance one shot at a time. This Studio adapter is for non-commercial tests only. |

Try “Draft an LTX-2.5 prompt for S01–S04” after planning the drive. The four beats give three views and two edits. Keep the 6/6/4/4 timing in the plan. A native multi-shot prompt expresses the order and pacing, while exact edit points require checking the output. For a longer film, select a group of up to four shots per request.

> From inside a white coupe, the red chevrons of a mountain hairpin grow in the windshield. Warm sunlight flickers through the cedars and the engine hums behind glass. Cut to a high, wide side view of the same white coupe turning right past the chevrons. The engine is louder outside and the rear tires begin to slide. Without a cut the camera closes in from that height as the rear wheels regain grip and the squeal fades. A hard cut reveals the coupe from low behind. The engine climbs, then dwindles as the empty road holds in frame.

The [shared profiles](../ads/filmmaking/video-prompt-engineer/references/profiles.json) include model references, examples and checks. See [Lightricks' prompting guide](https://docs.ltx.io/open-source-model/usage-guides/prompting-guide) for multi-shot guidance. A listed profile does not imply the corresponding model, workflow or optional prompt enhancer is installed.

## Use the skills in Codex

With the [skill folders](../ads/filmmaking/) installed in your Codex skills directory, start a new session and try `$film-director Plan this as a timed sequence. Give me the opening and exit of each shot, then check every join.` Paste the brief above. Invoke a specialist by name for a second pass.

| Task | Skills |
|---|---|
| Sequence, cuts and rhythm | `$film-director`, `$film-editor` |
| Camera, geography and rehearsal | `$cinematographer`, `$spatial-director`, `$blender-previz` |
| Action, contact and momentum | `$motion-choreographer`, `$physics-director` |
| Visual treatment and generation prompts | `$art-director`, `$video-prompt-engineer` |
| Sound, continuity and evidence | `$sound-director`, `$continuity-supervisor`, `$film-verifier` |

Studio reads short guidance from the bundled skills for each task. Codex can use the full workflows. Visual checks are goals until someone checks the actual frames or audio.
