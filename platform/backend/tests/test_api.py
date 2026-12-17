from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx

from maker import api, storage
from maker.workflow import build_workflow


class ApiTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.enter_patch("maker.storage.GENERATED_DIR", self.root)
        self.client = api.create_app().test_client()

    def enter_patch(self, *args, **kwargs):
        change = patch(*args, **kwargs)
        self.addCleanup(change.stop)
        return change.start()

    def test_page_and_status(self):
        with self.client.get("/") as page:
            self.assertIn(b"generate-3d-btn", page.data)
        self.enter_patch("maker.comfyui_service.is_ready", return_value=False)
        self.assertFalse(self.client.get("/api/health").json["comfyui_ok"])
        self.enter_patch("maker.comfyui_service.ensure_comfyui", side_effect=RuntimeError("offline"))
        self.assertEqual(self.client.post("/api/start-backend").status_code, 503)

    def test_invalid_requests_do_not_start_inference(self):
        for value in [None, [], 123, " "]:
            response = self.client.post("/api/generate-image", json={"subject": value})
            self.assertEqual(response.status_code, 400)
        for url in ["https://example.org/a.png", "../a.png", "/static/generated/../a.png",
                    "C:/a.png", "/static/generated/a.json"]:
            response = self.client.post("/api/generate-3d", json={"prompt": "a", "image_url": url})
            self.assertIn(response.status_code, (400, 404))
        self.assertEqual(self.client.get("/static/generated/%2e%2e/.env").status_code, 404)

    def test_image_to_exports(self):
        self.enter_patch("maker.comfyui_service.ensure_comfyui")
        png = bytes.fromhex("89504e470d0a1a0a") + b"test"

        def respond(request):
            if request.url.path == "/prompt":
                self.assertIn(b"chair", request.content)
                return httpx.Response(200, json={"prompt_id": "job"})
            if request.url.path == "/history/job":
                return httpx.Response(200, json={"job": {"outputs": {
                    "9": {"images": [{"filename": "chair.png"}]}}}})
            self.assertEqual(request.url.path, "/view")
            return httpx.Response(200, content=png)

        client = httpx.Client(transport=httpx.MockTransport(respond))
        self.enter_patch("maker.images.httpx.Client", return_value=client)
        result = self.client.post("/api/generate-image", json={"prompt": "椅子"}).json
        self.assertEqual(result["english_subject"], "chair")
        with self.client.get(result["url"]) as image:
            self.assertEqual(image.data, png)
        self.assertTrue(storage.source_image(result["url"]).with_suffix(".json").is_file())

        def export(image, output):
            self.assertEqual(image.read_bytes(), png)
            output.write_bytes(b"glTF")
            output.with_suffix(".stl").write_bytes(b"solid")

        self.enter_patch("maker.models.release_gpu")
        self.enter_patch("maker.models.run_worker", side_effect=export)
        body = {"prompt": "chair", "image_url": result["url"]}
        model = self.client.post("/api/generate-3d", json=body).json
        for key, expected in [("model_url", b"glTF"), ("stl_url", b"solid")]:
            with self.client.get(model[key]) as file:
                self.assertEqual(file.data, expected)

    def test_legacy_link_and_character(self):
        folder = self.root / "2025-01-01"
        folder.mkdir()
        (folder / "old.png").write_bytes(b"old")
        self.assertEqual(storage.find("old.png"), folder / "old.png")
        graph = build_workflow("banana", "dancing character", 42)
        self.assertNotIn("hands", graph["7"]["inputs"]["text"])
        self.assertEqual(graph["3"]["inputs"]["seed"], 42)
