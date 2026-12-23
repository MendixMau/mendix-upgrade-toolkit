#!/usr/bin/env python3
"""marketplace_control.py CASE BIN TMP: bin/marketplace.py against two real local https servers (self-signed), the API and the
storage host its downloads redirect to. Prints what the tool printed, its exit code, and per host which requests carried the key."""
import contextlib, http.server, io, json, os, ssl, subprocess, sys, threading, urllib.request, zipfile

case, bindir, tmp = sys.argv[1:4]
sys.path.insert(0, bindir)
import marketplace as mp

KEY = "control-key-0123456789"
os.makedirs(tmp, exist_ok=True)
pem = os.path.join(tmp, "s.pem")
subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=localhost", "-addext",
                "subjectAltName=DNS:localhost,IP:127.0.0.1", "-keyout", pem + ".k", "-out", pem + ".c"], check=True, capture_output=True)
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("project.mpr", "x" * 5000)
PKG = buf.getvalue()
seen = []


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def answer(self, code, body=b"", head=()):
        self.send_response(code)
        for k, v in head:
            self.send_header(k, v)
        if not any(k == "Content-Length" for k, _ in head):
            self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        api = self.server.label == "api"
        seen.append((self.server.label, "key" if KEY in str(self.headers) else "no key"))
        if api and self.headers.get("Authorization") != "MxToken " + KEY:
            return self.answer(401)
        if api and "/versions/" in self.path:   # .../v1/versions/<id>/download
            to = f"https://localhost:{store.server_port}/pkg?X-Signature=SIGNED-SECRET"
            return self.answer(303, head=[("Location", to.replace("https:", "http:") if case == "http" else to)])
        if api:
            off = int(self.path.split("offset=")[1])
            rows = [{"name": "Mod", "versionNumber": f"1.{n}.0", "minSupportedMendixVersion": "10.24.0", "publicationDate": "2026-01-02T00:00:00Z",
                     "downloadUrl": f"https://{mp.HOST}/v1/versions/{n}/download"} for n in range(44, -1, -1)]
            return self.answer(200, json.dumps({"items": rows[off:off + 20]}).encode())
        if case == "cut":
            self.answer(200, PKG[:100], [("Content-Length", str(len(PKG)))]); self.close_connection = True; return
        if case == "damaged":
            return self.answer(200, b"<html>not a package</html>")
        if case == "gone":
            return self.answer(503)
        self.answer(200, PKG)


def serve(label):
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); s.label = label
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain(pem + ".c", pem + ".k")
    s.socket = c.wrap_socket(s.socket, server_side=True)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


api, store = serve("api"), serve("storage")
mp.HOST = f"127.0.0.1:{api.server_port}"; mp.API = f"https://{mp.HOST}/v1/"
mp.OPENER = urllib.request.build_opener(type(next(h for h in mp.OPENER.handlers if isinstance(h, urllib.request.HTTPRedirectHandler))),
                                        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=pem + ".c")))
os.environ["MENDIX_PAT"] = "wrong-key" if case == "refused" else KEY
if case == "oddkey":
    os.environ["MENDIX_PAT"] = KEY + "\nX"
if case == "nokey":
    del os.environ["MENDIX_PAT"]
f = os.path.join(tmp, "7-1.3.0.mpk")
if case == "folder":
    open(os.path.join(tmp, "file"), "w").close(); f = os.path.join(tmp, "file", "7-1.3.0.mpk")
if case == "kept":
    open(f, "w").write("mine")
sys.argv = ["marketplace.py"] + (["versions", "7"] if case == "versions" else ["download", "7", "--version", "9.9.9" if case == "noversion" else "1.3.0", "-o", f])
out, rc = io.StringIO(), 0
with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
    try:
        mp.main()
    except mp.Stop as e:
        print(f"marketplace: {e}"); rc = e.code
text = out.getvalue()
print(text if case != "versions" else "\n".join(text.splitlines()[:3] + [f"rows {len(text.splitlines()) - 1}"]))
print("exit", rc)
for h in ("api", "storage"):
    print(f"{h}: {len([1 for x in seen if x[0] == h])} request(s), with the key {len([1 for x in seen if x == (h, 'key')])}")
print("file:", ("complete" if open(f, "rb").read() == PKG else "other content") if os.path.exists(f) else "none",
      "| leftovers:", len([x for x in os.listdir(tmp) if x.endswith(".part")]))
print("leak:", "YES" if KEY in text or "SIGNED-SECRET" in text else "none")
