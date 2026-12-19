#!/usr/bin/env python3
"""后端测试：对照交接包验收用例（A02–A22 中能在服务端验证的部分）+ 雷达适配器 + HTTP/推送长连接。

    python3 -I test_server.py
"""

import copy
import datetime as dt
import json
import os
import sys
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import server as S  # noqa: E402

TZ = S.ZoneInfo("Asia/Shanghai")
SEED = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed.json"), encoding="utf-8"))
U1, U2, U3, U9 = ("user", "u1"), ("user", "u2"), ("user", "u3"), ("user", "u9")
DEV = ("device", "d1")


class FakeClock(S.Clock):
    def __init__(self, t):
        self.t = t

    def now(self):
        return self.t


def at(hhmmss, day="2026-12-19"):
    return dt.datetime.fromisoformat(f"{day}T{hhmmss}+08:00").timestamp()


def fall(ep="ep1", rv=1, det="09:40:00", trig="09:41:01", still=61, lim=60):
    return {"deviceId": "d1", "episodeId": ep, "ruleVersion": rv, "detectedAt": f"2026-12-19T{det}+08:00",
            "triggeredAt": f"2026-12-19T{trig}+08:00", "detected": True, "stillOnFloor": True,
            "continuousStillSec": still, "limitSec": lim}


