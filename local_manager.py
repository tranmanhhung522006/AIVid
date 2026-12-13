"""Windows installer / launcher for local-only AIVid. No GPU service credentials.

Downloads only explicit official distribution files. Heavy installs are opt-in.
Runtime files, models, logs and configuration stay outside tracked source.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime"
CONFIG = RUNTIME / "install.json"
GIB = 1024 ** 3
UA = "AIVid-local-installer/0.5"
WAN_BASE = "https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files/"
WAN_MODELS = [
    ("diffusion_models/wan2.2_ti2v_5B_fp16.safetensors", "456f901338bd9eadbded3828b819109a9b68e8a525ca5cf8d0049a69fcfeca1e"),
    ("text_encoders/umt5_xxl_fp8_e4m3fn_scaled.safetensors", "c3355d30191f1f066b26d93fba017ae9809dce6c627dda5f6a66eaa651204f68"),
    ("vae/wan2.2_vae.safetensors", "e40321bd36b9709991dae2530eb4ac303dd168276980d3e9bc4b6e2b75fed156"),
]
FFMPEG_URL = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
ENGINE_CHOICES = ("framepack", "wan", "editor")

def request(url, headers=None):
    if not url.startswith("https://"):
        raise ValueError("Only HTTPS distribution URLs are accepted.")
    return urllib.request.urlopen(
        urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})}),
        timeout=120)

def read_small(url):
    with request(url) as response:
        raw = response.read(4 * 1024 * 1024 + 1)
    if len(raw) > 4 * 1024 * 1024:
        raise ValueError("Metadata response too large.")
    return raw

def release_asset(repo, release, name):
    data = json.loads(read_small("https://api.github.com/repos/" + repo + "/releases/" + release))
    assets = [a for a in data.get("assets", []) if a["name"] == name]
    if len(assets) != 1:
        raise RuntimeError(f"Official release no longer offers {name}. See docs/LOCAL_WINDOWS.md.")
    a = assets[0]
    url = a["browser_download_url"]
    if not url.startswith("https://github.com/" + repo + "/releases/download/"):
        raise ValueError("Unexpected release asset URL.")
    digest = a.get("digest") or ""
    sha = digest.removeprefix("sha256:") if digest.startswith("sha256:") else None
    if sha and not re.fullmatch("[0-9a-f]{64}", sha):
        raise ValueError("Invalid upstream checksum.")
    size = int(a["size"])
    if size <= 0 or size > 30 * GIB:
        raise ValueError("Unexpected distribution size.")
    return url, sha, size

def digest_file(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        while block := stream.read(8 * 1024 * 1024):
            h.update(block)
    return h.hexdigest()

def verified(path, sha=None, size=None):
    return (path.is_file() and path.stat().st_size > 0
            and (size is None or path.stat().st_size == size)
            and (sha is None or digest_file(path) == sha))

def download(url, dest, sha=None, size=None, limit=30*GIB):
    """Resume partial files when the origin confirms the requested byte range."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if verified(dest, sha, size):
            print("Already verified:", dest.name, flush=True)
            return dest
        raise RuntimeError(f"Existing file failed verification: {dest}. Move it away and rerun Setup.")
    part = dest.with_name(dest.name + ".part")
    offset = part.stat().st_size if part.exists() else 0
    if offset > limit or (size is not None and offset > size):
        raise ValueError("Unexpected partial file size. Move the .part file and retry.")
    if offset and verified(part, sha, size) and (sha or size is not None):
        part.replace(dest)
        return dest
    print("Downloading:", dest.name, flush=True)
    headers = {"Range": f"bytes={offset}-"} if offset else {}
    with request(url, headers) as src:
        resume = offset and src.status == 206 and src.headers.get("Content-Range", "").startswith(f"bytes {offset}-")
        if src.status == 206 and not resume:
            raise RuntimeError("Unexpected partial response from distribution server.")
        if not resume:
            offset = 0
        total = offset
        length = src.headers.get("Content-Length")
        expected = size or (offset + int(length) if length and length.isdigit() else None)
        last = total // (64 * 1024 * 1024)
        with part.open("ab" if resume else "wb") as dst:
            while block := src.read(1024 * 1024):
                total += len(block)
                if total > limit or (size and total > size):
                    raise ValueError("Download exceeds expected size.")
                dst.write(block)
                tick = total // (64 * 1024 * 1024)
                if tick != last:
                    if expected:
                        print(f"  {total / 1e9:.2f} / {expected / 1e9:.2f} GB ({total/expected:.0%})", flush=True)
                    else:
                        print(f"  {total / 1e9:.2f} GB", flush=True)
                    last = tick
    if not verified(part, sha, size or expected):
        raise RuntimeError(f"Downloaded file failed checksum/size check: {part}. Move it away and retry.")
    if not sha:
        print("Verified published file size; publisher did not provide a SHA256 digest.")
    part.replace(dest)
    return dest

