"""Exercise the real HTTP client and agent loop without contacting an external model."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

from fake_device import FakeDevice, ui
from phone_use.agent import AgentLoop
from phone_use.llm import OpenAICompatibleClient
from phone_use.safety import CaptchaGuard, SafetyPolicy


@pytest.mark.parametrize("screen", ["Battery", "Display", "Sound", "Storage", "Accessibility"])
def test_settings_http_round_trip(screen):
    requests = []

    class Provider(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append((self.path, body))
            action = (dict(action="tap", x=180, y=150) if len(requests) == 1
                      else dict(action="done", summary=screen))
            data = json.dumps({"choices": [{"message": {"content": json.dumps(action)}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    device = FakeDevice([ui(f"{screen}|||[60,120][300,180]"), ui(f"{screen} details|||")])
    with HTTPServer(("127.0.0.1", 0), Provider) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            client = OpenAICompatibleClient(
                base_url=f"http://127.0.0.1:{server.server_port}/v1", model="fixture", timeout=3)
            result = AgentLoop(device=device, llm=client, guard=CaptchaGuard(),
                               policy=SafetyPolicy()).run("Open " + screen)
        finally:
            server.shutdown()
            thread.join()
    assert result.status == "done" and result.summary == screen
    assert device.actions == [("tap", 180, 150)]
    assert [path for path, _ in requests] == ["/v1/chat/completions"] * 2
    content = requests[1][1]["messages"][-1]["content"]
    assert any(c.get("text", "").find(screen + " details") >= 0 for c in content)
    assert any(c["type"] == "image_url" for c in content)
