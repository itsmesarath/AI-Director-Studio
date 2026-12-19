# Camera, composition, blocking, coverage

A shot has six layers: subject and action; shot size; angle and height; lens and focus; camera move; pace and limits (start, end, speed, what stays fixed). Name each once. An adjective is a guess; a camera instruction is a decision.

Before writing a move, answer: what do we look at, where are we standing, how do we approach, and where does the subject stand and move? Describe blocking as well as the camera, or both drift. If the action and composition fail as a static frame, no move will save them.

## Shot size

Say the size literally.

| Size | What is in frame |
|---|---|
| Extreme wide / establishing | The place is large; people are tiny. Always give a scale ruler ("a single figure at the lower edge of frame") |
| Wide | Whole body plus space |
| Medium wide | Knees up |
| Medium | Waist up |
| Medium close-up | Head and shoulders |
| Close-up | Face fills the frame |
| Extreme close-up | Eyes, mouth, a hand, a detail |
| Insert | An object that carries stakes or a clock (a gauge, a key, a letter) |

## Angle, height, composition

- **Eye level:** neutral. **High angle:** subject smaller, more vulnerable. **Low angle:** power, awe.
- **Bird's-eye / top-down:** map-like, fate. **Worm's-eye:** towering scale.
- **Dutch (tilted):** unease; use sparingly and hold the tilt (a roll is a moving horizon).
- **Over-the-shoulder:** dialogue and perspective. **POV:** through the character's eyes (hands and sleeve edges, not their own face, unless there is a mirror).
- **Two-shot:** a relationship. **Profile:** thought, resolve.
- **Symmetry / one-point perspective:** order, ritual, inevitability. **Rule of thirds / asymmetry:** natural tension.
- **Through an object** (doorway, leaves, window), mirror, underwater: depth and mood.
- **Stage in depth:** foreground object, midground subject, background world. Parallax only pays off if those layers exist.
- **Hold the line:** keep the camera on one side of the 180° axis; write screen direction ("she travels frame left to frame right") and keep it until the story turns.
- **Vertical space:** tilts, pedestals, cranes and overheads make a space feel taller than the frame.
- **Frame for the delivery ratio.** In 16:9, lateral tracks and landscape scale gain. In 9:16, tilts, pedestals, cranes and depth carry the frame; leave caption-safe area clear.

## Lens and depth of field

Default generations are sharp everywhere, which looks cheap. Name focal length and aperture.

| Aperture | Look | Typical shot |
|---|---|---|
| f/1.4 | Only the eyes sharp; background melts | Intimate ECU / memory |
| f/2–2.8 | Subject pops; room still readable | CU, MCU, dialogue, interiors |
| f/4 | Subject sharp; background gently soft | Medium-wide, small groups |
| f/8 | Sharp front to mid-distance | Streets, action geography |
| f/16 | Sharp to the horizon | Establishing, scale |

Auto rule if the brief is silent: ECU/CU f/1.4–2, MCU f/2, MS f/2.8, MWS f/4, WS f/8, EWS f/16.

Focal length: **24–35 mm** wide and spatial (35 mm reads most natural); **50 mm** human-eye; **85 mm** portraits (flattering, soft ground); **100 mm** macro; telephoto compresses backgrounds. In H3 prompts, prefer real spherical cinema primes unless anamorphic is requested. Pair them: "85 mm, f/1.8, shallow depth of field, natural bokeh".

**Rack focus** needs two subjects at different distances. Write the start plane and the end plane. Camera and framing usually hold.

## One sealed move

One main move per shot. Two at most, joined by a trigger ("when she passes the second pillar…"). Everything else is a cut.

Seal every move with: **name, direction, amplitude, speed, object, start frame, end frame, stability and limits.** "Pan right" alone pans until the clip ends.

In the H3 body, write the move as a natural English action, official type + amplitude + speed when they matter (medium / normal may be omitted):

> The camera pushes in with small amplitude at slow speed toward the folded letter in her hands.