def safe_member(name):
    posix = PurePosixPath(name.replace("\\", "/"))
    win = PureWindowsPath(name)
    return bool(name and not posix.is_absolute() and not win.drive
                and not win.is_absolute() and ".." not in posix.parts
                and all(":" not in p for p in posix.parts))

def unpack(archive, dest):
    """Use a fresh directory; never overwrite an installed engine or user data."""
    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".extract-", dir=dest.parent) as work:
        stage = Path(work) / "package"
        stage.mkdir()
        if archive.suffix.lower() == ".zip":
            with zipfile.ZipFile(archive) as z:
                if not all(safe_member(n) for n in z.namelist()):
                    raise ValueError("Archive contains unsafe paths.")
                z.extractall(stage)
        else:
            import py7zr
            with py7zr.SevenZipFile(archive, "r") as z:
                if not all(safe_member(n) for n in z.getnames()):
                    raise ValueError("Archive contains unsafe paths.")
                z.extractall(stage)
        for p in stage.rglob("*"):
            if p.is_symlink() or not p.resolve().is_relative_to(stage.resolve()):
                raise ValueError("Unexpected link in distribution archive.")
        stage.replace(dest)

def locate_framepack(root):
    candidates = [p.parent.parent for p in root.rglob("demo_gradio.py")
                  if p.parent.name.lower() == "webui"
                  and (p.parent.parent / "system/python/python.exe").is_file()]
    if len(candidates) != 1:
        raise RuntimeError("Official FramePack package layout changed; see manual setup.")
    return candidates[0]

def locate_comfy(root):
    candidates = [p.parent.parent for p in root.rglob("main.py")
                  if p.parent.name.lower() == "comfyui"
                  and (p.parent.parent / "python_embeded/python.exe").is_file()]
    if len(candidates) != 1:
        raise RuntimeError("Official ComfyUI package layout changed; see manual setup.")
    return candidates[0]

def find_ffmpeg(root):
    for p in root.rglob("ffmpeg.exe"):
        if (p.parent / "ffprobe.exe").is_file():
            return p.parent
    raise RuntimeError("FFmpeg or ffprobe not found in distribution.")

def runtime_path(relative, runtime=None):
    runtime = (runtime or RUNTIME).resolve()
    p = (runtime / relative).resolve()
    if not p.is_relative_to(runtime):
        raise ValueError("Runtime configuration must stay inside runtime/.")
    return p

def gpu_info():
    exe = shutil.which("nvidia-smi")
    if not exe:
        fallback = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32/nvidia-smi.exe"
        exe = str(fallback) if fallback.is_file() else None
    if not exe:
        return []
    try:
        raw = subprocess.check_output([exe, "--query-gpu=name,memory.total,driver_version",
            "--format=csv,noheader,nounits"], text=True, timeout=15, errors="replace")
        result = []
        for line in raw.splitlines():
            name, memory, driver = [v.strip() for v in line.split(",")]
            result.append({"name":name, "vram_mib":int(memory), "driver":driver})
        return result
    except (OSError, ValueError, subprocess.SubprocessError):
        return []

def recommend(gpus):
    if not gpus:
        return "editor"
    gpu = max(gpus, key=lambda g: g["vram_mib"])
    name, mem = gpu["name"].upper(), gpu["vram_mib"]
    if mem >= 12000:
        return "wan"
    if mem >= 5800 and re.search(r"RTX\s*[34]\d{3}", name):
        return "framepack"
    return "editor"

def pip_install(*args):
    subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", *args],
                   cwd=ROOT, check=True)

def ensure_disk(minimum):
    free = shutil.disk_usage(ROOT).free
    print(f"Free disk space: {free/GIB:.1f} GiB")
    if free < minimum*GIB:
        raise RuntimeError(f"At least {minimum} GiB free is recommended for this fresh install. "
                           "Move AIVid to a larger drive or choose editor-only.")

def relative(p):
    return p.resolve().relative_to(RUNTIME.resolve()).as_posix()

def store_config(config):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(config, indent=2), encoding="utf-8")
    tmp.replace(CONFIG)

def load_config():
    if not CONFIG.is_file():
        raise RuntimeError("Run Setup.bat first.")
    c = json.loads(CONFIG.read_text(encoding="utf-8"))
    if c.get("engine") not in ENGINE_CHOICES:
        raise ValueError("Invalid installed engine. Rerun Setup.bat.")
    for field in ("engine_root", "ffmpeg_bin"):
        if c.get(field):
            runtime_path(c[field])
    return c

