"""Integration tests for local server; no real records touched."""
import importlib.util
import http.cookiejar
import json
import io
import zipfile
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
            app.DEFAULTS = Path(tmp) / "test-defaults.json"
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
                self.assertEqual(req(anon,route+"/document")[0],401)
                self.assertEqual(req(anon,route+"/qr.png")[0],401)
                self.assertTrue(req(admin,route+"/qr.png")[1].startswith(b"\x89PNG\r\n\x1a\n"))
                self.assertIn(b"data:image/png;base64,",req(admin,route+"/document")[1])
                self.assertIn(b"/print.js", req(admin,route+"/document?print=1")[1])
                edited = dict(sample["r"], actual_vol="175", actual_date="2026-12-19", mat="Edited")
                result = req(admin,route,"PUT",{"r":edited,"done":True,"rev":2})
                self.assertEqual(result[0],200)
                modified=result[1]
                self.assertEqual(modified["n"],1)
                self.assertEqual(modified["files"],["test.pdf"])
                self.assertEqual(modified["actual_vol"],"175")
                self.assertEqual(req(admin,route,"PUT",{"r":edited,"done":True,"rev":2})[0],409)
                self.assertIn("Edited", (app.DATA/modified["fn"]).read_text())
                self.assertEqual(req(admin,route,"PUT",{"r":dict(edited,actual_vol="-1"),"rev":3})[0],400)
                code,copy=req(admin,"/api/requests","POST",{"r":sample["r"],"copied_from":r["id"]})
                self.assertEqual(code,201)
                self.assertEqual(copy["n"],2)
                self.assertEqual(copy["copied_from"],1)
                self.assertEqual(copy["files"],[])
                self.assertFalse(copy["done"])
                self.assertEqual(copy["actual_vol"],"")
                code,raw=req(admin,"/api/export?from=2026-12-19&to=2026-12-19")
                self.assertEqual(code,200)
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    self.assertIsNone(z.testzip())
                    self.assertIn("xl/worksheets/sheet2.xml",z.namelist())
                    sheet=z.read("xl/worksheets/sheet1.xml")
                    self.assertIn(b"175.0",sheet)
                    self.assertIn(b"Edited",sheet)
                self.assertEqual(req(admin,"/api/export?from=2026-12-20&to=2026-12-19")[0],400)
                code,backup=req(admin,"/api/backups","POST",{})
                self.assertEqual(code,201)
                self.assertIn(backup["name"],[x["name"] for x in req(admin,"/api/backups")[1]])
                code,raw=req(admin,"/api/backups/"+backup["name"])
                self.assertEqual(code,200)
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    self.assertIn("data/data.json",z.namelist())
                    self.assertIn("data/users.json",z.namelist())
                    self.assertTrue(any(x.endswith("test.pdf") for x in z.namelist()))
                    self.assertFalse(any(x.startswith("data/backups/") for x in z.namelist()))
                    self.assertIsNone(z.testzip())
                self.assertIsNotNone(app.backup_create("system",automatic=True))
                self.assertIsNone(app.backup_create("system",automatic=True))
                codes={e["action"] for e in req(admin,"/api/audit")[1]}
                self.assertTrue({"create","edit","copy","export","backup","backup_auto","backup_download","ttn_add"}.issubset(codes))
                self.assertEqual(req(anon,"/api/export")[0],401)
                self.assertEqual(req(anon,"/api/backups/"+backup["name"])[0],401)
                self.assertEqual(req(anon,route+"/ttn/0")[0],401)
                self.assertEqual(req(admin,route+"/ttn/-1")[0],404)
                for name,role in [("viewer","viewer"),("operator","operator")]:
                    self.assertEqual(req(admin,"/api/users","POST",{"username":name,"password":"integration-password-2","role":role})[0],201)
                self.assertEqual(req(viewer,"/api/login","POST",{"username":"viewer","password":"integration-password-2"})[0],200)
                self.assertEqual(req(viewer,"/api/requests")[0],200)
                self.assertEqual(req(viewer,"/api/requests","POST",sample)[0],403)
                self.assertEqual(req(viewer,"/api/users")[0],403)
                self.assertEqual(req(viewer,"/api/audit")[0],403)
                self.assertEqual(req(viewer,"/api/backups")[0],403)
                self.assertEqual(req(viewer,"/api/backups/"+backup["name"])[0],403)
                self.assertEqual(req(viewer,route,"PUT",{"r":edited,"rev":3})[0],403)
                self.assertEqual(req(viewer,route+"/document")[0],200)
                self.assertEqual(req(operator,"/api/login","POST",{"username":"operator","password":"integration-password-2"})[0],200)
                self.assertEqual(req(operator,route,"PUT",{"done":False})[0],200)
                self.assertEqual(req(operator,route,"DELETE")[0],403)
                # V4: separate user settings and protected recognition/attachment endpoints.
                for path in ("/extras.js","/manifest.webmanifest","/sw.js","/icon-192.png","/wall-ship.webp","/offline.html"):
                    self.assertEqual(req(anon,path)[0],200)
                self.assertEqual(req(anon,"/api/ocr/status")[0],401)
                self.assertEqual(req(viewer,"/api/ocr","POST",b"bad")[0],404)
                self.assertEqual(req(operator,"/api/ocr","POST",b"bad")[0],404)
                self.assertEqual(req(viewer,"/api/profile","PUT",{"display_name":"Тест","widgets":["recent","plan"],"color":"teal","density":"compact"})[0],200)
                self.assertEqual(req(viewer,"/api/me")[1]["profile"]["widgets"],["recent","plan"])
                self.assertNotEqual(req(admin,"/api/me")[1]["profile"]["display_name"],"Тест")
                self.assertEqual(req(viewer,"/api/profile","PUT",{"widgets":["bad"]})[0],400)
                avatar=Path(__file__).with_name("icon-192.png").read_bytes()
                self.assertEqual(req(viewer,"/api/profile/avatar","PUT",avatar)[0],200)
                self.assertEqual(req(viewer,"/api/profile/avatar")[1],avatar)
                self.assertEqual(req(anon,"/api/profile/avatar")[0],401)
                self.assertEqual(req(admin,"/api/profile/avatar")[0],404)
                self.assertEqual(req(viewer,"/api/profile/avatar","DELETE")[0],200)
                code, photo=req(operator,route+"/ttn?name=photo.jpg","POST",avatar)
                self.assertEqual(code,201)
                self.assertEqual(photo["uploaded_file"],"photo.png")
                self.assertEqual(req(operator,route+"/ttn/1")[1],avatar)
                review={"filename":"photo.png","fields":{"number":"001","date":"2026-12-19","material":"Уголь","volume":"5","unit":"т"}}
                self.assertEqual(req(operator,route+"/ttn/1/recognize","POST",{})[0],404)
                self.assertEqual(req(operator,route+"/ttn/1/review","PUT",review)[0],404)
                # Retain saved metadata from previous versions, even after editing a request.
                with app.LOCK:
                    items=app.read_json(app.DB,[])
                    old=app.find_request(items,str(r["id"]))
                    old["ttn_meta"]={"photo.png":{"fields":review["fields"],"reviewed_by":"operator","reviewed_at":"2026-12-19"}}
                    app.write_json(app.DB,items)
                self.assertEqual(req(operator,route,"PUT",{"done":True})[1]["ttn_meta"]["photo.png"]["fields"]["unit"],"т")
                self.assertEqual(req(admin,route+"/ttn/1","DELETE")[1]["ttn_meta"],{})
                self.assertEqual(req(admin,route+"/ttn/0","DELETE")[0],200)
                self.assertEqual(req(admin,route,"DELETE")[0],200)
                self.assertEqual(req(admin,"/api/requests","POST",sample)[1]["n"],3)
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
