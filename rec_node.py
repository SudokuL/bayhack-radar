#!/usr/bin/env python3
"""从正在运行的 radar_node 服务录制：/events（两个雷达 + YOLO）+ /video.mjpg（画面），同一时钟。

用法: python3 rec_node.py --seconds 60 --out ~/rec/jump1
"""
import argparse, json, os, threading, time, urllib.request

def sse(url, path, stop, st):
    with open(path, "w") as f:
        while not stop.is_set():
            try:
                with urllib.request.urlopen(url, timeout=5) as r:
                    for raw in r:
                        if stop.is_set(): return
                        if raw.startswith(b"data:"):
                            d = json.loads(raw[5:]); d["t_rx"] = time.time()
                            f.write(json.dumps(d, ensure_ascii=False) + "\n"); st["events"] += 1
            except Exception as e:
                st["err"] = str(e); time.sleep(0.3)

def mjpg(url, outdir, stop, st):
    while not stop.is_set():
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                buf = b""
                while not stop.is_set():
                    buf += r.read(4096)
                    a = buf.find(b"\xff\xd8"); b = buf.find(b"\xff\xd9", a + 2)
                    if a >= 0 and b > a:
                        jpg, buf = buf[a:b + 2], buf[b + 2:]
                        with open(os.path.join(outdir, f"{int(time.time() * 1000)}.jpg"), "wb") as f: f.write(jpg)
                        st["frames"] += 1
        except Exception as e:
            st["err"] = str(e); time.sleep(0.3)

ap = argparse.ArgumentParser(); ap.add_argument("--seconds", type=float, default=60)
ap.add_argument("--base", default="http://127.0.0.1:8000"); ap.add_argument("--out", required=True)
a = ap.parse_args(); out = os.path.expanduser(a.out); os.makedirs(os.path.join(out, "frames"), exist_ok=True)
st = {"events": 0, "frames": 0}; stop = threading.Event()
for fn, args in ((sse, (a.base + "/events", os.path.join(out, "events.jsonl"))), (mjpg, (a.base + "/video.mjpg", os.path.join(out, "frames")))):
    threading.Thread(target=fn, args=(*args, stop, st), daemon=True).start()
t0 = time.time(); time.sleep(a.seconds); stop.set(); time.sleep(0.5)
st.update(t0=t0, t1=time.time()); json.dump(st, open(os.path.join(out, "meta.json"), "w")); print(json.dumps(st))
