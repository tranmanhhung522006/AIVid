"""Local-only Cinematic Studio. Media never goes to Neon or Render Free."""
from __future__ import annotations
import base64
import binascii
import copy
import io
import json
import os
import secrets
import shutil
import threading
from urllib.parse import urlsplit
from pathlib import Path
from fastapi import APIRouter, Body, HTTPException, Request, Depends
from fastapi.responses import FileResponse
from PIL import Image, ImageOps, UnidentifiedImageError
from studio import DATA, ROOT
from cinema_engine import Comfy, check_id, new_id, wan_graph, custom_graph, probe, ff, SIZES

HOME = DATA / "cinema"
LOCK = threading.RLock()
ACTIVE = None
BUSY = {"submitting", "generating", "exporting"}
UPLOAD_LIMIT = 64 * 1024 * 1024

def local_only(request: Request):
    if not request.client or request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(403, "Cinematic Studio is available only on this computer.")
    host = request.headers.get("host", "")
    try:
        if urlsplit("http://" + host).hostname not in ("localhost", "127.0.0.1", "::1"):
            raise HTTPException(403, "Non-loopback host rejected.")
    except ValueError:
        raise HTTPException(403, "Invalid host.")
    if request.method not in ("GET", "HEAD"):
        origin = request.headers.get("origin")
        if origin and origin != "http://" + host:
            raise HTTPException(403, "Cross-origin request rejected.")
        try:
            if int(request.headers.get("content-length", "0")) > UPLOAD_LIMIT * 2:
                raise HTTPException(413, "Upload too large.")
        except ValueError:
            raise HTTPException(400, "Invalid length.")

router = APIRouter(prefix="/cinema", dependencies=[Depends(local_only)])

def fail(message, code=422):
    raise HTTPException(code, str(message))

def ident(value):
    try:
        return check_id(value)
    except ValueError as exc:
        fail(exc, 404)

def folder(pid):
    return HOME / ident(pid)

