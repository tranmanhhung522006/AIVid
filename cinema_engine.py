"""Local ComfyUI video backend and deterministic FFmpeg film assembly.

No cloud generation, API keys or automatic model downloads. The built-in graph
uses native ComfyUI Wan 2.2 TI2V 5B nodes. Custom API graphs are owner-configured.
"""
from __future__ import annotations
import copy
import json
import os
import re
import shutil
import subprocess
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

MAX_MEDIA = 512 * 1024 * 1024
MODEL = "wan2.2_ti2v_5B_fp16.safetensors"
ENCODER = "umt5_xxl_fp8_e4m3fn_scaled.safetensors"
VAE = "wan2.2_vae.safetensors"
NEGATIVE = "blurry, flicker, distorted faces, duplicate people, broken hands, watermark, text, still image"
VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".webm"}
SIZES = {"draft": (640, 384), "portrait": (384, 640), "hd": (1280, 704)}

def new_id():
    return uuid.uuid4().hex

def check_id(value):
    if not isinstance(value, str) or not re.fullmatch("[a-f0-9]{32}", value):
        raise ValueError("Invalid identifier")
    return value

def ff(args, timeout=600):
    exe = shutil.which(args[0])
    if not exe:
        raise RuntimeError("Install " + args[0] + " and add it to PATH.")
    result = subprocess.run([exe, *map(str, args[1:])], capture_output=True,
                            timeout=timeout, check=False)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace")[-2000:] or "Media command failed")
    return result.stdout

def probe(path):
    info = json.loads(ff(["ffprobe", "-v", "error", "-show_streams",
                          "-show_format", "-of", "json", path], 60))
    duration = float(info.get("format", {}).get("duration", 0))
    if not 0 < duration <= 1800:
        raise ValueError("Invalid media duration; maximum 30 minutes.")
    return {"duration": duration,
            "video": any(s.get("codec_type") == "video" for s in info["streams"]),
            "audio": any(s.get("codec_type") == "audio" for s in info["streams"])}

def wan_graph(shot, start_image=None, prefix="aivid/shot"):
    w, h = SIZES[shot["size"]]
    frames = shot["seconds"] * 24 + 1
    def node(kind, **inputs):
        return {"class_type": kind, "inputs": inputs}
    graph = {
        "1": node("UNETLoader", unet_name=MODEL, weight_dtype="default"),
        "2": node("CLIPLoader", clip_name=ENCODER, type="wan", device="default"),
        "3": node("VAELoader", vae_name=VAE),
        "4": node("CLIPTextEncode", clip=["2", 0], text=shot["prompt"]),
        "5": node("CLIPTextEncode", clip=["2", 0], text=shot["negative"] or NEGATIVE),
        "6": node("Wan22ImageToVideoLatent", vae=["3", 0], width=w, height=h,
                  length=frames, batch_size=1),
        "7": node("ModelSamplingSD3", model=["1", 0], shift=8.0),
        "8": node("KSampler", model=["7", 0], seed=shot["seed"], steps=shot["steps"],
                  cfg=5.0, sampler_name="uni_pc", scheduler="simple", denoise=1.0,
                  positive=["4", 0], negative=["5", 0], latent_image=["6", 0]),
        "9": node("VAEDecode", samples=["8", 0], vae=["3", 0]),
        "10": node("CreateVideo", images=["9", 0], fps=24.0),
        "11": node("SaveVideo", video=["10", 0], filename_prefix=prefix,
                   format="mp4", codec="h264"),
    }
    if start_image:
        graph["12"] = node("LoadImage", image=start_image)
        graph["6"]["inputs"]["start_image"] = ["12", 0]
    return graph

