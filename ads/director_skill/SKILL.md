---
name: cinematic-h3-director
description: Use when writing or refining cinematic MiniMax H3 image or video prompts — choosing T2V/I2V/FL2VA/Ref2VA, locking subjects and style, and directing camera, light, atmosphere and sound into official H3 field order.
---

# Cinematic H3 Director

Write image and video prompts as a production brief: every choice the model would otherwise guess (frame, lens, light, air, sound, medium) is said once, plainly, in film language, then assembled in official MiniMax H3 field order.

This skill is general-purpose. Characters, places and story come only from the shot being written. One style profile at a time. No negative prompts (H3 runs at CFG 1).

Read a reference only when the step needs it:

| File | Open when |
|---|---|
| `references/h3-structure.md` | Picking a mode, filling templates, labels, cuts, resolution, turbo, Multiframe |
| `references/camera.md` | Shot size, angle, lens, DoF, move, composition, blocking, coverage |
| `references/lighting.md` | Light, atmosphere, backlight, colour, continuity |
| `references/sound.md` | Soundscape, score, dialogue tags, diegetic cues |
| `references/styles.md` | Choosing or holding a medium (Anime-Realistic, Realistic, Painting, Drawing, Pencil, B&W Pencil) |
| `references/examples.md` | A worked still, T2V, I2V, FL2VA, Ref2VA, or multi-shot prompt |

## Workflow

Work through these in order. Skip a step only when the brief already answers it.

### 1. Pick the mode

| Situation | Mode |
|---|---|
| Text only; invent the look | **T2V / T2VA** — start at the three core fields, no alignment line |
| One image is literally the first frame; motion develops forward | **I2V / I2VA** — first-frame alignment line, then the three fields |
| First frame, or first and last frames, and the job is the path between them | **FL2VA** (or **L2VA** if only a last frame) — alignment line; prefer one continuous shot |
| Face, wardrobe, place, style, motion, voice, or a clip to edit — treated as a *reference*, not as the first/last frame | **Ref2VA** — six sections, every asset labelled with a job |
| Still image / keyframe / character / world plate (not a video request) | **Still** — style preamble + cinematic brief; no H3 video fields |

Never mix first/last-frame mode and reference mode in one request. If an image is a frame, it is FL/I2V. If it is a likeness or style lock, it is Ref2VA. Details and templates: `references/h3-structure.md`.

### 2. Lock subjects, refs and style

- Choose **one** style from `references/styles.md`. Keep that medium for the whole still or clip.
- Write a locked identity line for every recurring character (and a locked place line for the location). Reuse the same words in every clip. In Ref2VA, put them in `subject_definitions` and repeat that block at the start of every new clip in a series.
- Give every reference a job and a stable label: `<Picture 1>`, `<Video 1>`, `<Audio 1>`, `<Subject 1>`. Tight, well-lit face crops beat full-body sheets for likeness.
- Environment plates with no named character: phrase as an *empty, uninhabited, pure environment plate, the whole frame given to the setting*. Do not invent crowds, vehicles or a path unless asked.

### 3. Direct the shot

Answer: what do we look at, where are we standing, how do we approach, and where does the subject stand and move (blocking). Specify:

- **Size and angle** (and composition: thirds, symmetry, depth layers, scale ruler, 180° line).
- **Lens and aperture** — auto DoF from size if unspecified: ECU/CU f/1.4–2, MCU f/2, MS f/2.8, MWS f/4, WS f/8, EWS f/16. 24–35 mm wides, 50 mm naturalistic, 85 mm portraits.
- **One main move**, sealed: name, direction, amplitude, speed, start frame, end frame, what stays fixed. Two moves only if a subject action or a place in space triggers the second. Static first if unsure.
- **Coverage** for a sequence: establish geography, hold screen direction, change size or angle enough between cuts, give wides a scale reference.

Vocabulary and look-alike pairs (pan vs truck, zoom vs dolly, tilt vs pedestal): `references/camera.md`.

In the H3 body, write the move as a natural English action using official terms: *The camera pushes in with small amplitude at slow speed toward…*

**The tiniest detail.** The model fills every gap with a guess, and a guess can be a second copy of one prop, a person sitting on a rope that hangs in front of them, or a figure climbing toward the camera on stairs that run away from it. Say, for each person and in this order: where they are in the place and in the frame, and their pose; what is between them and the camera; which way they face and how the camera sees them; what each hand holds, with how that thing looks and, when they face toward or away from the camera, which side of the frame that hand is on; then each movement with its direction relative to the camera. A thing is described by its shape, colour and material the first time it is named, not by its name alone, and a changed thing (torn, mended) is shown by its own reference picture. Keep one continuous shot per clip; when the clip opens on a frame, keep that frame's size and write any change of size as a camera move. Never refer to another clip: the model sees only this one.

### 4. Light and atmosphere

Name **source, direction, quality** (hard/soft), and **colour temperature**. Prefer motivated, physically plausible light. Reuse one light line per location; change it only on purpose.

Put something in the air and, when it should glow, light it from behind: thin haze, dust in a sunbeam, rain backlit by lamps. Keep atmosphere thin when faces matter.

Colour carries point of view (warm vs cool, monochrome vs colour); grade by meaning, not by garnish. Full presets: `references/lighting.md`.

