# AIVid Cinematic Studio (local preview)

This adds true text-to-video and image-to-video generation to the existing
animation editor, using your own ComfyUI GPU. It is NOT a new hosted inference
service. No paid API, no automatic model download, no upload of your pictures
to Neon, no credits. Compute, electricity, storage and model license terms still
apply. This branch has no verified GPU benchmark or identity guarantee.

## Start here (Windows)

For automated setup use [Setup.bat and Start.bat](LOCAL_WINDOWS.md). The following is the manual setup path.

1. Install FFmpeg (both ffmpeg and ffprobe on PATH). Install eSpeak NG only if
   you want offline narration. Keep your existing Python 3.11+ AIVid setup.
2. Install a trusted ComfyUI distribution from https://github.com/Comfy-Org/ComfyUI
   following its own GPU-specific setup. Run it locally at 127.0.0.1:8188.
   Do not enable public listen, remote tunnels, API/partner nodes or untrusted
   custom nodes. No keys are required by the bundled graph.
3. Download the following official model files following
   https://comfyanonymous.github.io/ComfyUI_examples/wan22/ :
   - diffusion_models/wan2.2_ti2v_5B_fp16.safetensors
   - text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors
   - vae/wan2.2_vae.safetensors
   The paths are relative to ComfyUI/models. These are large files. A recent
   ComfyUI with the native Wan22ImageToVideoLatent, CreateVideo and SaveVideo
   nodes is required. Start ComfyUI, test its official 5B video example first.
4. For a manual Windows installation, run .venv\Scripts\python.exe launch_local.py (or run.sh on Linux/macOS) after setting up AIVid's virtual environment. The local launcher clears cloud database/API variables for this process, disables proxy headers, and opens
   http://127.0.0.1:8000/cinema/ and click the engine check. The page reports
   connectivity, model filenames and reported GPU memory, not proof of available
   inference memory. Optional environment AIVID_COMFY_PORT changes the loopback port.
5. Create a project. Upload one reference image per person, or an approved
   composed scene keyframe containing the people in the desired positions.
   Add a shot, choose a start image (or leave blank for text-to-video), enter a
   motion prompt, set duration 1–8s and generate. Start with 1–3s draft and
   test faces before generating a whole movie. The built-in graph uses 24fps,
   4n+1 frames, and 640x384 draft (or 1280x704 HD).
6. Watch ComfyUI for detailed GPU progress. AIVid polls job status, retrieves
   the generated video, stores an H.264 MP4 in the local library, and selects
   it as the shot's latest take. Older takes remain selectable. Do not submit
   duplicates if a job is interrupted: check ComfyUI history first.
7. Review each clip and select the good take, rearrange the timeline, add
   captions and an optional local music track. Export creates a real 720p
   24fps MP4 with an optional soft subtitle track plus SRT. Audio in the source
   clips is retained unless you select offline eSpeak narration. A dialogue
   longer than its video fails clearly instead of stretching the image. This
   is not automatic lip-sync. You can import a per-shot dialogue recording
   instead. Upload a pre-lip-synced video to preserve its mouth movements.

## A low-VRAM laptop

A 6–8 GB laptop may run out of VRAM with the full Wan 2.2 5B weights, even at
draft resolution. Try ComfyUI's documented low-VRAM settings and a 1-second
test. Do not buy anything based on this app's status check alone.
For NVIDIA RTX laptops, the official FramePack project
https://github.com/lllyasviel/FramePack documents a 6 GB minimum. It has its own
desktop UI and needs substantial system RAM, disk space and time. For experimental direct integration install the optional client:

    .venv\Scripts\python.exe -m pip install -r requirements-cinema.txt

Start official FramePack demo_gradio.py with --server 127.0.0.1 --port 7860,
without --share. In AIVid select FramePack, choose a starting image, and
generate. The adapter checks the official 13-input /process signature.
AIVID_FRAMEPACK_PORT can choose another loopback port. FramePack determines
its native resolution from the image; the final export normalizes to 24fps.
If the API is incompatible, use FramePack's own UI and import the MP4.
Do not run two GPU engines simultaneously on a low-VRAM machine. Multiple
people in one video and consistency across shots remain hard; review every
take, avoid changing reference angles unnecessarily, and use approved
keyframes, short shots and the same clothing.

## Advanced: configurable local ComfyUI graph

Set the environment variable AIVID_CINEMA_WORKFLOW to the absolute path of a
trusted ComfyUI **API-format** JSON graph (not the editor UI workflow). This
is an owner-only file, never a web upload. Start AIVid after setting it.
In the graph, replace exact input values with the following quoted markers.
For numeric inputs, the adapter substitutes a real integer.

- __AIVID_PROMPT__ (required), __AIVID_NEGATIVE__
- __AIVID_START__ (optional uploaded keyframe)
- __AIVID_REF_1__ through __AIVID_REF_8__ (additional images, ordered by selected
  media list; the graph must actually contain the corresponding inputs)
- __AIVID_SEED__, __AIVID_STEPS__, __AIVID_WIDTH__, __AIVID_HEIGHT__
- __AIVID_SECONDS__, __AIVID_FRAMES__ (24fps * seconds + 1),
  __AIVID_FPS__, __AIVID_PREFIX__

The graph must return a saved video via a compatible output node (e.g. native
SaveVideo). Use only locally executing, trusted nodes. If your graph needs
other parameter types or video/audio inputs, it must be adapted explicitly;
the app cannot add identity control or lip-sync to a model that lacks those
features. A marker is a full string value, not interpolated text. Test the
graph in ComfyUI before connecting AIVid. For API routes see
https://docs.comfy.org/development/comfyui-server/comms_routes .

## Storage and limits

- Local-only routes, excluded from production. Existing Render and Neon
  features remain unchanged. The app and ComfyUI must remain loopback-only.
- All project manifests, uploaded images, generated takes and exports are
  stored beneath STUDIO_DATA/cinema (default data/cinema). Media is not in
  PostgreSQL. Back up the entire cinema folder. Do not commit personal
  photos or project data to this public repository.
- 120 shots/project, up to 30 minutes of actual film, 64 MB per manual
  upload and 512 MB per generated clip download. Film length is the sum
  of actual clips, not a promise of arbitrary-length single generation.
- One generation/export at a time. Generate one shot or explicitly queue
  missing shots in timeline order. The batch stops on its first failure and
  keeps successful takes. No automatic retries. Test one shot first.
  AIVid restart marks interrupted jobs; an already queued ComfyUI prompt
  may continue in ComfyUI. Import the result manually if necessary.
- The local library intentionally keeps previous takes and exports.
  Close AIVid before deleting unwanted local project folders.
- AIVid does not verify model licenses or user likeness permissions. Only
  use images and recordings you have permission to use and label fictional
  depictions appropriately.

## Test

Run python -m pytest -q and node --check cinema_ui/app.js. Unit tests exercise
the local graph, validation, storage and export preconditions without GPU.
A real 1–3 second video test on your GPU is required before bulk rendering.

## Where videos are saved

Finished movies are retained at `data/cinema/<project-id>/exports/<export-id>/film.mp4`, with `film.srt` next to them, and are downloadable in the project's export history. Source images, audio and takes are retained in `media/`. These local cinematic exports are not part of the legacy temporary export janitor. Set `STUDIO_DATA` before launching to choose a different drive. Never commit the project folders to GitHub.
