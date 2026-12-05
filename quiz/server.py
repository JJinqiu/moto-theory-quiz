"""摩托理论刷题的局域网服务：提供网页文件，并把刷题进度统一保存在电脑上，手机和电脑共用。

用法：python server.py（或双击「手机刷题.bat」）
进度文件：data/progress.json
"""
import json
import os
import socket
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

PORT = 8765
ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT, "data")
DATA_FILE = os.path.join(DATA_DIR, "progress.json")
LOCK = threading.Lock()


def empty():
    return {"v": 1, "upd": 0, "s": {}, "wb": {}, "ex": [], "pos": {}}


def load():
    try:
        with open(DATA_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("v") == 1:
            base = empty()
            base.update(data)
            return base
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        print("读取进度文件失败，按空进度处理：", e)
    return empty()


def store(data):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, DATA_FILE)


def ok_id(x):
    return isinstance(x, str) and 0 < len(x) <= 20


def merge(P, L):
    """把另一台设备原有的本地进度并进来（只在该设备第一次连上服务时发生）。"""
    newer = L.get("upd", 0) > P.get("upd", 0)
    for qid, s in (L.get("s") or {}).items():
        if not ok_id(qid) or not (isinstance(s, list) and len(s) == 3):
            continue
        if qid in P["s"]:
            a = P["s"][qid]
            P["s"][qid] = [a[0] + s[0], a[1] + s[1], s[2] if newer else a[2]]
        else:
            P["s"][qid] = list(s)
    for qid, c in (L.get("wb") or {}).items():
        if ok_id(qid) and isinstance(c, int):
            P["wb"][qid] = min(P["wb"].get(qid, c), c)
    P["ex"] = (P["ex"] + [e for e in (L.get("ex") or []) if isinstance(e, dict)])[-30:]
    for k, v in (L.get("pos") or {}).items():
        if isinstance(v, int):
            P["pos"].setdefault(k, v)


def apply(P, o):
    """与 index.html 里的 applyOp 保持同一套规则。"""
    t = o.get("t")
    if t == "rec" and ok_id(o.get("id")):
        qid = o["id"]
        s = P["s"].get(qid, [0, 0, 0])
        if o.get("ok"):
            s[0] += 1
            s[2] = 1
            if qid in P["wb"]:
                P["wb"][qid] += 1
                if P["wb"][qid] >= 2:
                    del P["wb"][qid]
        else:
            s[1] += 1
            s[2] = 0
            P["wb"][qid] = 0
        P["s"][qid] = s
    elif t == "rmwb" and ok_id(o.get("id")):
        P["wb"].pop(o["id"], None)
    elif t == "pos" and o.get("k") in ("all", "1", "4") and isinstance(o.get("i"), int):
        P["pos"][o["k"]] = o["i"]
    elif t == "exam" and isinstance(o.get("e"), dict):
        P["ex"] = (P["ex"] + [o["e"]])[-30:]
    elif t == "import" and isinstance(o.get("data"), dict):
        merge(P, o["data"])


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=ROOT, **kw)

    def end_headers(self):
        # 双击打开的 file:// 页面也能连本机服务；网页和题库不缓存，改完刷新就生效
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Private-Network", "true")
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.split("?")[0] == "/api/progress":
            with LOCK:
                return self.send_json({"data": load()})
        if self.path.startswith("/data/"):
            return self.send_error(404)
        return super().do_GET()

    def do_POST(self):
        if self.path.split("?")[0] != "/api/ops":
            return self.send_error(404)
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 2_000_000:
                return self.send_error(413)
            ops = json.loads(self.rfile.read(n) or b"{}").get("ops") or []
        except (ValueError, AttributeError):
            return self.send_error(400)
        with LOCK:
            P = load()
            for o in ops:
                if isinstance(o, dict):
                    apply(P, o)
            if ops:
                P["upd"] = int(time.time() * 1000)
                store(P)
            return self.send_json({"data": P})

    def log_message(self, fmt, *args):
        pass  # 不刷屏


def lan_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.168.0.1", 9))  # 不会真的发包，只用来找本机局域网地址
            return s.getsockname()[0]
    except OSError:
        return None


if __name__ == "__main__":
    ip = lan_ip()
    print()
    print("  电脑上打开： http://localhost:%d" % PORT)
    if ip:
        print("  手机上打开： http://%s:%d   （手机要连同一个 Wi-Fi）" % (ip, PORT))
    print()
    print("  进度保存在：", DATA_FILE)
    print("  刷题期间别关这个窗口；关掉窗口，服务就停了。")
    print("  第一次运行如果弹出 Windows 防火墙提示，勾选「专用网络」后点「允许」。")
    print()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
