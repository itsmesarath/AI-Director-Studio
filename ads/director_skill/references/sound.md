# Sound and dialogue

H3 generates native stereo audio. Direct sound as deliberately as the picture. There are three places a sound can live; do not duplicate the same event in all three.

| Place | What belongs there |
|---|---|
| Shot body (`integrated_multimodal_description` or `detailed_description`) | Dialogue, singing, diegetic music the characters can hear, and sound events *synchronised to this moment* (the glass breaks, the bell rings) |
| `overall_soundscape` | Ambience, physical Foley, and non-verbal human sound across the **whole** clip (rain, room tone, footsteps as a texture, breath, fabric) — 1–4 sentences, one paragraph |
| `non_diegetic_music` | Score only the audience can hear — 1–3 sentences of instrumentation, tempo, rhythm and dynamics. Not abstract mood words ("sad", "epic"). `N/A` if there is none |

`overall_soundscape` is `N/A` only when the brief asks for complete silence. If unwanted speech appears in a result, fill both audio fields explicitly so the model has a track to follow.

When reference audio is used, state the copy or reference relationship in the field that matches the layer: ambience and SFX in `overall_soundscape`, audience-only score in `non_diegetic_music`.

## Writing the soundscape and the score

Source + action + space + texture, with distance: "rain on a wooden roof, close"; "stone door grinding open inside a dark chamber, long stone echo"; "wolves howling beyond the walls, distant".

Prefer location-accurate diegetic sound that matches the style's world (a painting still has weather and footsteps *inside the depicted scene*). Add the physical sounds of the action you already wrote (footfalls, cloth, a blade, water).

Score: name instruments, tempo, and how dynamics change over the clip, including where a hit lands. "Sparse piano notes at a slow tempo, joined by sustained low strings that gradually increase in volume before fading out." If the scene should have source-only sound, write `N/A`.

A held near-silence before an impact is a direction too — write the drop in the soundscape or the score, and let the diegetic hit live in the shot body.

## Dialogue and speakers

- Assign stable IDs **`(S1)`, `(S2)`** in the order voices first occur in the *target* video. Reuse the same ID in every later shot. Characters who never vocalize get no speaker ID. A duet or chorus: `(S1,S2)`.
- IDs index **speakers**, not character numbers, and not `<Subject N>` numbers. In Ref2VA, when a defined subject speaks, write `<Subject 2> (S1)`.
- On first vocal appearance, give a short voice identity outside the tag: age/gender or character type, on- or off-screen, pitch, timbre, pace, accent if relevant.
- Place identity, ID, action and delivery **outside** `<d>`. Inside `<d>`: only the language tag and the exact words.
- Keep lines **short**. Preserve the original language and wording; do not translate or polish. Keep `, . ? !`. Drop decorative repeats, tildes and emoji. End a complete sentence with `. ? !` before `</d>`. If a span is unintelligible, write `[unclear]` rather than guessing. Ellipses often hurt intelligibility — prefer a clean stop.
- Spoken lines use `<d>`, not quotation marks. Quotation marks are for **on-screen text** only (signs, labels, subtitles, neon), verbatim, in the original language: `A red neon sign reading "OPEN" glows above the doorway.`

```text
The young woman with a quiet, breathy voice (S1) says: <d>[English] I get off at the next station.</d>
<Subject 2> (S1) turns toward her and says, <d>[English] Last summer I went to the lake.</d>
The two children (S1,S2) shout together, <d>[English] Wait for us!</d>
```

**Voiceover:** use the exact phrase `says in an off-screen voiceover`, then state that the on-screen mouth stays closed:

```text
The man (S1) says in an off-screen voiceover: <d>[English] I still remember that road.</d> while his lips remain completely closed.
```

**Across a cut:** put `<scenetrans>` at the join in both shots and say the audio continues (`continues seamlessly across the cut`, `carries over from the previous shot`). **Truncated by the end of the clip:** `<cutoff>`.

Tie lines to visible events, not only to timecodes, especially with several speakers or an audio reference. If a reused BGM already contains words and no on-screen person is speaking them, cite `<Audio N>` as the source and do not invent a new `(Sx)`.

When only timbre is referenced, do not carry the original reference dialogue into the new clip unless the brief asks to reuse or re-perform those words.

## Diegetic music vs score

A radio, phone, busker, or on-screen orchestra is diegetic: write it in the shot body (and, if it is a copied track, cite `<Audio N>` there). Audience-only score belongs only in `non_diegetic_music`.
