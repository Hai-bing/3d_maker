from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from maker import api, mobile_jobs


class MobileTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        for name, value in (("config.BASE_DIR", self.root), ("config.WORK_DIR", self.root),
                            ("storage.GENERATED_DIR", self.root / "custom")):
            change = patch("maker." + name, value)
            change.start()
            self.addCleanup(change.stop)
        self.app = api.create_app()
        self.queue = self.app.extensions["init_mobile_queue"]()
        self.addCleanup(self.queue.pool.shutdown)
        self.client = self.app.test_client()
        self.body = dict(id=str(uuid4()).upper(), kind="stl",
                         input=dict(prompt="chair", seed="42", steps="30", octree_resolution="256"))

    def post(self):
        return self.client.post("/api/jobs", json=self.body)

    def read(self):
        return self.client.get("/api/jobs/" + self.body["id"]).json["job"]

    def test_stl_download_and_sftp(self):
        folder = self.root / "custom/2026-12-17/chair"
        folder.mkdir(parents=True)
        (folder / "a.png").write_bytes(b"image")
        mesh = bytes(80) + struct.pack("<I12fH", 1, 0, 0, 1, -1, 0, 0, 1, 0, 0, 0, 3, 4, 0)

        def worker(image, output, **options):
            self.assertEqual(options, dict(steps=30, octree_resolution=256, enable_tex=False))
            self.assertEqual(output.suffix, ".stl")
            output.write_bytes(mesh)

        with patch("maker.comfyui_service.ensure_comfyui"), patch("maker.models.release_gpu"), \
                patch("maker.images.generate", return_value={
                    "url": "/static/generated/2026-12-17/chair/a.png"}) as generate, \
                patch("maker.models.run_worker", side_effect=worker), \
                patch.object(Path, "hardlink_to", side_effect=OSError):
            self.assertEqual(self.post().status_code, 202)
            self.queue.pool.shutdown()
            self.assertEqual(self.post().status_code, 200)
            generate.assert_called_once_with("chair", "", seed=42)
        job = self.read()
        self.assertEqual(job["status"], "succeeded", job)
        result = job["result"]
        self.assertEqual(result["model_url"], result["stl_url"])
        self.assertEqual(result["bounds"], dict(width_mm=2, depth_mm=3, height_mm=4, triangles=1))
        with self.client.get(result["stl_url"]) as response:
            self.assertEqual(response.data, mesh)
        self.assertEqual((self.root / "static/generated/a.stl").read_bytes(), mesh)

    def test_conflict_capacity_and_restart(self):
        with patch.object(self.queue.pool, "submit") as submit:
            for i in range(8):
                self.body["id"] = str(uuid4())
                self.assertEqual(self.post().status_code, 202)
            self.assertEqual(self.post().status_code, 200)
            self.body["input"]["prompt"] = "cat"
            self.assertEqual(self.post().status_code, 409)
            self.assertEqual(submit.call_count, 8)
            self.assertEqual(self.client.post("/api/jobs", json={
                **self.body, "id": str(uuid4())}).status_code, 429)
        self.app = api.create_app()
        self.client = self.app.test_client()
        self.assertEqual(self.read()["status"], "failed")
        self.app.extensions["mobile_queue"].pool.shutdown()

    def test_bad_request(self):
        for value in (12, "", "a" * 2001):
            self.body["input"]["prompt"] = value
            self.assertEqual(self.post().status_code, 400)
        self.assertEqual(self.client.get("/api/jobs/" + str(uuid4())).status_code, 404)