Official motion types: Static Shot; Zoom In / Zoom Out (lens only); Push In / Pull Out (camera travels); Pan Left / Pan Right; Truck Left / Truck Right; Tilt Up / Tilt Down; Pedestal Up / Pedestal Down; Arc Shot; Tracking Shot; Shake Slightly / Shake Strongly; POV; Roll Clockwise / Roll Counterclockwise.

Useful film terms the model also reads, written the same way: crane up/down, reveal from behind, track behind / lead / lateral track, foreground wipe, whip pan, handheld, gimbal, dolly zoom, vehicle or body mount.

The start image must support the move. An over-the-shoulder needs a shoulder; a reveal from behind a pillar needs the pillar; a dive needs water. Design the keyframe for the move you plan.

## Look-alike pairs — do not mix them by accident

- **Pan vs truck.** Pan turns in place (sweeps). Truck slides the body sideways (near things race past; far things barely move).
- **Tilt vs pedestal.** Tilt turns up or down in place. Pedestal raises or lowers the body with the lens level.
- **Zoom vs dolly / push.** Zoom changes focal length; the image scales evenly. A push moves the camera, so layers shift (parallax). Use a push for walking in, a zoom for optical enlargement, both in opposite directions only for a **dolly zoom** (subject size constant, corridor or door-frames in the background).
- **Handheld vs gimbal.** Same path, different texture. Handheld: restrained footstep bob and breathing, subject still readable. Gimbal: smooth, with natural inertia, not a weightless float.
- **Crane vs pedestal.** A crane swings on an arc (height, distance and angle change together). A pedestal only goes straight up or down.
- **POV vs FPV.** POV is whose eyes we borrow (can be still). FPV is a flown route: waypoints, speed, what to go around.
- **Barrel roll vs Dutch.** A roll keeps rotating the horizon. A Dutch tilts once and holds.
- **Long take vs slow motion.** A long take does not cut ("single continuous shot, no cuts"). Slow motion is playback speed.

## Choosing a move

By job: performance alone → static. Change inside the character → slow push in. Surroundings change what they mean → slow pull out. New information off-frame → pan or tilt. Already in frame → rack focus. Crossing the space → tracking or truck. Need three dimensions → a short arc. Want a detail bigger and the space unchanged → zoom. Scale or release → crane or pull out to a wide. Urgency → restrained handheld. Shock with space lunging → dolly zoom, subject size constant.

By feeling (starting points, not laws): calm → static; intimacy → slow push; loneliness → slow pull out; awe → tilt or crane up, or a short orbit; surprise → whip pan or fast push, then a hard settle; journey → track or truck; documentary presence → light handheld.

Name speed and smoothness: slow, steady, at fast speed, hard stop, slight speed ramp. Micro-motion sells life: breath, blink, cloth, hair, weight shift. Motion blur on the surroundings with a sharp subject sells speed (in Realistic, ~180° shutter). In drawn or painted styles, use medium-appropriate smear instead of photographic blur — see `styles.md`.

## Coverage and sequences

Plan like a shoot: one establishing wide so the audience has a map (subject, threat, safety), then mediums, close-ups, inserts, reverses. Keep the 180° line. Change size or angle enough between cuts so it does not jump. Pick the best angles from a master frame; do not re-prompt the scene from scratch for every view.

Time is a material. Decide story time, screen time and rhythm before the shot list. Shrink shot length toward a climax; hold one beat longer than comfortable before a reveal. Cut on action, on a sound, or on a downbeat. A match cut links two shots by shape, motion or sound. Cross-cut two clocks only when they will converge.

Every shot must change what the audience knows or feels. If it does not, cut it.

## Image-to-video and first/last-frame notes

- Build the start image for the move (space to travel into, something to reveal).
- I2V describes the path forward from the frame; do not contradict the picture, and do not re-describe every pixel.
- FL2VA is usually one continuous shot from first-frame state through intermediate changes to the last-frame state. Keep both frames from the same master and lighting unless the path is a deliberate transformation.
- Short clips (around 4–8 s) hold identity better than long ones; split at a trigger and let the next clip start exactly where the last ended.