def setup():
    if os.name != "nt":
        raise RuntimeError("Automatic GPU setup is for Windows. On Linux follow docs/CINEMA.md.")
    if not (sys.version_info >= (3, 11) and sys.version_info < (3, 15)):
        raise RuntimeError("Use Python 3.11–3.14 (3.12 recommended).")
    print("\nAIVid local setup — no API keys or cloud generation")
    gpus = gpu_info()
    for g in gpus:
        print(f"GPU: {g['name']} | {g['vram_mib']/1024:.1f} GiB VRAM | driver {g['driver']}")
    choice = recommend(gpus)
    if CONFIG.exists():
        choice = load_config()["engine"]
    print("1. FramePack — image-to-video; RTX 30/40, nominal 6+ GB VRAM")
    print("2. ComfyUI + Wan 2.2 — text/image-to-video; more GPU/RAM")
    print("3. Editor only — import existing video, no GPU model download")
    print("Recommendation:", choice)
    selected = input("Choose 1, 2, or 3 [Enter = recommendation]: ").strip()
    if selected and selected not in ("1","2","3"):
        raise ValueError("Invalid choice.")
    engine = {"1":"framepack", "2":"wan", "3":"editor"}.get(selected, choice)
    target = RUNTIME / "engines" / engine
    if engine != "editor":
        if not gpus or max(g["vram_mib"] for g in gpus) < 5800:
            raise RuntimeError("No compatible NVIDIA GPU with nominal 6 GB VRAM detected. "
                               "Use editor-only or install/update the NVIDIA driver.")
        if engine == "framepack" and not any(re.search(r"RTX\s*[34]\d{3}", g["name"].upper()) for g in gpus):
            raise RuntimeError("The bundled FramePack CUDA 12.6 package is selected only for RTX 30/40. "
                               "Choose ComfyUI or follow the official GPU-specific setup.")
        if not target.exists():
            ensure_disk(65 if engine == "framepack" else 45)
        print("Models require large downloads; FramePack may download over 30 GB on its first start.")
        print("The official model and software licenses apply. Review the links in docs/LOCAL_WINDOWS.md.")
    if input("Install selected local components now? [y/N]: ").strip().lower() != "y":
        print("No changes made.")
        return False
    RUNTIME.mkdir(exist_ok=True)
    pip_install("-r", str(ROOT/"requirements.txt"))
    if engine == "framepack":
        pip_install("-r", str(ROOT/"requirements-cinema.txt"))
    if engine != "editor" and not target.exists():
        pip_install("py7zr>=1.0,<2")
    config = {"engine":engine, "engine_root":"", "ffmpeg_bin":""}
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        ffdir = RUNTIME / "tools/ffmpeg"
        if not ffdir.exists():
            raw = read_small(FFMPEG_URL+".sha256").decode("ascii", errors="replace")
            match = re.search(r"\b[a-fA-F0-9]{64}\b", raw)
            if not match:
                raise RuntimeError("FFmpeg publisher checksum unavailable.")
            archive = download(FFMPEG_URL, RUNTIME/"downloads/ffmpeg.zip",
                               sha=match.group().lower(), limit=512*1024*1024)
            unpack(archive, ffdir)
            archive.unlink()
        config["ffmpeg_bin"] = relative(find_ffmpeg(ffdir))
    if engine != "editor":
        if not target.exists():
            if engine == "framepack":
                asset = release_asset("lllyasviel/FramePack", "tags/windows", "framepack_cu126_torch26.7z")
            else:
                recent = any(re.search(r"RTX\s*5\d{3}", g["name"].upper()) for g in gpus)
                asset = release_asset("Comfy-Org/ComfyUI", "latest",
                    "ComfyUI_windows_portable_nvidia.7z" if recent else "ComfyUI_windows_portable_nvidia_cu126.7z")
            archive = download(asset[0], RUNTIME/"downloads"/(engine+".7z"), sha=asset[1], size=asset[2])
            unpack(archive, target)
            archive.unlink()
        if engine == "framepack":
            package = locate_framepack(target)
            marker = package / ".aivid-updated"
            if not marker.exists():
                if not (package/"update.bat").is_file():
                    raise RuntimeError("FramePack update.bat is missing from official distribution.")
                print("Running official FramePack update.bat (one time).", flush=True)
                subprocess.run(["cmd.exe", "/d", "/c", "update.bat"], cwd=package,
                               stdin=subprocess.DEVNULL, check=True)
                marker.write_text("Official update script completed.\n", encoding="utf-8")
        else:
            package = locate_comfy(target)
            for filename, sha in WAN_MODELS:
                download(WAN_BASE+filename, package/"ComfyUI/models"/filename, sha=sha)
        config["engine_root"] = relative(package)
    store_config(config)
    print("\nSetup finished. Double-click Start.bat to start AIVid.")
    if engine == "framepack":
        print("First engine start downloads model weights. Internet and disk space are needed once.")
    return True

