import json
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer

from sitexray.web import make_handler


def test_web_rejects_empty_and_blocks_traversal(tmp_path):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(str(tmp_path), allow_private=False))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        assert b"SiteXray" in urllib.request.urlopen(base + "/").read()
        req = urllib.request.Request(base + "/api/scan", data=b'{"url": ""}', method="POST")
        try:
            urllib.request.urlopen(req)
            assert False
        except urllib.error.HTTPError as e:
            assert e.code == 400
        (tmp_path.parent / "outside.txt").write_text("secret")
        try:
            urllib.request.urlopen(base + "/files/../outside.txt")
            assert False
        except urllib.error.HTTPError as e:
            assert e.code == 404
        # a job against a private address fails cleanly instead of crawling it
        req = urllib.request.Request(base + "/api/scan", data=json.dumps({"url": "http://127.0.0.1:9/"}).encode(), method="POST")
        job = json.loads(urllib.request.urlopen(req).read())["job"]
        for _ in range(50):
            st = json.loads(urllib.request.urlopen(f"{base}/api/job/{job}").read())
            if st["state"] != "running":
                break
            time.sleep(0.2)
        assert st["state"] == "failed"
    finally:
        srv.shutdown()