class Base(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock(at("09:41:02"))
        self.app = S.App(copy.deepcopy(SEED), S.Store(":memory:"), clock=self.clock)
        for u in ("u1", "u2", "u3"):
            self.app.update_prefs(("user", u), {"installationId": f"inst-{u}", "sound": True, "vibration": True,
                                                "permission": "GRANTED", "tokenAction": "bind",
                                                "platform": "ANDROID", "pushToken": f"stream-{u}"})

    def err(self, fn, *a):
        with self.assertRaises(S.ApiError) as cm:
            fn(*a)
        return cm.exception

    def pushes(self, kind=None):
        rows = self.app.s.q("SELECT * FROM pushes")
        return [(r["user_id"], r["kind"], r["event_id"]) for r in rows if kind is None or r["kind"] == kind]

    def rule_body(self, **kw):
        r = self.app.get_rule(U1, "d1")
        b = {k: r[k] for k in ("timezone", "dayStart", "dayEnd", "day", "night", "syncFamily")}
        b["expectedVersion"] = r["version"]
        b.update(kw)
        return b


class EventTests(Base):
    def test_A02_threshold_strict(self):
        e = self.err(self.app.report_fall, DEV, fall(ep="b", trig="09:41:00", still=60))
        self.assertEqual((e.status, e.code), (422, "INVALID_FALL"))

    def test_A03_create_and_A09_replay(self):
        code, ev = self.app.report_fall(DEV, fall())
        self.assertEqual((code, ev["status"], ev["version"]), (201, "PENDING", 1))
        self.assertEqual([s["kind"] for s in ev["timeline"]], ["DETECTED", "TRIGGERED"])
        code2, ev2 = self.app.report_fall(DEV, fall())
        self.assertEqual((code2, ev2["eventId"]), (200, ev["eventId"]))
        self.assertEqual(self.pushes("FALL_ALERT"), [("u1", "FALL_ALERT", ev["eventId"])])   # 只推第一联系人、一次
        e = self.err(self.app.report_fall, DEV, fall(trig="09:41:05", still=65))
        self.assertEqual(e.code, "REPLAY_MISMATCH")

    def test_wrong_device_and_rule_version(self):
        self.assertEqual(self.err(self.app.report_fall, U1, fall()).status, 403)
        self.assertEqual(self.err(self.app.report_fall, DEV, fall(rv=9)).code, "RULE_MISMATCH")
        self.assertEqual(self.err(self.app.report_fall, DEV, fall(lim=45, still=61)).code, "RULE_MISMATCH")

    def test_A07_rule_by_detected_time(self):
        self.app.update_rule(U1, "d1", self.rule_body(night={"enabled": True, "limitSec": 90}))
        code, ev = self.app.report_fall(DEV, fall(ep="x", rv=2, det="21:59:50", trig="22:00:51", still=61, lim=60))
        self.assertEqual((code, ev["limitSec"]), (201, 60))
        e = self.err(self.app.report_fall, DEV, fall(ep="y", rv=2, det="22:00:00", trig="22:01:01", still=61, lim=60))
        self.assertEqual(e.code, "RULE_MISMATCH")

    def test_A08_paused_window(self):
        self.app.update_rule(U1, "d1", self.rule_body(day={"enabled": False, "limitSec": 60}))
        e = self.err(self.app.report_fall, DEV, fall(rv=2))
        self.assertEqual((e.status, e.code), (422, "INVALID_FALL"))

    def test_A10_new_episode_after_resolved(self):
        _, ev = self.app.report_fall(DEV, fall())
        self.app.act(U1, ev["eventId"], {"requestId": "r", "expectedVersion": 1, "action": "resolve", "confirmedSafe": True})
        code, ev1 = self.app.report_fall(DEV, fall())
        self.assertEqual((code, ev1["status"]), (200, "RESOLVED"))
        code, ev2 = self.app.report_fall(DEV, fall(ep="ep2", det="10:00:00", trig="10:01:01"))
        self.assertEqual(code, 201)
        self.assertNotEqual(ev2["eventId"], ev["eventId"])

    def test_A12_claim_race(self):
        _, ev = self.app.report_fall(DEV, fall())
        eid = ev["eventId"]
        _, a = self.app.act(U1, eid, {"requestId": "a1", "expectedVersion": 1, "action": "claim"})
        self.assertEqual((a["status"], a["handlerId"], a["version"]), ("PROCESSING", "u1", 2))
        e = self.err(self.app.act, U2, eid, {"requestId": "b1", "expectedVersion": 1, "action": "claim"})
        self.assertEqual((e.status, e.code), (409, "ALREADY_CLAIMED"))
        self.assertEqual(self.app.get_event(U2, eid)["version"], 2)
        e = self.err(self.app.act, U2, eid, {"requestId": "b2", "expectedVersion": 2, "action": "resolve",
                                            "confirmedSafe": True})
        self.assertEqual(e.code, "ALREADY_CLAIMED")      # A16 不允许他人代替接手人关闭

    def test_A13_request_replay(self):
        _, ev = self.app.report_fall(DEV, fall())
        eid = ev["eventId"]
        body = {"requestId": "a1", "expectedVersion": 1, "action": "claim"}
        _, r1 = self.app.act(U1, eid, body)
        _, r2 = self.app.act(U1, eid, dict(body))
        self.assertEqual(r1, r2)
        self.assertEqual(self.app.get_event(U1, eid)["version"], 2)
        e = self.err(self.app.act, U1, eid, {"requestId": "a1", "expectedVersion": 1, "action": "notify_family"})
        self.assertEqual((e.status, e.code), (409, "REPLAY_MISMATCH"))

    def test_A14_notify_family(self):
        _, ev = self.app.report_fall(DEV, fall())
        eid = ev["eventId"]
        _, r = self.app.act(U2, eid, {"requestId": "n1", "expectedVersion": 1, "action": "notify_family"})
        self.assertEqual((r["status"], r["version"], r["timeline"][-1]["kind"]), ("PENDING", 2, "FAMILY_NOTIFY_QUEUED"))
        self.assertEqual(sorted(u for u, k, _ in self.pushes("NOTIFY")), ["u1", "u3"])   # 排除操作者

    def test_A15_A16_resolve(self):
        _, ev = self.app.report_fall(DEV, fall())
        eid = ev["eventId"]
        e = self.err(self.app.act, U2, eid, {"requestId": "x", "expectedVersion": 1, "action": "resolve"})
        self.assertEqual(e.status, 400)
        self.assertEqual(self.app.get_event(U2, eid)["status"], "PENDING")
        _, r = self.app.act(U2, eid, {"requestId": "y", "expectedVersion": 1, "action": "resolve", "confirmedSafe": True})
        self.assertEqual((r["status"], r["resolvedBy"], r["version"]), ("RESOLVED", "u2", 2))
        self.assertNotIn("CLAIMED", [s["kind"] for s in r["timeline"]])    # 不补造接手
        e = self.err(self.app.act, U1, eid, {"requestId": "z", "expectedVersion": 2, "action": "claim"})
        self.assertEqual(e.code, "EVENT_CLOSED")

    def test_stale_version(self):
        _, ev = self.app.report_fall(DEV, fall())
        self.app.act(U2, ev["eventId"], {"requestId": "n", "expectedVersion": 1, "action": "notify_family"})
        e = self.err(self.app.act, U1, ev["eventId"], {"requestId": "c", "expectedVersion": 1, "action": "claim"})
        self.assertEqual(e.code, "STALE_VERSION")

    def test_sync_family_pushes_all(self):
        self.app.update_rule(U1, "d1", self.rule_body(syncFamily=True))
        self.app.report_fall(DEV, fall(rv=2))
        self.assertEqual(sorted(u for u, _, _ in self.pushes("FALL_ALERT")), ["u1", "u2", "u3"])

    def test_list_events_paging(self):
        for i in range(3):
            self.app.report_fall(DEV, fall(ep=f"p{i}", det=f"1{i}:00:00", trig=f"1{i}:01:01"))
        p1 = self.app.list_events(U1, None, "2")
        self.assertEqual([e["episodeId"] for e in p1["items"]], ["p2", "p1"])
        p2 = self.app.list_events(U1, p1["nextCursor"], "2")
        self.assertEqual(([e["episodeId"] for e in p2["items"]], p2["nextCursor"]), (["p0"], None))


class HouseholdTests(Base):
    def test_A17_member_cannot_edit_rule(self):
        e = self.err(self.app.update_rule, U2, "d1", self.rule_body())
        self.assertEqual(e.status, 403)
        p = self.app.update_prefs(U2, {"installationId": "i2", "sound": False, "vibration": True,
                                       "permission": "GRANTED", "tokenAction": "keep"})
        self.assertEqual((p["sound"], p["tokenBound"]), (False, True))
        r = self.app.update_rule(U1, "d1", self.rule_body(day={"enabled": True, "limitSec": 45}))
        self.assertEqual((r["version"], r["day"]["limitSec"]), (2, 45))
        e = self.err(self.app.update_rule, U1, "d1", self.rule_body(expectedVersion=1))
        self.assertEqual(e.code, "STALE_VERSION")
        r = self.app.update_rule(U1, "d1", self.rule_body(day={"enabled": True, "limitSec": 3}))
        self.assertEqual(r["day"]["limitSec"], 3)            # 演示档：最短 3 秒
        for bad in ({"day": {"enabled": True, "limitSec": 4}}, {"day": {"enabled": True, "limitSec": 2}},
                    {"day": {"enabled": True, "limitSec": 47}}, {"day": {"enabled": True, "limitSec": 95}},
                    {"dayStart": "22:00", "dayEnd": "07:00"}, {"dayStart": "7:00"}):
            self.assertIn(self.err(self.app.update_rule, U1, "d1", self.rule_body(**bad)).status, (400, 422))

    def test_A18_waiting_device_sync(self):
        self.app.report_status(DEV, {"deviceId": "d1", "observedAt": S.iso(self.clock.t, TZ),
                                     "appliedRuleVersion": 1, "monitoring": True})
        self.app.update_rule(U1, "d1", self.rule_body(day={"enabled": True, "limitSec": 45}))
        d = self.app.home(U1)["devices"][0]
        self.assertEqual((d["rule"]["version"], d["appliedRuleVersion"], d["appliedRule"]["day"]["limitSec"]), (2, 1, 60))
        ack = self.app.report_status(DEV, {"deviceId": "d1", "observedAt": S.iso(self.clock.t, TZ),
                                           "appliedRuleVersion": 1, "monitoring": True})
        self.assertEqual(ack["ruleVersion"], 2)
        self.app.report_status(DEV, {"deviceId": "d1", "observedAt": S.iso(self.clock.t, TZ),
                                     "appliedRuleVersion": 2, "monitoring": True})
        self.assertEqual(self.app.home(U1)["devices"][0]["appliedRule"]["day"]["limitSec"], 45)

    def test_A19_test_notification(self):
        r = self.app.test_notification(U1, {"requestId": "t1"})
        self.assertEqual(r, {"type": "TEST", "queued": True})
        self.app.test_notification(U1, {"requestId": "t1"})
        self.assertEqual(self.pushes(), [("u1", "TEST", None)])
        self.assertEqual(self.app.home(U1)["stats"]["todayEventCount"], 0)
        self.app.update_prefs(U2, {"installationId": "i2", "sound": True, "vibration": True,
                                   "permission": "DENIED", "tokenAction": "unbind"})
        self.assertEqual(self.err(self.app.test_notification, U2, {"requestId": "t2"}).code, "PUSH_NOT_READY")

    def test_A20_no_permission_still_listed(self):
        self.app.update_prefs(U1, {"installationId": "i1", "sound": True, "vibration": True,
                                   "permission": "DENIED", "tokenAction": "unbind"})
        _, ev = self.app.report_fall(DEV, fall())
        self.assertEqual(self.pushes(), [])
        self.assertEqual(self.app.home(U1)["latestEvent"]["eventId"], ev["eventId"])

    def test_A21_outsider(self):
        _, ev = self.app.report_fall(DEV, fall())
        for fn, args in ((self.app.home, ()), (self.app.get_event, (ev["eventId"],)), (self.app.get_contact, ("h1",)),
                         (self.app.get_rule, ("d1",)), (self.app.list_events, (None, None))):
            self.assertEqual(self.err(fn, U9, *args).status, 403)

    def test_A22_stats_merge(self):
        self.app.devices["d2"] = {"deviceId": "d2", "name": "x", "areaId": "bed", "token": "t"}
        s = self.app.s
        s.x("INSERT INTO care (device_id,start,end) VALUES ('d1',?,?)", at("09:00:00"), at("10:00:00"))
        s.x("INSERT INTO care (device_id,start,end) VALUES ('d2',?,?)", at("09:10:00"), at("09:40:00"))
        s.x("INSERT INTO care (device_id,start,end) VALUES ('d1',?,?)", at("23:30:00", "2026-12-18"), at("00:30:00"))
        st = self.app.stats(at("12:00:00"))
        self.assertEqual(st["daily"][-1], {"date": "2026-12-19", "careSec": 3600 + 1800})
        self.assertEqual(st["daily"][-2], {"date": "2026-12-18", "careSec": 1800})
        self.assertEqual(st["careDays"], 2)

    def test_offline_device(self):
        self.app.report_status(DEV, {"deviceId": "d1", "observedAt": S.iso(self.clock.t, TZ),
                                     "appliedRuleVersion": 1, "monitoring": True})
        self.assertTrue(self.app.home(U1)["devices"][0]["online"])
        self.clock.t += 31
        d = self.app.home(U1)["devices"][0]
        self.assertEqual((d["online"], d["monitoring"]), (False, False))


# ---------------------------------------------------------------- 雷达适配器

class FakeRadar:
    def __init__(self):
        self.active = None
        self.acks = []
        self.frames = 0
        fr = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _j(self, obj):
                b = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if self.path == "/api/alarm":
                    self._j({"ok": True, "active": fr.active, "pending": [], "config": {}})
                else:
                    fr.frames += 1
                    self._j({"frames": fr.frames, "error": None, "vert": {"frames": fr.frames, "error": None},
                             "alarm": {"active": fr.active}})

            def do_POST(self):
                b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fr.acks.append(b)
                if fr.active and b.get("id") == fr.active["id"]:
                    fr.active = None
                self._j({"ok": True})
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"


class AdapterTests(Base):
    def setUp(self):
        super().setUp()
        self.radar = FakeRadar()
        self.ad = S.RadarAdapter(self.app, self.radar.url, "d1", clock=self.clock)
        self.ad.step()                    # 心跳 → 拿到规则 v1
        self.ad.step()

    def tearDown(self):
        self.radar.srv.shutdown()

    def run_for(self, sec):
        for _ in range(sec):
            self.clock.t += 1
            self.ad.step()

    def test_sync_and_monitoring(self):
        d = self.app.home(U1)["devices"][0]
        self.assertEqual((d["online"], d["monitoring"], d["appliedRuleVersion"]), (True, True, 1))

    def test_fall_triggers_after_limit_and_ack_on_resolve(self):
        t0 = self.clock.t
        self.radar.active = {"id": 5, "type": "fall", "node": "lrd-pi", "t": t0 + 3, "t_start": t0, "acked": False,
                             "recovered": False}
        self.run_for(60)                    # 恰好 60 秒：不触发
        self.assertEqual(self.app.list_events(U1, None, None)["items"], [])
        self.run_for(1)                     # 61 秒：触发
        items = self.app.list_events(U1, None, None)["items"]
        self.assertEqual(len(items), 1)
        ev = items[0]
        self.assertEqual((ev["continuousStillSec"], ev["limitSec"], ev["status"]), (61, 60, "PENDING"))
        self.run_for(5)                     # 继续躺着：不重复建单
        self.assertEqual(len(self.app.list_events(U1, None, None)["items"]), 1)
        self.radar.active["recovered"] = True
        self.run_for(2)                     # 触发后站起：不自动结案
        self.assertEqual(self.app.get_event(U1, ev["eventId"])["status"], "PENDING")
        self.app.act(U1, ev["eventId"], {"requestId": "r", "expectedVersion": 1, "action": "resolve", "confirmedSafe": True})
        time.sleep(0.3)
        self.assertEqual(self.radar.acks[-1]["id"], 5)
        self.assertIsNone(self.radar.active)

    def test_three_second_limit(self):
        self.app.update_rule(U1, "d1", self.rule_body(day={"enabled": True, "limitSec": 3},
                                                      night={"enabled": True, "limitSec": 3}))
        self.run_for(11)                    # 心跳拿到 v2
        t0 = self.clock.t
        self.radar.active = {"id": 9, "type": "fall", "t": t0 + 2, "t_start": t0, "acked": False, "recovered": False}
        self.run_for(3)
        self.assertEqual(self.app.list_events(U1, None, None)["items"], [])
        self.run_for(1)
        ev = self.app.list_events(U1, None, None)["items"]
        self.assertEqual((len(ev), ev[0]["limitSec"], ev[0]["continuousStillSec"]), (1, 3, 4))

    def test_recover_before_limit(self):
        t0 = self.clock.t
        self.radar.active = {"id": 6, "type": "fall", "t": t0 + 3, "t_start": t0, "acked": False, "recovered": False}
        self.run_for(50)
        self.radar.active["recovered"] = True
        self.run_for(20)
        self.assertEqual(self.app.list_events(U1, None, None)["items"], [])
        self.assertEqual(self.radar.acks[-1]["id"], 6)

    def test_signal_loss_cancels(self):
        t0 = self.clock.t
        self.radar.active = {"id": 7, "type": "fall", "t": t0 + 3, "t_start": t0, "acked": False, "recovered": False}
        self.run_for(30)
        self.ad.base = "http://127.0.0.1:9"       # 断线
        self.run_for(10)
        self.ad.base = self.radar.url
        self.run_for(40)                    # 断线前 30 秒不算：恢复后才 40 秒
        self.assertEqual(self.app.list_events(U1, None, None)["items"], [])
        self.run_for(25)                    # 恢复后连续 61 秒以上仍在地上：照常提醒
        items = self.app.list_events(U1, None, None)["items"]
        self.assertEqual(len(items), 1)
        self.assertGreater(items[0]["continuousStillSec"], 60)
        self.assertLess(items[0]["continuousStillSec"], 66)

    def test_test_alarm_ignored_by_default(self):
        self.radar.active = {"id": 8, "type": "test", "t": self.clock.t, "acked": False, "recovered": False}
        self.run_for(70)
        self.assertEqual(self.app.list_events(U1, None, None)["items"], [])


# ---------------------------------------------------------------- HTTP + 推送流

class HttpTests(unittest.TestCase):
    def setUp(self):
        self.app = S.App(copy.deepcopy(SEED), S.Store(":memory:"))
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), S.make_handler(self.app, None, True))
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()

    def call(self, method, path, body=None, token="demo-u1"):
        req = urllib.request.Request(self.base + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_flow_over_http_with_stream(self):
        self.assertEqual(self.call("GET", "/v1/home", token="nope")[0], 401)
        st, p = self.call("PUT", "/v1/me/notifications", {"installationId": "emu", "sound": True, "vibration": True,
                                                          "permission": "GRANTED", "tokenAction": "bind",
                                                          "platform": "ANDROID", "pushToken": "stream:emu"})
        self.assertEqual((st, p["tokenBound"]), (200, True))
        got = []
        req = urllib.request.Request(self.base + "/v1/me/stream?installationId=emu",
                                     headers={"Authorization": "Bearer demo-u1"})
        resp = urllib.request.urlopen(req, timeout=30)

        def reader():
            for line in resp:
                if line.startswith(b"data: {\"type\""):
                    got.append(json.loads(line[6:]))
        threading.Thread(target=reader, daemon=True).start()
        st, ev = self.call("POST", "/v1/dev/fall", {})
        self.assertEqual(st, 201)
        st, t = self.call("POST", "/v1/me/test-notification", {"requestId": "t1"})
        self.assertEqual((st, t["queued"]), (202, True))
        for _ in range(50):
            if any(g["type"] == "TEST" for g in got):
                break
            time.sleep(0.1)
        types = [g["type"] for g in got]
        self.assertIn("FALL_ALERT", types)
        self.assertIn("TEST", types)
        self.assertEqual(next(g for g in got if g["type"] == "FALL_ALERT")["eventId"], ev["eventId"])
        st, e = self.call("POST", f"/v1/events/{ev['eventId']}/actions", {"requestId": "c", "expectedVersion": 1,
                                                                         "action": "claim"}, token="demo-u2")
        self.assertEqual((st, e["handlerId"]), (200, "u2"))
        st, e = self.call("POST", f"/v1/events/{ev['eventId']}/actions", {"requestId": "c", "expectedVersion": 2,
                                                                         "action": "resolve", "confirmedSafe": True})
        self.assertEqual((st, e["code"]), (409, "ALREADY_CLAIMED"))
        self.assertEqual(self.call("GET", "/v1/households/h1/contact")[1], {"name": "妈妈", "phone": None})
        self.assertEqual(self.call("GET", "/v1/home", token="demo-u9")[0], 403)
        resp.close()


if __name__ == "__main__":
    unittest.main(verbosity=1)