def custom_graph(template, shot, start_image, refs, prefix):
    """Owner-supplied API-format graph with exact scalar placeholders."""
    if not isinstance(template, dict) or not template or any(
        not isinstance(n, dict) or not isinstance(n.get("class_type"), str)
        or not isinstance(n.get("inputs"), dict) for n in template.values()
    ):
        raise ValueError("Use ComfyUI Save (API Format), not a UI workflow.")
    w, h = SIZES[shot["size"]]
    values = {"__AIVID_PROMPT__": shot["prompt"],
              "__AIVID_NEGATIVE__": shot["negative"] or NEGATIVE,
              "__AIVID_SEED__": shot["seed"], "__AIVID_STEPS__": shot["steps"],
              "__AIVID_WIDTH__": w, "__AIVID_HEIGHT__": h,
              "__AIVID_FRAMES__": shot["seconds"] * 24 + 1,
              "__AIVID_SECONDS__": shot["seconds"], "__AIVID_FPS__": 24,
              "__AIVID_PREFIX__": prefix, "__AIVID_START__": start_image}
    values.update({f"__AIVID_REF_{i+1}__": value for i, value in enumerate(refs)})
    used = set()
    def replace(v):
        if isinstance(v, str) and v.startswith("__AIVID_"):
            if v not in values or values[v] is None:
                raise ValueError("Missing workflow input: " + v)
            used.add(v)
            return values[v]
        if isinstance(v, dict):
            return {k: replace(x) for k, x in v.items()}
        if isinstance(v, list):
            return [replace(x) for x in v]
        return v
    graph = replace(copy.deepcopy(template))
    if "__AIVID_PROMPT__" not in used:
        raise ValueError("Custom graph must contain __AIVID_PROMPT__.")
    if start_image and "__AIVID_START__" not in used:
        raise ValueError("Custom graph does not consume the selected start image.")
    if any(f"__AIVID_REF_{i+1}__" not in used for i in range(len(refs))):
        raise ValueError("Custom graph does not consume all selected references.")
    return graph

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

