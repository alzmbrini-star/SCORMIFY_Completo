"""Exercise cold/warm SCORM exports without external services or course writes."""
import base64
import copy
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

from PIL import Image

from models import Project
from services import asset_store
from services.scorm_exporter import export_scorm_package


class Cursor:
    def __init__(self, docs):
        self.docs = docs

    def batch_size(self, size):
        assert 0 < size <= 8
        return self

    def __enter__(self):
        return iter(self.docs)

    def __exit__(self, *_):
        pass


def test_scorm_reuses_ready_media_and_preserves_local_snapshot(tmp_path, monkeypatch):
    image = tmp_path / "example.png"
    Image.new("RGB", (1536, 1024), "lightblue").save(image, compress_level=0)
    image_bytes = image.read_bytes()
    name = "ai_img_aaabbbcccddd.png"
    query_log, transfer_log, closed = [], [], []
    docs = [
        {"filename":name,"data":base64.b64encode(image_bytes).decode()},
        {"filename":"../invalido.bin","data":"YWJj"},
    ]

    class Client:
        project_assets = property(lambda self: self)

        def __getitem__(self, _):
            return self

        def close(self):
            closed.append(True)

        def find(self, query, projection):
            assert query["project_id"] == "hq"
            assert projection["data"] == 1
            query_log.append(query)
            excluded = (query.get("filename") or {}).get("$nin", [])
            selected = [doc for doc in docs if doc["filename"] not in excluded]
            transfer_log.append(sum(len(doc["data"]) for doc in selected))
            return Cursor(selected)

    monkeypatch.setattr(asset_store, "MongoClient", lambda *a, **kw: Client())
    monkeypatch.setenv("MONGO_URL", "mongodb://fixture.invalid")
    monkeypatch.setenv("DB_NAME", "fixture")
    source_html = (
        '<body data-comic-course="v3" data-comic-image-profile="light-v1">'
        '<img src="/api/projects/hq/assets/' + name + '"><p>Fala em negrito</p></body>'
    )
    project = Project(id="hq", name="piloto", enableVlibras=False, course={
        "slides":[{"title":"HQ","elements":[{"type":"html","htmlContent":source_html}]}],
    })
    before = copy.deepcopy(project.model_dump())
    stages = []
    projects = tmp_path / "projects"
    exports = tmp_path / "exports"
    first = export_scorm_package(project, str(projects), str(exports),
                                 on_progress=lambda p, _: stages.append(p))
    second = export_scorm_package(project, str(projects), str(exports))
    assert project.model_dump() == before
    assert stages == [28, 42, 71]
    assert first != second and len(closed) == 2
    assert query_log[0] == {"project_id":"hq"}
    assert query_log[1]["filename"] == {"$nin":[name]}
    assert transfer_log[1] < transfer_log[0] / 100
    assert (projects / "hq" / "assets" / name).read_bytes() == image_bytes
    assert not list(exports.glob("scorm-stage-*"))
    assert not (projects / "hq" / "invalido.bin").exists()
    with ZipFile(first) as cold, ZipFile(second) as warm:
        assert cold.testzip() is None and warm.testzip() is None
        hq = [item for item in warm.namelist() if item.startswith("assets/hq-")]
        assert len(hq) == 1 and warm.getinfo(hq[0]).compress_type == ZIP_STORED
        assert cold.read(hq[0]) == warm.read(hq[0])
        assert cold.read("course.json") == warm.read("course.json")
        assert b"vlibras-plugin.js" not in warm.read("index.html")
        slide = json.loads(warm.read("course.json"))["slides"][0]
        assert hq[0] in slide["elements"][0]["htmlContent"]
        assert Path(hq[0]).name.encode() in warm.read("imsmanifest.xml")
