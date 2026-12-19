# AnimCode

Open any project and select **AnimCode** in the production rail, or press **5** outside a text field. The tab works without a storyboard, AI model or credits.

## AI Director

Enter a brief above the preview and choose **Direct**. Studio chat accepts the same commands with the prefix **AnimCode**. The tab works with starter scenes and imported code offline. New creative plans and **Fix with AI** use the Studio’s local Director model. Start it in Model Center first. The model receives labels, asset IDs, style and timing, plus the active layer data. It does not see the pixels. Include positions when a movement needs to meet a particular object.

Try “Use S01 for 7 seconds at 24 fps in 16:9. Push in slowly, add light rain, and land an amber butterfly at x 21%, y 64%.” Specify approved shot numbers or choose **From project** or **Import** and refer to tray images as tray0, tray1 and so on. The Director checks the requested shots and the proposed layers and can request a corrected plan once.

Review the list, then choose **Preview plan** or **Apply and export**. A new layer plan starts a separate composition. Save an existing draft before switching away. **Undo AI** returns to the preceding draft within this session. The **Layers** inspector lets you add, reorder, hide, rename and edit up to 16 layers. Each layer has up to ten keyframes. Key times use the percentage of the whole clip. Use **+ At playhead** to insert a key at the current position. Positive X goes right and positive Y goes down. Editing generated JavaScript directly switches to custom code. The inspector remains available only for scripts in the generated format.

Exact commands work without model inference. Use a unique layer name or kind.

- “Hide Light Rain”, “Show rain”, “Raise butterfly”, “Lower petals”, “Duplicate Motes”, “Delete Motes copy”.
- “Set Amber Butterfly opacity to 20% at 50%”, “Set rain intensity to 25%”, “Set butterfly scale to 110%”. Omitting the time changes every key for that property.
- “Add S01 to tray”, “Load After the Rain”, “Open library”, “Show layers”, “Show code”, “Open JS”, “Save JS”.
- “Set 720p”, “Set 30 fps”, “Set 9:16”, “Set duration to 7 seconds”, “Go to frame 84”, “Next frame”, “Play”, “Pause”.
- “Save copy”, “Export MP4”, “Cancel export”, “Show exports”, “Download last clip”, “Send latest clip to Cut”. The final Cut action requires confirmation. File pickers require your selection.

After a drawing error, **Fix with AI** sends the script and error to the local model. Review the replacement and choose **Apply and test**. For repairs, the editable source limit is 14,500 characters. Run only trusted source.

## Pure code films

In **AnimCode → Pure code**, write a short brief with the action, camera, timing, style and aspect ratio. For a first run try “A brass orrery in a dark blue observatory, with three orbiting planets and a tiny moon that follows one of them. Seven seconds, 16:9.” Choose **Write new**. The local Director proposes timed beats and original Canvas drawing code. **Open study** opens *Lantern Reach*, the bundled, offline sailboat example.

1. Review the script. **Open in editor** allows changes before execution. **Run preview** starts the sandboxed worker. The new draft has no image inputs. Use only trusted scripts. Save an existing draft before replacing it.
2. **Check frames** samples up to nine evenly spaced points including frame one and the last frame. Select a thumbnail to seek. Near-uniform frames or nearly identical pairs are prompts for inspection. Deliberate fades and holds can trigger them.
3. **Review with AI** sends a JPEG grid, your brief and pixel measurements to the configured Director for visual review. The review does not see or hear a continuous film. Inspect fast motion during playback as well. If a vision model is unavailable, the contact sheet still works locally.
4. Type or adjust the feedback and use **Propose revised code**. Review the new program before running. **Fix with AI** uses drawing errors to request targeted edits. You can also use **Pure code → Revise** with your own instructions. Revisions apply to the editable drawing body, up to 14,500 characters. The helper block is regenerated when a new script is compiled. **Undo AI** returns to the preceding draft.
5. Export MP4 locally. **Save JS** includes the drawing helpers. Use **Open JS** to load that file in another Studio project. Set the same aspect, frame rate, resolution and duration. Add sound in Cut.

From Studio chat try “AnimCode pure code, create a 10 second film about …”, “AnimCode open Lantern Reach”, “AnimCode check frames”, “AnimCode revise the film so the moon follows the smallest planet” or “AnimCode export MP4”. Revision requires the relevant draft to be open. The model generates and proposes source. The user reviews it before it runs.