class Comfy:
    def __init__(self):
        port = int(os.getenv("AIVID_COMFY_PORT", "8188"))
        if not 1 <= port <= 65535:
            raise ValueError("Invalid ComfyUI port")
        self.base = f"http://127.0.0.1:{port}"
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, route, payload=None, *, data=None, content_type="application/json", timeout=30):
        if payload is not None:
            data = json.dumps(payload).encode()
        req = urllib.request.Request(self.base + route, data=data,
                                     headers={"Content-Type": content_type} if data is not None else {})
        try:
            with self.opener.open(req, timeout=timeout) as response:
                raw = response.read(8 * 1024 * 1024 + 1)
            if len(raw) > 8 * 1024 * 1024:
                raise RuntimeError("ComfyUI response too large.")
            return json.loads(raw)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"ComfyUI HTTP {exc.code}: " +
                               exc.read(4000).decode(errors="replace")) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise RuntimeError("Cannot reach local ComfyUI: " + str(exc)) from exc

    def upload(self, path):
        boundary = "aivid" + new_id()
        name = "aivid_" + new_id() + ".png"
        data = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; filename=\"{name}\"\r\n"
            "Content-Type: image/png\r\n\r\n"
        ).encode() + path.read_bytes() + (
            f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"type\"\r\n\r\n"
            f"input\r\n--{boundary}--\r\n"
        ).encode()
        out = self.request("/upload/image", data=data,
                           content_type="multipart/form-data; boundary=" + boundary)
        return (out.get("subfolder", "").strip("/") + "/" + out["name"]).lstrip("/")

    def submit(self, graph):
        info = self.request("/prompt", {"prompt": graph, "client_id": new_id()})
        if not info.get("prompt_id"):
            raise RuntimeError("ComfyUI rejected the graph: " + str(info)[:2000])
        return str(info["prompt_id"])

    def wait(self, prompt_id, progress=lambda _msg: None):
        deadline = time.monotonic() + 12 * 3600
        misses = 0
        while time.monotonic() < deadline:
            try:
                item = self.request("/history/" + urllib.parse.quote(prompt_id, safe="")).get(prompt_id)
                if item:
                    status = item.get("status", {})
                    if status.get("status_str") == "error":
                        raise ValueError("GPU workflow failed: " + str(status.get("messages"))[-1800:])
                    outputs = item.get("outputs", {})
                    videos = [v for output in outputs.values() if isinstance(output, dict)
                              for group in output.values() if isinstance(group, list)
                              for v in group if isinstance(v, dict)
                              and v.get("type", "output") == "output"
                              and Path(str(v.get("filename", ""))).suffix.lower() in VIDEO_SUFFIXES]
                    if videos:
                        return videos[0]
                    if status.get("completed"):
                        raise ValueError("Workflow completed without a saved video. Add SaveVideo.")
                misses = 0
            except RuntimeError:
                misses += 1
                if misses > 20:
                    raise
            progress("Waiting for GPU; see ComfyUI for node-level progress.")
            time.sleep(3)
        raise TimeoutError("GPU wait exceeded 12 hours. Check ComfyUI history before retrying.")

    def download(self, output, dest):
        query = urllib.parse.urlencode({"filename": output["filename"],
            "subfolder": output.get("subfolder", ""), "type": "output"})
        temp = dest.with_suffix(".partial")
        try:
            with self.opener.open(self.base + "/view?" + query, timeout=120) as src, temp.open("wb") as dst:
                total = 0
                while block := src.read(1024 * 1024):
                    total += len(block)
                    if total > MAX_MEDIA:
                        raise ValueError("Generated clip exceeds 512 MB.")
                    dst.write(block)
            if not probe(temp)["video"]:
                raise ValueError("ComfyUI result is not video.")
            ff(["ffmpeg", "-y", "-v", "error", "-i", temp, "-map", "0:v:0",
                "-map", "0:a?", "-c:v", "libx264", "-preset", "fast", "-crf", "19",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", dest])
        finally:
            temp.unlink(missing_ok=True)

def stamp(seconds):
    ms = round(seconds * 1000)
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}"

def export_film(project, folder, dest, progress=lambda _msg: None):
    """Use actual clips, not stills. Preserve clip sound or substitute selected dialogue."""
    from studio import voice
    import tempfile
    w, h = (1280, 720) if project["format"] == "landscape" else (720, 1280)
    elapsed = 0.0
    subtitles = []
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix="cut-") as tmp:
        tmp = Path(tmp)
        clips = []
        for i, shot in enumerate(project["shots"]):
            progress(f"Encoding shot {i+1}/{len(project['shots'])}")
            source = folder / "media" / (check_id(shot["clip"]) + ".mp4")
            info = probe(source)
            if not info["video"]:
                raise ValueError("Missing video for shot " + shot["title"])
            duration = info["duration"]
            if elapsed + duration > 1800:
                raise ValueError("Film exceeds 30 minutes.")
            args = ["ffmpeg", "-v", "error", "-y", "-i", source]
            if shot["voice"] == "local" and shot["dialogue"]:
                audio = tmp / f"speech-{i}.wav"
                voice(shot["dialogue"], project["language"], audio, "local")
                if probe(audio)["duration"] > duration + .05:
                    raise ValueError("Dialogue longer than clip: " + shot["title"] +
                                     ". Shorten dialogue or generate a longer shot.")
                args += ["-i", audio, "-map", "0:v:0", "-map", "1:a:0"]
            elif shot["voice"] == "file":
                audio = folder / "media" / (check_id(shot["audio"]) + ".audio")
                audio_info = probe(audio)
                if not audio_info["audio"] or audio_info["duration"] > duration + .05:
                    raise ValueError("Imported audio is invalid or longer than clip: " + shot["title"])
                args += ["-i", audio, "-map", "0:v:0", "-map", "1:a:0"]
            elif info["audio"]:
                args += ["-map", "0:v:0", "-map", "0:a:0"]
            else:
                args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                         "-map", "0:v:0", "-map", "1:a:0"]
            clip = tmp / f"{i:03}.mp4"
            args += ["-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24",
                     "-af", "apad", "-t", str(duration),
                     "-c:v", "libx264", "-preset", "fast", "-crf", "19",
                     "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000",
                     "-ac", "2", "-b:a", "128k", clip]
            ff(args)
            actual = probe(clip)["duration"]
            if shot["dialogue"]:
                subtitles.append(f"{len(subtitles)+1}\n{stamp(elapsed)} --> {stamp(elapsed+actual)}\n{shot['dialogue']}\n")
            elapsed += actual
            clips.append(clip)
        listing = tmp / "concat.txt"
        listing.write_text("".join(f"file '{c.name}'\n" for c in clips), encoding="utf-8")
        joined = tmp / "joined.mp4"
        ff(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "1",
            "-i", listing, "-c", "copy", joined], 1800)
        srt = dest.with_suffix(".srt")
        srt.write_text("\n".join(subtitles), encoding="utf-8")
        args = ["ffmpeg", "-v", "error", "-y", "-i", joined]
        music = project.get("music")
        if music:
            args += ["-stream_loop", "-1", "-i", folder / "media" / (check_id(music)+".audio")]
        if subtitles:
            args += ["-i", srt]
        if music:
            args += ["-filter_complex", "[1:a]volume=0.18[m];[0:a][m]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]",
                     "-map", "0:v:0", "-map", "[a]", "-c:a", "aac", "-b:a", "160k"]
        else:
            args += ["-map", "0:v:0", "-map", "0:a:0", "-c:a", "copy"]
        if subtitles:
            args += ["-map", ("2:s:0" if music else "1:s:0"), "-c:s", "mov_text",
                     "-metadata:s:s:0", "language=" + ("vie" if project["language"] == "vi" else "eng")]
        pending = dest.with_name("pending.mp4")
        try:
            ff(args + ["-c:v", "copy", "-t", str(elapsed), "-movflags", "+faststart", pending], 1800)
            measured = probe(pending)["duration"]
            os.replace(pending, dest)
        finally:
            pending.unlink(missing_ok=True)
    return measured
