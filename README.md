# AI Director Studio

**[Download AI Director Studio v1.63.0 for Windows x64 (.exe)](https://github.com/itsmesarath/AI-Director-Studio/releases/download/v1.63.0/AI-Director-Studio-Setup-x64.exe)** · [Installation steps](#install-on-windows) · [Changelog](#changelog) · [SHA-256 checksum](https://github.com/itsmesarath/AI-Director-Studio/releases/download/v1.63.0/AI-Director-Studio-Setup-x64.exe.sha256)

Windows 10 or 11 (64-bit) · 12.6 MB web installer · Internet required · 23 GB free for setup, plus space for models

AI Director Studio is a local-first filmmaking workspace for **ComfyUI**. Turn a screenplay into a shot list, build a library of characters and sets, and carry approved frames from one shot into the next. Compare takes, inspect the references that produced them, then assemble the cut.

Studio defaults to **[LTX-2.5 Preview](docs/LTX-2.5.md)**. Select up to four consecutive shots for one native audio and video generation. Studio divides the result into draft takes at the planned times. Try the [20-second mountain drive](docs/Filmmaking.md#try-a-20-second-mountain-drive).

In **Ask Director**, try **“Build a 3D reference video for S01 through S04 and guide LTX-2.5.”** Studio plans the cameras, renders a local rehearsal and lets you watch it before generating the sequence. See [3D reference video](docs/LTX-2.5.md#3d-reference-video) for setup and limits.

You can also animate a scene directly in the browser with **AnimCode**. The starter scenes run without a GPU, model downloads, or an API key.

![AnimCode showing the Golden passage starter scene, an animated sailboat at sunset with its editable JavaScript and playback controls](docs/animcode-preview.png)

*Golden passage, one of the editable examples included in the [scene library](web/ads/animcode_scenes.js).*

[Try the preview](#try-the-preview) · [Install in ComfyUI](#install-in-comfyui) · [Build for Windows](#build-for-windows) · [Contribute](#development-and-tests)

## Install on Windows

**Updating an existing installation?** Let active jobs finish, close Studio and back up the entire **Data** folder. Run the new installer. When it shows **Manage your studio**, confirm the existing location, review the components and choose **Repair**. This replaces the runtime and keeps your projects and models.

**First installation**

1. **[Download the Windows installer](https://github.com/itsmesarath/AI-Director-Studio/releases/latest/download/AI-Director-Studio-Setup-x64.exe)** and open **AI-Director-Studio-Setup-x64.exe**. You can skip Git, Python and manual ComfyUI setup.
2. Choose an empty folder on a local drive. Leave **Include Ollama for local AI** selected if you want to run the local director. Review the download list, tick the consent box and click **Install**.
3. Choose **Open Studio** when installation finishes. The two local services can take a few minutes to start. You can reopen **AI Director Studio** from the Windows Start menu.
4. Choose **New project** to try the editor. For AI generation, open **Model Center** and install the models you want. Start with one task, such as still images or narration.

Setup needs .NET Framework 4.8 and downloads about **6.21 GB** with Ollama or **4.47 GB** without it. It may prompt for Microsoft WebView2 or Visual C++ runtimes. Allow additional space for models and projects. The LTX-2.5 pack needs about **39.71 GB** on top of setup. Review the [Lightricks model terms](https://huggingface.co/Lightricks/LTX-2.5) and request access before downloading the pack in Model Center. For GPU rendering, use a compatible NVIDIA card with an up-to-date driver.

> **The installer is unsigned.** Windows may display an unknown-publisher warning. Download from this project's [GitHub Releases](https://github.com/itsmesarath/AI-Director-Studio/releases/latest). To check the file, run the following command from your download folder in PowerShell and compare the result with the [published SHA-256](https://github.com/itsmesarath/AI-Director-Studio/releases/latest/download/AI-Director-Studio-Setup-x64.exe.sha256).

~~~powershell
Get-FileHash .\AI-Director-Studio-Setup-x64.exe -Algorithm SHA256
~~~

If a download is interrupted, retry in the same folder. The installed version uses local ports 18188 and 18189. **Studio maintenance** in the Start menu lets you stop the services or repair the installation. Back up the entire **Data** folder before moving or upgrading Studio.

## Changelog

### [v1.63.0](https://github.com/itsmesarath/AI-Director-Studio/releases/tag/v1.63.0)

- **3D reference video for LTX-2.5.** Ask Director to build a reference for one to four consecutive shots. Studio stages the subject, plans camera movement and renders a silent video for you to review before generation.
- **Two guidance modes.** Choose **Close match** to follow the 3D geometry more closely or **Cinematic** for more freedom with lighting and surfaces. The complete reference video guides the first LTX sampling pass.
- **Camera continuity.** A continuous push-in starts from the previous view. Guided prompts use the planned angle, and each draft records its reference and camera plan.
- **Safer imports.** Studio checks the reference before generation and keeps the input preview out of the generated takes.

[Windows ZIP with installer, checksum and guide](https://github.com/itsmesarath/AI-Director-Studio/releases/download/v1.63.0/AI-Director-Studio-1.63.0-Windows-x64.zip) · [Compare changes since v1.62.0](https://github.com/itsmesarath/AI-Director-Studio/compare/v1.62.0...v1.63.0)

### [v1.62.0](https://github.com/itsmesarath/AI-Director-Studio/releases/tag/v1.62.0)

- **LTX-2.5 is the default video model.** Start from text, an approved still or the last visible frame of a kept take. Choose Preview or Final with 2× spatial upscaling.
- **Native multi-shot video.** Open the first shot, choose **Make the clip** and select up to four consecutive shots under **Shots in one generation**. Edit the combined prompt before starting the job.
- **Draft takes and sound.** Studio splits the picture and soundtrack at the planned times and checks every part before importing the group. Review the joins because the model can place a camera cut early or late.
- **Film direction.** Track landmarks, exit poses, camera moves and timed action across shots. Ask Director now offers seven model-specific prompt profiles.
- **Model Center.** Install the LTX-2.5 model pack separately. Existing H3 workflows remain available with their own models.

[Windows ZIP with installer, checksum and guide](https://github.com/itsmesarath/AI-Director-Studio/releases/download/v1.62.0/AI-Director-Studio-1.62.0-Windows-x64.zip) · [Compare changes since v1.61.2](https://github.com/itsmesarath/AI-Director-Studio/compare/v1.61.2...v1.62.0)

### [v1.61.2](https://github.com/itsmesarath/AI-Director-Studio/releases/tag/v1.61.2)

- **Saving and recovery.** Studio rejects stale saves after a film moves or is replaced. Rapid saves keep separate backups, and interrupted log entries no longer hide the next event.
- **Media imports.** Concurrent imports reserve unique filenames. Failed copies no longer leave partial takes.
- **Project switching.** A slow response can no longer replace the selected film, mix run histories or show a completed job as still running.
- **Timeline.** Trims require whole frames. Motion joins respect the previous clip’s trim, and clips with no playable frames are flagged.
- **AnimCode.** Studio checks every generated drawing before importing a sequence, so a missing or damaged frame cannot leave half a sequence behind.
- **AI tools.** Style prompts respect the project aspect ratio. Model Center handles malformed Ollama replies, and image analysis supports newer Pillow versions.
- **Windows.** Desktop verification now catches a blank editor or a failed navigation.

[Windows ZIP with installer, checksum and guide](https://github.com/itsmesarath/AI-Director-Studio/releases/download/v1.61.2/AI-Director-Studio-1.61.2-Windows-x64.zip) · [Compare changes since v1.61.1](https://github.com/itsmesarath/AI-Director-Studio/compare/v1.61.1...v1.61.2)

### [v1.61.1](https://github.com/itsmesarath/AI-Director-Studio/releases/tag/v1.61.1)

First public Windows installer with the desktop editor, local production services and AnimCode starter scenes.

## What you can do

| Workspace | What to try |
| --- | --- |
| **Story** | Paste a script and break it into scenes and timed shots. Start with the rule-based planner or configure a local director model. |
| **Library** | Create or import character, location and prop references. Approve a version, reuse it across shots and see which shots need review when it changes. |
| **Board** | Arrange subjects in a frame, choose camera positions and check the actual reference crops before rendering a still or clip. |
| **Studio** | Compare drafts with approved work, inspect the inputs used for a take, and request a targeted image edit. Selecting a draft and approving it are separate actions. |
| **Director** | Review continuity across the sequence, plan camera movement, and inspect pending production jobs. Optional tools include Blender staging and visual checks. |
| **Cut** | Arrange and trim takes, review transitions, work with sound, and export a local cut with FFmpeg. |
| **AnimCode** | Edit JavaScript, layer artwork, keyframe camera moves and export a silent MP4. Use a starter scene or bring in approved project images. |

## Try the preview

Use this route to explore the editor, test the shot planner or work with the included animations. The preview runs the Studio web interface and project API with **simulated AI and generation services**. It saves real project files in the folder you choose. Its model status, AI responses and simulated renders are for testing.

The following commands use Git and Python 3.12. Run them in PowerShell.

~~~powershell
git clone https://github.com/itsmesarath/AI-Director-Studio.git
cd AI-Director-Studio
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-preview.txt
.\.venv\Scripts\python.exe tools/ads_dev/serve.py --root ./demo-projects
~~~

On macOS or Linux, use `.venv/bin/python` in place of the Windows virtual environment executable. Windows is the primary development platform.

Open [127.0.0.1:8195](http://127.0.0.1:8195/). Choose **New project**, give it a name, select **Landscape · 16:9**, then choose **Create project**. Open **AnimCode** or press **5** outside a text field. Play *Golden passage*, pause on a frame, then change the sun position in the code and press **Run**. Use **Save copy** to keep your version.

For a first storyboard, open **Story**, paste this short script and choose **Plan shots**.

~~~text
EXT. HARBOR - SUNSET

A small sailboat crosses the harbor. A red lantern swings from its mast.

EXT. PIER - SUNSET

MIRA raises a matching lantern. The boat turns toward the pier.
~~~

Look for the two locations in **Library**. Reuse the lantern reference in both scenes, then inspect the framing in **Board**. For real image and video generation, use the ComfyUI installation below.

Stop the preview with **Ctrl+C**. Reuse the same `--root` to reopen your projects. Choose a different port with `--port 8196` if needed.

## Install in ComfyUI

Start with a working local [ComfyUI](https://github.com/Comfy-Org/ComfyUI) installation. Run these commands **from the directory containing ComfyUI's main.py**.

~~~powershell
git clone https://github.com/itsmesarath/AI-Director-Studio.git custom_nodes/ComfyUI-ContinuityStudio
~~~

1. Restart ComfyUI with your usual launcher. The repository root is the custom node. Keep only one copy of this pack in `custom_nodes` to avoid duplicate routes.
2. Open [AI Director Studio](http://127.0.0.1:8188/?ads=1) or click **AI Director Studio** in ComfyUI. Adjust the port if your instance uses another one.
3. Create a project and try **Plan shots** first. Then open **Model Center** to inspect the available model packages, download sizes and terms. Install only what you need.
4. Approve a character or set reference, render a draft still and inspect the result before starting a longer sequence. A successful model download alone does not verify that all required ComfyUI nodes are available.

The source includes the original Continuity Studio nodes, the rebuilt AI Director Studio interface and [example ComfyUI graphs](example_workflows/). Existing users should back up their projects and test this checkout in a separate ComfyUI installation before replacing an older node pack.

### Optional production components

| Goal | Setup |
| --- | --- |
| Local writing and direction | Run [Ollama](https://ollama.com/) on `127.0.0.1:11434` and select an installed model in Studio. Advanced features may need a vision-capable model. |
| Ideogram stills and edits | Use a separate ComfyUI instance with Ideogram 4.6 support on port **8189**. See the [required filenames](engines_image/ideogram_46_dev.json). Set `CS_IDEOGRAM_URL` to override the service address and `ADS_IDEOGRAM_MODELS` for its model folder. |
| LTX-2.5 video | Choose the LTX-2.5 pack in Model Center. Use a ComfyUI version with native LTX-2.5 nodes and install FFmpeg with ffprobe. See [the multi-shot guide](docs/LTX-2.5.md). |
| Legacy H3 video | Use the main ComfyUI instance with the matching H3 model files. The pi-H3 workflow also uses ComfyUI-piFlow and compatible Spark H3 nodes. Check [the graph builder](ads/clipgraph.py) and [model manifest](ads/model_packs.json) for exact dependencies. |
| Video and audio export | Install [FFmpeg](https://ffmpeg.org/) with `ffprobe` beside it. Add the directory to `PATH` or set `ADS_FFMPEG` to the full executable path. |
| 3D and vision tools | Blender Stage needs Blender. Tidelands and LTX 3D reference video use ModernGL and glcontext in the worker's Python environment. Depth, segmentation, character analysis and narration use separate packages. |
| Cloud assistance | Optional provider integrations use your own accounts. Check the selected model, what material will be sent and any usage charges before approving a request. |

The development setup used ComfyUI 0.45 for the main service and 0.48 for the separate Ideogram service. These are reference versions. Engine compatibility, VRAM and disk needs depend on the selected models, resolution and installed nodes. Several optional workers and the [example Windows launchers](launchers/) assume a specific Windows folder layout. Review those paths before use.

## Build for Windows

The optional WinForms shell uses the .NET 10 SDK, the x64 .NET Desktop Runtime and Microsoft Edge WebView2. Start the main ComfyUI service on port **8188** first. Run from the repository root in PowerShell.

~~~powershell
dotnet restore DirectorDesktop/Director.csproj
dotnet publish DirectorDesktop/Director.csproj -c Release --no-restore -o "./AI Director Studio"
& "./AI Director Studio/AI Director Studio.exe"
~~~

The build copies the web interface into the output directory. Rebuild after changing the interface and restart ComfyUI after changing Python code. Closing the window leaves the backend and queued work running.

For the ready-to-run Windows installer, see [Releases](https://github.com/itsmesarath/AI-Director-Studio/releases/latest). The [installer scripts](DirectorDesktop/Installer/) are for maintainers with a separate packaging workspace, third-party node sources, wheels, headers and runtime files. Pass the packaging workspace to the build script with `-DependenciesRoot`. The desktop build above works independently of that packaging step.

## Projects and privacy

- On Windows, the installer keeps projects in `Data/video/user/default/ai_director_studio/projects/` under your installation folder.
- The preview stores data under `--root`. The ComfyUI installation normally stores projects under `ComfyUI/user/default/ai_director_studio/projects/`. Older Continuity Studio files live separately in `user/default/continuity_studio/`.
- Back up whole project folders, including media and version records. Keep projects, provider settings, authorization records and model weights outside Git.
- Run the services on a trusted local machine. Keep the ports private. Only run AnimCode scripts and custom nodes you trust.
- The source and installer exclude model weights, API keys, personal model permissions and production films.

## Guides

- [Film planning, directing and continuity](docs/Filmmaking.md) · Includes a 20-second mountain drive to try in Story
- [AnimCode and keyframes](docs/AnimCode.md) · [Blender Stage](docs/Blender-Stage.md) · [Cinematic rendering](docs/Cinematic-Render.md)
- [Character Studio](docs/Character-Studio.md) · [Multi-view cast](docs/Multi-view-Cast.md) · [Character identity](docs/character-identity.md)
- [Set Studio](docs/SET_STUDIO.md) · [Cross-shot memory](docs/cross-shot-memory.md) · [Visual development](docs/visual-development.md)

## Development and tests

The Python backend is in [ads/](ads/), with HTTP routes in [web_routes.py](ads/web_routes.py). The browser loads [web/ads/main.js](web/ads/main.js) directly as a JavaScript module. The [desktop shell](DirectorDesktop/) uses the same interface. The root `cs_*.py` modules and [web/cs/](web/cs/) serve the earlier Continuity Studio workflow.

Use the preview environment and Node.js 24 for the included tests. FFmpeg and ffprobe are needed for media tests. Run Python tests from the tests directory so pytest does not import the ComfyUI entry point.

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
cd tests
..\.venv\Scripts\python.exe -m pytest -c pytest.ini . -q
cd ..
node --test "tests/*.test.mjs" "tests/js/*.test.mjs"
~~~

Contributions are welcome. For a bug report, include the mode you used, operating system, versions and a minimal reproduction with dummy media. Remove keys, local paths and project content from logs. For a pull request, describe the user-facing change, add a focused test and note any model or hardware requirements.

## License and credits

Original AI Director Studio code is released under the [GNU General Public License, version 3](LICENSE) (GPL-3.0-only). Third-party materials retain their own licenses. See [NOTICE](NOTICE) for credits, including the Visual Skills material adapted from Serge Shima under CC BY 4.0, [screenplay-tools](vendor/screenplay_tools/LICENSE) and the [Depth Anything 3 inference code](ads/vendor/README.md).

Model weights, external services and separate node packs have their own terms. Check the upstream model or service before using it or distributing outputs.