def child_env(config):
    env = os.environ.copy()
    for key in ("DATABASE_URL","OPENAI_API_KEY","OPENAI_MODEL","OPENAI_TTS_MODEL",
                "OPENAI_TTS_VOICE","HF_TOKEN","HUGGING_FACE_HUB_TOKEN"):
        env.pop(key, None)
    env.update(APP_ENV="local", AIVID_DEFAULT_ENGINE=config["engine"],
               PYTHONNOUSERSITE="1", GRADIO_ANALYTICS_ENABLED="False",
               HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1",
               AIVID_FRAMEPACK_PORT="7860", AIVID_COMFY_PORT="8188")
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    if config.get("ffmpeg_bin"):
        env["PATH"] = str(runtime_path(config["ffmpeg_bin"])) + os.pathsep + env.get("PATH","")
    return env

def engine_command(config):
    if config["engine"] == "editor":
        return None
    package = runtime_path(config["engine_root"])
    if config["engine"] == "framepack":
        return ([str(package/"system/python/python.exe"), "-s", "demo_gradio.py",
                 "--server","127.0.0.1","--port","7860"], package/"webui", 7860, "/config")
    return ([str(package/"python_embeded/python.exe"), "-s", "ComfyUI/main.py",
             "--listen","127.0.0.1","--port","8188","--lowvram",
             "--disable-auto-launch","--disable-api-nodes","--disable-all-custom-nodes"],
             package, 8188, "/system_stats")

def port_open(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False

def valid_existing(port, route):
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}{route}", timeout=3) as response:
            raw = response.read(4*1024*1024)
            if response.geturl() != f"http://127.0.0.1:{port}{route}":
                return False
        info = json.loads(raw)
        return ("components" in info and "dependencies" in info) if route == "/config" else ("devices" in info and "system" in info)
    except (OSError, ValueError):
        return False

def start():
    c = load_config()
    env = child_env(c)
    if port_open(8000):
        if valid_aivid():
            import webbrowser
            webbrowser.open("http://127.0.0.1:8000/cinema/")
            print("AIVid is already running.")
            return
        raise RuntimeError("Port 8000 is occupied. Close the other service before launching.")
    command = engine_command(c)
    child = None
    log = None
    try:
        if command:
            args, cwd, port, route = command
            if port_open(port):
                if not valid_existing(port, route):
                    raise RuntimeError(f"Port {port} is busy and is not the expected local engine.")
                print("Using the already-running local engine.")
            else:
                if not Path(args[0]).is_file() or not cwd.is_dir():
                    raise RuntimeError("GPU engine files missing. Run Setup.bat or repair the engine.")
                if c["engine"] == "framepack":
                    system = Path(args[0]).parent.parent
                    env["PATH"] = os.pathsep.join([str(system/"python"),str(system/"python/Scripts"),
                                                str(system/"git/bin"),env.get("PATH","")])
                logs = RUNTIME/"logs"
                logs.mkdir(parents=True, exist_ok=True)
                log = (logs/(c["engine"]+".log")).open("a", encoding="utf-8")
                print("Starting GPU engine. Model loading progress:", log.name, flush=True)
                child = subprocess.Popen(args, cwd=cwd, env=env, stdout=log,
                                         stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                         creationflags=getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0))
        print("Opening AIVid at http://127.0.0.1:8000/cinema/")
        print("Leave this window open. Use Ctrl+C to stop the app and the engine it started.")
        subprocess.run([sys.executable, str(ROOT/"launch_local.py")], cwd=ROOT, env=env, check=True)
    finally:
        if child and child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=15)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        if log:
            log.close()

def valid_aivid():
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:8000/cinema/api/projects", timeout=2) as response:
            return response.geturl() == "http://127.0.0.1:8000/cinema/api/projects" and isinstance(json.loads(response.read(1024*1024)), list)
    except (OSError, ValueError):
        return False

def diagnose():
    print("Python:", sys.version)
    print("GPUs:", json.dumps(gpu_info(), indent=2))
    print("Free disk (GiB):", round(shutil.disk_usage(ROOT).free/GIB,1))
    if CONFIG.exists():
        c = load_config()
        print("Engine:", c["engine"])
        print("FFmpeg:", c.get("ffmpeg_bin") or shutil.which("ffmpeg"))
        print("Logs:", RUNTIME/"logs")
    else:
        print("Setup not finished.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("setup","start","diagnose"))
    args = parser.parse_args()
    try:
        if args.command == "setup":
            sys.exit(0 if setup() else 2)
        elif args.command == "start":
            start()
        else:
            diagnose()
    except KeyboardInterrupt:
        print("\nStopped.")
    except Exception as exc:
        print("\nAIVid error:", exc, file=sys.stderr)
        sys.exit(1)
