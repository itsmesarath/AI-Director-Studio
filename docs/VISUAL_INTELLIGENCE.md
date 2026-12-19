# Visual intelligence and continuity

## Phase 60 · Director learning and Model Center

### Teaching Ask Director

Rate a model reply **Helpful** or **Missed it**. Each film keeps up to 20 ratings per topic in `director-learning.json`. **Ask Director → Learning** shows the next approach and its evidence. Pause it or clear ratings there. Clearing the conversation leaves ratings intact. Pausing continuity learning also pauses this feature.

For example, flag a missed sleeve change. The next wardrobe question gets extra guidance about matching clothes to the correct age and character. A miss on that approach returns the next wardrobe question to the standard instructions. After a helpful rating, the higher success fraction wins, with one initial success and failure added to each approach to soften very small samples. Ties use standard instructions. A film with no feedback starts with standard instructions.

Ratings only affect relevant Ask Director instructions. They cannot change model weights, edit Studio code, authorize actions or run extra tests on the GPU. The ratings file contains categories, approach choices, votes, creation identifier and pause status. It stores no prompts or film images. Questions remain in the separate local chat history. An unanswered rating expires after one hour, a film revision or a service restart.

This design borrows the idea of comparing alternative approaches from [Harness²](https://github.com/google-research/harness2) and incremental learning from [Agentic Context Engineering](https://huggingface.co/papers/2510.04618). It compares feedback across requests. It does not execute competing versions of a film operation.

### Installing models

Open **Model Center** on the first film screen or under **Settings → Local intelligence**. Pick a package and review its source, destination and size. Approve only the downloads you want. Closing the window leaves a running job on the local service. Reopen Model Center to check progress or stop a download. Completed files remain available. A partial Ollama download may stay cached.

1. For the local Director, install and start [Ollama](https://ollama.com/download/windows) and review Qwen 3.5 9B. Qwen 4 is optional. Choose the active model in Settings after installation.
2. For stills, request access on the [Ideogram model page](https://huggingface.co/ideogram-ai/Ideogram-4.6-dev-Comfy). Supply your own Hugging Face read token for this download or use the service account's HF_TOKEN. The Studio does not save the supplied token. The separate Ideogram service must already be set up.
3. For the default clip workflow, review pi-H3 and the Real-ESRGAN upscaler. H3 Preview and Final are separate options. A later review skips files already present at the expected size, including common H3 weights.
4. For additional local visual checks, install the four visual continuity packages. The vision worker and its dependencies must be available.

**Add another Ollama model** takes a local library tag in the form `model:tag`. It can register an already installed tag. Studio checks for local completion and vision capabilities. Performance, memory fit and structured responses still need testing. Added models are manually selectable. Adaptive Qwen keeps its two benchmark targets. New image and video architectures need compatible graph definitions, nodes and verified file entries.

### Distribution checklist

The desktop shell needs its local Studio backend, the service launcher, WebView2, .NET desktop runtime, ComfyUI environments, required nodes, FFmpeg and the vision worker. Include `ads/model_packs.json` with the Python service. Use writable model directories. Configure ADS_IDEOGRAM_MODELS or ADS_VISION_MODELS for a custom installation layout. Model Center checks package presence by exact file size and verifies each newly downloaded catalog file against its SHA-256 digest. It does not read every existing multi-gigabyte file on startup. A file being present does not prove a graph will load on the current GPU.

Ship clean application files. Exclude user projects, settings, credentials, caches, downloaded weights and logs. Test on a clean Windows machine before distributing. Model Center handles model acquisition. Installing the underlying runtimes and services is a separate packaging step.

## Phase 59 · Adaptive local AI

Choose **Settings → Local intelligence → Adaptive Qwen** to let the Studio choose a model. Select a specific model to keep using it for every local task. **Write with** still determines whether writing uses a cloud provider. The separate credit fallback option keeps its previous meaning.

| Work | Adaptive behaviour |
|---|---|
| Planning, directing shots and detailed story questions | Consider Qwen 4 when installed and there is sufficient free memory. |
| Short requests, correction directions and image checks | Use Qwen 3.5 9B to keep interactive checks responsive and visual review history consistent. |
| Qwen 4 unavailable or memory low | Use Qwen 3.5. Settings shows the current planning choice. |
| Qwen 4 inference times out, fails to load or produces invalid structured output | Retry the same local inference once on Qwen 3.5 and avoid Qwen 4 for ten minutes. A busy GPU, a render taking priority or changed settings stops the request. |

Ask Director displays which model handled each adaptive inference. Explicit requests such as “Open the Sound Studio for this film” offer the registered panel button directly. The Studio releases models after each call so that rendering can use the GPU. Loading time is part of the wait you see. Adaptive mode requires Qwen 3.5 9B and does not download models, start Ollama, close other applications or retry render submissions.

Adaptive mode considers Qwen 4 with at least 10 GiB of free GPU memory, 12 GiB of available system memory and 36 GiB combined. On Windows it also requires 12 GiB of remaining commit capacity. These are initial scheduling estimates. Actual memory use depends on the context, model package and how Ollama splits the workload.

## Phase 58 · Film intelligence and project memory

Open **Director → Ask Director**. Type “Film memory S02” or select **Film memory** on the welcome screen. You can also search by title, for example “Film memory yellow boots”. The shot selector covers the whole plan.

| Tab | What to check |
|---|---|
| Story | Read the scene turn, opening, exit, gaze and planned transfers. Compare adjacent shots in the same continuous scene. Follow saved performance cues across linked shots. |
| Continuity | Review cast, height, wardrobe, position, prop state and location details. Use linked shot numbers to trace the same Library design. Explicit handoffs include the planned hands when the script identifies them. |
| Decisions | Save one editable note of up to 240 characters for the film, scene or shot. A replacement overwrites that scope. Clear its text and save to remove it. |

Try “Remember for S02: Keep the umbrella closed until he steps out.” The Director shows the draft. Only **Save decision** changes the project. Use **Remember for scene S02** to cover S02’s scene or **Remember for this film** for a project-wide decision. Notes are part of the project revision. A new revision can require a new export verification. Existing media stays unchanged. Clear chat leaves saved decisions intact.

Ask about the story, for example “Who takes the umbrella and in which shot?” Expand **From the film plan** when available to check source details alongside the AI answer. These records describe intent. Use **Inspect frames** to compare rendered material. The Director uses linked cast and explicit actions. Save family relationships or age changes as a decision if the plan leaves them implicit.

Direct shots receives relevant project context, including decisions, through the selected writing provider. Choose local writing to keep it on this computer. New local visual checks use scoped notes, and new correction proposals receive shot context. Existing prompts are not silently rewritten. **Director memory** remains the separate opt-in list of review priorities shared across films.

In **Settings → Local intelligence**, expand **Qwen 4** for a memory snapshot on supported NVIDIA systems. Opening Settings does not install or load a model. Available memory varies with other applications. A model must be installed before it can be selected.

## Phase 57 · Self-correcting Studio agent

In **Director → Ask Director**, use **Report issue** and describe what should be visible. Check the target version and proposed direction before rendering.

| Ask the Director | What happens |
|---|---|
| Diagnose production | Reads the production checkpoint and suggests a next step for recognized failures. |
| Diagnose S02 | Checks the latest recorded still or clip render for S02. Open Runs to see the full error. |
| Check motion correction S02 | Checks three samples from the requested view of the latest corrected take. |
| Check motion correction S02 take 3 | Checks that specific Director correction. A missing cut boundary or inadequate evidence leaves the result unclear. |
| Director memory | Choose or remove extra review priorities for all films on this installation. |

**Still corrections** start with one draft. Choose **2 drafts** to permit one extra attempt. The second edit uses the first draft as its source and keeps your requested result. It only runs when the reviewer still sees the reported mismatch, the other checks pass and the references remain usable. Uncertainty, a repeated frame, a new problem or a changed project stops the loop. You choose which version to approve.

**Motion corrections** still create one draft take. Once it finishes, request a motion check. The Director checks the beginning, middle and end of the visible view against your note. Play the clip before choosing it. Three samples cannot establish continuity throughout the motion.

**Director memory** is optional. Expand **Remember checks across films** on a correction to see suggested categories. Select hands and grip, wardrobe, prop orientation, character scale or camera and framing. The shared file stores category switches only. These priorities affect new local still and motion reviews. Existing reports and approvals stay in place.

The Studio retries selected read-only local AI checks once after transient connection errors or timeouts. A render timeout never authorizes a duplicate submission. Check Runs before retrying. Memory settings and diagnostics cannot install models or modify engine files.

## Phase 56 · Autonomous Studio agent and corrections

Open **Director → Ask Director**. For a new film, review and apply the shot plan in Story first.

| Ask the Director | What happens |
|---|---|
| Produce my film | Preview remaining work. After confirmation the Studio reviews eligible drafts, generates missing material, automatically approves passing work, assembles the cut and checks the export. Unresolved errors can pause the pass. |
| Production status | See progress, the affected step or the current export check. An older pass may refer to a previous revision. |
| Pause production | Choose **Pause after current step**. Saved work stays in the project. |
| Resume production | Review a fresh plan from the current approvals and confirm it. A verified current export prevents a duplicate production pass when the material is approved. |

### Report a mistake

Choose **Report issue**, check the shot and select the still version or take. Describe the visible mistake and the intended result. For example, “In S02 the umbrella is upside down. The father should grip the curved wooden handle with the metal tip pointing down.”

* **Still** — Edit the proposed direction if needed. Choose **Review correction**, check the references, then confirm one draft. Your report overrides an earlier AI pass. The reviewer checks your correction separately alongside its usual checks. Missing evidence leaves the issue unresolved.
* **Take** — Check the view number and direction. **Render one draft take** uses the current shot setup and adds your note to that view. Review the new take before choosing it. If the prompt is locked or the camera needs changing, edit the shot setup first.

Corrections keep the original and its approval. For another attempt, select the new version explicitly or follow up in the same conversation with “It is still upside down.” Recheck the target after changing projects or versions. Approve the result you want before resuming production.

For a failed production step, ask for status and fix any missing inputs or engine setup in the indicated panel. The agent uses Studio tools and cannot repair application code or install models.

## Phase 55 · Studio agent and Image director

Use **Director → Ask Director**. Local Qwen chooses a registered tool. The Studio resolves shot IDs and versions against the current film. Local checks can run directly. Image changes open a review screen. The agent has no shell, arbitrary URL or general API access.

| Ask the Director | What happens |
|---|---|
| How many clips are approved? | Counts the opening frames, clips and Library approvals. |
| Audit the reference links across the film. | Resolves planned references, checks files and reports continuity risks. |
| Show the camera, lighting and references for S02. | Reads the shot's current still plan. |
| Check the composition of S02 v1. | Uses the current saved review or runs the local review for that version. |
| Check the clip for S03. | Inspects samples from the kept take. Use Inspect frames for a specific frame. |
| Improve the still for S02. | Opens the image loop and offers the appropriate draft limits. |
| Generate a fresh still for S05. | Prepares the Ideogram render for confirmation. |
| Edit S02 so the father looks at the girl. | Prepares an editable instruction. An existing unsent edit takes priority. |
| Compare the reviewed versions of S02. | Compares current review evidence and offers a version to open. |
| Is my export ready for delivery? | Checks the saved scan for the current export and revision. |
| Open Sound Studio. | Offers a shortcut to the requested panel. |

Use one shot per image request. The source defaults to the approved version, or the newest draft if none is approved. Specify **v2** or **latest** to choose another version. Film-wide checks can cover multiple shots. Some tools such as export, sound editing and production settings open their own controls.

### Image director

In Studio select **Image director** or follow the review button in chat. Check the source, references, planned change and budget. A first render or an alternative counts toward the limit of one or two new images. An unchecked existing still also offers a check without rendering. A first opening requires a valid automatic Ideogram plan. Use the normal still card to retain custom wording.

The loop can use a targeted edit for a specific supported change to clothing, grip, lighting, gaze or a location feature. It can rebuild a composition from the shot plan and approved references for a framing, position or scale problem. It stops for an inconclusive finding, changed issue, repeated pixels, a changed project, missing inputs or exhausted budget. Stop prevents later attempts. A submitted render may finish.

The recommendation compares the detail, composition and applicable hand checks on each version. The Director prefers a new version when it gains a match without losing a previous match or introducing a new discrepancy. A tie keeps the earlier choice. These are review estimates. Use the thumbnails and open a version before approval. The loop never replaces an approval or queues a clip.

### Research decisions

[Harness²](https://github.com/google-research/harness2) informed the bounded approach of proposing a change, checking evidence and deciding what to keep. Studio uses its own Windows-compatible tools and local review service. [Open Scenes](https://github.com/egeozin/open-scenes) is a useful reference for future fixed-camera previews with relighting, rain and occlusion. Its calibrated scene preparation would be a separate workflow. Neither repository is bundled.

## Phase 54 · Cinematic composition verification

In **Board** or **Studio**, select an opening still and expand **Continuity → Composition**. With **Auto-check new stills in this film** enabled, new renders and edited drafts enter the existing local review queue. For earlier stills use **Check now** or **Retry check**. Earlier detail-only reports cannot certify composition. Rechecking does not change approvals or replace media.

The local model first describes the still on its own. It then compares the frame and that observation with the opening direction and approved references. **Direction & evidence** shows the planned shot and the independent observation. The panel puts potential mismatches first. A visible issue offers **Prepare edit**, which opens a draft for review. Rendering is a separate action.

* **Framing & angle** and **Light & shadows** apply to every reviewed opening. Later movement belongs to the clip.
* **Screen position**, **Eyeline** and **Prop & grip** use directed sides, gaze and opening prop states when supplied. A pose in a Library image is not the intended action.
* **Location geometry** compares visible fixed features when the review includes a location reference and the shot is wide enough. A tight insert may omit the location entirely.
* **Standing proportions** applies to comparable upright pairs with known heights. With two supported detections, directed left and right sides, matched placement and comparable foot levels, the panel can show a measured height ratio. A relative difference over 12% prompts a check. The ratio describes the two screen positions. Confirm who occupies each one.

These are local visual estimates. Occlusion, perspective and tiny details can mislead the model. An unresolved check prevents an automatic match. Inspect the still before marking a variation intentional or accepting it. Manual approval remains available. A decision applies to the specific version and review inputs.

## Phase 53 · Ideogram image direction and precision inspection

Open **Board → Make the still → Ideogram 4.6 · Camera & light** to check framing, focus, lighting and the numbered references. Open **Exact model caption** to see the structured instructions for the automatic still. For example, a boot close-up can use a crop for the footwear and a second image of its owner for age, proportions and costume.

The Studio builds the caption after arranging the references, including any blocking or collage. It uses [Ideogram’s 4.6 Dev reference prompting format](https://github.com/ideogram-oss/ideogram4.6/blob/main/docs/prompting.md) to separate changes in pose, framing and light from the details to preserve. Automatic reference stills send this caption directly to the model. Hand-written prompts and revision requests keep their existing workflow.

In **Director → Ask Director → Inspect frames**, leave **Magnify** on **Automatic** or choose a detail. For **Linked item**, select a Library image under **Compare with**. Choose **Off** to skip detection. When Grounding DINO and OWLv2 agree on the location, a close-up accompanies the full view. For a kept take, magnification targets the middle sample. Use **One frame** to inspect another moment.

Agreement helps locate the detail. Check that the crop shows the right person or object, especially in crowded scenes. Verify finger counts, grips and hidden edges by eye before approval. Inspection leaves the shot unchanged.

## Phase 52 · Visual AI Director

In **Director → Ask Director**, choose **Inspect frames**. Select a shot and source. Type a question or press **Send** for a general continuity check. The highlighted control stays on for follow-ups. Click it again to return to text conversation.

* **Kept take** samples the first, middle and last distinct frames inside the current trim. Choose **One frame** for a specific zero-based source frame in the displayed range.
* **Still** checks the selected draft or approved version against the opening direction.
* **Compare with** adds one approved Library image linked to the shot or the exit frame of another kept shot. For a shot without a kept take, the approved still is available instead. The local model looks at the reference on its own before comparing the images. Open **Separate reference check** to see that first description.

Click any thumbnail to enlarge it. Images go to the selected local model through Ollama. The chat keeps text and frame labels locally. Preview images are available while the dialog is open. Reinspect to see them again.

Results concern the sampled images only. Check hands and partially hidden details manually. The model can mistake occlusions for defects or miss problems between frames. A suggested correction can be opened in **Prepare still edit** or **Prepare motion revision**. Review the wording before generating anything. Inspection never changes approvals, starts a render or clears a Film QC finding.

## Phase 51 · Conversational AI Director

Open **Director → Ask Director**. Conversation runs in Ollama using the local model selected in Settings. It never falls back to a paid model. Enter sends the message and Shift + Enter adds a line.

On an empty film, describe the story, duration, look and sound. Ask for revisions before choosing **Use brief**. That copies the proposal into the working Story draft and saves the proposed visual style if one is shown. **Use brief & review planning** also opens the usual planner confirmation. The planner can use a paid model. For scripts longer than 3,000 characters, use Story directly.

If you accept a brief with the Director preset, the Command Center preselects local checks, adaptive takes and targeted repairs when available. Change them in production settings or use **Remove Director preset** in the conversation. Starting production still requires confirmation.

On an existing film, include a shot number for precise questions. Text mode uses script directions, reference warnings, production counts and the current export scan. Switch on **Inspect frames** for a visual check.

The last eight exchanges are kept locally for each project. Up to four recent exchanges from the same revision inform follow-ups. **Clear chat** removes the conversation and leaves the working draft and production preference in place. If the film changes, ask again for a current suggestion.

## Phase 50 · Director Command Center

The desktop app opens each project in **Director**. For a new film, choose **Visual style** and enter a brief or script. The draft is shared with **Story** on this device. Choose the selected AI planner or use **Plan from headings** for a screenplay with scene headings. Review the proposed plan before applying it.

For an existing film, the main button follows the project’s current state. Use it to review a pending plan, follow a running job, inspect a shot, start production or play a verified export. Select a preview to open that shot in Studio. **All tools** opens the specialist views.

When local AI review is available, choose **Production settings → Use Director settings** to enable local checks, adaptive takes, retries, targeted repairs and continued work on independent shots. The preset selects managed resources when available and preserves your draft and overnight choices. Review the settings and press **Start** to begin.

**Reference links** counts shots with source warnings. **Final quality check** tracks findings in the rendered film. These counts can differ. The final runtime replaces the planned duration only when the verified scan matches the current revision and export file.

## Phase 49 · Resource management

Choose **Produce film → Resource management** before starting. The panel shows physical GPU memory, available RAM and free space on the project drive. During a managed pass, the readings update at production checkpoints and while the Studio waits.

| Mode | Behavior |
| --- | --- |
| Standard | Use the original queue and engine checks. |
| Managed | Check resources before each render, review, export and final scan. Group reviews of already kept clips before assembly. |
| Overnight | Use Managed with a 4, 8 or 12 hour window starting when you press Start or Resume. Keep the laptop plugged in. |

Managed is the initial choice on monitored installations with no previous film pass. Older Standard passes keep their setting. Each overnight window requires a new selection. The Studio keeps new shots in film order, reviews new renders immediately and preserves the project's quality, references and approval rules.

Both render queues and the shared GPU reservation are checked before GPU work. When memory is low, the Studio can request that idle local ComfyUI workers release their cached models once per wait. It measures again before continuing. A busy GPU, low memory or missing readings can hold a step for up to ten minutes. Less than 4 GiB free on the project drive pauses production immediately at a checkpoint. The RAM threshold is 3 GiB. Free GPU memory thresholds are half the card, capped at 7 GiB for rendering and 6 GiB for vision. These are scheduling thresholds. A specific model may need more memory.

Overnight mode requests that Windows stay awake during production. Keep Studio and both render services running. Closing the laptop lid or putting it to sleep can interrupt the pass. On battery power or at the time limit, the Studio pauses at the next checkpoint. It also defers a clip when the estimated render time alone would exceed the remaining window. An active render, review or export can finish past the cutoff. The Studio saves drafts and preserves completed approvals. Review the saved results before resuming.

**Production benchmark** shows the last managed pass's wait count, time spent waiting and cache release requests. A release request records an instruction to an idle worker and makes no claim about how much memory it freed.

## Phase 48 · Adaptive generation

Open **Produce film**, enable **Local AI review** and **Adaptive QC**, then choose **Adaptive generation** under **Intelligent take selection**. The project remembers your choice after you start a pass. Existing projects keep their previous setting. Standard review remains the initial choice.

Each missing clip starts with one render. A passing take can go straight into the cut. For a failed take the Studio uses the following evidence.

- A measured issue such as audio, motion or texture buildup can justify one fresh take using the same direction.
- With **Autonomous visual repair** enabled, an isolated, supported defect can use that retry to correct one view. The Studio verifies the replacement and checks the whole clip again. An unaddressable or locked prompt stays intact.
- A visual opinion alone, a failed second attempt or a disabled retry leaves the clip for review. Approval still requires every check to pass. Draft groups and single drafts use the same grading without spending a render. Existing approvals stay in place.

The Studio considers the last 12 completed adaptive retries in this film, including earlier shots in the current pass. If the last two matching attempts failed, it holds that issue for review. Matching uses the action, fault, reviewer, engine, quality and view count. Pausing continuity learning disables both the use and recording of matching information. This is a local decision rule. It does not retrain the model.

The estimate lists initial renders separately from possible clip retries. **Production benchmark** distinguishes first passes, early holds, new takes, targeted repairs and successful retries. In **Animation**, expand the shot to inspect the evidence and the reason for the decision.

## Phase 47 · Intelligent take selection

**Compare → Rank with local AI** reviews the two selected takes against the current shot. Choose two non-rejected versions with current inputs. This is a read-only comparison. Use the existing playback and Keep controls to make a manual choice. The local model can misread anatomy, fast actions and intentional cuts. Expand a take to inspect its evidence.

In **Produce film**, enable **Local AI review** and **Adaptive QC**. Choose **Always compare two** under **Intelligent take selection**. It requests two renders for each missing clip, even if the first passes. The estimate includes both renders and excludes evaluation time. If autonomous repair is also enabled and the first attempt has a supported defect, the second render can target that defect. There is no third render for that shot in the pass.

With draft review enabled, a group of eligible drafts is compared without rendering more. A single draft follows the existing review path. A kept take is never displaced. Rejected takes, unlinked or stale inputs, raw replacement views and previews built from rejected footage are excluded from automatic selection.

Each candidate is reviewed independently with the local model temperature set to zero for this comparison. Any unresolved technical, motion or visual issue, or a weak or uncertain grade, prevents automatic selection. Among passing versions, a strong rating adds four points for script, three each for anatomy and continuity and two for camera work, normalized over applicable dimensions. A good rating clears the requirement without adding points. Ties use lower total cut timing error, higher opening similarity and then earlier take number. Ratings are estimates and can vary with the model and hardware.

The chosen take feeds the normal cut and export checks. Other candidates remain drafts. If no version qualifies, production waits for review before export. The production benchmark counts all candidate renders and preserves the first automatic verdict in chronological order.

## Phase 46 · Autonomous visual repair

In **Direction → Produce film**, enable **Local AI review**, **Adaptive QC** and the single retry. Turn on **Autonomous visual repair** to let the Studio spend that retry on a targeted correction to a new render. The setting is optional and remembered for the project. It does not expand the render budget.

* For a new opening still, a visible defect must agree with the independent detail check and the linked design. Ideogram edits the original draft with its reference. The Studio verifies the corrected detail again.
* For a new clip, the Studio can address an unexpected pullback, a missing hand insert, or corroborated hand, costume and prop defects. A targeted H3 request renders a full alternate take using the original settings. The Studio replaces only the affected view, checks the decoded frames and original audio, then runs the review again. The original, alternate and assembled versions remain available. Carried openings, edited prompts, ambiguous targets and incompatible source versions are excluded from targeted repair.
* A visual concern alone does not trigger a retry. The ordinary technical retry can still run when enabled. A missed cut, insufficient footage or an uncertain recheck requires review. Pausing lets any submitted render finish.

For an **already kept take**, open **Visual intelligence → Verify shot details**. If a directed grip and the corresponding cut are both missing, the Studio looks for a matching view from the same shot. This comparison supports short takes up to 30 seconds without spoken lines or carried frames. Eligible sources are drafts and alternates rejected for camera movement. Check the source label before using one.

**Preview repair** builds a silent comparison, rechecks the replacement and leaves the project unchanged. **Save as new draft** preserves the original audio, keeps the approved take selected and adds a version to the Board. Review hand anatomy, contact and camera movement in motion. A detector can locate hands without verifying the grip.

## Phase 45 · Visual verification

**Produce film** runs a second check when both Adaptive QC and Local AI review are enabled. It prioritizes hand contact, clothing, footwear and directed prop details. A flagged view can also trigger inspection of a supporting prop. Opening stills use their own pose. A later grip is only expected in the moving view. Existing approvals are preserved.

Open **Visual intelligence** from the scene or continuity review and select **Verify opening details** or **Verify shot details**. This follows the shot direction automatically. For other details, select a region and use the existing manual tools. Select a clip sample to return to its source frame.

Grounding DINO locates details independently on up to five frames per view. DINOv2 compares appearance when a single clear detection can be followed. A directed cut resets the comparison. The Studio can flag a large reduction in screen area in a locked close-up, a persistent gap between two hand regions during a grip, or simultaneous shifts in a prop's shape and appearance. Location counts describe coverage only. Regions can include the wrong subject, particularly after a change of framing.

The local vision model receives context, sampled details and the linked design when available. It receives no verdict from the first check. It can still make the same mistake. Hidden digits are not counted as missing. Check the original frames when its description conflicts with a flag. A second opinion cannot erase an earlier concern or trigger a clip retry on its own. Opening disagreements wait for review. The extra pass uses local GPU time and can be disabled by turning off Adaptive QC.

## Phase 44 · Adaptive quality control

In **Direction → Produce film**, Adaptive QC starts enabled. Switch it off for the original checks. It applies to take review. Opening still approval and final export verification keep their own checks. Existing approvals stay in place.

* A small change in opening texture can be advisory when the approved source file is verified and structure, edges, background, histogram and colour still agree. A matched cut within six frames at 24 fps can be advisory. Motion at that exact cut is counted once. Missing edits, unexpected jumps and one-frame reversals still need attention.
* Muted clip sound can be advisory if there are no lines to hear. Dialogue and narration intended for the clip still count.
* **Local AI review** compares the first and last visible frames and a sample from each directed view against design references. It checks close hand contact separately at three points. A directed exit or expression can be advisory only for the corresponding subject and sample. Rejection reasons from earlier takes with the same opening guide inspection until a kept take or a pause in continuity learning.
* A visual concern alone holds the take for human review. Only an independent technical issue can trigger the optional automatic clip retry. Inspect the actual frames for anatomy, hidden fingers and very short actions. Sampling can miss intermediate defects.

The production benchmark counts completed adaptive clip decisions after any retries. Held decisions count cases without a technical retry reason. The historical first-pass rate retains the first decision per shot. Replaying a film separately does not change those counts.

## Phase 43 · Production quality benchmarking

Open **Direction → Produce film → Production benchmark** after a production pass. Each first-pass count uses the first automatic decision for each shot in this project. A retry means the first version needed attention. A manually selected version supplies no automatic verdict. Flags can include intentional cuts or changes in framing. Inspect the shot to decide what to keep.

Render time includes completed animation runs from saved production passes, including retries. It excludes stills, review, waiting for decisions and export. The per-second figure uses generated frames at 24 fps, including any extra tail. The export result only applies to the scanned revision. Passes are saved locally under the project's benchmarks folder.

**Continue independent shots** leaves flagged takes unapproved until review. It stops before a carried join, a shot using a previous frame or export. Hand inserts get a separate local check of the gesture and visible digits when local vision is enabled. Inspect contact in motion before release. Obscured fingers can be difficult to judge.

For precise gestures use **Make clip → Ending frame** to choose a second still version from the same shot. Single-stage independent clips support this. The target frame follows the planned duration. A later manual trim can remove it. Select **Mute clips** on a music lane to silence all original take audio while the lane is enabled.

## Phase 42 · Autonomous film production

Save your direction first. Open **Studio → Direction → Produce film** to see the production plan. Opening the panel does not queue a render. **Start production** uses the saved direction, current render profiles and timeline. Render estimates use local history and exclude review, retries and final assembly.

The Studio generates missing Library designs and approves them after checking their files. It generates missing openings, checks framing and keeps passing versions. With local vision enabled it compares openings against approved designs and samples each clip. Technical and motion checks run on takes. The Studio keeps new takes that pass. Existing approvals, kept takes and trims stay in place.

**Review eligible drafts** requires local AI. It considers the newest generated still when there is no approved opening and a single draft take when there is no kept take. Imported stills, changed inputs, multiple draft takes and unapproved Library drafts may require manual review. Turn the option off to choose those versions yourself.

The optional retry makes one additional version with a new seed after a quality failure on a newly generated still or clip. Earlier versions remain available. Unclear still comparisons, input problems and engine errors call for review. The Studio groups flagged openings before animation. Fix or approve the flagged versions, then reopen **Produce film**. **Pause after step** finishes the current operation. Accepted work is saved, and a restarted Studio waits for you to resume.

The completed timeline is exported with the project's soundtrack and optional voice subtitles. **Film QC** checks delivery, decoded frames and audio. If the check flags a problem, the export is still available for inspection. AI review samples selected frames and cannot guarantee perfect continuity. Watch the film before delivery.

## Phase 41 · Unified AI Director

Open **Studio → Direction → Direct with AI** after directing the shots in Story. The whole film appears in one review, including shots with no proposed changes. Choose a scene to limit the pass. The local model can suggest a camera move at the same moment it selects for an emotional reaction. The camera planner checks framing, duration and nearby movement. **Use script now** keeps the automatic plan without waiting for local AI.

Select a cut to see its action and proposed direction. Open **Camera** for the movement and lighting notes. **Camera & light** adds restrained camera changes and visual emphasis at key beats. **Gestures** adds reachable choreography. Uncheck any proposed cuts to exclude them. Existing looks, approved openings, saved choreography, performance cues and manual camera settings constrain camera changes. Locked scenes and kept takes are protected.

Each shot lists its opening inputs in engine order. A collage counts as one input. The guide shows available reference crops, scene matches, planned height ratios and blocking estimates. These describe the shot opening, even when viewing a later cut. The Studio resolves automatic references and blocking again for generation so new approvals can be used. The review checks reference files and planning data. It cannot verify the pixels of a future render.

Use **Review shots** to visit flagged openings. When a prop is in the wrong state, **Prepare Library draft** creates a description immediately. Generate and approve the picture in Library. When there is one eligible approved match, **Link** updates the shot separately. These Library and reference actions have their own buttons and are outside the direction batch.

**Apply direction** saves the checked camera, lighting, acting and movement changes together. It does not queue a render. **Undo last pass** restores the affected fields if they are still editable and unchanged. **Advanced tools** retains individual controls.

## Phase 40 · Emotional continuity

After directing the shots in Story, open **Studio → Direction → Direct with AI**. The first review covers the whole film. Choose a scene to narrow the pass. The Studio prepares a script plan immediately, then asks your local model to identify key reactions. **Use script now** keeps that plan and ignores the pending AI result. The request may still finish in the background. If the local model is unavailable the script plan stays usable.

Select a row to read its proposed clip direction and rehearse a facial transition. Uncheck any changes you want to skip. The Studio recalculates later cues from the remaining choices and scripted actions. **Include gestures** adds reachable choreography inferred from the script, such as a handoff or an umbrella tilt. Camera and lighting settings stay as they are.

The acting cues feed future clip prompts. Saved performances appear read-only in the review. Use **Advanced tools** in the Direction panel to adjust individual cuts.

The Studio follows one lead per cut by linked character ID. It can carry an expression across inserts and into the next scene. Time jumps, transitions into or out of flashbacks, and reflections separate sequences. It treats different library IDs as distinct performers, including different ages of the same person. The local model proposes a reaction on an open beat using a matching phrase from the action. Recognized scripted expressions and saved work take precedence. Check ambiguous actions and intentionally abrupt changes in the rehearsal. The generic face illustrates timing and cannot verify the acting in a rendered clip.

## Phase 39 · AI performance direction

Open **Studio → Direction → Advanced tools → AI performance direction**. Choose a directed cut and one performer. The Studio estimates visibility from the framing, linked cast and English action text. It skips recognized inserts and hidden faces. If a performer is missing, check the linked cast, subject and action for that cut.

Play or scrub the expression guide. **Attention beat** sets when attention shifts within the cut. **Hesitation** sets the delay before the expression and breath respond. For example, try a 300 ms delay between a glance at a partner and a small smile. Select **Meet eyes** for mutual gaze in a wider shot. The other face represents the gaze target. A scripted exchange of smiles can animate both faces.

**Suggest with local AI** uses the configured local model, the current action, scene intent, choreography and adjacent cuts in the scene. The result is a draft. You can also set all the controls manually. The guide uses generic faces and estimated screen directions. It does not analyze facial pixels or predict exact model output.

The scrubber uses cut time. The prompt shows times from the start of the shot. **Save performance** adds the cue to future Studio-built clip prompts and to the live **Intelligent previsualization → Blocking** inspector. Already rendered media and exported animatics stay unchanged. Locked scenes and kept takes are preview only. **Remove saved cue** restores generation from the remaining direction. A change to the cut, staging, cast names or choreography can invalidate the saved performance. Review the cue again after those edits.

## Phase 38 · Intelligent shot choreography

Open **Studio → Direction → Advanced tools → Intelligent shot choreography**. Choose a directed cut with visible performers, then play or scrub the blocking view. The Studio can suggest joined hands, a grip, an umbrella tilt, a handoff or a wave from explicit English action text. It uses linked character and prop names. Ambiguous actions may need manual direction. Close inserts without a body guide are skipped.

Choose the performer, partner, walking pace, hand gesture and prop action. When holding an object, the grip hand stays on the prop and the free hand performs the gesture. During a handoff the performer gives and the partner receives. The hands briefly share the grip. **Gesture timing** is measured from the beginning of the cut. The text below shows timing in shot seconds.

The guide estimates reach from blocking and character scale. A warning prevents saving when an arm cannot reach the requested contact. Adjust the placement or the hand choice. The stage shows estimated movement in the plane of the picture. It cannot verify depth, actual finger positions or how a video model will interpret the cue.

**Save choreography** adds direction to future Studio-built clip prompts. Existing stills, shot text, duration and rendered clips stay intact. The usual saved-wording review applies. **Remove saved cue** restores generation from the other shot fields. Script suggestions can still appear in the rehearsal. Edits to the cut, linked designs' names, placement or facing can invalidate a saved cue. Review and save again if the shot changes.

The same paths are shown under **Intelligent previsualization → Blocking** and in animatics exported with **Export guides**. Those previews can display suggestions before you save them. A saved storyboard path takes precedence over automatic walking estimates.

## Phase 37 · Intelligent previsualization

Open **Studio → Direction → Advanced tools → Intelligent previsualization** to play the directed film at 24 fps. **Preview rough cut** in Autonomous cinematography temporarily includes proposed camera moves for the checked cuts. The other cuts remain in the reel for context. Open the same player from **Director → Previsualization** to try unsaved storyboard edits. Saved board paths and timeline cameras take priority.

The picture uses approved opening stills and, when **Draft stills** is on, the latest available draft for openings awaiting approval. Later cuts can use their own pinned art, approximate layouts made from approved Library designs or a diagram. These layouts illustrate crop and scale. Gestures, props and expressions can differ from the script. Use the storyboard editor to supply exact artwork and paths.

**Blocking** shows estimated positions in a separate view. Explicit walking directions and umbrella tilts toward a named person are supported. These figures model the plan and do not track the actors in the picture. **Timeline transitions** uses saved dips. **Dip between scenes** adds temporary black dips at ordinary scene breaks without shortening the reel. The preview follows script and board timing, including existing audio lanes and dialogue cues.

**Export MP4** makes a separate verified animatic in the project's media/previz folder. **Export guides** overlays the blocking on the picture. The audio toggle controls monitoring. Exports include enabled project lanes. No image or clip generation, shot approvals or final cut changes are involved.

## Phase 36 · Autonomous cinematography

Open **Studio → Direction → Advanced tools → Autonomous cinematography** after directing the shots. The automatic plan considers the full script order, including cuts inside each shot. A highlighted bar marks each scene's proposed emphasis. Its position comes from the scripted turn or, when there is no clear match, the shot scale and timing. The center list lets you inspect individual cuts. A later cut shows the opening still of its shot as context.

**Preserve cameras** adds composition and lighting only. **Balanced** allows up to one new move per scene. **More movement** allows up to two. The planner leaves planned moves intact, holds tight inserts steady and checks neighboring moves across scene boundaries. Matching locations and light settings share a light treatment. Time jumps and flashback boundaries start a fresh lighting plan. Lighting references identify the source shot in the plan. They do not add an image input to the render.

**Plan with local AI** asks the selected local model to choose each scene's key cut, a movement preference and a detail from the action. This pass reads the shot plan and uses no cloud credits. The Studio verifies the quoted detail against the action and falls back to general composition guidance for unmatched phrases. The model can still choose an imperfect focus. Review the selected cuts before applying. **Use automatic plan** removes the model suggestions.

Use the checkboxes to include or exclude scenes or individual cuts. **Apply selected** changes camera and look fields together for future renders. Existing looks, approved opening cuts, kept takes and locked scenes are skipped. The Studio asks before displacing saved prompt wording. **Undo film pass** restores the latest batch when the affected scenes still match. No renders run during planning or saving.

## Phase 35 · Cinematic intelligence

Open **Studio → Direction → Advanced tools → Cinematic intelligence** and choose a scene. Select a cut in the framing strip or list. Taller bars indicate closer shots and wider bars indicate longer cuts. The turn is an estimate based on shared words between the declared turn, action and shot purpose. It stays unmarked when the match is weak. Undirected shots have no cuts to inspect.

The center shows the approved opening still or the latest draft. Later cuts share that preview with a reminder about timing. The palette and average luma come from a small copy of the verified image. Lighting checks compare similarly framed openings, skipping close inserts and resetting across time jumps. Subject color and intentional changes can also cause warnings.

**Ask local AI** uses the configured local model, the current fields, scene intent and nearby cuts. A verified opening still is included for the first cut when local vision is available. Later cuts use the plan alone. **Use idea** stages editable camera and appearance text. You can also type directly. **Save direction** applies all staged cuts in one scene to future renders and leaves existing media intact. **Undo last save** restores the previous fields if the scene's cuts still match. No automatic rendering or cloud request occurs.

## Phase 34 · Autonomous visual quality loop

Select a still version in **Studio → Direction → Advanced tools → Visual quality loop**. The panel compares that opening frame with up to four approved references. A close-up can show the exact design crop used for the check. The comparison runs on the configured local vision model and reuses a current review when available.

1. Choose **Check only** to inspect an unchecked frame without generating images. A clear finding includes the observation, the expected detail and a proposed edit when the subject is identifiable.
2. Select **1 draft** or **2 drafts** to authorize that many Ideogram edits for this run. The button below the panel shows the limit before you start. Studio edits the selected version using the relevant approved design. A second attempt can use the first draft only for the same subject and issue category.
3. Each correction is a new version. Studio asks the reviewer to check the original subject and expected detail again. An unrelated positive finding cannot clear that issue. A match, unclear result, changed issue, repeated image, updated source or exhausted budget ends the loop. **Stop after current step** prevents further edits. A submitted render can finish. Closing the window lets the job continue. Reopen the panel to see progress.
4. Choose **Open** to inspect the result in Studio. Compare it with the original and decide whether to approve it. The loop never replaces an approval or queues a clip. After a service restart, check Runs and any saved drafts before starting another loop.

Automatic editing covers visible wardrobe, construction, opening state and contact discrepancies linked to one character or prop. Scale issues, conflicting measurements, ambiguous subjects and missing input records require manual review. **No recorded input** means the old render lacks evidence for that reference, even if an approved design exists today. Use **Review references** to investigate. A match describes the reviewed evidence only. Check proportions, ownership and any details the reviewer did not address.

## Phase 33 · Visual continuity learning

Open **Studio → Direction → Advanced tools → Visual continuity learning**. Choose a still version. Feedback belongs to that version in the current film. The director uses recorded decisions locally, without training a model or starting a generation.

- **Save guidance** works on drafts and approvals. Choose a linked design and a trait such as **Wardrobe**, then describe what should remain consistent. For example, “Keep the yellow boots child-sized, with white socks visible above the rim.” Leaving the instruction empty uses a short reminder for that trait. Each still version holds one feedback record. Saving a different trait replaces the previous one for that version.
- **Prefer frame** gives an approved Studio frame priority when choosing compatible scene references. A scene master has higher priority. The director also favours approved edits and uses the number of approved shots that relied on a frame to break ties. It checks scene, cast, Library approvals and prop state before using a frame as an automatic scene reference.
- **Exclude frame** keeps the artwork and its approval, and removes that version from automatic matching. If the frame used an earlier scene reference, the director avoids that pairing on retries of this shot. Choose **Frame only** to rate the frame without teaching a trait.
- **Film history** shows approved stills, saved feedback and relevant visual rejections. Select **View** to open a source. **Forget** clears the selected version’s feedback. **Pause learning** stops learned ranking and instructions for the film. Explicit frame exclusions remain in effect.

Guidance applies from the selected shot forward within a continuous scene, for the matching approved design and directed state. Newer applicable versions take precedence for the same trait. A continuity pin takes precedence over learned traits. Check **Learned guidance** on the run card for its source. Studio adds reminders to automatically built Ideogram stills and supported clips starting from a still. Saved prompt wording is preserved.

When you reject a clip for face, shape, hands, colour or extra people, the next supported retry can include reminders for the two most frequent visual problems on the same opening still. Keeping a subsequent take or changing the opening stops those reminders. The director cannot guarantee a match in the rendered pixels. Review the result before approval.

## Phase 32 · Autonomous continuity director

Open **Studio → Direction → Advanced tools → Autonomous continuity director**. The **Director** filter lists shots with automatic adjustments or a proposed prop change. **Review** includes unresolved conflicts and blocked shots. Select **All shots** to check the rest of the film. The same adjustments run when building the default still plan, even if you have never opened this view.

### Changes made during planning

- When a close-up or reflection mentions distinctive footwear, the director compares the phrase with the full descriptions of the people in the shot. If only one matches and Ideogram has room, it keeps both full designs and adds the matching detail crop. A tie or missing description leaves the decision for review.
- For an upright pair holding hands or walking arm in arm, automatic blocking can bring them closer. With a tilted camera it preserves the projected heights. The director leaves manual blocking alone. For a rear view, a bag or suitcase explicitly held in one hand in the previous shot can follow that hand within the scene. Check hand contact and carried objects after rendering.
- The run card lists automatic adjustments. The plan uses local rules and approved images. It does not analyze new pixels, consume API credits or start a render.

### Preparing a changed prop

1. Select the affected shot. Check the proposed state against the action at the opening. **Prepare Library draft** creates a version in the same folder and opens the Library. This step saves the description only.
2. Select **Make this picture** to review the State recipe. Generate and approve the image when it matches the intended change. The original design remains available. If a draft already exists, **Open Library draft** reuses it.
3. Return to the director. **Link to** applies the approved version to that shot only. Check the new shot plan before rendering. If several versions match or a pin prevents switching, choose the correct version in the shot inspector. A changed project or missing source file requires a fresh check.

## Phase 31 · Predictive continuity

Open **Studio → Direction → Advanced tools → Predictive continuity**. The scan reads the current film and default shot plans locally. It leaves the film unchanged and starts no renders. Use **Review** to see flagged shots, then **Open shot** to inspect the shot or change direction.

- **References** shows approved Library versions and planned image order. Automatic Ideogram detail shots can pair a cropped detail with its owner's full design when space allows. An automatic collage can include a separate prop image. Required images and compatible scene references keep their slots. Check the individual run card after changing engines or overriding the shot plan.
- **Scale** compares Library heights at equal depth. Studio checks the guide when blocking is in use, the shot is wide and level, and the characters are upright with comparable foot positions. A relative deviation above 12% prompts review. Different depths and close-ups can still show the target proportion.
- **Props** shows the planned opening, exit and any recognized handoff. Select another appearance to compare shots. A state can carry across an insert in the same scene. A time jump, reflection or scene change breaks automatic carry. Check the directed state and any pinned design if the shot disagrees with the Library.
- **Before rendering**, review conflicts on the still or clip card. A changed pin, conflicting directed state, inconsistent handoff or large scale mismatch requires acknowledgement for that plan. A changed or missing reference file must be restored or replaced. Queued clips are checked before rendering starts.

The planner uses Library metadata, blocking and English wording. It cannot verify the pixels of a planned shot. State recognition covers common pairs such as open and closed, lit and unlit, and broken and intact. For ambiguous actions, specify who holds the prop at the opening and what changes by the end. Use visual and temporal review after generation.

## Phase 30 · Intelligent continuity repair

1. In **Director → Continuity → Temporal intelligence**, scan a kept take. Select a visual flag and choose **Investigate with AI**. When no matching flag is selected, the Studio opens the first finding. You can also review motion events from the finding menu.
2. The local reviewer compares earlier context, the flagged frame, relevant detail crops and the approved design when available. For a missed detection it checks the actual missing sample and the frames on either side. If multiple characters could own a detail, choose the correct approved design before starting. **Investigate all** checks the current take's findings in sequence, skipping ambiguous assignments. **Stop after check** finishes the current request.
3. Check what is visible. An uncertain opinion is labeled **Check manually**. Expand **Unverified model observation** only for context. A missed detection or an unlinked design cannot trigger an automatic repair suggestion. You can write your own retake plan. A clear mismatch may offer an editable **Draft retake**. Saving a retake plan does not start rendering.
4. For a suitable rigid prop, **Review tracked repair** opens the earlier and flagged crops in Repair. Confirm A shows the desired detail and B is the correct target. The suggested range extends up to 12 frames either side, stays within directed cuts and excludes a same-take reference. The timeline labels use zero-based source frames. Repair controls count from 1 at the trim start. **Generate preview** starts local Ideogram. Inspect the mask, adjust the blend and choose **Create draft take** only if the preview looks right. The original remains kept.
5. To evaluate another take, return to the original finding and choose **Compare with AI**. Repair drafts use the same source frame. Other takes align by elapsed trim time, so compare the action yourself. **Play both** opens synchronized playback. **Return to finding** returns to the selected pair. In Repair, **Compare at repair** also opens synchronized playback. Keeping a take is an explicit choice.

The Studio caches up to 512 opinions in `cache/temporal_repair`. Results depend on the scan, source versions, selected subject, direction, reviewer and candidate. New versions or trims can require a new investigation. Model observations can be inaccurate. Pay particular attention to occlusions, camera angle and planned changes in prop state.

## Phase 29 · Temporal intelligence

In **Director → Continuity**, select a shot with a kept take and open **Temporal intelligence**. Scans are local and start on request. The Studio uses the current trim of each kept source take, before export effects, grading or transitions.

1. Select **Scan take** or **Scan kept film**. The second option visits each kept shot in order. **Stop after shot** or closing the window leaves the current check running to completion. The shot menu shows visual flag counts as the batch progresses.
2. The Studio looks for people, faces, shirts and shoes on cast shots and up to three named props. Add an optional detail such as *yellow boot* or *lamp* and scan again. Exact search words matter. A generic search cannot assign ownership.
3. Choose a flag or thumbnail. The highlighted regions are detector suggestions. The height graph shows the selected region as a fraction of each sampled frame. Select a bar to follow the same track. A break can mean occlusion, a cut or a lost match.
4. **Inspect frame** opens Visual intelligence. Verify the selected design and region before asking the local reviewer for a second opinion. **Go to frame** seeks to the source frame. **Motion events** lists abrupt movement and holds separately from visual flags.

Motion analysis reads every frame. Grounding DINO finds regions in up to 24 samples per trim, including the first and last frames and both sides of directed cuts. DINOv2 compares crops. At a cut the Studio resets position, scale and movement history. It can show the previous kept shot’s last frame when the immediately adjacent shots share a scene and eligible approved subjects with unchanged state. Transitions such as time jumps reset this comparison.

Review flags are suggestions. For example, a sustained drop below 0.54 similarity to the start of a track can flag gradual change. A change of more than 20% in two tracked figures’ relative screen heights can flag a shift. Camera moves, perspective, pose and clothing folds can explain these differences. A detection gap does not prove a subject disappeared. Similarity does not verify identity. Brief changes between samples can be missed.

Reports are stored in the project's `cache/temporal` folder, up to 48 per project. Reopening the same scan uses its saved results. Changing the take, trim, relevant directions, model files or search invalidates the corresponding comparison. No clip is approved, altered or regenerated by this check.

## Phase 28 · Spatial intelligence

Open **Spatial intelligence** in the Studio Direction panel, on the Board or in Review scene. Before a still exists, the diagram shows the planned blocking. People are represented by height guides. A prop guide represents its longest dimension. Saved blocking takes priority. Automatic blocking brings a hand-holding pair within estimated arm reach in eligible wide shots with confirmed sizes.

1. Select the exact still version. Check the names and outlines. The automatic review can suggest two people when their screen sides are directed and two detectors agree. It assigns names by planned position. Correct swapped identities manually. For older shots, use **Find in frame** or drag a rectangle for each subject.
2. Include each person's head and feet, and the complete outline of a carried prop. Exclude shadows. Mark only subjects you want checked. **Hide marks** reveals the original.
3. Use **Placement and contact only** for inserts, partial figures, seated poses or ambiguous depth. The comparison can flag a visible gap between a holder and a prop or between two people meant to be linked. Overlapping boxes cannot establish a convincing grip.
4. Choose **Compare at equal depth** only for full standing figures and comparable props at the same camera distance. The Library sizes provide the target ratio. An umbrella's width is its open diameter. A folded umbrella is excluded from that measurement.
5. For a level camera and standing people on one flat surface, choose **Perspective · level floor**. Move the line to the vanishing horizon above all marked feet. The expected height ratio is the physical height ratio multiplied by the ratio of each person's foot distance below the horizon. Steps, camera tilt and hidden feet make this estimate unreliable.
6. **Check spacing** previews the result. A relative difference above 12% prompts a review. **Draft repair** prepares an edit with the linked design when available. It leaves the source intact.
7. **Save measurements** records this version's findings for the clip check. To remove an inaccurate flag, correct and save the boxes again or choose **Clear saved measurements**. Measurements live in the project's `cache/spatial` folder. Changing the guide, direction, sizes or version can invalidate them.

For adjoining shots in the same scene, the inspector checks explicit left/right directions and can overlay saved marks from the previous approved still. Confirm a deliberate crossing or camera reversal visually. A new scene, time jump or reflection can break the comparison.

## Automatic review in Phase 27

**Auto-check new stills in this film** is on by default. Change it in the Studio Direction panel or on the Board. The setting controls future local checks of generated stills and edited drafts. For existing pictures, select the version and choose **Check now**. Opening an old project does not start a batch review.

The Studio checks the image against up to four approved designs and the opening directions. For a footwear, hand or shoulder close-up or a prop with a planned state, it can enlarge one region when the detectors agree. **Inspect region** opens that box for further examination with the Phase 26 tools. A whole-frame check can still finish if no reliable region is found.

- **Looks consistent** describes the model's finding. Approval is separate.
- **Check manually** means the model could not establish a clear result. Compare the picture with the approved designs and check who owns the detail. If the change is intended, choose **Review → Mark intentional**.
- **Possible mismatch** can offer **Draft repair**. Inspect the instruction and linked references in Edit image. **Create edited draft** starts a separate render. The original version remains intact. Existing unsent edits are preserved.
- An outstanding check or unresolved finding appears on the clip card for that opening. Review the picture or tick **Continue with this opening despite the warning** for the current finding. A changed finding requires another decision. Unattended production pauses on warnings. The pre-existing autonomous production mode can still approve new pictures that pass all its checks.

If local inference fails, the image remains available. Check Ollama and retry. Automatic checks share the renderer's GPU and can take longer while it is busy. Results are stored outside the film manifest under `cache/still_review`. Project preferences and check status live under `cache/automatic`.

## Phase 26 tools

## Inspect an opening still

1. Open a shot in Studio. Choose **Review continuity → Review scene → Visual intelligence**.
2. Select the approved design. A linked shoulder or footwear detail uses the same reference crop as the shot. If the design is missing, check the Library approval and shot links. If a pinned design changed, review and relink it in Director → Continuity.
3. Enter a concrete object name such as **boot**, **shirt**, **umbrella** or **lamp**. Choose **Find detail**. Click a candidate and inspect the box. You can also drag a box on the picture.
4. Choose **Inspect shape**. Compare the selected crop with the reference. Hide the mask to judge fabric, lighting and colour. Choose **Review with AI** for a separate opinion about the selected box in the full frame. An eligible earlier approved still provides context when the design and state agree.
5. Check any discrepancy against the shot plan. A clear discrepancy can offer **Draft a repair**. Review the draft before rendering. Inspecting a detail never queues a render, changes a pin or approves a shot.

## Inspect a kept take

In **Director → Continuity**, choose a shot with a kept take. Pause on a frame and open **Visual intelligence**. Choose the design, select a region and press **Track detail**. Tracking starts inside the active trim and samples up to eight frames over two seconds. It stops before the next directed cut. Select a thumbnail to inspect its crop or use **Go to frame** to seek the player. To investigate a later sample with AI, jump to it and reopen the inspector.

A missing mask can indicate occlusion or tracking failure. A mask can also jump to a similar object. Check the surrounding footage, particularly around unscripted cuts and fast movement.

## Reading the evidence

- OWLv2 searches by words and by the approved reference image. Image search can return a region even when the object is absent. Grounding DINO searches independently by words. Overlap means the text boxes have at least 0.5 intersection over union. Each detector has its own scoring scale.
- SAM 2.1 outlines the selected region. DINOv2 compares the bounding crop with the design. Its cosine similarity ranges from −1 to 1. Different framing, lighting or a folded prop can lower the score. There is no automatic pass threshold.
- The local reviewer receives the actual frame, selected box, approved design and relevant direction. Inspect visual evidence before acting on a verdict. A model can confuse an isolated sleeve, a second person's clothing or an intentional change of state.
- Character height ratios come from the plan. Compare standing figures at equal depth. Perspective, kneeling and close-ups can make screen height misleading.

## Local installation

The desktop app uses the Studio service. Its offline worker reads the following folders under `ComfyUI/models/director_vision`.

| Folder | Source |
|---|---|
| `owlv2-base-patch16-ensemble` | [Google OWLv2](https://huggingface.co/google/owlv2-base-patch16-ensemble) |
| `grounding-dino-tiny` | [Grounding DINO Tiny](https://huggingface.co/IDEA-Research/grounding-dino-tiny) |
| `sam2.1-hiera-small` | [SAM 2.1 Small](https://huggingface.co/facebook/sam2.1-hiera-small) |
| `dinov2-small` | [DINOv2 Small](https://huggingface.co/facebook/dinov2-small) |

Keep the safetensors weights and matching processor, tokenizer and configuration files together. The local AI review uses the selected Ollama vision model, tested with `qwen3.5:9b`. The app does not download replacements or switch to a paid provider for these checks.

The worker uses the render service's Python environment. Administrators can override the interpreter with `ADS_VISION_PYTHON` or the model folder with `ADS_VISION_MODELS` before starting the service. Inference waits for user action and reports when the GPU is busy. The worker exits between requests. The project keeps up to 80 successful results, including image previews, in `cache/vision26`. They are separate from film approvals and rendered media.
