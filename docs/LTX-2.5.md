# LTX-2.5 in AI Director Studio

The default clip workflow uses the local LTX-2.5 22B distilled INT8 model. Preview samples once at 768 × 448 for a landscape film. Final starts at 640 × 352, upscales the latent by 2× and refines at 1280 × 704. Portrait projects swap those dimensions. Square projects use the longer edge on both axes.

## Set up

Use a recent ComfyUI with the built-in LTX-2.5 workflows, FFmpeg and ffprobe. In Model Center, check the LTX-2.5 pack. Access requires accepting the [model terms](https://huggingface.co/Lightricks/LTX-2.5). The [model manifest](../ads/model_packs.json) lists the five files and their checksums. Preview needs the transformer, Gemma encoder, video VAE and audio VAE. Final also needs the spatial upscaler. Restart the Studio backend and reopen Studio after updating the code.

## Plan a 20-second drive

1. Plan four shots in a 24 fps project. Use a motion join for the push toward the car.
2. Open S01 in Story and choose **Make the clip** to review the run card. Leave **LTX-2.5 · Preview** selected. Under **Shots in one generation**, choose **4 shots · S01 – S04**.
3. Review the combined prompt. You can paste a draft from **Ask Director** or edit it just for this run. Changing the range rebuilds the prompt. Changing quality keeps edits when the underlying wording is unchanged.
4. When ready to render, confirm **Generate 4 shots together**. This submits one job. Each shot receives a draft for review. Keep takes in film order so a continuation can follow its chosen source.

| Shot | Time | Camera and action | Edit |
| --- | --- | --- | --- |
| S01 | 0–6 s | Cockpit view approaching red chevrons | Opening |
| S02 | 6–12 s | Elevated side view, rear tires slide around the bend | Cut |
| S03 | 12–16 s | Push toward the coupe as it regains grip | Continue |
| S04 | 16–20 s | Low rear view, the coupe speeds away | Cut |

**Example prompt**

> Through the windshield of a white coupe, the chevrons grow larger on a wooded mountain road in Japan. The engine hums behind glass. Cut to a high, wide side view of the same coupe turning right past the chevrons. The rear wheels slide outward and the tires squeal. Without a cut, the camera moves closer from that height as the tires regain grip. Cut to a low rear view as the coupe accelerates away. The engine fades behind the trees.

Studio samples 481 frames for this plan, keeps 480 and splits the picture and soundtrack at 6, 12 and 16 seconds. Those file boundaries are exact. The model may place the visual edits earlier or later. Review the joins before keeping the takes. For frame-accurate changes of view, make the views separately and edit the cut.

## 3D reference video

Use **Ask Director → Tools → 3D reference video** on a planned film. Try “Build a 3D reference video for S01 through S04 and guide LTX-2.5.” Director reads the film order, subject, camera instructions, action and joins. Choose **Build & review 3D reference** to open the clip card and render the rehearsal locally. You can also choose a shot range on the LTX card, select **Video guidance**, then **Build 3D reference**.

Watch the silent preview before starting the model. The card lists the set, subject and timed cameras. For the drive above, use a cockpit mount, high tracking view, continuous push and fixed rear view. Edit the camera or action in the shot and reopen the card to replan. Changing only the LTX prompt affects the generated styling and action description, leaving the 3D path unchanged.

- **Cinematic** gives LTX more room to reinterpret surfaces and lighting. It uses four sampling steps starting at 0.963.
- **Close match** follows the proxy geometry more closely. It uses three steps starting at 0.909375.
- **Text or opening image** returns to the ordinary workflow.

Director suggests Close match for less than 10 seconds and Cinematic for longer selections. Name either mode in your request to override it. The model can still alter framing or introduce extra objects, particularly in Cinematic mode.

The worker needs OpenGL 3.3, NumPy, ModernGL, glcontext, FFmpeg with libx264 and ffprobe. Use the same Python environment as ComfyUI. The renderer builds a procedural coupe and mountain road or a simple figure or prop in a grove or studio. It supports a single primary subject and shared set per selection. It uses the film's shot directions and a bounded set of camera moves. Complex character performances, custom meshes and arbitrary Blender scenes need separate staging. Review framing, identity and contact in the output.

For a 20-second film the preview has 480 frames. The encoder receives 481 frames with the last frame repeated. Studio stores the preview, padded video and plan under the project's `media/previz` folder. It verifies both videos and stages the input by content hash. ComfyUI decodes the video and encodes it with the LTX video VAE. The resulting latent initializes the first sampling pass. Final adds spatial upscaling and refinement. LTX generates a new soundtrack from the prompt.

The guide replaces the opening image for this run. Start a continuation from its preceding shot in the same selection. Building the reference leaves approvals and existing takes unchanged. Confirm generation on the clip card to save new draft takes with the plan and reference identity in their provenance. The separate H3 motion control still supplies text cues only.

## Inputs and limits

- An approved first still guides the opening. With no approved still, the workflow uses text. Later stills in the group do not condition the sequence. A separate continuation uses the last visible frame of the previous kept take. It cannot inherit the original velocity or soundtrack.
- Native sequences start on the clip card. The queue handles independent clips. Automated production still works shot by shot. H3 reference banks, ending frames and legacy Blender takes cannot supply the LTX input. Use the built-in 3D reference mode to create a timed video.
- Studio pads to the model's 8n + 1 frame grid. The audio node limits each job to 1,000 sampled frames. Long sequences can use substantial memory. Try a shorter range or Preview first.
- Studio checks each returned part for size, frame count and audio before saving the group. If verification fails, check the original ComfyUI outputs and ffprobe. No partial group is added.

See the [Lightricks prompting guide](https://docs.ltx.io/open-source-model/usage-guides/prompting-guide) and [Studio filmmaking guide](Filmmaking.md).
