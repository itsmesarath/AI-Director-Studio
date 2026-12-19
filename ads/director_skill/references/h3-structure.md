# H3 modes, templates, labels, technical limits

Write prompt sections in English. Keep dialogue, lyrics and on-screen text in their original language. Prefer concrete visual and audio detail over stacked adjectives ("cinematic", "beautiful", "epic" add nothing once style and camera are named).

Duration must match the request: **4–15 seconds at 24 fps**. Local ComfyUI H3 often expresses length as frame count (default 124 ≈ 5.17 s), snapped to a `17k+5` pattern. Hosted endpoints may allow other sizes; for local ComfyUI stay at or under **1344×768**, both sides multiples of 32 (native 16:9 is 1344×768). Mention aspect ratio when it is not 16:9.

## Which mode

| You have | Mode | What the prompt must do |
|---|---|---|
| Text only | **T2V / T2VA** | Invent a complete audiovisual timeline. No alignment line. Three core fields. |
| One image that *is* the first frame | **I2V / I2VA** | Alignment line; Shot 1 starts *from* that frame and develops forward. |
| First frame, or first *and* last frames; the job is the motion between them | **FL2VA** | Alignment line; prefer **one continuous shot**; first → intermediate → last, landing on the last frame at the end time. |
| Only a last frame | **L2VA** | Alignment line tying `<Picture 1>` to the final shot at duration `S.SS`; infer a plausible opening and converge. |
| Likeness, wardrobe, place, style, motion, voice, or a clip to edit — not used as the first/last frame | **Ref2VA** | Six sections. Every asset gets a label and a job. Up to 9 images, 3 videos (2–15 s each), 3 audios, 12 files total on typical hosted Ref endpoints. |
| Still / keyframe / character sheet / world plate | **Still** | Cinematic still brief, no video fields. See `styles.md`. |

**Never mix first/last-frame mode and reference mode in one request.** An image is either a timeline frame (I2V / FL2VA / L2VA) or a reference (Ref2VA), not both in the same call.

**Turbo:** a Lightning LoRA or reduced steps (about 6–8, or a published 4-step turbo LoRA) is for drafts and layout. Turn turbo off and use full steps for hero shots; audio and motion are cleaner.

## Alignment lines (first line, then a blank line, then the fields)

**I2VA** (always this wording):

```text
For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.
```

**FL2VA** (`N` = final shot index, `S.SS` = duration to two decimal places):

```text
How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot N) aligns with the S.SS-second mark of the target video.
```

**L2VA:**

```text
How the reference pictures align with the target video — <Picture 1> (from [Shot N]) aligns with the S.SS-second mark of the target video.
```

T2VA has no alignment line.

## Template: T2V / T2VA

```text
integrated_multimodal_description: [Shot 1] [Style], a [size] [angle] on a [lens, aperture] frames [locked subject] [blocking and one visible action] in [locked setting]. The camera [move: type, amplitude, speed], starting [start frame] and stopping [end frame]. Light: [source, direction, quality, colour]. [Atmosphere]. [Speaker (S1) delivery] <d>[Language] Short line.</d> [Diegetic sound in this moment.] [Shot 2] At 00:05.000, the camera cuts to [new size/angle and new information]...

overall_soundscape: [1–4 sentences: ambience, physical action, non-verbal human sound across the whole clip.]

non_diegetic_music: [1–3 sentences: instrumentation, tempo, dynamics.] or N/A
```

