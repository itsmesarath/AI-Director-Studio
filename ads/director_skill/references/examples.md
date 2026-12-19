# Worked examples

Fill brackets in your own shots; reuse the structure, not the story. All video examples assume 16:9 and a local cap of 1344×768. Dialogue is illustrative.

## 1. Still image — Anime-Realistic, Day, empty environment plate

> Flat 2D anime-cel characters would stay cel if present; this frame has no named character. A vibrant near-photoreal ancient rainforest just after rain, an empty, uninhabited, pure environment plate, the whole frame given to the forest. Ultra-photorealistic nature photograph of the place itself, 8K, full-frame 24 mm, rich saturated colour, high dynamic range. A crowded grove of colossal trees standing close together, massive gnarled trunks wrapped in luminous emerald moss. Enormous thick horizontal branches, as wide as trunks, stretch out at several heights and interlock with neighbouring trees, forming natural bridges and stepping platforms through the canopy. Aerial roots and hanging lianas drape from the branches; giant ferns and broad leaves cover the forest floor in layered undergrowth. Foliage in vivid lime, jade and deep emerald, with crimson, orange and purple blossoms tucked among the leaves. Golden sunbeams pierce small gaps in the thick canopy as visible god rays; sparkling raindrops sit on every leaf; soft turquoise mist weaves between the trunks. Eye-level, slight low angle, f/8, deep but layered focus, wet bark and leaf veins crisp, atmospheric perspective into a glowing green depth.

## 2. T2V — Realistic, single continuous shot (6 s)

```text
integrated_multimodal_description: [Shot 1] Live-action, cinematic, a medium shot at eye level on a 50 mm lens at f/2.8 frames a weathered ferry deckhand in a faded orange life-vest and grey knit cap, standing at the rail of a small steel ferry in mid-channel. He is already looking down at the dark water; his gloved hands rest on the cold rail. The camera pushes in with small amplitude at slow speed toward his face, starting waist-up and stopping on a close-up as a pale shaft of late-afternoon sun breaks through the overcast and rims his cheek. Thin river mist drifts behind him, backlit, kept thin so the face stays clear. Warm key from the break in the clouds, cool fill from the water, realistic skin texture and salt stains on the vest. His breath shows in the cold air; he blinks once and shifts his weight. The middle-aged man with a low, gravelly voice (S1) says quietly, <d>[English] Almost home.</d> His mouth closes. A gull crosses the far background, small.

overall_soundscape: A low diesel throb and the wash of water against the hull continue throughout. Wind moves through the rigging, and a single gull call passes in the distance after he speaks.

non_diegetic_music: A single muted trumpet phrase at a slow tempo over a quiet low string drone, thinning out after the line.
```

## 3. T2V — Realistic, multi-shot with a timed cut (8 s)

```text
integrated_multimodal_description: [Shot 1] Live-action, cinematic, a medium-wide two-shot at eye level, 35 mm, f/4, inside a small bicycle workshop lit by a single warm practical desk lamp and cool leftover daylight from a rain-streaked shop window. On the left, a young woman with short black hair, a rust-brown work apron and a thin gold stud in one ear (S1) tightens a quick-release skewer on an upturned road bike. On the right, a man in his thirties in a damp navy raincoat, glasses dotted with rain (S2), holds a folded paper map. Soft side light from the lamp models both faces; thin workshop haze in the lamp beam. Locked camera. The woman (S1) speaks in a clear, slightly amused mid voice, <d>[English] You can wait out the rain. I am not done.</d> [Shot 2] At 00:04.500, the camera cuts to a close-up, 85 mm, f/2, of the man's face as he looks from the map to her, the same lamp key and window fill, rain ticking the glass behind him. He answers in a quiet, even tenor (S2), <d>[English] I can wait.</d> He folds the map once along its existing crease and smiles with his mouth closed.

overall_soundscape: Rain ticks steadily on the shop window and tin awning. A ratchet clicks in the first half of the clip, then settles into a small-room hush with the soft rasp of folded paper.

non_diegetic_music: N/A
```

## 4. I2V — from a first-frame still (7 s)

The still shows a teenage girl in a yellow raincoat on a covered railway platform at night, holding a steaming paper cup, a single overhead sodium lamp behind her.

```text
For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.

integrated_multimodal_description: [Shot 1] Live-action, cinematic, the shot begins from <Picture 1>, preserving the girl in the yellow raincoat, her hair, the paper cup, the empty wet platform, the sodium overhead lamp and the night rain beyond the roof edge. She is in a medium shot, eye level, 50 mm, f/2.8, warm practical key from above and behind, a soft rim on the raincoat, thin mist of rain spray backlit at the platform edge, face still readable. After a brief hold she lifts the cup, blows once across the surface, and turns her head toward the tracks as a train's headlight blooms in the distance. The camera trucks right with small amplitude at slow speed, keeping her size constant, revealing more of the empty platform and the approaching light. The teenage girl with a soft, unhurried voice (S1) says, <d>[English] That is us.</d> She lowers the cup and takes one step closer to the yellow safety line, stopping in a still, balanced stance as the headlight brightens.

overall_soundscape: Rain falls on the platform roof and drips from the gutter throughout. Distant rail hum grows slowly into a clearer approach, with a single soft footstep near the end.

non_diegetic_music: Sparse electric-piano notes at a slow tempo, held under a faint high synth pad that does not swell.
```

