import base64
import io
import os
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from PIL import Image
from fastapi.testclient import TestClient
import cinema
from cinema_engine import wan_graph, custom_graph, ff, probe, export_film
from cinema_framepack import check_signature, PARAMETERS
from app import app

@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(cinema, "HOME", tmp_path / "cinema")
    monkeypatch.setattr(cinema, "ACTIVE", None)
    import app as module
    monkeypatch.setattr(module, "PASSWORD", "")
    return TestClient(app, base_url="http://127.0.0.1:8000",
                      client=("127.0.0.1", 50000))

def path(p):
    return "/cinema/api/projects/" + p["id"]

def create(client):
    r = client.post("/cinema/api/projects", json={"title": "Local film"})
    assert r.status_code == 200, r.text
    return r.json()

def image(client, p):
    b = io.BytesIO()
    Image.new("RGB", (64, 64), "blue").save(b, "PNG")
    r = client.post(path(p)+"/media", json={"kind": "image", "name": "Cast",
                    "data": base64.b64encode(b.getvalue()).decode()})
    assert r.status_code == 200, r.text
    p = r.json()
    return p, next(iter(p["media"]))

def save(client, p):
    r = client.put(path(p), json=p)
    assert r.status_code == 200, r.text
    return r.json()

def wait(client, p):
    for _ in range(200):
        p = client.get(path(p)).json()
        if p["job"]["state"] not in cinema.BUSY:
            return p
        time.sleep(.05)
    pytest.fail("Mock/local job did not finish")

def test_wan_graph():
    shot = dict(prompt="Walking", negative="", seconds=3, steps=20,
                seed=1, size="draft")
    g = wan_graph(shot)
    assert g["6"]["inputs"]["length"] == 73
    assert "12" not in g
    assert g["11"]["class_type"] == "SaveVideo"
    g = wan_graph(shot, "local.png")
    assert g["6"]["inputs"]["start_image"] == ["12", 0]
    assert g["12"]["inputs"]["image"] == "local.png"

def test_custom_graph_consumes_references():
    shot = dict(prompt="Walk", negative="", seconds=3, steps=20, seed=7, size="draft")
    t = {"1":{"class_type":"Example","inputs":{"text":"__AIVID_PROMPT__",
             "seed":"__AIVID_SEED__","image":"__AIVID_START__","ref":"__AIVID_REF_1__"}}}
    g = custom_graph(t, shot, "start.png", ["cast.png"], "local")
    assert g["1"]["inputs"] == dict(text="Walk", seed=7, image="start.png", ref="cast.png")
    assert t["1"]["inputs"]["seed"] == "__AIVID_SEED__"
    with pytest.raises(ValueError):
        custom_graph(t, shot, "start.png", ["cast.png", "unconsumed.png"], "local")

def test_framepack_signature():
    check_signature({"named_endpoints":{"/process":{"parameters":[{"parameter_name":p} for p in PARAMETERS]}}})
    with pytest.raises(ValueError):
        check_signature({"named_endpoints":{}})

def test_local_security(client):
    assert client.get("/cinema/").status_code == 200
    assert client.get("/cinema/api/projects", headers={"Host":"example.org"}).status_code == 403
    assert client.post("/cinema/api/projects", json={"title":"x"},
                       headers={"Origin":"https://example.org"}).status_code == 403
    remote = TestClient(app, base_url="http://127.0.0.1:8000",
                        client=("192.0.2.1", 50000))
    assert remote.get("/cinema/api/projects").status_code == 403

def test_persistence_and_preconditions(client):
    p, aid = image(client, create(client))
    p["shots"] = [{"title":"First scene","prompt":"Walk","frame":aid}]
    p = save(client, p)
    sid = p["shots"][0]["id"]
    assert client.get(path(p)+"/media/"+aid).headers["content-type"] == "image/png"
    assert client.get(path(p)).json()["shots"][0]["frame"] == aid
    assert client.post(path(p)+"/export", json={"approved":True}).status_code == 422
    assert client.post(path(p)+"/generate/"+sid, json={"rights":False}).status_code == 422
    p["shots"][0]["refs"] = [aid]
    p = save(client, p)
    assert client.post(path(p)+"/generate/"+sid, json={"rights":True}).status_code == 422
    p["shots"][0]["frame"] = "not-an-asset"
    assert client.put(path(p), json=p).status_code == 422
    assert client.get(path(p)+"/media/not-an-asset").status_code == 404

def test_mock_batch(client, monkeypatch):
    p, aid = image(client, create(client))
    p["shots"] = [{"title":"A","prompt":"Walk","frame":aid},
                  {"title":"B","prompt":"Turn","frame":aid}]
    p = save(client, p)
    class FakeComfy:
        def upload(self, path):
            assert path.is_file()
            return "cast.png"
        def submit(self, graph):
            assert graph["6"]["inputs"]["start_image"] == ["12",0]
            return "prompt-id"
        def wait(self, pid):
            return {"filename":"clip.mp4"}
        def download(self, output, dest):
            dest.write_bytes(b"test mocked video")
    monkeypatch.setattr(cinema, "Comfy", FakeComfy)
    monkeypatch.setattr(cinema, "probe", lambda _: {"video":True, "duration":3.0, "audio":False})
    r = client.post(path(p)+"/generate-missing", json={"rights":True})
    assert r.status_code == 200, r.text
    p = wait(client, p)
    assert p["job"]["state"] == "complete", p["job"]
    assert p["job"]["done"] == 2
    assert all(s["clip"] in p["media"] for s in p["shots"])
    assert len(p["media"]) == 3

@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg unavailable")
def test_real_local_export(tmp_path):
    from cinema_engine import new_id
    media = tmp_path / "media"
    media.mkdir()
    aid = new_id()
    ff(["ffmpeg","-v","error","-y","-f","lavfi","-i","color=c=blue:s=320x180:r=24",
        "-t","1","-c:v","libx264","-pix_fmt","yuv420p",media/(aid+".mp4")])
    shot = {"clip":aid,"title":"Scene","dialogue":"Xin chào","voice":"clip"}
    dest = tmp_path/"exports"/"film.mp4"
    duration = export_film({"shots":[shot,shot],"format":"landscape","language":"vi","music":""},tmp_path,dest)
    assert 1.9 <= duration <= 2.3
    assert probe(dest)["video"] and probe(dest)["audio"]
    assert "Xin chào" in dest.with_suffix(".srt").read_text(encoding="utf-8")
    assert dest.exists()