Open Shot 1 with overall style and initial composition (`Live-action, cinematic,` or the active style's medium line).

## Template: I2V / I2VA

```text
For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.

integrated_multimodal_description: [Shot 1] [Style]. The shot begins from <Picture 1>, preserving [identity, wardrobe, pose, spatial anchors, light]. [Action onset]. The camera [move]. [Continuous development]. [Result or reaction]. ...

overall_soundscape: ...

non_diegetic_music: ...
```

Path: **first-frame anchor → action onset → continuous development → result**. Do not contradict the image.

## Template: FL2VA (usually one shot)

```text
How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the 8.00-second mark of the target video.

integrated_multimodal_description: [Shot 1] [Style], beginning in the position and framing established by Picture 1. The camera [one sealed move] as [observable intermediate changes: pose, object, light, weather]. Toward the end, [subject, camera, light and composition] settle into the exact state established by Picture 2.

overall_soundscape: ...

non_diegetic_music: N/A
```

Path: **first-frame state → observable intermediate changes → progressively narrowing differences → last-frame state**. Do not spend the prompt re-describing both stills; spend it on the path. Use multiple shots only when the brief explicitly asks for cuts; the last frame must belong to the final shot at the end time.

## Template: L2VA

```text
How the reference pictures align with the target video — <Picture 1> (from [Shot 1]) aligns with the 6.00-second mark of the target video.

integrated_multimodal_description: [Shot 1] [Style], beginning from a plausible earlier state compatible with <Picture 1>. [Action and transition]. Toward the end, motion settles into the exact arrangement, angle, lighting and composition of <Picture 1>.

overall_soundscape: ...

non_diegetic_music: ...
```

## Template: Ref2VA

Six sections, this order, all in English (except dialogue / visible text).

```text
subject_definitions:
<Subject 1> is the [person] in <Picture 1>, [locked look: face, hair, wardrobe, colours].
<Picture 2> is the first frame of [Shot 1], showing [composition].
<Video 1> is the [source edit / motion / camera-rhythm] reference.
<Audio 1> is the voice-timbre reference for <Subject 1> (S1).

summary:
[reference generation] The target video is a [duration] [style] clip in which <Subject 1> [main action], using <Picture 1> for appearance and <Audio 1> for voice.

retention_analysis:
<Subject 1> (appears in [Shot 1], [Shot 2]): fully_preserved - appearance, wardrobe and colours remain as defined.
<Picture 2> ([Shot 1] first frame): fully_preserved - the shot begins on this composition.
<Audio 1>: reference - the speaker follows this timbre and delivery; the original signal is not copied.

detailed_description:
The target video is [one or two sentences of style].
[Shot 1] [Composition, <Subject 1> appearance and position, environment and lighting, action, camera move, diegetic sound, where each reference takes effect.] <Subject 1> (S1) says, <d>[Language] Line.</d>
[Shot 2] At 00:04.000, the camera cuts to ...

overall_soundscape: ...

non_diegetic_music: ...
```

`detailed_description` is the main body: for generation tasks, typically a dense 350–500 English words unless dialogue needs the time more than the word count. It is not a plot summary and not a list of reference relationships. At a subject's first appearance, restate the visible locked features, then keep using the same label.

**Summary prefixes** (join with ` + ` when several apply, no repeats): `keyframe completion` (an image is a real first/key/last frame); `reference generation` (guidance for look, style, action, camera, storyboard — not a concrete frame and not a source being edited); `video editing` (an existing clip is modified); `video continuation` (new material extends a source clip); `audio reuse` (the signal is copied in full or in part); `audio reference` (timbre, style, beat, or texture only). Editing or continuing a video is not implied just because a video was attached.

If `<Picture N>` or `<Video N>` only names the source of a subject and will not be analyzed on its own, cite it inside that subject's definition and do not give it its own line.

## Labels and jobs

| Label | Job |
|---|---|
| `<Subject N>` | Reusable visible unit: person, animal, object, costume, place, style, pose, action |
| `<Picture N>` | A still used as a concrete frame, keyframe, last frame, or shot-planning / composition anchor |
| `<Video N>` | A clip used as an edit source, a continuation starting point, or a whole-video camera/cut/rhythm structure |
| `<Audio N>` | A track to copy or to reference (voice, score style, SFX, beat) |

One subject may come from several assets; one asset may yield several subjects. Say what each asset provides: `<Subject 1> is the woman whose appearance comes from <Picture 1> and whose walking motion comes from <Video 1>.` Once assigned, a label keeps that meaning in every section.

**Tight face references beat full-body sheets** for likeness. Use a well-lit, sharp face crop as the appearance source; use a separate full-body or wardrobe still if costume must lock too. A multi-panel sheet can be one `<Picture N>` if you describe the panels and point a shot at a panel ("full front view of `<Subject 1>` from the left panel of `<Picture 1>`").

**Identity lock:** list the features that must survive (hair, marks, wardrobe, colours, materials). Repeat that list in `subject_definitions` at the start of every clip in a series.

**Edits:** name each change and what stays stable together, in positive language: "the newspaper becomes a green hardcover book; the chair becomes a red sofa; her face is clear and unobstructed."

## Retention markers

Visible (`<Subject>`, `<Picture>`, `<Video>`):

| Marker | Meaning |
|---|---|
| `fully_preserved` | The defined role is kept in full |
| `partially_preserved` | Still used, but some defined traits change |
| `attribute_transfer` | Traits move onto a different identifiable subject |
| `weak_reference` | Only broad style, category, composition or atmosphere |

Audio (`<Audio N>`): `fully_copy`, `partially_copy`, `reference`, `weak_reference`.

Form:

```text
<Subject 1> (appears in [Shot 1], [Shot 3]): fully_preserved - ...
<Picture 2> ([Shot 1] first frame): fully_preserved - ...
<Audio 1>: reference - timbre and delivery only; the original signal is not copied.
```

Do not put `(S1)` speaker IDs in `retention_analysis`. New action or plot in the target video is not a loss of reference fidelity.

## Shots, cuts, timestamps

- `[Shot 1]` starts at 0.00 s and takes **no** timestamp.
- Later shots: `[Shot 2] At 00:03.500, the camera cuts to…` — **one** point time, never a range (`[5s-8s]`, `from 3s to 6s`, `[0 to 2 seconds]`).
- Times strictly increase and stay inside the clip duration. Use three decimal places in the official cut form (`00:03.500`).
- Phrase cuts as actions: `the camera cuts to`, `the shot transitions to`. Use a dissolve, fade or wipe only when asked, and describe it as an event (blur, settle, snap to focus), not only as a label.
- Cut when subject, space, state, viewpoint or time changes. A small reframe is camera motion inside the same shot, not a new shot.

## Positive phrasing (no negative prompts)

H3 in ComfyUI is typically guided at **CFG 1** with no negative branch. Ban lists and "no people / no path / no morphing" often add the very concepts you hoped to suppress. State what *is* in the frame. For empty plates: *empty, uninhabited, pure environment plate, the whole frame given to the setting (nature, architecture, or interior as the brief requires).* For medium limits, say what the image is ("graphite only, monochrome values on off-white paper"). For edits and identity, use retention markers and explicit preserve-lists. (Some hosted endpoints respond to "do not" lines; do not rely on them in local CFG-1 workflows.)

## Multiframe pinning

In ComfyUI Multiframe / Add Guide workflows, each guide pins a still (and optional audio) to a **frame index at 24 fps**: `frame_idx = round(seconds * 24)`. Negative indices count from the end. The index plus the guide length must stay inside the generated duration.

Pictures wired only to Add Guide are composition pins; the text encoder cannot see them unless they are also plugged into `ref_images`, where they become `<Picture 1>`, `<Picture 2>`, … in slot order. In the Ref2VA prompt, map each `<Picture N>` to the shot or time it anchors ("`<Picture 2>` is the keyframe of [Shot 2] at 00:03.000"). Chain additional guide blocks in series. `<Picture 1>` is often both the identity lock and the first frame of Shot 1.

## Optional ComfyUI style embeddings

If files live in `ComfyUI/models/embeddings/`, a prompt may include `embedding:name`. Community H3 embeddings exist but are unofficial; use them only when requested, and still write a complete directed prompt around them.
