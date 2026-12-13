from pathlib import Path
import hashlib
import sys
import zipfile
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import local_manager as m

def test_recommend():
    assert m.recommend([]) == "editor"
    assert m.recommend([{"name":"NVIDIA GeForce RTX 4050 Laptop GPU","vram_mib":6141}]) == "framepack"
    assert m.recommend([{"name":"NVIDIA GeForce RTX 4060 Laptop GPU","vram_mib":8192}]) == "framepack"
    assert m.recommend([{"name":"RTX 4070 Ti","vram_mib":12288}]) == "wan"
    assert m.recommend([{"name":"RTX 3050","vram_mib":4096}]) == "editor"

@pytest.mark.parametrize("name", ["../escape", "/etc/file", "C:/file", r"..\escape", r"C:\bad", "ok/../../bad"])
def test_archive_traversal(name):
    assert not m.safe_member(name)

def test_zip_unpack(tmp_path):
    archive = tmp_path/"good.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("folder/model.txt","hello")
    m.unpack(archive,tmp_path/"out")
    assert (tmp_path/"out/folder/model.txt").read_text() == "hello"
    bad = tmp_path/"bad.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("../escape","no")
    with pytest.raises(ValueError):
        m.unpack(bad,tmp_path/"bad")
    assert not (tmp_path/"escape").exists()

def test_verification(tmp_path):
    p=tmp_path/"model"
    p.write_bytes(b"sample")
    h=hashlib.sha256(b"sample").hexdigest()
    assert m.verified(p,h,6)
    assert not m.verified(p,"0"*64,6)
    assert not m.verified(p,h,7)

def test_runtime_and_commands(monkeypatch,tmp_path):
    monkeypatch.setattr(m,"RUNTIME",tmp_path)
    assert m.runtime_path("engines/wan") == tmp_path/"engines/wan"
    with pytest.raises(ValueError):
        m.runtime_path("../outside")
    cmd,cwd,port,route=m.engine_command({"engine":"framepack","engine_root":"engines/framepack"})
    assert cmd[-4:]==["--server","127.0.0.1","--port","7860"]
    assert port==7860 and route=="/config"
    cmd,cwd,port,route=m.engine_command({"engine":"wan","engine_root":"engines/wan"})
    assert "--disable-api-nodes" in cmd and "--disable-all-custom-nodes" in cmd
    assert port==8188 and route=="/system_stats"
    assert m.engine_command({"engine":"editor"}) is None

def test_no_cloud_credentials(monkeypatch):
    monkeypatch.setenv("DATABASE_URL","secret")
    monkeypatch.setenv("OPENAI_API_KEY","secret")
    env=m.child_env({"engine":"framepack"})
    assert "DATABASE_URL" not in env and "OPENAI_API_KEY" not in env
    assert env["APP_ENV"]=="local" and env["AIVID_DEFAULT_ENGINE"]=="framepack"
