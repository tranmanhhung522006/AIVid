"""Optional local FramePack adapter. Fail closed for unexpected APIs."""
import inspect
import os
import tempfile
from pathlib import Path
from cinema_engine import ff, probe, MAX_MEDIA

PARAMETERS = ["input_image", "prompt", "n_prompt", "seed", "total_second_length",
              "latent_window_size", "steps", "cfg", "gs", "rs",
              "gpu_memory_preservation", "use_teacache", "mp4_crf"]

def base_url():
    port = int(os.getenv("AIVID_FRAMEPACK_PORT", "7860"))
    if not 1 <= port <= 65535:
        raise ValueError("Invalid FramePack port")
    return f"http://127.0.0.1:{port}"

def check_signature(info):
    endpoint = info.get("named_endpoints", {}).get("/process", {})
    names = [p.get("parameter_name") for p in endpoint.get("parameters", [])]
    if names != PARAMETERS:
        raise ValueError("Incompatible FramePack API. Run official demo_gradio.py; "
                         "otherwise generate in FramePack and import its MP4.")

def render(shot, frame, dest):
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
    os.environ.setdefault("HF_HUB_DISABLE_IMPLICIT_TOKEN", "1")
    try:
        from gradio_client import Client, handle_file
    except ImportError as exc:
        raise RuntimeError("Install optional requirements-cinema.txt for FramePack.") from exc
    with tempfile.TemporaryDirectory(prefix="framepack-", dir=dest.parent) as temp:
        params = inspect.signature(Client).parameters
        kwargs = {"verbose": False, "download_files": temp, "httpx_kwargs": {"trust_env": False}}
        if "analytics_enabled" in params:
            kwargs["analytics_enabled"] = False
        if "hf_token" in params:
            kwargs["hf_token"] = False
        if "token" in params:
            kwargs["token"] = False
        client = Client(base_url(), **kwargs)
        try:
            check_signature(client.view_api(return_format="dict", print_info=False))
            job = client.submit(handle_file(str(frame)), shot["prompt"], "",
                                shot["seed"], float(shot["seconds"]), 9,
                                shot["steps"], 1.0, 10.0, 0.0, 6.0, True, 16,
                                api_name="/process")
            output = job.result(timeout=12 * 3600)
            video = output[0] if isinstance(output, (tuple, list)) else output
            if isinstance(video, dict):
                video = video.get("video")
                if isinstance(video, dict):
                    video = video.get("path")
            if not isinstance(video, str):
                raise ValueError("FramePack returned no video; inspect the GPU job.")
            path = Path(video).resolve()
            if not path.is_relative_to(Path(temp).resolve()) or not path.is_file():
                raise ValueError("FramePack returned an unexpected file path.")
            if path.stat().st_size > MAX_MEDIA or not probe(path)["video"]:
                raise ValueError("FramePack output invalid or too large.")
            ff(["ffmpeg", "-v", "error", "-y", "-i", path, "-map", "0:v:0",
                "-map", "0:a?", "-c:v", "libx264", "-preset", "fast", "-crf", "19",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", dest])
        finally:
            if hasattr(client, "close"):
                client.close()
