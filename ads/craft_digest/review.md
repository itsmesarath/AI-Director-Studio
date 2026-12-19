<!--
Digest D4, the review digest (plan section 25.7, step 8). Page text for a person, in review mode: the Look for list and
the score sheet. ads/scoresheet.py reads it and the route GET review/craft hands it to the page. Sent to no model: not to
Plan with AI, Direct the shot, Direct every shot, the local AI, Refine in the film's look or a Library picture, and never
part of H3's own text (tests/test_ads_craft_digest.py and tests/test_ads_phase2_review.py check it).
Written in the Studio's own words from the filmmaker's skill .claude/skills/filmmaking-fundamentals/SKILL.md and its reference
references/minimax-h3-studio.md. The sections it was written from, each with the SHA-256 of its text
(tests/test_ads_craft_digest.py checks them; a mismatch means the skill changed, and this digest is read again against it):
sha256 0ea10ba3de9c63b0220139f2672711c17a4ec545826bb654c97f102f1e4f6ff4 ### After generating
sha256 4454c453efee89789a256bb0775f96468818282d22707f38c77a6cfc532f8002 ## 6. Critique rubric
sha256 3f99370254bc0ed419d839ef73dd7f86d722471b8eb78515ff6783f37236cd71 references/minimax-h3-studio.md ## 6. What is checked for you, and what is not
sha256 b3638a78a4247b01d3616970ed2c0d28df2cd745544bbf94590382a3dc345547 references/minimax-h3-studio.md ## 7. Sacred figures
The form ads/scoresheet.py reads: each part opens on a line in capitals; a Look for line is "- Name: what to see", in the
order of scoresheet.LOOK; a score line is "- Area | at 1 | at 3 | at 5", in the order of scoresheet.LINES; the pass rule
is the paragraph that opens "Passes when"; the last line is the advice.
-->
LOOK FOR

The take's check measures the first frame against the still, where each cut landed, softness, drift, burn, where the picture holds still, a jump where no cut was written, and whether there is sound enough for the words. What follows it cannot measure: watch the take for each line. Judge the camera on a take made at Final: the speed-up that Preview and Final size in two stages use can add moves nobody asked for.

- Identity: the face, hair, costume and build match the Library from the first frame to the last.
- Morphing: nothing changes shape, appears or vanishes, in the people, the things or the place.
- Hands and lettering: fingers are whole and the right number, and any writing reads.
- Extra people: the number of people is right, and nobody is there who was not asked for.
- Physics: weight and contact are believable, and what is touched shows it.
- Left and right: nobody has swapped sides; travel and looks go the planned way, and the light stays on its side.
- The move asked for: the camera makes the move the shot asks for, and ends where it was planned to end.
- A clean end frame: the action is whole, with its wind-up and its settle, and the last frame is clean enough to cut on.
- Feeling: the reaction fits the stakes and reads from the pose alone, even small. A figure marked sacred keeps a lit face, a level frame and a calm pose.
- Colour: the colour and the light match the scene's colour note and the shots beside it.
- Sound: in step with the picture, the right voice for each line, and nothing heard that was not asked for.

Then keep the take, make another with one named change, or go back to the plan. Another take is a new run, with its own press.

THE SCORE SHEET

One sheet a scene, once its takes are kept. Score each line from 1 to 5: the words say what 1, 3 and 5 look like, and 2 and 4 sit between them.

- Story intent | Nobody can say what the scene is for | The intent is clear, but some shots do not serve it | Every shot and beat serves the scene's intent
- Geography | Nobody can tell who is where | The place is shown, with one or two confusing shots | Who is where is clear from the first shots, and sides and directions hold throughout
- Shot choice | Sizes and angles look chosen at random | Mostly chosen with reason, with some repeats or jumps | Each size and angle carries meaning, and the scene builds
- Cut motivation | Cuts fall at random | Most cuts have a reason | Every cut lands on a look, an action, a sound or a change of beat
- Staging and pose | The feeling rests on faces alone, and the poses are unclear | The poses read, and the staging is plain | The feeling reads from the shape of the pose and the framing, one clear idea a shot
- Anticipation and payoff | Payoffs come with no setup | Setups are there, but the pauses are rushed | Details are shown early, given time and paid off, and reactions fit the stakes
- Light and colour | The light comes from nowhere, and the colour has nothing to do with the story | Steady, but it does not follow the story | The light has a source, and the colour marks each change in the story
- Pacing and sound | One speed throughout, and the sound is an afterthought | Some change of pace, and the sound follows the picture | The rhythm rises and rests, and the sound carries across the joins and goes quiet where the scene wants quiet
- Continuity | People or places change between shots | Small mismatches a careful viewer would see | Nothing changes that the story did not change
- AI artefacts | Morphing, drift or garbled detail in plain view | Small flaws in the background or at the edges | None to be seen at full size, frame by frame

Passes when no line is below 3, and Continuity and AI artefacts are at 4 or above. Then name the two weakest lines and one fix for each.

A score is advice: a person decides.