Depict religious or sacred figures with dignity: level frame, faces lit, calm posing, researched iconography. Avoid comic or sexualised staging and sinister under-lighting.

### 5. Sound

H3 generates native audio. Direct it as deliberately as the picture.

- **In the shot body:** diegetic events in time — footsteps, a door, the spoken line.
- **Dialogue:** speaker ID `(S1)` outside the tag; inside `<d>` only `[Language]` and the exact words, short, in the original language. Voiceover: *says in an off-screen voiceover* and *lips remain completely closed*.
- **`overall_soundscape`:** 1–4 sentences of ambience, Foley and non-verbal human sound for the whole clip. Not dialogue. `N/A` only for true silence.
- **`non_diegetic_music`:** 1–3 sentences of audience-only score (instrumentation, tempo, dynamics), or `N/A`.

Formats: `references/sound.md`.

### 6. Assemble in H3 field order

**Still:** style → shot size/angle → subject (locked look) → action → setting → light → atmosphere → lens/aperture. Phrase positively.

**T2V / I2V / FL2VA / L2VA:** optional alignment line (I2V/FL/L only), blank line, then:

```text
integrated_multimodal_description: [Shot 1] ...
overall_soundscape: ...
non_diegetic_music: ...
```

**Ref2VA**, in this order:

```text
subject_definitions:
summary:
retention_analysis:
detailed_description:
overall_soundscape:
non_diegetic_music:
```

Open `[Shot 1]` with style and composition (in Ref2VA, a one- or two-sentence style line may precede Shot 1). Later shots: `[Shot 2] At 00:03.500, the camera cuts to…` — a single rising timestamp, inside the clip length (4–15 s at 24 fps). Do not write ranges like `[3s-6s]`.

FL2VA: one continuous shot unless cuts are requested; describe first-frame state → observable intermediate changes → last-frame state, landing on the last frame at the end.

Local ComfyUI H3: resolution at or under **1344×768**, multiples of 32. Turbo / 6–8 steps (or a 4-step Lightning LoRA) for drafts; turbo off and full steps for hero shots. Multiframe pinning: see `references/h3-structure.md`.

Templates and a fill-in for each mode live in that file. Worked prompts: `references/examples.md`.

### 7. Self-check

Before generating, and again on a weak result:

- [ ] Mode matches the assets; FL and Ref are not mixed in one request
- [ ] Field names and section order match the mode; I2V/FL/L alignment line is present and duration is formatted to two decimal places
- [ ] Every reference has a job and a consistent label; retention markers are set; tight face refs used for likeness
- [ ] Locked identity / place wording is identical to previous clips; `subject_definitions` repeated at the start of a new clip in a series
- [ ] Shot 1 has no timestamp; later cuts use one rising `At MM:SS.mmm` inside 4–15 s
- [ ] One main sealed move (or a clearly triggered second); start image can support the move
- [ ] Size, angle, lens and aperture are named; wides have a scale reference; depth is staged
- [ ] Light has source, direction, quality and colour; atmosphere is named; faces stay readable
- [ ] Medium stays consistent for the whole clip (cel characters stay cel; drawings stay drawings; B&W pencil stays monochrome)
- [ ] Empty plates are phrased positively; no negative prompts or "no people / no path" lists
- [ ] Dialogue is short, original language, in `<d>[Language] …</d>` with stable `(S1)` IDs
- [ ] `overall_soundscape` and `non_diegetic_music` are filled or honestly `N/A`
- [ ] Resolution ≤ 1344×768 (×32); 16:9 unless specified; sacred figures treated with dignity
- [ ] In a sequence: geography established, screen direction held, each shot changes what the audience knows or feels

## Credits

Paraphrased and combined, not copied at length:

- Cinematography checklist, shot sizes, DoF-from-size, light presets, atmosphere + backlight, and prompt order: the `ai-video-prompting` skill, itself condensed from Daniel Riley's AI Video Bootcamp.
- Blocking, six shot layers, sealed-move spec, look-alike pairs, coverage, and time/space direction: the `shot-director` skill (MIT). Move vocabulary there is adapted from Adrian Punk's AI-video camera-movement guides; the time-and-space chapter is original to that skill.
- Official MiniMax H3 prompt-writing guides: [base-en.txt](https://github.com/MiniMax-AI/MiniMax-H3/blob/main/skills/h3-prompt-writing/references/base-en.txt) and [ref-en.txt](https://github.com/MiniMax-AI/MiniMax-H3/blob/main/skills/h3-prompt-writing/references/ref-en.txt) (skill `h3-prompt-writing`).
- [ComfyUI MiniMax H3 prompt guide](https://docs.comfy.org/tutorials/video/minimax/minimax-h3-prompt-guide) and [Multiframe](https://docs.comfy.org/tutorials/video/minimax/minimax-h3-multiframe) docs.
- [fal.ai MiniMax H3 prompting guide](https://fal.ai/learn/devs/minimax-h3-prompting-guide) (Bennett Heyn): mode picker, one job per reference, identity locks, transitions as events. Where that guide uses time ranges or negative lists, this skill follows the official MiniMax/ComfyUI notation and CFG-1 positive phrasing instead.