## 5. FL2VA — one continuous path, Anime-Realistic, Day (8 s)

Picture 1: a cel-animated youth crouched on a massive mossy branch in a photoreal rainforest, golden god rays, raindrops on leaves. Picture 2: the same youth mid-landing on a neighbouring interlocking branch, a little closer to camera, same day light.

```text
How the reference pictures align with the target video — Picture 1 (from Shot 1) aligns with the 0.00-second mark of the target video; Picture 2 (from Shot 1) aligns with the 8.00-second mark of the target video.

integrated_multimodal_description: [Shot 1] Anime-Realistic, Day: a flat 2D anime-cel youth with clean thin line art, flat colour fills and two-tone cel shading, inside a vibrant near-photoreal rainforest. The shot is a single continuous medium-wide, slight low angle, 35 mm, f/4, beginning in the crouched pose, branch, canopy and golden god-ray light established by Picture 1. After a short coiled hold the youth springs along the thick branch, tail or scarf streaming for balance, then leaps the gap toward the neighbouring interlocking branch. Photoreal leaves and hanging lianas sway; raindrops scatter from the moss; turquoise mist hangs in the depth, kept thin around the figure. The camera tracks sideways alongside the youth at branch height with small amplitude at a steady speed, then eases as the landing begins. Cel lines and fills stay registered; the forest keeps real mass and wet-surface speculars. Toward the end, the jump settles into the exact mid-landing pose, camera distance, framing and daylight established by Picture 2.

overall_soundscape: A dense wet forest ambience of dripping leaves and distant birds continues throughout. A short rush of air and a solid thud on bark mark the leap and the landing.

non_diegetic_music: Light hand drums at a moderate running tempo, with a brief woodwind accent on the landing, then a quick fade.
```

## 6. Ref2VA — identity lock, place reference, short dialogue (10 s, two shots)

Assets: `<Picture 1>` tight well-lit face crop; `<Picture 2>` full-body wardrobe; `<Picture 3>` the conservatory location; `<Audio 1>` a quiet female speaking voice.

```text
subject_definitions:
<Subject 1> is the woman whose face and likeness come from <Picture 1> and whose wardrobe comes from <Picture 2>: mid-thirties, dark wavy hair parted to the left, a small mole at the right cheek, olive coat over a cream knit, brass buttons, a thin leather satchel on one shoulder.
<Subject 2> is the glass conservatory in <Picture 3>, with iron ribbing, fogged panes, rows of hanging ferns and a wet stone path between planting beds.
<Audio 1> is the voice-timbre reference for <Subject 1> (S1).

summary:
[reference generation] The target video is a ten-second cinematic live-action clip in which <Subject 1> walks a short way into <Subject 2> and speaks one line, using <Picture 1> and <Picture 2> for her appearance and <Audio 1> for her voice.

retention_analysis:
<Subject 1> (appears in [Shot 1], [Shot 2]): fully_preserved - face, hair, mole, olive coat, cream knit, brass buttons and satchel remain as defined.
<Subject 2> (appears in [Shot 1], [Shot 2]): fully_preserved - iron ribbing, fogged glass, hanging ferns and wet stone path remain as defined.
<Audio 1>: reference - <Subject 1> (S1) follows this quiet female timbre and measured delivery; the original signal is not copied.

detailed_description:
The target video is live-action and cinematic, with natural colour, subtle film grain, and motivated greenhouse light.
[Shot 1] A medium-wide, eye-level, 35 mm, f/4, follows <Subject 1> from the conservatory doorway into <Subject 2>. Soft overcast daylight filters through the fogged panes as a cool key; a warmer practical lamp on a potting table gives a slight fill from the right; thin mist hangs between the ferns, backlit, kept thin so her face stays clear. <Subject 1> has the face of <Picture 1> and the olive coat, cream knit, brass buttons and satchel of <Picture 2>. She walks toward camera on the wet stone path, satchel bumping once, a few droplets falling from an overhead frond onto her shoulder. The camera pulls out with small amplitude at slow speed, holding her size as she advances, and stops when she does at the first bed. She looks up into the iron ribs.
[Shot 2] At 00:05.500, the camera cuts to a medium close-up, 85 mm, f/2, eye level, of <Subject 1>, the same cool pane-light and warm practical mix, shallow depth of field, ferns softening behind her. Using the quiet, measured timbre referenced from <Audio 1>, <Subject 1> (S1) says, <d>[English] It still smells like rain in here.</d> She closes her mouth, breathes once, and a faint smile settles without showing teeth. A single drop travels down the pane beside her and holds.

overall_soundscape: Soft rain on glass continues throughout, with a close greenhouse hush underneath. Two footsteps on wet stone are heard in the first shot, and a single drop strikes a leaf after she speaks.

non_diegetic_music: A sparse solo piano at a slow tempo, two or three notes at a time, with a low cello tone held quietly to the last frame.
```
