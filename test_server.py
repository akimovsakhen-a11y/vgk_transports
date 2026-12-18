"""Integration tests for local server; no real records touched."""
import importlib.util
import http.cookiejar
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

class TestServer(unittest.TestCase):
    def test_workflow(self):
        with tempfile.TemporaryDirectory(dir=os.environ.get("TEST_TMP_DIR", ".")) as tmp:
            old_dir = os.environ.get("REQUESTS_DATA_DIR")
            os.environ["REQUESTS_DATA_DIR"] = tmp
            try:
                spec = importlib.util.spec_from_file_location("test_app", Path(__file__).with_name("server.py"))
                app = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(app)
            finally:
                if old_dir is None:
                    os.environ.pop("REQUESTS_DATA_DIR", None)
                else:
                    os.environ["REQUESTS_DATA_DIR"] = old_dir
            app.TTN.mkdir(parents=True)
            app.change_user("admin", "integration-password-1", "admin")
            server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = "http://127.0.0.1:" + str(server.server_port)
            def client():
                return urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
            def req(c, path, method="GET", data=None, guard=True):
                headers = {"X-Requested-With": "VGK-Transport"} if guard else {}
                if isinstance(data, dict):
                    headers["Content-Type"] = "application/json"
                    data = json.dumps(data).encode()
                request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
                try:
                    with c.open(request, timeout=5) as response:
                        raw = response.read()
                        return response.status, json.loads(raw) if response.headers.get_content_type() == "application/json" else raw
                except urllib.error.HTTPError as error:
                    return error.code, error.read()
            admin, anon, viewer, operator = client(), client(), client(), client()
            try:
                self.assertEqual(req(anon, "/")[0], 200)
                self.assertEqual(req(anon, "/api/defaults")[0], 401)
                self.assertEqual(req(anon, "/api/requests")[0], 401)
                self.assertEqual(req(anon, "/api/login", "POST", {"username":"admin","password":"wrong"})[0], 401)
                self.assertEqual(req(admin, "/api/login", "POST", {"username":"admin","password":"integration-password-1"})[0], 200)
                self.assertEqual(req(admin, "/api/me")[1]["role"], "admin")
                self.assertEqual(req(admin, "/api/requests", "POST", {}, guard=False)[0], 403)
                sample = {"r":{"dz":"2026-12-18","di":"2026-12-19","mat":"Test <script>","vol":"200","qty":"1","tr":"Самосвал"}}
                code, r = req(admin,"/api/requests","POST",sample)
                self.assertEqual(code,201)
                self.assertEqual(r["n"],1)
                self.assertIn("&lt;script&gt;", (app.DATA/r["fn"]).read_text())
                route = "/api/requests/"+str(r["id"])
                self.assertEqual(req(admin,route,"PUT",{"done":True})[0],200)
                self.assertEqual(req(admin,route+"/ttn?name=test.pdf","POST",b"not pdf")[0],400)
                self.assertEqual(req(admin,route+"/ttn?name=test.pdf","POST",b"%PDF-1.4\n%%EOF")[0],201)
                self.assertEqual(req(admin,route+"/ttn/0")[1],b"%PDF-1.4\n%%EOF")
                self.assertEqual(req(anon,route+"/ttn/0")[0],401)
                self.assertEqual(req(admin,route+"/ttn/-1")[0],404)
                for name,role in [("viewer","viewer"),("operator","operator")]:
                    self.assertEqual(req(admin,"/api/users","POST",{"username":name,"password":"integration-password-2","role":role})[0],201)
                self.assertEqual(req(viewer,"/api/login","POST",{"username":"viewer","password":"integration-password-2"})[0],200)
                self.assertEqual(req(viewer,"/api/requests")[0],200)
                self.assertEqual(req(viewer,"/api/requests","POST",sample)[0],403)
                self.assertEqual(req(viewer,"/api/users")[0],403)
                self.assertEqual(req(operator,"/api/login","POST",{"username":"operator","password":"integration-password-2"})[0],200)
                self.assertEqual(req(operator,route,"PUT",{"done":False})[0],200)
                self.assertEqual(req(operator,route,"DELETE")[0],403)
                self.assertEqual(req(admin,route+"/ttn/0","DELETE")[0],200)
                self.assertEqual(req(admin,route,"DELETE")[0],200)
                self.assertEqual(req(admin,"/api/requests","POST",sample)[1]["n"],2)
                self.assertEqual(req(admin,"/api/users/viewer","DELETE")[0],200)
                self.assertEqual(req(viewer,"/api/me")[0],401)
                self.assertEqual(req(operator,"/api/password","POST",{"old":"integration-password-2","password":"integration-new-password"})[0],200)
                self.assertEqual(req(operator,"/api/me")[0],401)
                self.assertEqual(req(operator,"/api/login","POST",{"username":"operator","password":"integration-new-password"})[0],200)
                self.assertEqual(req(admin,"/api/logout","POST",{})[0],200)
                self.assertEqual(req(admin,"/api/me")[0],401)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()

if __name__ == "__main__":
    unittest.main()
