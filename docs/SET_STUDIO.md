# Set Studio

One approved location can appear in several scenes. A look is a full-size alternative picture in that location's folder. Each shot keeps its own framing.

## Pose-guided stills

Open **Predictive continuity → Opening interaction** on the still card. When **Pose guide · Image 1** appears, the next Studio-directed Ideogram 4.6 run uses that pose automatically. The contact dots mark a shared palm or an umbrella grip. The diagram shows only the actors and arms involved in those contacts.

Use front-facing, upright full figures with measured heights and a level camera. Describe the starting position, who stands on each side and which hand grips the open umbrella. For example, “Mili on the left and Father on the right walk hand in hand toward the camera. Father holds the open umbrella in his left hand.” Keep later changes in the action.

The solver bends the elbows within reach and preserves the actor boxes. The opening collage uses the approved designs, with simple replacement arms over the resting poses and the gripping fingers in front of the shaft. Separate identity references stay in their original slots. The guide and input hashes travel with the run evidence. Check fingers, clothing and the handle before approval. The image model can vary the result.

Saved blocking, manual wording, layouts, inserts, ambiguous or unreachable grips and unsupported angles keep their existing workflow. Saving a manual blocking lets you direct the frame yourself. No new model download is needed.

### Anatomy in still review

For eligible poses Studio plans 21 points per hand, including the wrist and four points for each thumb or finger. A closed grasp uses a separate thumb and staggered knuckles. The smaller hand can pass behind the other palm. These points guide the illustration. They are never used as proof that the generated still is correct.

Open **Anatomy** in the continuity check or scene review. Review the crops from the actual still, especially the rows marked **Check manually**. When automatic review is enabled the check runs with the existing opening review. An explicit comparison also runs it.

- **Limb continuity** and **Balance & footing** use the rendered figures. A raised foot can be normal in a stride.
- **Shaft grip** and **Joined hands** use separate crops. The local grounding model first looks for a hand near each planned location. The vision reviewer checks the crop with the body view. A single detection cannot confirm two locations.
- A hidden fingertip can be normal in a clasp. Missing detection, low resolution, a changed frame shape or an inconclusive observation requires a manual check. Models can still misread small fingers, wrist accessories and perspective.
- **Prepare edit** drafts a correction for a visible discrepancy. Review the wording before rendering. Manual acceptance remains available. A revised still inherits the review areas only through a matching parent version and file hash.

The check uses the configured local vision reviewer and existing grounding model. A missing model never starts a download. Each planned wrist accessory can add a design lookup and a visual comparison. Standard hand inserts use the dedicated close-up check.

### Local repairs and accessory continuity

Describe an accessory on the approved character variant, including its anatomical side. For example, “A steel wristwatch with a round white face on a black strap, on the left wrist.” Studio reads the character’s full description and selected traits. Automatic Ideogram direction and design review can use watches, bracelets, bangles, earrings, necklaces, glasses and rings. An explicit removal in the opening overrides the design cue. Check ambiguous or unusual wording manually.

Detailed wrist checks require a saved pose with the relevant arm and one identifiable watch or bracelet on a specified side. The detector looks for the accessory at the planned wrist and checks the opposite wrist when both arms are guided. The reviewer compares the magnified area with a crop from the approved design. A hidden wrist or conflicting evidence can require manual review.

1. In the still review, expand **Anatomy**. Review the actual pixels in each flagged area.
2. Choose **Repair this area** for a localized grip, joined hands or wrist mismatch. Check the enlarged outline. To draw your own boundary or write a different correction, close this view and use **Circle a problem**.
3. Choose one to three attempts and click **Start auto repair**. Each attempt starts from the original version. Restoring a missing wrist accessory uses the approved crop as a second Ideogram reference. A duplicate removal targets the other wrist.
4. Studio rejects edits that change outside pixels and rechecks the hands and accessories. Uncertain results can be saved as a draft for review. A repair never replaces the approved still. Compare the draft with the original before approving.

If the image, model, review or reference changes, run the comparison again. An unavailable design crop or an unlocated hand may require a manual outline.

### Optional 3D inspection

