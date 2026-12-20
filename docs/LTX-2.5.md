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

## Inputs and limits

- An approved first still guides the opening. With no approved still, the workflow uses text. Later stills in the group do not condition the sequence. A separate continuation uses the last visible frame of the previous kept take. It cannot inherit the original velocity or soundtrack.
- Native sequences start on the clip card. The queue handles independent clips. Automated production still works shot by shot. H3 reference banks, ending frames and direct 3D take inputs are unsupported in this LTX workflow.
- Studio pads to the model's 8n + 1 frame grid. The audio node limits each job to 1,000 sampled frames. Long sequences can use substantial memory. Try a shorter range or Preview first.
- Studio checks each returned part for size, frame count and audio before saving the group. If verification fails, check the original ComfyUI outputs and ffprobe. No partial group is added.

See the [Lightricks prompting guide](https://docs.ltx.io/open-source-model/usage-guides/prompting-guide) and [Studio filmmaking guide](Filmmaking.md).
