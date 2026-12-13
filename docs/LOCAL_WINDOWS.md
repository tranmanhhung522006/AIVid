# AIVid — Windows local quick start

## Download and run

1. Download the repository ZIP from the main branch, then extract it to a short
   writable path such as D:\AIVid (do not run scripts inside the ZIP). If updating
   an existing installation, back up data/ and runtime/ first.
2. Double-click Setup.bat. It detects the NVIDIA GPU and asks which engine you
   want. If Python is missing, it offers to install official Python 3.12 using
   Windows Package Manager. You can instead install Python 3.12 yourself.
3. Choose FramePack for a typical RTX 4050/4060 laptop, or ComfyUI + Wan for
   text-to-video on a stronger GPU. Choose editor-only to import existing clips
   without downloading an AI model. Confirm the downloads. The installer uses
   isolated .venv and runtime/ folders; it does not install a cloud service.
4. Double-click Start.bat. It launches the selected engine and the AIVid web UI
   on this computer. Do not close its console while generating. The first
   FramePack launch downloads model weights from Hugging Face (over 30 GB
   according to its upstream documentation); the model must finish loading before
   the engine check is green. See runtime/logs/framepack.log or wan.log.
5. Open http://127.0.0.1:8000/cinema/ if the browser did not open automatically.
   Create a project, import an approved character/scene image, add a shot and
   describe its movement. Start with 1–3 seconds and check the result.
6. Save the selected clips, add dialogue/music, review all shots, and export.
   The real MP4 and SRT are kept in data/cinema/<project-id>/exports/.
   Use the download link in the editor or copy the local files.

AIVid does not require an API key, Render, Neon, a paid GPU endpoint or credits.
An Internet connection is needed for the initial dependencies and models.
Inference is local. FramePack may check its model cache on startup; after the
complete cache is available, offline use depends on the upstream engine.
No private pictures are committed to GitHub or uploaded by the bundled pipeline.

## Components and limitations

The setup uses:
- FramePack official Windows portable CUDA 12.6 package and its official
  update.bat: https://github.com/lllyasviel/FramePack#installation
  This package is intended here for RTX 30/40 GPUs. RTX 50 drivers/PyTorch
  require a newer GPU-specific setup. FramePack is image-to-video, not
  text-to-video, and the integration uses the upstream Gradio API. If its API
  changes, generate from the upstream UI at http://127.0.0.1:7860 and import MP4.
- ComfyUI official NVIDIA portable packages: https://github.com/Comfy-Org/ComfyUI
  Wan 2.2 5B model sources: https://comfyanonymous.github.io/ComfyUI_examples/wan22/
  The three Wan files are checked against published SHA256 hashes. Release
  assets are verified by published byte size and SHA256 where provided.
  The built-in graph has no paid/partner nodes. ComfyUI auto-start disables
  custom nodes; owner-supplied custom graphs require a separately configured,
  trusted local ComfyUI instance.
- FFmpeg Essentials Windows binaries from https://www.gyan.dev/ffmpeg/builds/
  with the publisher's SHA256 checksum if FFmpeg/ffprobe are not already present.
- Standard Python packages from PyPI.

Review the upstream licenses before distribution or commercial use. The
installer is not a bundled, signed Windows executable and does not contain
third-party model weights. On a freshly installed Windows machine you may
need to approve the Python installation or update the NVIDIA driver yourself.
There is no claim that every NVIDIA GPU runs these models. A 6 GB GPU can
still be slow or run out of VRAM or system RAM. The installer recommends at
least 65 GiB free for a fresh FramePack installation and 45 GiB for Wan;
additional space is needed for your renders. Do not run both engines at once.

FramePack accepts a single start image. It does not directly lock several
independent faces. Wan's built-in graph also accepts one composed keyframe.
Use approved scene images and short shots. Identity, motion and lip-sync
are not guaranteed. Offline eSpeak is optional (install it separately if
you need synthesized narration); you can import recorded audio without it.
There is no automatic lip-sync model in this release.

## Troubleshooting and updates

- Double-click Diagnose.bat to see Python, GPU, available disk and engine choice.
- Re-run Setup.bat after a failed download; it keeps partially downloaded
  files and resumes when the server supports HTTP Range. If verification
  explicitly fails, move the indicated corrupt file away before retrying.
- If no local engine is detected, check runtime/logs/. FramePack's first
  model load takes time; use the Engine Check button when ready. An engine
  error is not a finished video.
- If you change engines, stop the current Start.bat console, rerun Setup.bat,
  choose the other engine, and start again. Keep your data/ folder.
- On a custom installation, use docs/CINEMA.md. Running run.sh on Linux
  uses separately installed engines. For Windows, run.bat delegates to Start.bat.
- Never expose these local development services to the Internet. Start.bat
  binds engines and the app to 127.0.0.1. Do not enable remote/share options.
- Backup data/ for projects, media, and films. Backup runtime/ if you want
  to preserve model weights and avoid downloading them again. Do not upload
  either directory to GitHub.

## Verification status

Automated tests exercise installer decisions, graph construction, local-only
API behavior, mocked generation and FFmpeg assembly. They are not a live
NVIDIA inference or full Windows download test. A successful short render on
your own GPU is the required final check before generating a long movie.