**Export Sculta pose** saves a local file containing numeric geometry only. With [Sculta](https://github.com/wrong-nebula/sculta) installed separately, run `sculta eval --strict --scene --out pose.glb --render pose.png --view front S04-pose.sculta` in the download folder. Use your shot's filename. The scene uses approximate depth and relative scale for inspection. It has no animation rig. The exported scene is independent of generation and changes to it do not feed back into Studio.

## Predictive interaction planning

Open **Predictive continuity → Opening interaction** on a still run card or in the film forecast. The plan shows who holds each prop, the anatomical hand when known, and which hands should touch. The Director can also describe the plan when you ask about the shot setup.

Write the starting pose in the opening and keep later movement in the cuts. For example, “Mili's hand is still at her side. Father's right palm is open.” The first cut can then describe her taking his fingers. For two simultaneous contacts, specify the holder and hand for the prop. Studio can reserve the other hand for the partner. A handoff starts with the giver and finishes with the receiver.

Studio uses linked performers, English action cues, saved choreography, confirmed heights and prop designs. It can carry a known grip forward within a continuous scene. Check the visible evidence and correct ambiguous cues in the shot or choreography. Conflicting assignments require review before a run. Automatic staging can bring the pair closer and position an open umbrella within reach. Saved layouts stay in place.

Studio includes the plan in its generated Ideogram 4.6 captions and checks the intended pose in composition review. A saved or manually edited prompt keeps its own wording. Always inspect the rendered grip, scale and prop shape before approving a still.

## Circle a problem

Open the dotted Director in the header and choose **Circle a problem**, or use that button on a shot still or Library picture. Check the version label. For small details, choose **Zoom in** and click the area to magnify it three times. Drag a loop around everything that can change. Drawing again replaces the previous outline. **Fit image** keeps the outline.

Describe the problem. **Ask Director** sends the marked overview and an unmarked close-up to the selected local vision model. The first scripted action helps the Director check who holds what. Read its observation and edit the correction. If the change needs a different hand, include both hands and the relevant prop in the outline. The Director can miss details or suggest the wrong side. You can also enter the exact instruction directly without calling the reviewer.

**Make draft image** requests an Ideogram edit of a crop with surrounding context. Studio blends the result inside the outline and keeps the original pixels outside it. Check the edges with **Original** and **Draft** before approving. A change to the film during rendering invalidates the request. Reopen the current version and mark it again.

### Auto repair

The default **Single edit** runs one Ideogram edit using your instruction. To let the Director review and revise it, choose **Auto repair** under **Repair mode**, select a limit of one to three renders and click **Start auto repair**. Choosing the mode alone starts nothing.

The local model checks the marked area and plans the edit. After each render it describes the result without seeing the request, compares matching crops, and checks its verdict against the independent description. The Director can retry a specific remaining defect within the original outline. It stops for uncertainty, a wider area, repeated instructions, or the render limit.

The attempt list identifies the selected draft. A partial improvement can be saved for manual review if the later attempts do not pass both checks. If no useful change is identified, no draft is added. Check fine details yourself, especially hands and small props. The same model performs all reviews and can misread them. Your approved image stays active.

Closing the dialog lets the job continue while the Studio service runs. Open **Circle a problem** on the same source to reconnect. **Stop repair** waits for the current model operation to finish and discards the pending result. Changes to the project or local reviewer invalidate an active repair.

### Hand check

When a hand repair reaches the selection step, Auto repair checks the candidate in context and in a close-up. Open **Hand check** in the attempt history to see the observations. The checks depend on the request. They cover wrist position, finger anatomy, a grip on a prop, whether the prop stays connected, and whether two people are holding hands. Describe both contacts when both matter. For example, “The hand with the watch should grip the umbrella shaft. His other hand should hold the girl's hand.”

Grounding DINO helps frame the hands when installed. Studio can also inspect the outlined region with the local vision reviewer. Overlapping boxes alone cannot prove contact. A closed hand may hide fingers naturally. **Needs review** means the evidence was incomplete or conflicting. A confirmed problem can trigger another render within your limit. Neither result qualifies that attempt for selection. Check the draft yourself before approving it, especially when fingers are small or partly hidden.

For changes that need new space, such as a missing finger or a new grip, outline the hand, wrist, and both sides of the contact. Studio keeps the larger outline for these changes. Any manual pin still limits the editable area.

### Precision repair

For a still or Library image, draw an outline around the problem. **Auto repair** has **Automatically isolate a small detail** enabled by default. For an existing detail such as a watch or cuff, the Director names the target, Grounding DINO finds candidates and SAM 2 traces the object. If a smaller selection is missing or ambiguous, the repair pauses before rendering. Changes such as moving an arm or adding a prop can need the whole outline. Turn off automatic isolation to use the whole outline explicitly.

For manual control in either repair mode, choose **Pin detail**. Click the part to keep editable, or drag from its centre to limit the radius around a fingertip or button. Check the amber preview. **Remove pin** lets you try again. A pin takes precedence over automatic detection. If the preview expires or the source changes, reopen the image and pin again. A pin needs SAM 2 only. Check local vision models in Model Center.

Each attempt uses the same edit area. The generator sees surrounding context, and Studio blends the result only inside the selection. The Director gets a magnified view of small details for review. Use **Original**, **Draft** and **Show edit area** to check the result, especially where fingers touch an object.

## Dynamic weather

In **Board**, choose a shot with a video take. Select **Dynamic weather** beside **Weather and light**. Studio identifies camera changes and shows the first frame of each angle. Pick one kind of subject for the take and mark each angle to treat. A check beside an angle indicates a selection. Leave angles unmarked to skip the effect.

- **Open umbrella** follows the canopy and shades the area beneath it. Outline the open fabric alone.
- **Person** keeps added rain behind the silhouette. Include the feet for a ground shadow and wet reflection. These are visual approximations and can look out of place on steps or dry ground.

Set the rain intensity and choose **Make draft take**. The local SAM 2 model tracks one subject from the bounds of each outline. Install it through Model Center if needed. The tracker restarts at detected cuts and skips lost frames. If it loses more than 10% of selected frames, try a tighter outline. Review fast moves, occlusions and camera changes, since the tracker can switch subjects. Existing rain in the source remains visible.

Studio supports 2–720 frames, up to 4096 pixels per side and twelve detected angles. It re-encodes the video, copies audio and checks dimensions, frame count, frame rate and sound before adding the draft. The kept take remains active until you select another one.

## Try it on a recurring location

1. In Library, choose an approved location and **Open Set Studio**. The shot list shows the exact reference in use. For example, the original Narrow Lane in The Dry Side appears in 14 shots.
2. Select **Blue hour**. Click the street lamp to position the warm light. Set intensity and spread. Use **Cool light** to add a second pool of light. **Compare** displays the source.
3. In **Weather**, adjust mist, rain and wind. **Play rain** previews motion. Presets replace both the light and weather settings. For a moving rain pass on a finished take, leave rain at zero here and use Weather and light on the take.
4. Name the look and choose **Save draft look**. This creates a separate PNG and records the settings and source fingerprint. Use **Remix set look** to adjust it from the original picture. If the original changes, review the new source before recreating the look.
5. Approve the new Library picture. On the Board use **Which version** on the shot, optionally selecting **For the whole scene** first. This can mark dependent stills or clips for review. Check any time-of-day or weather instructions in the script for conflicts.
6. On the Board choose **Set Studio** on a shot. The Camera tab frames the assigned picture. Zoom, pan and tilt stay inside it. In Light and Weather the shot crop toggle lets you check an unsaved look at that framing. Saving a look always preserves the full set.
7. Save framing to update that shot's Blocking. Existing boxes keep their positions relative to the frame. Where there was no saved blocking, Studio saves its proposed subject positions too. Check them in Blocking before generating a still. Detail shots that use only the subjects keep their reference slots.

## Depth

1. Select **Depth → Build depth map** on an approved location. If the optional model is missing, choose **Model Center → Visual continuity → Depth Anything V2 Small** and review the download. The three files total about 99 MB. The map is calculated locally on the CPU. The first run may take a few seconds.
2. Inspect **Map**. Near surfaces are white and distant ones are black. Check fine edges and any painted borders. Select **Look** to return to the picture. **Depth strength** sets the influence on lighting, mist and rain. **Turn depth off** restores flat layers and disables dry areas.
3. Position the lights in **Light**. Each light samples the depth at its centre. Place it directly on the surface you want to illuminate. The lamp on Narrow Lane is roughly 70% across and 29% down. Foreground surfaces obstruct a distant glow. Mist builds with distance.
4. Choose **Weather** and play the rain. Four layers place drops at different distances. A nearer surface can hide drops behind it, while drops in front remain visible. In **Depth → Mark shelter**, click around the area that should receive no added rain, then choose **Finish shelter**. Each outline takes 3 to 64 points, with up to 12 shelters per look. Rain already painted into the source remains visible.
5. In **Parallax**, adjust **Camera slide** or use **Play slide** to inspect the textured mesh. This preview requires WebGL 2. Camera motion, map inspection and shelter outlines do not appear in saved stills.
6. Save a named look from Light, Weather or Depth. It retains the map fingerprint, model revision, strength and shelter outlines. Reopening a draft uses the cached map. If the cache was cleared, rebuild it. A different estimate needs review before reuse.

Maps live in the project's `cache/set_depth` folder. Each key uses the approved file hash, pinned model revision and processing version. Changing the source creates a new key. The worker verifies model hashes, runs offline and checks the approved picture again before publishing the result.

## Automatic surface detection

Choose **Library → approved location → Open Set Studio → Depth → Analyze scene** to estimate depth and find surfaces in one pass. If depth is already enabled, use **Depth → Surfaces → Find surfaces**. For a new installation, review Depth Anything V2 Small, Grounding DINO and SAM 2.1 under **Model Center → Visual continuity**. Both analysis steps run locally on the CPU. You can still build depth alone or use manual shelter.

The colored overlay shows what the detector found. Click a region or its matching chip to toggle its effects. Dim chips are off. Hover over a chip to see its detector score. Scores help sort suggestions and do not guarantee accurate labels. Use **Regions** to hide the overlay and check the rendered look.

| Surface | Interaction |
|---|---|
| Sky | Mist uses the far end of the depth range. |
| Leaves and roofs | Dampen light spilling across their outlines. |
| Lamp | A new scan targets the first active lamp if the warm light is still at its default position. **Aim warm light at lamp** turns it on. |
| Windows | Warm light adds a glow inside the outline. |
| Paving and puddles | Rain and an active light add a reflection. Puddles also gain ripple rings when rain plays. |
| Umbrellas, awnings and roofs | Enable the region, then use its shelter switch to project a dry area below the outline in the direction of the wind. |

Strong umbrella and awning detections can enable shelter automatically. Roof shelter always starts off because the visible roof can be far behind the subject. Teal marks projected shelter. If the estimate is wrong, turn it off and use **Depth → Look → Mark shelter**. The outline only controls added effects on the approved location. A separate umbrella or person introduced later in a shot needs a mask on the take.

The draft stores the active region IDs, shelter choices, model revisions and the surface map fingerprint. Maps are saved in `cache/set_surfaces` per source and processing version. A missing map can be rebuilt. A changed map requires review before reuse. Only the rendered look is saved to the Library picture. The colored overlay stays in the editor.

## Scope

The design takes inspiration from [Open Scenes](https://github.com/egeozin/open-scenes) and its [scene construction workflow](https://github.com/egeozin/open-scenes/blob/main/docs/BUILDING_A_SCENE.md). This version uses Studio's own Library, shot links and canvas renderer. It requires no additional weights or API credits. It ships no Open Scenes assets.

The [Depth Anything V2 Small model](https://huggingface.co/depth-anything/Depth-Anything-V2-Small-hf) estimates relative depth from one picture. Light occlusion and fog are approximations. The mesh contains visible surfaces only, so moving sideways can stretch edges. The lighting pass does not reconstruct material response or cast physical shadows. The saved still uses the first instant of the rain animation. For a new viewpoint, create and review a separate angle with Turn the camera in the Library. A generation engine may still redraw details.
