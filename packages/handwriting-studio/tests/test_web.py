import http.client
from io import BytesIO
import json
import threading
import unittest

from PIL import Image, ImageDraw

from handwriting_studio.web.server import LocalServer


class WebTests(unittest.TestCase):
    def setUp(self):
        self.server = LocalServer(0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]
        self.origin = f"http://127.0.0.1:{self.port}"

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(timeout=5)
        self.server.server_close()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        try:
            conn.request(method, path, body, headers or {})
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            conn.close()

    def test_upload_review_export(self):
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"Handwriting Studio", body)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        image = Image.new("L", (800, 300), 255)
        ImageDraw.Draw(image).line([(80, 110), (105, 55), (125, 108), (145, 62), (165, 105)],
                                   fill=20, width=5)
        data = BytesIO()
        image.save(data, format="PNG")
        status, _, body = self.request("POST", "/api/upload", data.getvalue(),
                                       {"Origin": self.origin, "Content-Type": "application/octet-stream"})
        self.assertEqual(status, 200, body)
        candidates = json.loads(body)["candidates"]
        key = candidates[0]["id"]
        self.assertEqual(self.request("GET", "/crop/" + key)[0], 200)
        headers = {"Origin": self.origin, "Content-Type": "application/json"}
        payload = {"confirmed": False, "decisions": {key: {"action": "accept", "text": "газ"}}}
        self.assertEqual(self.request("POST", "/api/export", json.dumps(payload), headers)[0], 400)
        payload["confirmed"] = True
        status, _, body = self.request("POST", "/api/export", json.dumps(payload), headers)
        self.assertEqual(status, 200, body)
        self.assertIn("preview.pdf", json.loads(body)["downloads"])
        self.assertTrue(self.request("GET", "/download/preview.pdf")[2].startswith(b"%PDF"))
        self.assertIn(b"data-text", self.request("GET", "/download/bank.svg")[2])
        self.assertEqual(self.request("GET", "/download/../upload")[0], 404)

    def test_cross_origin_and_invalid_input(self):
        self.assertEqual(self.request("GET", "/", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.request("POST", "/api/upload", b"x",
                                      {"Origin": "http://evil.example", "Content-Type": "application/octet-stream"})[0], 403)
        self.assertEqual(self.request("POST", "/api/upload", b"not an image",
                                      {"Origin": self.origin, "Content-Type": "application/octet-stream"})[0], 400)
        self.assertEqual(self.request("POST", "/api/export", b"{}",
                                      {"Origin": self.origin, "Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.request("GET", "/crop/p999-c99")[0], 404)