"""截图用的演示后端：给 8101 端口的临时 family_care 实例灌好看的数据，并模拟设备心跳。
用法：python3 showcase_dev.py http://127.0.0.1:8101 /tmp/showcase.db [setup]
"""
import json, sqlite3, sys, time, urllib.request
from datetime import datetime, timezone, timedelta

BASE, DB = sys.argv[1], sys.argv[2]
TZ = timezone(timedelta(hours=8))
n = 0


def req(method, path, tok, body=None):
    global n
    n += 1
    if body is not None and method == "POST" and "requestId" not in body and "/device/" not in path:
        body["requestId"] = f"sc-{int(time.time())}-{n}"
    r = urllib.request.Request(BASE + path, method=method, data=None if body is None else json.dumps(body).encode(),
                               headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=5) as f:
            return json.loads(f.read() or b"{}")
    except urllib.error.HTTPError as e:
        print(method, path, e.code, e.read().decode()[:200])
        return None


def iso(t):
    return datetime.fromtimestamp(t, TZ).isoformat(timespec="seconds")


def beat(ver):
    r = req("POST", "/v1/device/status", "demo-device-d1",
            {"deviceId": "d1", "observedAt": iso(time.time()), "appliedRuleVersion": ver, "monitoring": True})
    return r["ruleVersion"] if r else ver


def setup():
    cur = req("GET", "/v1/devices/d1/rule", "demo-u1")
    body = {k: cur[k] for k in ("dayStart", "dayEnd", "syncFamily")}
    body.update(expectedVersion=cur["version"], timezone="Asia/Shanghai",
                day={"enabled": True, "limitSec": 3}, night={"enabled": True, "limitSec": 3})
    v = req("PUT", "/v1/devices/d1/rule", "demo-u1", body)["version"]
    beat(v)
    # 两条历史提醒：一条姐姐处理、一条小林处理，之后挪到前几天
    shift = {}
    for who, days in (("demo-u2", 3), ("demo-u1", 1)):
        time.sleep(1.2)   # dev/fall 的 episodeId 按秒取，同一秒会撞
        e = req("POST", "/v1/dev/fall", "demo-u1", {})
        eid, ver = e["eventId"], e["version"]
        e = req("POST", f"/v1/events/{eid}/actions", who, {"action": "claim", "expectedVersion": ver})
        req("POST", f"/v1/events/{eid}/actions", who, {"action": "resolve", "expectedVersion": e["version"],
                                                        "confirmedSafe": True})
        shift[eid] = days
    db = sqlite3.connect(DB)
    for eid, days in shift.items():
        d = days * 86400 + (days * 3907 % 20000)
        db.execute("UPDATE events SET detected_at=detected_at-?, triggered_at=triggered_at-?, received_at=received_at-?,"
                   " resolved_at=resolved_at-? WHERE event_id=?", (d, d, d, d, eid))
        # 每一步间隔拉开一点，看起来像真人操作
        for i, (k,) in enumerate(db.execute("SELECT n FROM steps WHERE event_id=? ORDER BY n", (eid,)).fetchall()):
            db.execute("UPDATE steps SET at=at-?+? WHERE event_id=? AND n=?", (d, [0, 3, 41, 95][min(i, 3)], eid, k))
    db.execute("DELETE FROM pushes")
    now = time.time()
    db.execute("UPDATE care SET start=? WHERE id=(SELECT MAX(id) FROM care)", (now - 12.4 * 86400,))
    db.commit()
    print("setup ok, rule v", v)
    return v


v = setup() if len(sys.argv) > 3 else req("GET", "/v1/devices/d1/rule", "demo-u1")["version"]
while True:
    v = beat(v)
    time.sleep(8)