def write(p):
    root = folder(p["id"])
    root.mkdir(parents=True, exist_ok=True)
    (root / "media").mkdir(exist_ok=True)
    temp = root / "project.tmp"
    temp.write_text(json.dumps(p, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, root / "project.json")

def read(pid):
    path = folder(pid) / "project.json"
    if not path.is_file():
        fail("Project not found", 404)
    p = json.loads(path.read_text(encoding="utf-8"))
    if p["job"]["state"] in BUSY and ACTIVE != pid:
        p["job"].update(state="interrupted", message="AIVid restarted. Check ComfyUI history; import finished clip instead of submitting it again.")
        write(p)
    return p

def editable(p):
    if p["job"]["state"] in BUSY:
        fail("Finish the current job before editing.", 409)

def text(v, limit, field):
    if not isinstance(v, str) or len(v) > limit:
        fail("Invalid " + field)
    return v.strip()

def integer(v, lo, hi, field):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        fail(f"{field} must be an integer from {lo} to {hi}.")
    return v

def asset(p, value, kind):
    if value in (None, ""):
        return ""
    if not isinstance(value, str) or p["media"].get(value, {}).get("kind") != kind:
        fail("Unknown " + kind + " asset.")
    return value

def shot_schema(p, s):
    if not isinstance(s, dict):
        fail("Invalid shot.")
    engine = s.get("engine", "wan")
    if engine not in ("wan", "framepack", "custom"):
        fail("Invalid engine.")
    size = s.get("size", "draft")
    if size not in SIZES:
        fail("Invalid size.")
    voice = s.get("voice", "clip")
    if voice not in ("clip", "local", "file"):
        fail("Invalid voice.")
    refs = s.get("refs", [])
    if not isinstance(refs, list) or len(refs) > 8:
        fail("At most eight custom workflow references.")
    sid = ident(s["id"]) if s.get("id") else new_id()
    return {"id": sid, "title": text(s.get("title", "New shot"), 120, "title"),
            "prompt": text(s.get("prompt", ""), 5000, "prompt"),
            "negative": text(s.get("negative", ""), 2000, "negative prompt"),
            "seconds": integer(s.get("seconds", 3), 1, 8, "Seconds"),
            "steps": integer(s.get("steps", 20), 4, 50, "Steps"),
            "seed": integer(s.get("seed", secrets.randbelow(2**32)), 0, 2**32-1, "Seed"),
            "size": size, "engine": engine, "voice": voice,
            "frame": asset(p, s.get("frame"), "image"),
            "refs": [asset(p, x, "image") for x in refs if x],
            "clip": asset(p, s.get("clip"), "video"),
            "audio": asset(p, s.get("audio"), "audio"),
            "dialogue": text(s.get("dialogue", ""), 600, "dialogue")}

def media_path(pid, aid, kind):
    suffix = {"image": ".png", "video": ".mp4", "audio": ".audio"}[kind]
    return folder(pid) / "media" / (ident(aid) + suffix)

def lookup(p, sid):
    for s in p["shots"]:
        if s["id"] == sid:
            return s
    fail("Shot not found", 404)

def status_update(pid, **kwargs):
    with LOCK:
        p = read(pid)
        p["job"].update(kwargs)
        write(p)

@router.get("")
@router.get("/")
def page():
    return FileResponse(ROOT / "cinema_ui/index.html")

@router.get("/ui.js")
def script():
    return FileResponse(ROOT / "cinema_ui/app.js", media_type="application/javascript")

@router.get("/ui.css")
def styles():
    return FileResponse(ROOT / "cinema_ui/style.css", media_type="text/css")

@router.get("/api/health")
def health():
    out = {"ffmpeg": bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
           "custom": bool(os.getenv("AIVID_CINEMA_WORKFLOW")),
           "framepack": False,
           "default_engine": os.getenv("AIVID_DEFAULT_ENGINE", "wan"),
           "comfy": False, "wan_ready": False}
    try:
        comfy = Comfy()
        stats = comfy.request("/system_stats", timeout=3)
        out["comfy"] = True
        out["devices"] = [{"name": d.get("name"), "vram_total": d.get("vram_total")}
                          for d in stats.get("devices", [])]
        from cinema_engine import MODEL, ENCODER, VAE
        required = [("diffusion_models", MODEL), ("text_encoders", ENCODER), ("vae", VAE)]
        missing = [name for category, name in required if name not in
                   comfy.request("/models/" + category, timeout=4)]
        out.update(wan_ready=not missing, missing_models=missing)
    except Exception as exc:
        out["note"] = str(exc)[:600]
    try:
        import importlib.util
        if importlib.util.find_spec("gradio_client"):
            from cinema_framepack import base_url
            from cinema_engine import NoRedirect
            import urllib.request
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
            with opener.open(base_url() + "/config", timeout=2) as response:
                out["framepack"] = response.status == 200
    except Exception:
        pass
    return out

@router.get("/api/projects")
def projects():
    with LOCK:
        rows = []
        for path in HOME.glob("*/project.json"):
            try:
                p = json.loads(path.read_text(encoding="utf-8"))
                rows.append({"id": p["id"], "title": p["title"]})
            except (OSError, ValueError, KeyError):
                continue
        return rows

@router.post("/api/projects")
def create(body: dict = Body(...)):
    with LOCK:
        p = {"id": new_id(), "title": text(body.get("title", "Untitled film"), 120, "title"),
             "format": "landscape", "language": "vi", "shots": [], "media": {},
             "music": "", "exports": [], "job": {"state": "idle", "message": ""}}
        write(p)
        return p

@router.get("/api/projects/{pid}")
def get(pid: str):
    with LOCK:
        return read(pid)

@router.put("/api/projects/{pid}")
def save(pid: str, body: dict = Body(...)):
    with LOCK:
        p = read(pid)
        editable(p)
        shots = body.get("shots", [])
        if not isinstance(shots, list) or len(shots) > 120:
            fail("Maximum 120 shots per project.")
        rows = [shot_schema(p, s) for s in shots]
        if len({s["id"] for s in rows}) != len(rows):
            fail("Duplicate shot ID.")
        fmt, lang = body.get("format", "landscape"), body.get("language", "vi")
        if fmt not in ("landscape", "portrait") or lang not in ("vi", "en"):
            fail("Invalid format or language.")
        p.update(title=text(body.get("title", ""), 120, "title"), shots=rows,
                 format=fmt, language=lang, music=asset(p, body.get("music"), "audio"))
        write(p)
        return p

@router.post("/api/projects/{pid}/media")
def upload(pid: str, body: dict = Body(...)):
    with LOCK:
        p = read(pid)
        editable(p)
        kind = body.get("kind")
        if kind not in ("image", "video", "audio"):
            fail("Unsupported media type.")
        name = text(body.get("name", "Media"), 160, "media name")
        encoded = body.get("data")
        if not isinstance(encoded, str) or len(encoded) > (UPLOAD_LIMIT * 4 // 3 + 8):
            fail("Maximum upload is 64 MB.", 413)
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error):
            fail("Invalid file encoding.")
        if not raw or len(raw) > UPLOAD_LIMIT:
            fail("Invalid file size.")
        aid = new_id()
        target = media_path(pid, aid, kind)
        temp = target.with_suffix(".upload")
        meta = {"kind": kind, "name": name}
        try:
            if kind == "image":
                with Image.open(io.BytesIO(raw)) as image:
                    if image.format not in ("PNG", "JPEG", "WEBP") or image.width * image.height > 25_000_000:
                        raise ValueError("Use PNG/JPEG/WebP under 25 megapixels.")
                    image = ImageOps.exif_transpose(image).convert("RGB")
                    image.thumbnail((2048, 2048))
                    image.save(temp, "PNG")
                os.replace(temp, target)
            else:
                temp.write_bytes(raw)
                info = probe(temp)
                if not info[kind]:
                    raise ValueError("File does not contain " + kind)
                if kind == "video":
                    ff(["ffmpeg", "-y", "-v", "error", "-i", temp, "-map", "0:v:0",
                        "-map", "0:a?", "-c:v", "libx264", "-preset", "fast", "-crf", "19",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", target])
                else:
                    os.replace(temp, target)
                meta["duration"] = probe(target)["duration"]
        except (ValueError, RuntimeError, OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
            target.unlink(missing_ok=True)
            fail(str(exc)[:1200])
        finally:
            temp.unlink(missing_ok=True)
        p["media"][aid] = meta
        write(p)
        return p

@router.get("/api/projects/{pid}/media/{aid}")
def media(pid: str, aid: str):
    with LOCK:
        p = read(pid)
        info = p["media"].get(ident(aid))
        if not info:
            fail("Media not found", 404)
        return FileResponse(media_path(pid, aid, info["kind"]),
                            media_type={"image": "image/png", "video": "video/mp4",
                                        "audio": "application/octet-stream"}[info["kind"]])

def start_job(p, state, message):
    global ACTIVE
    if ACTIVE is not None:
        fail("Another Cinema job is running.", 409)
    ACTIVE = p["id"]
    p["job"] = {"state": state, "message": message}
    try:
        write(p)
    except Exception:
        ACTIVE = None
        raise

def finish(pid, fn):
    global ACTIVE
    try:
        fn()
    except Exception as exc:
        status_update(pid, state="error", message=str(exc)[:1800])
    finally:
        with LOCK:
            ACTIVE = None

def check_generation(s):
    if not s["prompt"]:
        fail("Write a motion prompt first: " + s["title"])
    if s["engine"] != "custom" and s["refs"]:
        fail("Only custom workflows consume extra references. Prepare one composed start image.")
    if s["engine"] == "framepack" and not s["frame"]:
        fail("FramePack requires a start image: " + s["title"])
    if s["engine"] == "custom" and not os.getenv("AIVID_CINEMA_WORKFLOW"):
        fail("Configure AIVID_CINEMA_WORKFLOW to a trusted local API graph.")

def render_one(pid, s, index, total):
    label = f"Shot {index}/{total}: {s['title']}"
    status_update(pid, state="generating", message=label, shot_id=s["id"],
                  done=index-1, total=total, prompt_id=None)
    aid = new_id()
    path = media_path(pid, aid, "video")
    try:
        if s["engine"] == "framepack":
            from cinema_framepack import render
            render(s, media_path(pid, s["frame"], "image"), path)
        else:
            c = Comfy()
            first = c.upload(media_path(pid, s["frame"], "image")) if s["frame"] else None
            refs = [c.upload(media_path(pid, r, "image")) for r in s["refs"]]
            prefix = "aivid/" + new_id()
            if s["engine"] == "wan":
                graph = wan_graph(s, first, prefix)
            else:
                template = json.loads(Path(os.environ["AIVID_CINEMA_WORKFLOW"]).read_text(encoding="utf-8"))
                graph = custom_graph(template, s, first, refs, prefix)
            prompt_id = c.submit(graph)
            status_update(pid, state="generating", prompt_id=prompt_id, message=label + " — see ComfyUI for GPU progress.")
            out = c.wait(prompt_id)
            c.download(out, path)
        info = probe(path)
        if not info["video"]:
            raise ValueError("Engine returned no video.")
        with LOCK:
            current = read(pid)
            current["media"][aid] = {"kind": "video", "name": s["title"] + " (AI take)", "duration": info["duration"]}
            lookup(current, s["id"])["clip"] = aid
            current["job"].update(done=index, total=total, message=label + " ready")
            write(current)
    except Exception:
        path.unlink(missing_ok=True)
        raise

def generate_many(p, shots):
    if not shots:
        fail("No shots to generate.")
    for s in shots:
        check_generation(s)
    pid = p["id"]
    start_job(p, "submitting", "Preparing local generation")
    def work():
        for i, s in enumerate(shots, 1):
            render_one(pid, s, i, len(shots))
        status_update(pid, state="complete", message="Video takes ready. Review face and motion before export.")
    threading.Thread(target=finish, args=(pid, work), daemon=True).start()
    return p

@router.post("/api/projects/{pid}/generate/{sid}")
def generate(pid: str, sid: str, body: dict = Body(...)):
    if body.get("rights") is not True:
        fail("Confirm permission to use the selected images and likenesses.")
    with LOCK:
        p = read(pid)
        editable(p)
        return generate_many(p, [copy.deepcopy(lookup(p, ident(sid)))])

@router.post("/api/projects/{pid}/generate-missing")
def generate_missing(pid: str, body: dict = Body(...)):
    if body.get("rights") is not True:
        fail("Confirm permission to use the selected images and likenesses.")
    with LOCK:
        p = read(pid)
        editable(p)
        return generate_many(p, [copy.deepcopy(s) for s in p["shots"] if not s["clip"]])

@router.post("/api/projects/{pid}/export")
def export(pid: str, body: dict = Body(...)):
    from cinema_engine import export_film
    if body.get("approved") is not True:
        fail("Review and approve the finished clips before exporting.")
    with LOCK:
        p = read(pid)
        editable(p)
        if not p["shots"] or any(not s["clip"] for s in p["shots"]):
            fail("Every shot must have a real video clip. No still-image fallback.")
        if any(s["voice"] == "file" and not s.get("audio") for s in p["shots"]):
            fail("Select an audio file for every shot using imported dialogue.")
        snapshot = copy.deepcopy(p)
        export_id = new_id()
        destination = folder(pid) / "exports" / export_id / "film.mp4"
        start_job(p, "exporting", "Preparing film")
        def work():
            try:
                duration = export_film(snapshot, folder(pid), destination,
                                       lambda msg: status_update(pid, message=msg))
                with LOCK:
                    current = read(pid)
                    current.setdefault("exports", []).append({"id": export_id, "duration": duration})
                    current["job"].update(state="complete", message="Film exported",
                                          export_id=export_id, duration=duration)
                    write(current)
            except Exception:
                shutil.rmtree(destination.parent, ignore_errors=True)
                raise
        threading.Thread(target=finish, args=(pid, work), daemon=True).start()
        return p

@router.get("/api/projects/{pid}/export/{eid}/{filename}")
def download(pid: str, eid: str, filename: str):
    if filename not in ("film.mp4", "film.srt"):
        fail("Invalid export", 404)
    path = folder(pid) / "exports" / ident(eid) / filename
    if not path.is_file():
        fail("Export not found", 404)
    return FileResponse(path, filename=filename)
