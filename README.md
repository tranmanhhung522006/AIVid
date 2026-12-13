# AIVid — Animation + Local Cinematic Studio

**Recommended: Windows local setup.** Download and extract the repository ZIP, double-click `Setup.bat` once, then double-click `Start.bat` whenever you want to use AIVid. [Windows setup guide](docs/LOCAL_WINDOWS.md). On Linux/macOS use `run.sh` with a separately installed engine. No Neon, Render, or API key is needed. Video assets and completed films remain on your drive under `data/cinema`. See [Cinematic Studio setup](docs/CINEMA.md). Legacy cloud animation deployment remains optional.

## Legacy optional deployment (not needed for local AI video)

### Deploy Render + Neon
1. Create a Neon PostgreSQL project and copy its connection string (TLS `sslmode=require`).
2. Upload this source tree to GitHub (keep all files at the repository root). Create a Render Blueprint from the repository. Enter `DATABASE_URL`. Render generates `STUDIO_PASSWORD`; retrieve it from Environment. Use username `admin` over HTTPS.
3. Optional AI script generation: set `OPENAI_API_KEY` and `OPENAI_MODEL` (Chat Completions JSON mode). Optional paid TTS: set `OPENAI_TTS_MODEL` and `OPENAI_TTS_VOICE` (default `alloy`). The latter uses the same API key. No paid API calls occur unless explicitly requested; the TTS choice must be selected before rendering.
4. Verify `/health`, save/reload a storyboard and archive a snapshot. Render an approved short sample and download the MP4/SRT/PNG/JSON.

## Features
- Single-owner private workspace; HTTP Basic authentication required in production.
- Editable original character storyboard, motion presets: still, gentle bounce/blink, stylized walk and wave. 12 unique animation frames/sec encoded at 24 fps. Not full rig animation or AI video generation.
- Landscape 16:9 and portrait 9:16; preview 960×540 or 540×960. Local HD 1280×720 or 720×1280.
- Local eSpeak NG speech by default; optional OpenAI speech (paid, not live-tested). Narration can extend a scene beyond its requested duration. Separate SRT subtitle track.
- Archive up to 100 independent episode snapshots in Neon; preserves legacy single working draft. JSON import/export. No video bytes stored in Neon.
- Cloud cap: 8 scenes, 1,200 narration characters, 90 seconds both planned and actual (actual checked after speech generation), preview resolution only. Local cap: 20 scenes, 10 minutes actual. Render one job at a time. FFmpeg scene watchdog 180 seconds. One temporary export at a time. Preview on demand; download any desired files, verify they are saved, then confirm deletion, or explicitly discard. New renders are blocked until the previous export is deleted or expires. Render's filesystem is ephemeral. No persistent render queue or automatic publishing.

## Run locally
Install Python 3.11+, FFmpeg and eSpeak NG (available in PATH). Run `run.bat` on Windows or `bash run.sh` on Linux/macOS. Open http://127.0.0.1:8000. Without DATABASE_URL, the draft and snapshots persist in local data/. For local-only mode, STUDIO_PASSWORD is optional. Never expose an unauthenticated local server publicly.

## Test
`pip install -r requirements.txt pytest httpx`
`python -m pytest -q`
`node --check static/app.js` (optional JS syntax check)

## Publishing
Human review of each episode and commercial rights is required. Review the actual exported video and label child-directed YouTube videos appropriately. This is a preview-quality prototype; no guarantee of YouTube monetization. No YouTube integration, AI image generation, lip sync, persistent cloud video storage or real Render/Neon deployment test yet.

## Free-tier temporary exports
- No MP4, PNG, SRT, audio, or binary blobs in Neon. Only validated JSON drafts and explicitly archived episode snapshots. Unchanged draft saves skip the PostgreSQL update.
- Files are held under STUDIO_DATA/exports/<job-id>. All intermediate files are scoped to the job folder and removed after rendering. No permanent video library. On upgrade/startup **all previous export folders are removed**, including local exports; copy any old videos before upgrading. Saved project and episode JSON are untouched.
- EXPORT_TTL_SECONDS defaults to 1800 (30 minutes, clamped to 60–3600). Expiry is checked every 15 seconds while running and on API access; in-flight responses are allowed to finish before removal. Closing a browser does not immediately delete files. Render restarts may remove files sooner.
- Preview uses inline MP4 with byte-range support; video preloading is disabled. Downloads use attachments. Browser cannot verify that a file was saved to the device: explicitly confirm after checking your files. Deletion never deletes local downloads or saved storyboards.
- Cloud encoding limits bitrate (1.5 Mbps video target ceiling, 96 kbps audio); actual size varies. One render at a time. Job polling every 3 seconds only during rendering (and briefly during expiry cleanup); no database polling. AI generation and paid TTS remain opt-in.
- Do not use persistent disks for cloud exports. This design reduces storage and repeated database writes, but render CPU, memory, network egress, Neon connections and any paid API use still count. No live Render/Neon usage measurement yet.