Each frame is drawn independently from time and deterministic seeds. In addition to the Canvas API, use art.sky(colors), art.glow(x,y,r,hex,alpha), art.ball(x,y,r,hex), art.poly(points,fill,stroke,width), art.line(points,color,width), art.noise(x) and art.wave(x,t). Use art.camera(eye,target,verticalFOV) to project 3D points into the frame. The function returns [x,y,pixelsPerUnit,depth] or null behind the camera. Draw far geometry first. For buoyancy, sample the same wave field at both ends of a hull and use the height difference for its angle.

The workflow draws on public examples of [code-driven film production](https://developers.openai.com/showcase/a-river-of-light) and [shared wave physics](https://developers.openai.com/blog/how-to-build-games-with-astra). AnimCode uses its configured local Director and Canvas renderer. It does not install or train GPT-6.3 Astra.

## Character animation

Use **Characters** above the preview or **Edit characters** on a specific art layer. Start from an approved still or import a PNG. A custom JavaScript scene without layers starts a new composition using the first image when you apply the character setup. Save the original first. Up to six actors can share each art layer.

1. Choose **+ Actor** and name the performer. Set both eye centers on the original image, going from screen left to right. Add the center of the lips for expressions and mark hair or cloth where movement should be strongest. Pin one connected elbow, wrist and fingertip on the same visible arm. Choose an existing pin to reposition it. Source coordinates are percentages from the top left.
2. Select a control under **Performance**, enter time as a percentage of the clip and set a value. **Set key** adds or replaces that point. Each control accepts up to 24 keys. Blink keys are peak events. Other motions interpolate smoothly and hold the nearest end value outside the keys. Use a neutral key at 0% when a gesture should start from rest.
3. For a butterfly above the actor in the drawing order, choose the contact interval and **Perch on finger**. **Release** returns to the original flight. The hand follows the elbow and wrist rotations and accounts for the art layer camera move.
4. Choose **Apply performance**, check the motion and save a copy. Use **Direct performance** with a brief for AI choreography. The local model receives actor names, available landmark and track names, and contact timing. Pin placement is manual or supplied as coordinates. Reuse calibration only on the same artwork.

Use the commands below in the Director bar. In Studio chat, start with **AnimCode**.

- “Open characters”, “Rename actor Actor 1 to Daughter”, “Remove actor Daughter”.
- “Rig Daughter eyes 33.4 52.08 38.87 51.91 mouth 36.23 59.03 elbow 22.46 86.11 wrist 21.09 77.08 tip 21.68 66.49”. This example is specific to the porch picture in *A Small Visitor*.
- “Move Daughter hair pin to 29.3 61.8”, “Clear Daughter cloth pin”. Pin names are left, right, mouth, hair, cloth, elbow, wrist, tip, knuckle and ribbon.
- “Direct performance — Father nods once as Daughter raises her wrist and smiles. Stagger the blinks.”
- “Set Daughter blink to 100 at 30%”, “Set Father tilt to 3 at 50%”, “Clear Father tilt at 50%”. Omitting the time replaces or clears that entire motion track.
- “Attach Amber Butterfly to Daughter fingertip from 42% to 61%”, “Detach Amber Butterfly”.

Tilt (±8°), bend (±14°) and wrist (±22°) rotate clockwise for positive values. Nod, gazeX, gazeY and smile use −100 to 100. Positive gaze points right or down. Blink, breath, hair and cloth use 0 to 100. Small movements work best on unobstructed, nearly frontal faces. The renderer uses the original artwork, joint transforms, local skin weights and drawn eyelids. It cannot reveal hidden anatomy, produce a reverse angle or reconstruct a full body. Large gestures may pull nearby scenery. Check contact and use gentle settings near high-contrast edges.

### Living Characters

Open **Characters**, select an actor and choose **Add natural motion**. This initializes missing life and wind tracks on the selected actor. Choose **Clear living tracks** to remove the seven additional controls while keeping the original tracks, pins and butterfly contact. Use **Apply performance** to preview. The editor uses a layered still. Motion works best for small changes in pose with visible eyes and hands.

| Agent control | Range | Effect |
|---|---|---|
| life | 0–100 | Eye darts, gentle breathing, head movement, cheek response and spontaneous blinks. Existing blink keys take priority. |
| brow | −100–100 | Lift or lower the eyebrows. |
| squint | −100–100 | Positive values narrow the eyes. Negative values open them. |
| follow | 0–100 | Blend the eyes toward the first visible butterfly. Keep it after the character layer to use fingertip contact. |
| partner | 0–100 | Look toward the nearest other actor on the same image. This takes priority over follow. |
| curl | −18°–18° | Rotate a single finger about its knuckle, carrying the butterfly and camera hand target. Mark elbow, wrist and fingertip. Set a knuckle pin for accuracy, otherwise the joint is estimated. |
| wind | 0–100 | Hair, ribbon and cloth pins respond to a shared breeze with different delays. |

Try these in Studio chat. The AnimCode Director field also accepts them without the prefix.

- “AnimCode open living characters”
- “AnimCode enable living characters for Daughter” or “AnimCode enable living characters” for the whole cast
- “AnimCode set Daughter knuckle pin to 21.45 70” and “AnimCode set Daughter ribbon pin to 43.48 63.1” for the porch still
- “AnimCode direct living characters. Father raises his brows a little as Daughter nods.”
- “AnimCode set Father partner to 90” or “AnimCode clear Father partner”
- “AnimCode direct living characters. Daughter follow [[0,20],[42,95],[78,0]], Daughter partner [[0,0],[78,0],[85,100]], Father smile [[0,2],[90,60]]”
- “AnimCode clear living characters for Father”

For an exact cue sheet, supply all intended moves as actor, control and an array of [time percentage, value] pairs. These replace just the named tracks without calling a model. Use a separate natural-language request for an improvised performance. Keep the scene code unchanged to retain layer editing and camera tracking.

### Skeletal Animation

Choose **AnimCode → Characters → Skeleton** or ask the agent to “AnimCode open skeleton”. Select the actor and mark both eyes under **Expression** first. Landmarks use source-image percentages from the top left. The pose slider previews bones over the original picture. The colored lines show the posed joints. A reach warning means the requested position is outside the chain's reach. The solver limits the target to a reachable position. Apply the performance to see the animated artwork.

1. Place **Pelvis** (agent name `root`) at the center of the hips and **Neck** at the base of the neck. These drive lean, shift and rise. On a seated or cropped shot, use the lower torso as the pivot.
2. Place **Shoulder A**, **Elbow A** and **Wrist A** along the visible arm. Use the same arm as the existing fingertip contact. Add the B chain on the other side. The two arm chains respond independently. Keep the A side consistent between the arms and legs.
3. For a full-length figure, mark both hips, knees and ankles. **Auto walk** sets a repeating walk in place at 48 strength and 52 full cycles per minute. Change walk and pace independently. Use **Clear body motion** to remove skeletal tracks while keeping pins and expression.
4. Scrub, select the desired track and enter a time and value. **Set key** replaces that time. **Delete key** removes it. Save a copy after applying. Removing a required landmark also removes dependent tracks.

| Agent track | Range | Effect |
|---|---|---|
| lean | −10 to 10 degrees | Rotate the upper body about the pelvis. Clockwise is positive. |
| shift, rise | ±15, ±12 | Percent of torso length. Positive moves right or up respectively. |
| armx, army, armbx, armby | ±22 | Wrist A or B offsets as percent of limb length. X is right and Y is down. |
| legx, legy, legbx, legby | ±22 | Ankle A or B offsets using the same axes. |
| walk, pace | 0–100, 25–100 | In-place strength and full cycles per minute. |

Try these commands from Studio chat. Omit the AnimCode prefix in the tab's Director field.

- “AnimCode set Daughter root pin to 36 94” and “AnimCode set Daughter neck pin to 36.1 64” for the seated porch image
- “AnimCode direct skeletal animation. Father leans toward Daughter as the butterfly lands.”
- “AnimCode set Daughter army to -4 at 42%” and “AnimCode clear Daughter army at 42%”
- “AnimCode direct skeletal animation. Father lean [[0,0],[45,-2],[100,0]], Daughter shift [[0,0],[75,2],[100,1]]”
- “AnimCode auto walk Daughter strength 52 pace 60”, “AnimCode clear walk for Daughter”, “AnimCode clear skeletal motion for Father”

Pin names are root, neck, shoulder, elbow, wrist, shoulderb, elbowb, wristb, hip, knee, ankle, hipb, kneeb and ankleb. You can append the pins and their coordinates to a Rig command. Body and facial cues can be combined in a single explicit key list.

This is a 2D rig over existing art. Keep gestures small, especially near faces and background lines. Adjacent pixels can move with the actor. A frontal walk uses projected limb shortening and alternating foot lifts. It stays in place. It cannot reveal hidden parts of a character, infer missing limbs or walk through a reconstructed environment.

### Character Separation

When two people share a single illustration, use **Separate** to move each person's visible outline independently of the background. The original image stays intact.

1. Open a layered scene with an art layer. In **Characters**, mark both eyes for each actor. Add elbow, wrist and fingertip pins on the primary arm if you plan to isolate its forearm.
2. Open **Separate**, choose the art layer and click **Separate characters**. Studio uses the local SAM 2.1 Hiera Small model and the landmarks to identify one to six actors. Install the model in Model Center if prompted.
3. Inspect **Masks** and **Selected character** for missing clothing, hair, fingers and unwanted background. Choose a name and click **Include** or **Exclude**, then click the artwork. Use up to 24 guide points per actor. **Undo point** removes the last point for that actor. Run **Separate characters** again before applying. Points guide the current editing session. Only the resulting masks are saved.
4. Use **Bring to front** or **Send to back** to set the draw order. **Split forearm** moves the pinned forearm and hand on their own layer in front of that actor. **Join forearm** reverses the split. Compare **Forearm**, **Background fill** and **Original**.
5. Choose **Apply to copy**. Scrub to the widest movement and inspect overlaps. Use **Undo AI** to reverse the edit, or **Clear separation** in the dialog to return to the combined artwork with the motion intact. Save the copy to keep it.

The agent opens the same review dialog. Replace the actor names with those in your scene. Coordinates are percentages from the left and top of the original artwork.

- “AnimCode open separation” or “AnimCode separate characters”
- “AnimCode mask Daughter include 36 83” or “AnimCode mask Father exclude 12 20”
- “AnimCode bring Daughter to front” or “AnimCode send Father to back”
- “AnimCode split Daughter arm” or “AnimCode join Daughter arm”
- “AnimCode clear separation”

The masks travel inside Scene.js. Keep the matching source image at its original image index. Playback and export use the saved masks and can run without SAM. If you change the artwork or reposition landmarks, run separation again. The fill estimates hidden pixels from nearby colors. Large movements can reveal seams or missing detail, especially where people overlap. Use a separate background image or separately drawn assets for a large change of pose.

### Articulated Characters

Open **Characters → Skeleton** and mark both eyes under **Expression** if you have not already done so. Use A and B consistently on opposite sides of the body. For an arm, mark the shoulder, elbow and wrist. For a leg, mark the hip, knee and ankle. The chest uses the pelvis and neck. Optional fingertip and toe landmarks refine the hand and foot axes. If the characters overlap, separate them before animating a large gesture.

In **Characters → Joints**, choose an actor and segment. Scrub **Pose time**, adjust the angle, then click **Set key**. Gold marks the selected segment, green shows the posed chain and red warns of a reach limit. The slider previews the pose. Set a key to keep it. Click a time chip to revisit a key. **Delete key** removes the selected time. **Clear joint motion** removes the actor's joint rotations while preserving expression, walking and reach. Click **Apply performance** to see the moving artwork. Use **Undo AI** to reverse the edit.

Angles are in degrees. Positive values turn clockwise in the image. A rotation carries attached segments with it. For example, rotating the upper arm moves the elbow, wrist and fingers. Rotating the hand keeps the wrist in place. The chest turns above the pelvis. Studio first solves reach and walking, then applies local angles. Additional rotations can move an ankle or wrist off a fixed goal. Keep the angles at zero where exact ground or prop contact matters. A linked butterfly follows the resulting fingertip.

| Segment | A command | B command | Range |
| --- | --- | --- | --- |
| Chest | chest | shared | ±12° |
| Upper arm | upperarm | upperarmb | ±24° |
| Forearm | forearm | forearmb | ±32° |
| Hand | hand | handb | ±28° |
| Thigh | thigh | thighb | ±20° |
| Shin | shin | shinb | ±32° |
| Foot | foot | footb | ±20° |

In Studio chat, use the AnimCode prefix. The compact names in the table work in cue sheets. For single edits, the labels in the editor work too.

- “AnimCode open joints”
- “AnimCode set Daughter forearm A to -8 degrees at 32%”
- “AnimCode set Father hand B to 4 at 47%”
- “AnimCode clear Father hand B at 47%”
- “AnimCode direct articulated characters. Daughter upperarm [[0,0],[32,5],[100,0]], Daughter hand [[0,0],[38,-4],[100,0]], Father chest [[0,0],[46,-3],[100,0]]”
- “AnimCode clear joint motion for Daughter”

For model direction, try “AnimCode direct articulated characters. Daughter lifts her hand and waves as Father leans closer.” Check the proposed controls before applying. Exact keys work offline without model inference. Use zero keys at both ends if the gesture should return to rest. A single key holds throughout the shot.

These are 2D rotations over a posed illustration. Keep turns small for tightly folded limbs and inspect the elbow and sleeve at the extremes. Areas hidden in the source are approximate. **Separate** can isolate the primary forearm when the hand needs to travel in front of the torso.

### Character Mesh Animation

Start with separated artwork and an existing pose. In **Characters → Skeleton** mark the pelvis and neck. Place a **Cloth** pin in **Expression** on a shirt or skirt if you want secondary movement. Use **Separate** for all the actors on that layer. In **Characters → Mesh** select a person and choose **Enable mesh**.

Scrub the clip to see the posed wireframe over the original still. The preview shows the selected silhouette as a whole. It omits the separate forearm pass and facial animation. **Apply performance** renders the textured layers with facial motion, hand contacts and camera effects. Review near the largest bend before exporting.

| Control | Agent key | Effect |
| --- | --- | --- |
| Mesh detail | detail | 1 coarse, 2 medium, 3 fine. More triangles cost more time. |
| Joint blending | blend | 0–100. Higher values spread the influence of nearby bones. |
| Shape retention | shape | 0–100. Higher values resist stretching and shearing across the mesh. |
| Fabric response | fabric | 0–100. A cloth pin adds delayed sway near that point, driven by body motion and a breeze. |

Each actor starts at medium detail, 48 blending, 76 shape retention and zero fabric response. **Reset mesh** restores these values. **Disable mesh** removes the mesh settings while retaining the mask and motion. Clearing separation removes mesh settings. Removing the cloth landmark switches fabric response off.

Try these commands in Studio chat. Setting a value enables the mesh. Use the exact name from Characters or use “all” for the whole cast. If a cast member lacks a required mask or landmark, the proposal stops before it changes the composition.

- “AnimCode open mesh”
- “AnimCode enable character mesh”
- “AnimCode set Daughter mesh detail to 3”
- “AnimCode set Father mesh blend to 52”
- “AnimCode set Daughter mesh shape to 80”
- “AnimCode set all mesh fabric to 48”
- “AnimCode reset mesh for Father”
- “AnimCode disable mesh for Daughter”

Mesh settings travel with the actor in Scene.js. The renderer builds a triangle grid around the visible pixels once for each separated piece. Each frame uses the authored pose, nearby bone transforms and edge lengths to reposition the grid. The renderer samples the original textures through those triangles. The cloth response samples a prior pose by time, so backward seeking does not change it. Mesh playback needs no neural model.

This is a 2D rig. A large turn can reveal missing scenery or overlap the wrong pixels. Keep bends modest and inspect the sleeve, elbow and wrist in the rendered preview. The wireframe cannot recover hidden surfaces.

### Multi-Pose Characters

Use **Poses** to change how a character looks during a shot. The original background, animation curves, camera and layer order remain in place. Each person has an independent set of timed cues. For example, a father can turn to look at his daughter as she waits for a butterfly to fly away before opening her hand.

1. Begin with a rigged, separated cast. Import an alternate illustration of the same cast through **Images**. Match the original aspect ratio, framing, placement and scale. Image numbers start at zero. Use a frame without motion blur.
2. Open **Poses**. Under **Capture a pose for the cast**, choose the image and enter a short name such as Turn. **Capture pose** uses the local SAM model to separate all the actors in the alternate illustration. It starts from the original rig. This step requires SAM 2.1 Hiera Small. Preview and export use the saved masks.
3. Choose each character in turn. Review the highlighted silhouette and choose the landmark to correct. Click the new position in the artwork. Start with the eyes, mouth and neck, then check the wrists and fingertips. These edits affect the saved alternate pose only. Adjusting landmarks does not redraw its mask.
4. Choose **Start %** and **Blend %**. Both use a percentage of the entire shot. Zero blend cuts directly to the new pose. For a head turn, try a short blend around a blink. When fingers open or cross, try a cut on motion. **Set cue** adds a cue or replaces the cue at the same time. The pose holds until the next cue. Use **Original** to return to the initial artwork.
5. Click a timing chip to edit a cue. **Remove cue** removes one time, **Clear cues** removes all timing on the selected actor, and **Delete pose** removes that actor's alternate pose and cues that use it. **Apply to copy** previews a new composition. Use **Undo AI** to reverse the edit. Save the copy to keep it.

**Agent commands**

- “AnimCode open poses”
- “AnimCode capture pose Turn from image 2”
- “AnimCode set Father pose Turn left pin to 49.6 34.2”
- “AnimCode set Father pose Turn at 30% over 3%”
- “AnimCode pose sequence Father pose Turn at 30% over 3%, Daughter pose Notice at 66.5%, Father pose Original at 85% over 3%”
- “AnimCode clear Father pose at 30%”
- “AnimCode clear Daughter pose cues”
- “AnimCode delete Daughter pose Notice”

Capture opens a review dialog. Exact cues and landmark corrections use the current actor and pose names. Pin coordinates use percentages of the artwork measured from its top left. A capture creates an alternate for the cast on the selected art layer. With multiple layers the panel starts on the first rigged layer. Add “for Father” to the capture command to choose the layer containing that actor.

Each actor can have up to 24 non-overlapping cues. The scene must fit the normal image tray and portable script limits. Masks are compressed into Scene.js. Keep all referenced images with the script and import them in the same order. Referenced tray images are protected from removal and remapped on reorder. Clearing separation removes alternate poses, mesh settings and pose cues from the edited copy.

Illustrations supply the actual alternate views. AnimCode aligns available landmark chains and blends the artwork. A long transition can show doubled details where the views differ substantially. Try a shorter transition or supply an intermediate drawing. Use Automatic Pose Generation when the alternate artwork is missing.

### Automatic Pose Generation

Open **AnimCode → Poses** on a rigged, separated cast. Enter a new pose name and describe the changes in one shot. Specify who moves, screen direction and where each person looks. Studio starts from the original art layer for each edit so the results do not accumulate changes from earlier poses.

1. Choose **Heads only** for dialogue, a glance or a reaction. Studio estimates a feathered region around each head using the distance between the eye pins. Pixels and masks outside these regions come from the original. Check the boundary near hair, collars and nearby hands. Use **Full pose** for body motion. Keep the actors in approximately the same places for reliable separation.
2. Check the art style, start and blend percentages. The style defaults to the current cinematic look. The optional seed accepts integers from 0 to 4294967295. Reusing the seed can still produce variations.
3. **Generate pose** runs one reference edit on the configured Ideogram 4.6 service and then separates the cast with SAM 2.1 Hiera Small. Check the Studio image service and install SAM in Model Center first. The new image uses one of 12 tray slots. Generation adds a cue for everyone on that layer, replacing any cue at the same time. It keeps existing animation, mesh, layer order and camera settings.
4. Review the masks and landmarks for each actor. Local patch matching follows small movements and keeps the original pin when unsure. Check eyes and mouths closely on profile turns. Choose an uncertain pin and click its new location. If separation fails after generation, use **Capture pose** with the new tray image to retry without another Ideogram edit. Manual capture starts with the original pins and needs its own cues.
5. Choose **Apply to copy**. Then save or export the result to retain the scene. Cancel discards the draft, though the generated file can remain in project media.

In Studio chat, ask “AnimCode generate pose Glance at 30% over 2% heads only seed 247613 style Anime Realistic — The father on the right looks down and the girl looks up at him.” The agent opens the controls for review. Click **Generate pose** to run the model. The short form “AnimCode generate pose Wave — Both wave” uses full pose at the start of the clip. You can omit the AnimCode prefix in the tab's Director field.

To stagger reactions, first ask “AnimCode clear Daughter pose at 30%” and then “AnimCode set Daughter pose Glance at 70% over 2%”. Review each plan before moving on. For further adjustments use the pose commands above.

### AI Inbetweening

Open **Poses → Pose tool → AI Inbetweening** on a separated character scene with at least one hard pose cut. This tool fits a small neural network locally to each pair of drawings. It uses both images, each actor's landmarks and their existing masks to estimate motion. No model download, API credits or cloud processing are needed.

1. Choose **Whole cast** or a single character. Choose all cuts or a named transition. A group using the same two images and pose names shares one set of drawings. Each actor keeps their own timing.
2. Select one to four drawings, each held for one to four frames. Linear timing spaces the drawings evenly along the motion. Ease in & out slows the start and end. For head turns, try two or four eased drawings held one frame each.
3. Review the image count. Click **Generate inbetweens**. The editor places drawings immediately before the destination cue. It leaves original cues and fades intact. Reduce the count or spacing if a previous cue would be overwritten. Existing transitions with a blend need a zero blend at the destination before they can be filled.
4. Review the new Tween poses in **Saved pose** and use the time chips to check their timing. Correct a pin by clicking the artwork. Use **Apply to copy** for playback, then save or export. Cancel discards the draft, though generated PNG files can remain in project media.

In Studio chat, try “AnimCode inbetween all poses with 4 drawings every 1 frame smooth” or “AnimCode inbetween Notice to Glance with 2 drawings every 2 frames linear for Daughter”. “AnimCode open AI Inbetweening” opens the controls. The agent can edit the resulting drawings through the standard pose commands, such as “AnimCode set Father pose Tween 2 mouth pin to 53 40”. Generation requires the review button.

A composition holds 12 images, 11 alternate poses per person and 24 cues per person. Keep scripts under 240 KB. The engine works best with similar framing and clearly aligned pins. A large turn can reveal features absent from the source image. Check eyes and silhouettes at the midpoint. If a change looks abrupt, generate a new intermediate view with Automatic Pose Generation first. Use the clean key poses when trying a different spacing, since the inserted drawings become ordinary editable poses.

## Cinematic Engine

Open **Cinematic** above Preview. The WebGL 2 pass combines light shafts, color, haze, edge softness, animated water and procedural 3D geometry with the scene. **Tracked** replaces a butterfly layer with a mesh and keeps its timing and hand contact. **Orbit** adds a rotating sculpture. **None** keeps the original scene geometry. Use **Auto balance** to compare exposure and highlight clipping across three frames. **Apply to copy** makes an editable draft after a successful preview. Save or export to keep it. **Disable** removes both the look and the camera from the draft.

### Camera and focus

1. Open **Camera**. Scrub to a frame and choose **Set key**. Start at 0% and zoom 100 for the original composition. A single key holds for the entire shot.
2. Scrub to the landing, set another key and increase zoom. Center X and Y range from 0 to 100, measured from the top left. The center stays inside the usable crop so the frame has no empty borders. Zoom ranges from 100% to 250%. The shot eases between up to 16 keys.
3. Choose an animated face, rigged hand, butterfly or the frame center. **Focus blur** controls screen-space softness with distance from that point. The target follows the rig independently of the camera center. Unavailable targets fall back to frame center. A custom script without recognized layers has frame focus only.
4. **Check framing** samples the rig's animated eye midpoints at keys, endpoints and in between. It warns within 7% of the edge or outside the frame. It cannot certify framing for every frame or detect occlusion. Review the moving shot before export. A deliberate close-up can trigger a warning.
5. Select a percentage button to edit or delete a key. **Reset** resets the entire cinematic pass. **Save JS** includes the camera and lighting in a header. Keep the referenced images in the same tray order when opening the script.

In Studio chat, try these commands. In the AnimCode tab you may omit the prefix.

- “AnimCode open camera” opens the panel with a framing check on a running rigged scene.
- “AnimCode direct camera to push in on Daughter's hand, hold for the butterfly and return to both faces” asks the local model for a camera plan. It uses rig landmarks and timing. Review the framing in the preview.
- “AnimCode set camera key at 45% x 36 y 47 zoom 140 blur 33 focus hand Daughter” sets one key without a model. Use names from **Focus target**.
- “AnimCode delete camera key at 45%” drops one key. “AnimCode clear camera” removes the move and retains lighting.

## Make a clip

1. Choose **New / open**. Try **Golden passage** for a procedurally drawn landscape, **Image sequence** for a photo montage, **Monsoon** for layered rain, **Orbital** for a looping parametric drawing, or **Blank canvas** for a short example.
2. Add up to twelve images with **From project** or **Import**. You can also drop PNG, JPEG, WebP or SVG files into the tab. Hover over each thumbnail to reorder or remove it. Image indices start at zero. SVG files become still images at import. Use Canvas paths for independently animated vector shapes.
3. Set orientation, resolution, rate and duration. The editor supports 16:9, 9:16 or square, 720p or 1080p, and 24, 25, 30 or 60 fps. Duration is rounded to a whole frame and limited to three minutes per composition. Longer films can use multiple compositions.
4. Edit **Scene.js**, then select **Run** or press **Ctrl + Enter**. Scrub or step through the preview to check composition and timing. Use **Save** (Ctrl + S while editing) to store the scene with your project. **Save copy** creates an independent version. **Open JS** and **Save JS** handle source text only. Keep the image files with any script you share.
5. **Export MP4** saves the scene and renders every frame through local FFmpeg. Stay on the tab until it finishes. You can cancel an export. **Exports** lets you replay the clip, download it or reopen the source used for that render.
6. **Add to Cut** appends a new shot with the rendered file and opening frame. Choose the project's aspect and frame rate to enable this action. Existing shots stay in place. The MP4 is silent. Add sound in the Studio's Cut workspace.

## Example scene

This draws a pulsing ring and an orbiting light over the first image. It also works without an image.

```js
ctx.fillStyle = "#0e1e32";
ctx.fillRect(0, 0, W, H);
cover(0, 1.08, .5, .5, .7);
const r = Math.min(W, H) * (.22 + .02 * Math.sin(TAU * u));
ctx.strokeStyle = "#ffffff66";
ctx.lineWidth = 2;
ctx.beginPath();
ctx.arc(W/2, H/2, r, 0, TAU);
ctx.stroke();
circle(W/2 + r*Math.cos(TAU*u), H/2 + r*Math.sin(TAU*u), r*.06, "#ffd190");
```

The script draws one frame. Use **t** for seconds or **u** for normalized progress. **frame** starts at zero. **frames** and **fps** give the total count and rate. The preview scales the output coordinates **W** and **H** automatically. Use **rand(index)** for repeatable details. Avoid wall-clock time, Math.random and state from previous frames when seeking must reproduce the export.

Use **cover(index, zoom, x, y, opacity)** for a full-frame image and **ctx.drawImage(images[index], x, y, width, height)** for a positioned layer. Use **key(time, start, end, from, to)** for smooth movement between two values. Use **new Path2D(pathData)** for SVG path geometry.

Run only trusted scripts. Drawing happens in an isolated browser worker. The editor supplies drawing helpers and the selected images. It does not expose a Studio API, DOM or package loader to scene code. Imported and custom source requires a deliberate Run or Export. The server stores the source as text and encodes image frames. Preview and export share the same drawing function. MP4 compression, preview scaling and local fonts can cause small differences.

## Research and design decisions

These are references for the design and future experiments. AnimCode uses original templates, browser Canvas 2D and the Studio's existing FFmpeg installation. No external example scenes, model weights or native renderers were bundled.

| Reference | What it contributes |
| --- | --- |
| [CodeFrames anime scenes](https://github.com/code-frames/codeframes-anime-scenes) | Procedural landscapes. The sailboat example draws water, distant ridges, a moving boat and birds entirely in code. |
| [Lemo Opuscar](https://github.com/lemomo-ai/lemo-opuscar) and [C++ 3D styles](https://github.com/petergpt/cpp-3d-styles) | Browseable styles with editable examples. AnimCode starts with small, self-contained scripts and keeps the source with each export. |
| [Diorama](https://github.com/sloemo01/diorama) | Time-based rendering makes a particular frame reproducible. The preview and offline export share the same time coordinates. |
| [Open Scenes](https://github.com/egeozin/open-scenes) | A reference for image-based scenes and environmental motion. Monsoon uses procedural rain and camera movement. It does not reconstruct scene depth. |
| [Unlimited-SVG](https://github.com/baidu/Unlimited-SVG) | Potential route from a raster image to individually editable vector shapes. Evaluate path counts and character details before integrating. |
| [Qwen-SVG paper](https://huggingface.co/papers/2612.15631) | Uses code representations for objects and motion. The most useful direction for the Director is generating editable scenes that people can inspect before running. |
| [RayEngine releases](https://github.com/juggrnaute/rayengine/releases) | Native ray rendering is a separate integration with hardware and packaging costs. The current module works without it. |
| [Motion Canvas](https://github.com/motion-canvas/motion-canvas) and [p5.js](https://github.com/processing/p5.js) | Additional references for a code editor paired with a visual preview and a compact drawing API. Their package-specific scripts need adaptation. |
| [Lottie Web](https://github.com/airbnb/lottie-web) and [Mediabunny](https://github.com/Vanilagy/mediabunny) | Possible future vector interchange and browser-side encoding. The existing FFmpeg pipeline provides one local encoder across Studio workflows. |
| [LiveSVG](https://arxiv.org/abs/2605.30174) and [Editing Motion Graphics Video via Motion Vectorization and Transformation](https://arxiv.org/abs/2309.14642) | Research for recovering editable paths and motion from moving imagery. A generated target video is optional future research, outside this code-only render path. |
