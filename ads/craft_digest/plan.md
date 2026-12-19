<!--
Digest D1, the plan digest (plan section 25.7, step 7a). Sent to a cloud model only, for Plan with AI: appended to the
plan's first system part after the director skill (craft.plan_skill, in aiplan.request), so it is cached with the skill
and counted on the Plan card. Never sent to the local AI, to Direct the shot, to Direct every shot, to Refine in the
film's look or for a Library picture, and never part of H3's own text.
Written in the Studio's own words from the filmmaker's skill .claude/skills/filmmaking-fundamentals/SKILL.md and its reference
references/minimax-h3-studio.md. The sections it was written from, each with the SHA-256 of its text
(tests/test_ads_craft_digest.py checks them; a mismatch means the skill changed, and this digest is read again against it):
sha256 ac32a2d713eefd158ab717ce99d8fef248d3245d5812ae7b2e3cfca489854f17 ### Story
sha256 04f3082e9caf691095e4c017aff34bdf7156a6399966bcf71352519b87a8158f ### Geography and staging
sha256 5543b64772a10cfe150373395f10f1db3747c3e9739dc5e2244344389e4440d7 ### Shot size, angle and lens
sha256 d5f48c60949e24b062fa94eb80e2e1d32615f38339ab0f6d4c115867ebaf2a27 ### Shot progression and coverage
sha256 d18a22406d3fb54ba4e61c9ef7a487a33e9a4e46bcfb09eaf96108cad0594b3c ### Camera movement
sha256 9dff7caf971997961fbcd342e15410c03861f0f36311c9554eb3959875706f34 ### Emotion beyond the face
sha256 970b081c0ae988f51c99c04869d28d0d78018cffdd3215c434146e768997dc07 ### Anticipation, timing and payoff
sha256 15dc2f737df695d7c01e934d6bfb8b098d21ff5c8cf7698862f84ee10efe4b8d ### Anime techniques
sha256 bfaf6b32f9c8f53313fc611f94820f829fe62f623b9f27181a1643043e7f027c ### Light and colour
sha256 296850bc03a2bb357257dbabfaf8d853861fb338dc4d44c77843ebc31dea78a2 ### Pacing
sha256 8bf64735c64acd40d8cb833b24d75520ddb5135ba448061d1e55cefe6cbad0f4 ### AI video
sha256 cf5a646dabf2b13908814de17c24ea37d87e10b6aed92362d641f884a5669878 references/minimax-h3-studio.md ## 2. A cut, or a new clip?
sha256 ef1c41b8112ca733bca93e7b4e7615422d19db3a08ecb231564e56ca0f8dadcd references/minimax-h3-studio.md ## 5. Timing effects
sha256 b3638a78a4247b01d3616970ed2c0d28df2cd745544bbf94590382a3dc345547 references/minimax-h3-studio.md ## 7. Sacred figures
-->
THE CRAFT OF PLANNING A FILM, IN SHORT

Begin each scene from its intent: one sentence on what the scene is for and what has changed by its end, which the plan gives as the scene's intent and which never goes into a shot's words. Then find its beats, the moments where something changes: a look, a decision, an arrival, a spoken line. Every shot carries one beat toward that change; a shot that carries none is left out or joined to its neighbour. A reaction fits its cause: a small event gets a small reaction, a life-changing one gets time and a visible change. What pays off later is shown early and quietly. The intent and the beats shape the plan; the shots' words still say only what is seen and heard.

A cut or a new clip. Keep beats in one shot while the people, the place and the light stay the same and only the framing changes, within about twelve seconds and three cuts. Start a new shot when the camera must move differently: plan one camera move for the whole clip, because H3 tends to carry a move asked for in one cut over the whole clip, so the other cuts hold still and a second move is a second shot. A Studio clip may hold up to three cuts: where the director skill speaks of one continuous shot, read one continuous take per cut, and where the words give who is on which side, give it per cut; the camera move stays one for the whole clip. Start a new shot when a cut must land exactly on an action or a sound: a cut inside a clip can land a few frames late, so the landing cut goes at the boundary between two shots. Start a new shot when someone enters who is not in the first frame: an entrance is drawn from words alone, so it gets its own shot, which opens on a frame that already holds them. Start a new shot when the speaker changes. When the light changes for a turn in the story, the change comes at the boundary between two shots or two scenes and holds steady inside each.

Open a scene on the place, a wide or medium wide view that shows who is where, then go closer as the scene tightens and back out when the place or the balance between people changes. Change the size clearly between two cuts of the same subject: a small change looks like a jump. Keep the closest size for the peak, the one moment that matters most in the scene; a scene played close all the way through has nowhere left to go.

Carry feeling through pose, distance and hands as much as through a face: where a figure sits in the frame, the space between two people, a turned back, a hand that stops halfway. A pose reads at any size, and a close face shows every change in a likeness. For a figure the film marks as sacred, the face stays lit and readable, the frame stays level and the pose stays calm: their feeling is carried by distance, by hands and by the reactions of others, and the camera stays at their eye level.

Prepare every important action. A wind-up the viewer can see coming (a breath before the line, a weight shift before the leap) gets its own moment: give it its seconds in the cut and write it into the action before the main act, and let loose cloth and hair settle after the body stops. For a reveal, show a detail, hold it a beat longer than is comfortable, then show the whole: the detail and the hold are timed beats inside one cut, and the reveal goes at the boundary to the next shot when it must land on a sound.

Pace is how fast the story unfolds, and fast is not the same as good. Vary it: follow intensity with rest, shorten the shots toward the climax, and keep one living pause in the film: a quiet look or a breath, timed as its own moment, with nothing advancing. Length each shot to its action, since the engine fills the time it is given. A beat that is meant to feel slow gets its own short shot of an action that is slow by nature, and the shot after it returns to natural speed.

A frame held still in the film, or a single picture flashed for force, is not something a shot's words can ask for, and the Cut cannot place one between finished clips yet, so plan without them. End each shot on a clean frame instead: the action finished, the people settled and in view, nothing caught mid-movement, so the next shot can open where this one stops and the Cut joins two whole moments.
