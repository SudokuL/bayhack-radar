#!/usr/bin/env python3
"""家人看护后端：实现交接包 openapi.json 的 11 个 /v1 接口，外加雷达适配器和 App 推送长连接。

只用 Python 标准库 + SQLite，和 radar_node.py 一起放在树莓派上跑：

    python3 server.py --port 8100 --db ~/family-care/care.db --radar http://127.0.0.1:8000

组成：
  - /v1 接口：家庭概览、规则、个人通知偏好、设备心跳与倒地上报、事件列表 / 详情 / 处理、按需取号、测试通知。
  - 雷达适配器（--radar）：扮演终端 d1。轮询 radar-node 的 /api/alarm 和 /api/latest，
    把"竖装 LD2450 判定倒地后一直在低位"换算成交接包要求的 detected / stillOnFloor / continuousStillSec，
    严格超过已生效阈值才走 reportFall；家属确认平安后回调 radar-node 的 /api/alarm/ack 停掉现场报警。
  - 推送：没有接 FCM。App 前台服务连 GET /v1/me/stream（SSE）收 FALL_ALERT / TEST，离线期间的消息上线后补发。

凭据和预置家庭在 seed.json（演示用测试令牌，只在内网用）。
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import uuid
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
# 交接包原型是 30–90 秒、每档 5 秒；黑客松现场演示放开到最短 3 秒（3、5、10 … 90）
LIMIT_CHOICES = [3] + list(range(5, 91, 5))
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def log(msg: str):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def bad(msg):
    return ApiError(400, "BAD_REQUEST", msg)


# ---------------------------------------------------------------- 时间

class Clock:
    """可替换的时钟（测试里拨快）。"""

    def now(self) -> float:
        return time.time()


def iso(ts: float | None, tz: ZoneInfo) -> str | None:
    if ts is None:
        return None
    return dt.datetime.fromtimestamp(ts, tz).isoformat(timespec="seconds")


def parse_iso(s, field: str) -> float:
    if not isinstance(s, str):
        raise bad(f"{field} 必须是带时区的 ISO 8601 时间")
    try:
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        raise bad(f"{field} 不是合法时间：{s}") from None
    if d.tzinfo is None:
        raise bad(f"{field} 缺少时区")
    return d.timestamp()


def period_of(ts: float, rule: dict, tz: ZoneInfo) -> str:
    """日间含 dayStart、不含 dayEnd，其余为夜间。"""
    hm = dt.datetime.fromtimestamp(ts, tz).strftime("%H:%M")
    return "day" if rule["dayStart"] <= hm < rule["dayEnd"] else "night"


# ---------------------------------------------------------------- 校验

def need(body: dict, field: str, typ, *, allow_none=False):
    if field not in body:
        raise bad(f"缺少字段 {field}")
    v = body[field]
    if v is None and allow_none:
        return v
    if typ is int:
        ok = isinstance(v, int) and not isinstance(v, bool)
    else:
        ok = isinstance(v, typ)
    if not ok:
        raise bad(f"字段 {field} 类型不对")
    return v


def check_window(w, name: str) -> dict:
    if not isinstance(w, dict):
        raise bad(f"{name} 必须是对象")
    en = need(w, "enabled", bool)
    lim = need(w, "limitSec", int)
    if lim not in LIMIT_CHOICES:
        raise ApiError(422, "BAD_REQUEST", f"{name}.limitSec 只能是 3 秒或 5–90 秒（每档 5 秒）")
    return {"enabled": en, "limitSec": lim}


def body_hash(body: dict) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# ---------------------------------------------------------------- 存储

SCHEMA = """
CREATE TABLE IF NOT EXISTS rules (device_id TEXT, version INTEGER, body TEXT, created REAL,
    PRIMARY KEY (device_id, version));
CREATE TABLE IF NOT EXISTS devices (device_id TEXT PRIMARY KEY, applied_version INTEGER DEFAULT 0,
    last_seen REAL, monitoring INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS applied_history (device_id TEXT, version INTEGER, at REAL);
CREATE TABLE IF NOT EXISTS care (id INTEGER PRIMARY KEY, device_id TEXT, start REAL, end REAL);
CREATE TABLE IF NOT EXISTS events (seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE,
    device_id TEXT, episode_id TEXT, area_id TEXT, rule_version INTEGER, detected_at REAL, triggered_at REAL,
    still_sec INTEGER, limit_sec INTEGER, received_at REAL, status TEXT, version INTEGER,
    handler_id TEXT, resolved_by TEXT, resolved_at REAL, UNIQUE (device_id, episode_id));
CREATE TABLE IF NOT EXISTS steps (event_id TEXT, n INTEGER, kind TEXT, at REAL, actor_id TEXT);
CREATE TABLE IF NOT EXISTS requests (user_id TEXT, request_id TEXT, scope TEXT, hash TEXT,
    status INTEGER, response TEXT, PRIMARY KEY (user_id, request_id));
CREATE TABLE IF NOT EXISTS prefs (user_id TEXT PRIMARY KEY, installation_id TEXT, sound INTEGER, vibration INTEGER,
    permission TEXT, token_bound INTEGER, platform TEXT, push_token TEXT);
CREATE TABLE IF NOT EXISTS pushes (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, installation_id TEXT,
    kind TEXT, event_id TEXT, dedupe TEXT UNIQUE, payload TEXT, created REAL, sent REAL);
"""


class Store:
    def __init__(self, path: str):
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.lock = threading.RLock()

    def tx(self):
        return _Tx(self)

    def q(self, sql, *args):
        return self.db.execute(sql, args).fetchall()

    def q1(self, sql, *args):
        return self.db.execute(sql, args).fetchone()

    def x(self, sql, *args):
        return self.db.execute(sql, args)


class _Tx:
    def __init__(self, s: Store):
        self.s = s

    def __enter__(self):
        self.s.lock.acquire()
        self.s.db.execute("BEGIN IMMEDIATE")
        return self.s

    def __exit__(self, et, ev, tb):
        try:
            self.s.db.execute("ROLLBACK" if et else "COMMIT")
        finally:
            self.s.lock.release()
        return False


# ---------------------------------------------------------------- 推送

class Hub:
    """App 长连接：持久消息（FALL_ALERT / TEST）写 pushes 表，连上后按用户补发；刷新提示只发在线的。"""

    def __init__(self):
        self.cond = threading.Condition()
        self.conns: list = []   # 每条连接一个 dict：user、inst、queue

    def attach(self, user, inst):
        c = {"user": user, "inst": inst, "queue": deque(maxlen=50)}
        with self.cond:
            self.conns.append(c)
        return c

    def detach(self, c):
        with self.cond:
            if c in self.conns:
                self.conns.remove(c)

    def wake(self):
        with self.cond:
            self.cond.notify_all()

    def broadcast(self, msg: dict, users=None):
        with self.cond:
            for c in self.conns:
                if users is None or c["user"] in users:
                    c["queue"].append(msg)
            self.cond.notify_all()

    def online(self, user) -> bool:
        with self.cond:
            return any(c["user"] == user for c in self.conns)


# ---------------------------------------------------------------- 业务

class App:
    def __init__(self, seed: dict, store: Store, clock: Clock | None = None, offline_sec: float = 30.0,
                 contact_phone: str | None = None):
        self.seed, self.s, self.clock = seed, store, clock or Clock()
        self.offline_sec = offline_sec
        h = seed["household"]
        self.hid, self.hname = h["householdId"], h["householdName"]
        self.tzname = h["timezone"]
        self.tz = ZoneInfo(self.tzname)
        self.contact = {"name": h["contact"]["name"], "phone": contact_phone or h["contact"].get("phone")}
        self.areas = seed["areas"]
        self.devices = {d["deviceId"]: d for d in seed["devices"]}
        self.members = sorted(seed["members"], key=lambda m: m["priority"])
        self.member_ids = {m["userId"]: m for m in self.members}
        self.tokens = {}
        for m in seed["members"] + seed.get("outsiders", []):
            self.tokens[m["token"]] = ("user", m["userId"])
        for d in seed["devices"]:
            self.tokens[d["token"]] = ("device", d["deviceId"])
        self.hub = Hub()
        self.on_resolved = []      # 回调：雷达适配器在这里挂"确认平安后停现场报警"
        with self.s.tx() as s:
            for d in self.devices:
                s.x("INSERT OR IGNORE INTO devices (device_id) VALUES (?)", d)
                if not s.q1("SELECT 1 FROM rules WHERE device_id=?", d):
                    r = dict(seed["rule"])
                    s.x("INSERT INTO rules VALUES (?,?,?,?)", d, 1, json.dumps(r), self.clock.now())

    # ---- 身份
    def auth(self, header: str | None):
        if not header or not header.startswith("Bearer "):
            raise ApiError(401, "UNAUTHORIZED", "缺少登录凭据")
        who = self.tokens.get(header[7:].strip())
        if not who:
            raise ApiError(401, "UNAUTHORIZED", "登录凭据无效")
        return who

    def member(self, who) -> dict:
        if who[0] != "user" or who[1] not in self.member_ids:
            raise ApiError(403, "FORBIDDEN", "没有这个家庭的访问权限")
        return self.member_ids[who[1]]

    def device_of(self, device_id) -> dict:
        d = self.devices.get(device_id)
        if not d:
            raise ApiError(404, "NOT_FOUND", "没有这个设备")
        return d

    # ---- 规则
    def rule_row(self, device_id, version=None):
        if version is None:
            r = self.s.q1("SELECT * FROM rules WHERE device_id=? ORDER BY version DESC LIMIT 1", device_id)
        else:
            r = self.s.q1("SELECT * FROM rules WHERE device_id=? AND version=?", device_id, version)
        if not r:
            return None
        return {"deviceId": device_id, "version": r["version"], "timezone": self.tzname, **json.loads(r["body"])}

    def get_rule(self, who, device_id):
        self.device_of(device_id)
        if who[0] == "device":
            if who[1] != device_id:
                raise ApiError(403, "FORBIDDEN", "设备只能读取自己的规则")
        else:
            self.member(who)
        with self.s.lock:
            return self.rule_row(device_id)

    def update_rule(self, who, device_id, body):
        m = self.member(who)
        self.device_of(device_id)
        if m["role"] != "ADMIN":
            raise ApiError(403, "FORBIDDEN", "只有家庭管理员能修改提醒规则")
        exp = need(body, "expectedVersion", int)
        tzv = need(body, "timezone", str)
        if tzv != self.tzname:
            raise bad("timezone 必须是家庭时区 " + self.tzname)
        ds, de = need(body, "dayStart", str), need(body, "dayEnd", str)
        if not HHMM.match(ds) or not HHMM.match(de):
            raise bad("dayStart / dayEnd 须为 24 小时制 HH:mm")
        if ds >= de:
            raise ApiError(422, "BAD_REQUEST", "日间开始时间必须早于结束时间")
        new = {"dayStart": ds, "dayEnd": de, "day": check_window(body.get("day"), "day"),
               "night": check_window(body.get("night"), "night"), "syncFamily": need(body, "syncFamily", bool)}
        with self.s.tx() as s:
            cur = self.rule_row(device_id)
            if exp != cur["version"]:
                raise ApiError(409, "STALE_VERSION", f"规则已被更新到版本 {cur['version']}，请刷新后再改")
            ver = cur["version"] + 1
            s.x("INSERT INTO rules VALUES (?,?,?,?)", device_id, ver, json.dumps(new), self.clock.now())
        log(f"规则 {device_id} → v{ver} by {m['userId']}: {new}")
        self.hub.broadcast({"type": "HOME_UPDATED"})
        return self.rule_row(device_id, ver)

    # ---- 设备
    def report_status(self, who, body):
        did = need(body, "deviceId", str)
        if who[0] != "device" or who[1] != did:
            raise ApiError(403, "FORBIDDEN", "设备身份与 deviceId 不符")
        parse_iso(need(body, "observedAt", str), "observedAt")
        applied = need(body, "appliedRuleVersion", int)
        mon = need(body, "monitoring", bool)
        now = self.clock.now()
        with self.s.tx() as s:
            cur = self.rule_row(did)
            if applied < 0 or applied > cur["version"] or (applied and not self.rule_row(did, applied)):
                raise ApiError(409, "RULE_MISMATCH", "设备上报的规则版本不存在")
            row = s.q1("SELECT * FROM devices WHERE device_id=?", did)
            changed = row["applied_version"] != applied or bool(row["monitoring"]) != mon or \
                row["last_seen"] is None or now - row["last_seen"] > self.offline_sec
            if row["applied_version"] != applied:
                s.x("INSERT INTO applied_history VALUES (?,?,?)", did, applied, now)
            s.x("UPDATE devices SET applied_version=?, last_seen=?, monitoring=? WHERE device_id=?",
                applied, now, int(mon), did)
            if mon:   # 看护区间：上次心跳在离线门限内就续上，否则新开一段
                last = s.q1("SELECT * FROM care WHERE device_id=? ORDER BY end DESC LIMIT 1", did)
                if last and now - last["end"] <= self.offline_sec and row["monitoring"]:
                    s.x("UPDATE care SET end=? WHERE id=?", now, last["id"])
                else:
                    s.x("INSERT INTO care (device_id, start, end) VALUES (?,?,?)", did, now, now)
        if changed:
            self.hub.broadcast({"type": "HOME_UPDATED"})
        return {"serverTime": iso(now, self.tz), "ruleVersion": cur["version"]}

    def report_fall(self, who, body):
        did = need(body, "deviceId", str)
        if who[0] != "device" or who[1] != did:
            raise ApiError(403, "FORBIDDEN", "设备身份与 deviceId 不符")
        dev = self.device_of(did)
        ep = need(body, "episodeId", str)
        rv = need(body, "ruleVersion", int)
        t_det = parse_iso(need(body, "detectedAt", str), "detectedAt")
        t_trig = parse_iso(need(body, "triggeredAt", str), "triggeredAt")
        still = need(body, "continuousStillSec", int)
        lim = need(body, "limitSec", int)
        if need(body, "detected", bool) is not True or need(body, "stillOnFloor", bool) is not True:
            raise ApiError(422, "INVALID_FALL", "只有识别到倒地且仍在地面才能上报")
        now = self.clock.now()
        with self.s.tx() as s:
            old = s.q1("SELECT * FROM events WHERE device_id=? AND episode_id=?", did, ep)
            if old:   # 同一次倒地补报：返回原事件，不重复推送
                same = (old["rule_version"], round(old["detected_at"]), round(old["triggered_at"]), old["limit_sec"]) == \
                       (rv, round(t_det), round(t_trig), lim)
                if not same:
                    raise ApiError(409, "REPLAY_MISMATCH", "同一 episodeId 的补报内容和首次不一致")
                return 200, self.event_json(old["event_id"])
            rule = self.rule_row(did, rv)
            if not rule:
                raise ApiError(409, "RULE_MISMATCH", f"规则版本 {rv} 不存在，需要核实")
            win = rule[period_of(t_det, rule, self.tz)]
            if not win["enabled"]:
                raise ApiError(422, "INVALID_FALL", "检测时刻所在时段的倒地提醒已暂停")
            if lim != win["limitSec"]:
                raise ApiError(409, "RULE_MISMATCH", f"上报阈值 {lim} 秒与规则 v{rv} 的 {win['limitSec']} 秒不符")
            if still <= lim:
                raise ApiError(422, "INVALID_FALL", f"连续未动 {still} 秒未严格超过阈值 {lim} 秒")
            if t_trig < t_det or t_trig - t_det + 1 < still:
                raise ApiError(422, "INVALID_FALL", "触发时间与检测时间、未动时长对不上")
            n = s.q1("SELECT COUNT(*) c FROM events")["c"] + 1
            eid = f"e{n}"
            while s.q1("SELECT 1 FROM events WHERE event_id=?", eid):
                n += 1
                eid = f"e{n}"
            s.x("""INSERT INTO events (event_id, device_id, episode_id, area_id, rule_version, detected_at, triggered_at,
                   still_sec, limit_sec, received_at, status, version) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                eid, did, ep, dev["areaId"], rv, t_det, t_trig, still, lim, now, "PENDING", 1)
            s.x("INSERT INTO steps VALUES (?,?,?,?,?)", eid, 1, "DETECTED", t_det, None)
            s.x("INSERT INTO steps VALUES (?,?,?,?,?)", eid, 2, "TRIGGERED", t_trig, None)
            targets = self.members if rule["syncFamily"] else self.members[:1]
            area = self.area_name(dev["areaId"])
            delayed = now - t_trig > 120
            title = f"{self.short_home()} · {area}疑似有人倒地"
            body_txt = f"已超过 {lim} 秒未动，请立即联系{self.contact['name']}确认情况。"
            if delayed:
                body_txt = f"（延迟送达，发生于 {dt.datetime.fromtimestamp(t_trig, self.tz).strftime('%m-%d %H:%M')}）" + body_txt
            queued = self._queue(s, [m["userId"] for m in targets], "FALL_ALERT", eid, f"auto:{eid}",
                                 {"type": "FALL_ALERT", "eventId": eid, "title": title, "body": body_txt})
        log(f"新事件 {eid} {did}/{ep} 未动 {still}s > {lim}s，推送排队 {queued}")
        self.hub.broadcast({"type": "EVENT_UPDATED", "eventId": eid})
        return 201, self.event_json(eid)

    def _queue(self, s, users, kind, eid, dedupe, payload, inst=None) -> list:
        """按用户排队持久推送。只发给已开启通知并绑定本机的人；同一 dedupe 键只排一次。"""
        out = []
        for u in users:
            p = s.q1("SELECT * FROM prefs WHERE user_id=?", u)
            if not p or not p["token_bound"] or p["permission"] != "GRANTED":
                continue
            cur = s.x("INSERT OR IGNORE INTO pushes (user_id, installation_id, kind, event_id, dedupe, payload, created)"
                      " VALUES (?,?,?,?,?,?,?)", u, inst, kind, eid, f"{dedupe}:{u}", json.dumps(payload, ensure_ascii=False),
                      self.clock.now())
            if cur.rowcount:
                out.append(u)
        self.hub.wake()
        return out

    # ---- 事件
    def area_name(self, aid):
        return next((a["name"] for a in self.areas if a["areaId"] == aid), aid)

    def short_home(self):
        return self.hname[:-2] + "家" if self.hname.endswith("的家") else self.hname

    def event_json(self, eid) -> dict:
        r = self.s.q1("SELECT * FROM events WHERE event_id=?", eid)
        if not r:
            raise ApiError(404, "NOT_FOUND", "没有这条提醒")
        steps = self.s.q("SELECT * FROM steps WHERE event_id=? ORDER BY n", eid)
        z = self.tz
        return {
            "eventId": r["event_id"], "householdId": self.hid, "areaId": r["area_id"],
            "areaName": self.area_name(r["area_id"]), "deviceId": r["device_id"], "episodeId": r["episode_id"],
            "ruleVersion": r["rule_version"], "detectedAt": iso(r["detected_at"], z), "triggeredAt": iso(r["triggered_at"], z),
            "detected": True, "stillOnFloor": True, "continuousStillSec": r["still_sec"], "limitSec": r["limit_sec"],
            "receivedAt": iso(r["received_at"], z), "status": r["status"], "version": r["version"],
            "handlerId": r["handler_id"], "resolvedBy": r["resolved_by"], "resolvedAt": iso(r["resolved_at"], z),
            "timeline": [{"kind": x["kind"], "at": iso(x["at"], z), "actorId": x["actor_id"]} for x in steps],
        }

    def get_event(self, who, eid):
        self.member(who)
        with self.s.lock:
            return self.event_json(eid)

    def list_events(self, who, cursor, limit):
        self.member(who)
        try:
            off = int(cursor) if cursor else 0
            lim = int(limit) if limit else 20
        except ValueError:
            raise bad("cursor / limit 不合法") from None
        if off < 0 or not (1 <= lim <= 50):
            raise bad("limit 需在 1–50")
        with self.s.lock:
            rows = self.s.q("SELECT event_id FROM events ORDER BY triggered_at DESC, seq DESC LIMIT ? OFFSET ?",
                            lim + 1, off)
            items = [self.event_json(r["event_id"]) for r in rows[:lim]]
        return {"items": items, "nextCursor": str(off + lim) if len(rows) > lim else None}

    def act(self, who, eid, body):
        m = self.member(who)
        uid = m["userId"]
        rid = need(body, "requestId", str)
        exp = need(body, "expectedVersion", int)
        action = need(body, "action", str)
        if action not in ("claim", "notify_family", "resolve"):
            raise bad("action 只能是 claim / notify_family / resolve")
        if action == "resolve" and body.get("confirmedSafe") is not True:
            raise bad("确认平安必须带 confirmedSafe=true")
        h = body_hash({**body, "_event": eid})
        resolved = None
        with self.s.tx() as s:
            old = s.q1("SELECT * FROM requests WHERE user_id=? AND request_id=?", uid, rid)
            if old:
                if old["hash"] != h:
                    raise ApiError(409, "REPLAY_MISMATCH", "同一 requestId 已用于不同的操作")
                return old["status"], json.loads(old["response"])
            r = s.q1("SELECT * FROM events WHERE event_id=?", eid)
            if not r:
                raise ApiError(404, "NOT_FOUND", "没有这条提醒")
            if r["status"] == "RESOLVED":
                raise ApiError(409, "EVENT_CLOSED", "这条提醒已经确认平安")
            mine = r["handler_id"] == uid
            if r["status"] == "PROCESSING" and not mine and action in ("claim", "resolve"):
                name = self.member_ids.get(r["handler_id"], {}).get("name", "其他家人")
                raise ApiError(409, "ALREADY_CLAIMED", f"{name}已在处理，只有接手人能确认平安")
            if exp != r["version"]:
                raise ApiError(409, "STALE_VERSION", "提醒已有更新，请刷新后再操作")
            now = self.clock.now()
            n = s.q1("SELECT MAX(n) m FROM steps WHERE event_id=?", eid)["m"] + 1
            if action == "claim":
                if not mine:
                    s.x("UPDATE events SET status='PROCESSING', handler_id=?, version=version+1 WHERE event_id=?", uid, eid)
                    s.x("INSERT INTO steps VALUES (?,?,?,?,?)", eid, n, "CLAIMED", now, uid)
            elif action == "notify_family":
                others = [x["userId"] for x in self.members if x["userId"] != uid]
                if not others:
                    raise ApiError(409, "PUSH_NOT_READY", "没有其他授权家人可通知")
                area = self.area_name(r["area_id"])
                self._queue(s, others, "NOTIFY", eid, f"notify:{uid}:{rid}",
                            {"type": "FALL_ALERT", "eventId": eid,
                             "title": f"{m['name']}请你一起关注：{area}疑似有人倒地",
                             "body": f"请尽快联系{self.contact['name']}确认情况。"})
                s.x("UPDATE events SET version=version+1 WHERE event_id=?", eid)
                s.x("INSERT INTO steps VALUES (?,?,?,?,?)", eid, n, "FAMILY_NOTIFY_QUEUED", now, uid)
            else:
                s.x("""UPDATE events SET status='RESOLVED', resolved_by=?, resolved_at=?, version=version+1
                       WHERE event_id=?""", uid, now, eid)
                s.x("INSERT INTO steps VALUES (?,?,?,?,?)", eid, n, "RESOLVED", now, uid)
            ev = self.event_json(eid)
            s.x("INSERT INTO requests VALUES (?,?,?,?,?,?)", uid, rid, "event", h, 200, json.dumps(ev, ensure_ascii=False))
            if action == "resolve":
                resolved = ev
        log(f"事件 {eid} {action} by {uid} → {ev['status']} v{ev['version']}")
        self.hub.broadcast({"type": "EVENT_UPDATED", "eventId": eid})
        if resolved:
            for cb in self.on_resolved:
                try:
                    cb(resolved, m)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
        return 200, ev

    # ---- 联系人 / 偏好 / 测试
    def get_contact(self, who, hid):
        self.member(who)
        if hid != self.hid:
            raise ApiError(403, "FORBIDDEN", "没有这个家庭的访问权限")
        return dict(self.contact)

    def prefs_json(self, uid) -> dict:
        p = self.s.q1("SELECT * FROM prefs WHERE user_id=?", uid)
        if not p:
            return {"installationId": "", "sound": True, "vibration": True, "permission": "UNKNOWN", "tokenBound": False}
        return {"installationId": p["installation_id"], "sound": bool(p["sound"]), "vibration": bool(p["vibration"]),
                "permission": p["permission"], "tokenBound": bool(p["token_bound"])}

    def update_prefs(self, who, body):
        if who[0] != "user":
            raise ApiError(403, "FORBIDDEN", "只有家属账号能设置手机通知")
        uid = who[1]
        inst = need(body, "installationId", str)
        snd, vib = need(body, "sound", bool), need(body, "vibration", bool)
        perm = need(body, "permission", str)
        act = need(body, "tokenAction", str)
        if perm not in ("GRANTED", "DENIED", "UNKNOWN") or act not in ("keep", "bind", "unbind"):
            raise bad("permission / tokenAction 取值不对")
        with self.s.tx() as s:
            p = s.q1("SELECT * FROM prefs WHERE user_id=?", uid)
            bound = bool(p["token_bound"]) if p else False
            plat, tok = (p["platform"], p["push_token"]) if p else (None, None)
            if act == "bind":
                plat, tok = need(body, "platform", str), need(body, "pushToken", str)
                if plat not in ("IOS", "ANDROID", "WEB") or not tok:
                    raise bad("绑定需要 platform 和 pushToken")
                bound = True
            elif act == "unbind":
                bound, tok = False, None
            if perm != "GRANTED":
                bound = False
            s.x("INSERT OR REPLACE INTO prefs VALUES (?,?,?,?,?,?,?,?)", uid, inst, int(snd), int(vib), perm,
                int(bound), plat, tok)
        return self.prefs_json(uid)

    def test_notification(self, who, body):
        if who[0] != "user":
            raise ApiError(403, "FORBIDDEN", "只有家属账号能发测试通知")
        uid = who[1]
        rid = need(body, "requestId", str)
        with self.s.tx() as s:
            if s.q1("SELECT 1 FROM requests WHERE user_id=? AND request_id=?", uid, rid):
                return {"type": "TEST", "queued": True}
            p = s.q1("SELECT * FROM prefs WHERE user_id=?", uid)
            if not p or not p["token_bound"] or p["permission"] != "GRANTED":
                raise ApiError(409, "PUSH_NOT_READY", "本机通知未开启或未绑定，无法发送测试")
            s.x("INSERT INTO pushes (user_id, installation_id, kind, event_id, dedupe, payload, created) VALUES (?,?,?,?,?,?,?)",
                uid, p["installation_id"], "TEST", None, f"test:{uid}:{rid}",
                json.dumps({"type": "TEST", "title": "测试提醒", "body": "这是你发出的通知测试，无需处理。"}, ensure_ascii=False),
                self.clock.now())
            s.x("INSERT INTO requests VALUES (?,?,?,?,?,?)", uid, rid, "test", "", 202, "{}")
        self.hub.wake()
        return {"type": "TEST", "queued": True}

    # ---- 首页
    def home(self, who):
        m = self.member(who)
        now = self.clock.now()
        with self.s.lock:
            devs = []
            for did, d in self.devices.items():
                row = self.s.q1("SELECT * FROM devices WHERE device_id=?", did)
                online = row["last_seen"] is not None and now - row["last_seen"] <= self.offline_sec
                dj = {"deviceId": did, "name": d["name"], "areaId": d["areaId"], "online": online,
                      "lastSeenAt": iso(row["last_seen"], self.tz), "monitoring": bool(row["monitoring"]) and online,
                      "rule": self.rule_row(did), "appliedRuleVersion": row["applied_version"]}
                if row["applied_version"]:
                    dj["appliedRule"] = self.rule_row(did, row["applied_version"])
                devs.append(dj)
            latest = self.s.q1("SELECT event_id FROM events WHERE status!='RESOLVED' ORDER BY triggered_at DESC LIMIT 1") \
                or self.s.q1("SELECT event_id FROM events ORDER BY triggered_at DESC, seq DESC LIMIT 1")
            out = {
                "householdId": self.hid, "householdName": self.hname, "timezone": self.tzname,
                "currentUserId": m["userId"],
                "areas": [{"areaId": a["areaId"], "name": a["name"],
                           "deviceIds": [d for d, x in self.devices.items() if x["areaId"] == a["areaId"]]}
                          for a in self.areas],
                "devices": devs, "members": [{k: x[k] for k in ("userId", "name", "role", "priority")} for x in self.members],
                "contact": {"name": self.contact["name"], "householdId": self.hid},
                "stats": self.stats(now), "preferences": self.prefs_json(m["userId"]),
                "careLog": self.care_log(now),
            }
            if latest:
                out["latestEvent"] = self.event_json(latest["event_id"])
        return out

    def _merged_care(self):
        iv = sorted((r["start"], r["end"]) for r in self.s.q("SELECT start, end FROM care"))
        out = []
        for a, b in iv:
            if out and a <= out[-1][1]:
                out[-1][1] = max(out[-1][1], b)
            else:
                out.append([a, b])
        return out

    def _day_bounds(self, d: dt.date):
        a = dt.datetime.combine(d, dt.time(0), self.tz).timestamp()
        b = dt.datetime.combine(d + dt.timedelta(days=1), dt.time(0), self.tz).timestamp()
        return a, b

    def stats(self, now):
        merged = self._merged_care()
        per_day: dict = {}
        for a, b in merged:   # 家庭维度先合并重叠，再按本地日拆分
            t = a
            while t < b:
                d = dt.datetime.fromtimestamp(t, self.tz).date()
                _, end = self._day_bounds(d)
                seg = min(b, end) - t
                per_day[d] = per_day.get(d, 0) + seg
                t = min(b, end)
        today = dt.datetime.fromtimestamp(now, self.tz).date()
        daily = []
        for i in range(6, -1, -1):
            d = today - dt.timedelta(days=i)
            daily.append({"date": d.isoformat(), "careSec": int(min(86400, per_day.get(d, 0)))})
        a, b = self._day_bounds(today)
        cnt = self.s.q1("SELECT COUNT(*) c FROM events WHERE triggered_at>=? AND triggered_at<?", a, b)["c"]
        return {"careDays": sum(1 for v in per_day.values() if v >= 1), "daily": daily, "todayEventCount": cnt}

    def care_log(self, now):
        """日夜开启记录：看护区间开始时、以及区间内每次跨过日夜分界，按当时设备已应用的规则记一条。"""
        out = []
        since = now - 7 * 86400
        for did in self.devices:
            hist = self.s.q("SELECT version, at FROM applied_history WHERE device_id=? ORDER BY at", did)

            def rule_at(t):
                v = 0
                for h in hist:
                    if h["at"] <= t:
                        v = h["version"]
                return self.rule_row(did, v) if v else None
            for r in self.s.q("SELECT start, end FROM care WHERE device_id=? AND end>=?", did, since):
                a, b = max(r["start"], since), r["end"]
                rule = rule_at(a)
                if rule:
                    p = period_of(a, rule, self.tz)
                    if rule[p]["enabled"]:
                        out.append((a, did, p))
                d = dt.datetime.fromtimestamp(a, self.tz).date()
                while True:
                    rule_d = rule_at(self._day_bounds(d)[0]) or rule
                    if not rule_d:
                        break
                    for key, p in (("dayStart", "day"), ("dayEnd", "night")):
                        hh, mm = map(int, rule_d[key].split(":"))
                        t = dt.datetime.combine(d, dt.time(hh, mm), self.tz).timestamp()
                        if a < t <= b:
                            rr = rule_at(t)
                            if rr and rr[p]["enabled"]:
                                out.append((t, did, p))
                    d += dt.timedelta(days=1)
                    if self._day_bounds(d)[0] > b:
                        break
        out.sort(reverse=True)
        return [{"deviceId": did, "at": iso(t, self.tz), "period": p.upper()} for t, did, p in out[:20]]

    # ---- 演示
    def demo_fall(self, who, adapter):
        m = self.member(who)
        if m["role"] != "ADMIN":
            raise ApiError(403, "FORBIDDEN", "只有管理员能触发演示")
        did = next(iter(self.devices))
        row = self.s.q1("SELECT applied_version FROM devices WHERE device_id=?", did)
        rv = row["applied_version"] or self.rule_row(did)["version"]
        rule = self.rule_row(did, rv)
        now = self.clock.now()
        lim = rule[period_of(now, rule, self.tz)]["limitSec"]
        det = now - lim - 1
        body = {"deviceId": did, "episodeId": f"demo-{int(now)}", "ruleVersion": rv, "detectedAt": iso(det, self.tz),
                "triggeredAt": iso(now, self.tz), "detected": True, "stillOnFloor": True,
                "continuousStillSec": lim + 1, "limitSec": lim}
        return self.report_fall(("device", did), body)


# ---------------------------------------------------------------- 雷达适配器

class RadarAdapter(threading.Thread):
    """把 radar-node（竖装 LD2450 跌倒检测）接成交接包里的"终端"。

    radar-node 只能给出：某时刻起人体重心快速掉到低位（t_start），之后是否重新站起（recovered）。
    这里的对应关系：
      detected            = radar-node 报出 type=fall 的报警
      stillOnFloor        = 报警仍未确认，且没看到人重新站起
      continuousStillSec  = 从 t_start 起一直在低位的整秒数（雷达分不出"在地上但手在动"，这是近似）
    规则：检测开始时冻结当时已应用的规则版本；严格大于阈值才上报；上报前站起来或信号断了就作废。
    """

    def __init__(self, app: App, base: str, device_id: str, clock: Clock | None = None, poll: float = 1.0,
                 heartbeat: float = 10.0, signal_gap: float = 3.0, accept_test: bool = False, ack_on_recover: bool = True):
        super().__init__(daemon=True)
        self.app, self.base, self.did = app, base.rstrip("/"), device_id
        self.clock = clock or app.clock
        self.poll, self.heartbeat, self.signal_gap = poll, heartbeat, signal_gap
        self.accept_test, self.ack_on_recover = accept_test, ack_on_recover
        self.who = ("device", device_id)
        self.applied = 0            # 已应用的规则版本（重启后重新从后端拉）
        self.rule = None
        self.last_hb = 0.0
        self.last_ok = None
        self.last_frames = None
        self.monitoring = False
        self.cands: dict = {}       # episodeId -> 候选
        self.resumed: set = set()   # 因信号中断作废过的报警：恢复后从重新连上时开始计时，不拿缺失时间凑阈值
        self.reported: dict = {}    # episodeId -> radar 报警 id
        self.stop_flag = False
        app.on_resolved.append(self._on_resolved)

    # -- HTTP
    def _get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=3) as r:
            return json.loads(r.read())

    def _post(self, path, body):
        req = urllib.request.Request(self.base + path, data=json.dumps(body, ensure_ascii=False).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.loads(r.read())

    # -- 心跳 + 规则同步
    def _heartbeat(self, now):
        mon = False
        try:
            snap = self._get("/api/latest")
            v = snap.get("vert") or {}
            frames = (snap.get("frames"), v.get("frames"))
            mon = bool(v) and not v.get("error") and not snap.get("error") and snap.get("alarm") is not None \
                and (self.last_frames is None or frames != self.last_frames)
            self.last_frames = frames
        except Exception as exc:  # noqa: BLE001
            log(f"雷达快照读取失败：{exc}")
            return
        mon = mon and self.applied > 0      # 还没拿到规则就判断不了阈值，不能算"正在看护"
        self.monitoring = mon
        ack = self.app.report_status(self.who, {"deviceId": self.did, "observedAt": iso(now, self.app.tz),
                                                "appliedRuleVersion": self.applied, "monitoring": mon})
        self.last_hb = now
        if ack["ruleVersion"] != self.applied:
            rule = self.app.get_rule(self.who, self.did)
            if rule and rule["version"] == ack["ruleVersion"]:
                self.rule, self.applied = rule, rule["version"]
                log(f"终端已应用规则 v{self.applied}")
                self.last_hb = 0          # 立刻再报一次心跳，确认新版本

    # -- 主循环
    def step(self):
        now = self.clock.now()
        try:
            al = self._get("/api/alarm")
            self.last_ok = now
        except urllib.error.HTTPError as exc:
            al = None
            if exc.code == 404:      # radar-node 没开竖装雷达：在线但不能看护
                self.last_ok = now
        except Exception:  # noqa: BLE001
            al = None
        if self.last_ok and now - self.last_ok <= self.signal_gap and now - self.last_hb >= self.heartbeat:
            try:
                self._heartbeat(now)
            except Exception as exc:  # noqa: BLE001
                log(f"心跳失败：{exc}")
        if al is None:
            if self.cands and (self.last_ok is None or now - self.last_ok > self.signal_gap):
                log(f"雷达信号中断，作废候选 {list(self.cands)}")
                self.resumed.update(c["base"] for c in self.cands.values())
                self.cands.clear()
            return
        a = al.get("active")
        kinds = ("fall", "test") if self.accept_test else ("fall",)
        live = None
        if a and not a.get("acked") and a.get("type") in kinds:
            t0 = a.get("t_start") or a.get("t")
            base = f"{a.get('node', 'radar')}-{a['id']}-{int(t0)}"
            live = base + "-r" if base in self.resumed else base
            if live not in self.cands and live not in self.reported:
                self._new_cand(live, base, a, t0, now if base in self.resumed else t0)
        for ep in list(self.cands):
            if ep != live:
                log(f"候选 {ep} 结束（报警已被确认或换了新报警）")
                self.cands.pop(ep)
        c = self.cands.get(live) if live else None
        if not c:
            return
        if a.get("recovered"):
            log(f"候选 {live} 在 {int(now - c['tc'])} 秒时已站起，未达阈值，不提醒家属")
            self.cands.pop(live)
            if self.ack_on_recover:
                self._ack(a["id"], "家人看护：未达阈值已起身")
            return
        still = int(now - c["tc"])
        if still <= c["limit"]:
            return
        if "triggered" not in c:
            c["triggered"], c["still"] = now, still
        body = {"deviceId": self.did, "episodeId": live, "ruleVersion": c["rv"],
                "detectedAt": iso(c["t0"], self.app.tz), "triggeredAt": iso(c["triggered"], self.app.tz),
                "detected": True, "stillOnFloor": True, "continuousStillSec": c["still"], "limitSec": c["limit"]}
        try:
            code, ev = self.app.report_fall(self.who, body)
            log(f"上报倒地 {live} → {code} {ev['eventId']}")
            self.reported[live] = a["id"]
            self.cands.pop(live)
        except ApiError as e:
            log(f"上报倒地被拒 {live}: {e.status} {e.code} {e.message}")
            if e.status in (409, 422):
                self.cands.pop(live)
                self.reported[live] = None

    def _new_cand(self, ep, base, a, t0, tc):
        if not self.rule:
            log(f"候选 {ep}：终端还没拿到规则，不能判断阈值，忽略")
            self.reported[ep] = None
            return
        p = period_of(t0, self.rule, self.app.tz)
        win = self.rule[p]
        if not win["enabled"]:
            log(f"候选 {ep}：{p} 时段提醒已暂停，不创建提醒")
            self.reported[ep] = None
            return
        self.cands[ep] = {"t0": t0, "tc": tc, "base": base, "rv": self.rule["version"], "limit": win["limitSec"],
                          "alarm": a["id"]}
        log(f"疑似倒地 {ep}（规则 v{self.rule['version']} {p} {win['limitSec']} 秒）开始计时")

    def _ack(self, alarm_id, by):
        try:
            r = self._post("/api/alarm/ack", {"id": alarm_id, "by": by})
            log(f"雷达报警 #{alarm_id} 已确认 {by}: ok={r.get('ok')}")
        except Exception as exc:  # noqa: BLE001
            log(f"雷达报警确认失败：{exc}")

    def _on_resolved(self, ev, member):
        aid = self.reported.get(ev["episodeId"])
        if aid is not None:
            threading.Thread(target=self._ack, args=(aid, f"家人看护App·{member['name']}"), daemon=True).start()

    def run(self):
        log(f"雷达适配器启动：{self.base} → 设备 {self.did}")
        while not self.stop_flag:
            try:
                self.step()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            time.sleep(self.poll)


# ---------------------------------------------------------------- HTTP

def make_handler(app: App, adapter: RadarAdapter | None, demo: bool):
    route_rule = re.compile(r"^/v1/devices/([^/]+)/rule$")
    route_event = re.compile(r"^/v1/events/([^/]+)$")
    route_act = re.compile(r"^/v1/events/([^/]+)/actions$")
    route_contact = re.compile(r"^/v1/households/([^/]+)/contact$")

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "family-care/1"

        def log_message(self, fmt, *args):
            pass

        def _send(self, status, obj):
            data = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > 65536:
                raise bad("请求体太大")
            raw = self.rfile.read(n) if n else b""
            try:
                b = json.loads(raw or b"{}")
            except ValueError:
                raise bad("请求体不是 JSON") from None
            if not isinstance(b, dict):
                raise bad("请求体必须是 JSON 对象")
            return b

        def _run(self, method):
            u = urlparse(self.path)
            path, qs = u.path, parse_qs(u.query)
            trace = uuid.uuid4().hex[:12]
            try:
                if path == "/healthz":
                    return self._send(200, {"ok": True, "time": iso(app.clock.now(), app.tz)})
                who = app.auth(self.headers.get("Authorization"))
                body = self._body() if method in ("POST", "PUT") else None
                if method == "GET" and path == "/v1/home":
                    return self._send(200, app.home(who))
                if (m := route_rule.match(path)):
                    if method == "GET":
                        return self._send(200, app.get_rule(who, m[1]))
                    if method == "PUT":
                        return self._send(200, app.update_rule(who, m[1], body))
                if method == "PUT" and path == "/v1/me/notifications":
                    return self._send(200, app.update_prefs(who, body))
                if method == "POST" and path == "/v1/device/status":
                    return self._send(200, app.report_status(who, body))
                if method == "POST" and path == "/v1/device/falls":
                    return self._send(*app.report_fall(who, body))
                if method == "GET" and path == "/v1/events":
                    return self._send(200, app.list_events(who, (qs.get("cursor") or [None])[0],
                                                           (qs.get("limit") or [None])[0]))
                if method == "GET" and (m := route_event.match(path)):
                    return self._send(200, app.get_event(who, m[1]))
                if method == "POST" and (m := route_act.match(path)):
                    return self._send(*app.act(who, m[1], body))
                if method == "GET" and (m := route_contact.match(path)):
                    return self._send(200, app.get_contact(who, m[1]))
                if method == "POST" and path == "/v1/me/test-notification":
                    return self._send(202, app.test_notification(who, body))
                if method == "GET" and path == "/v1/me/stream":
                    return self._stream(who, (qs.get("installationId") or [""])[0])
                if method == "POST" and path == "/v1/dev/fall" and demo:
                    return self._send(*app.demo_fall(who, adapter))
                raise ApiError(404, "NOT_FOUND", "没有这个接口")
            except ApiError as e:
                if e.status >= 500 or e.status == 409:
                    log(f"{method} {path} → {e.status} {e.code} {e.message}")
                self._send(e.status, {"code": e.code, "message": e.message, "traceId": trace})
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception:  # noqa: BLE001
                traceback.print_exc()
                self._send(503, {"code": "TEMPORARY_FAILURE", "message": "服务暂时不可用，请稍后重试", "traceId": trace})

        def _stream(self, who, inst):
            if who[0] != "user":
                raise ApiError(403, "FORBIDDEN", "只有家属账号能订阅推送")
            uid = who[1]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            conn = app.hub.attach(uid, inst)
            log(f"推送长连接 {uid}/{inst} 已连上")
            try:
                self.wfile.write(b"event: hello\ndata: {}\n\n")
                self.wfile.flush()
                last_ping = time.time()
                while True:
                    with app.s.lock:
                        rows = app.s.q("SELECT * FROM pushes WHERE user_id=? AND sent IS NULL AND created>? "
                                       "AND (installation_id IS NULL OR installation_id=?) ORDER BY id",
                                       uid, app.clock.now() - 86400, inst)
                    for r in rows:
                        self.wfile.write(f"event: push\nid: {r['id']}\ndata: {r['payload']}\n\n".encode())
                        self.wfile.flush()
                        with app.s.lock:
                            app.s.x("UPDATE pushes SET sent=? WHERE id=?", app.clock.now(), r["id"])
                    while conn["queue"]:
                        msg = conn["queue"].popleft()
                        self.wfile.write(f"event: sync\ndata: {json.dumps(msg, ensure_ascii=False)}\n\n".encode())
                        self.wfile.flush()
                    if time.time() - last_ping > 15:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        last_ping = time.time()
                    with app.hub.cond:
                        app.hub.cond.wait(timeout=5)
            except OSError:
                pass
            finally:
                app.hub.detach(conn)
                log(f"推送长连接 {uid}/{inst} 断开")

        def do_GET(self):
            self._run("GET")

        def do_POST(self):
            self._run("POST")

        def do_PUT(self):
            self._run("PUT")

    return H


class QuietServer(ThreadingHTTPServer):
    """手机切网、锁屏时连接会被对端重置，这类断开不打整段堆栈。"""

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (ConnectionResetError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)


def main(argv=None):
    ap = argparse.ArgumentParser(description="家人看护后端")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8100)
    ap.add_argument("--db", default=os.path.join(HERE, "care.db"))
    ap.add_argument("--seed", default=os.path.join(HERE, "seed.json"))
    ap.add_argument("--radar", default=None, metavar="URL", help="radar-node 地址，如 http://127.0.0.1:8000；不填则不接雷达")
    ap.add_argument("--radar-device", default="d1")
    ap.add_argument("--radar-accept-test", action="store_true", help="把 radar-node 的手动测试报警也当作倒地（演示用）")
    ap.add_argument("--no-radar-ack-on-recover", action="store_true",
                    help="未达阈值就站起时不自动确认雷达报警（默认会确认，否则雷达会一直挂着旧报警、挡住下一次检测）")
    ap.add_argument("--offline-sec", type=float, default=30.0, help="多久没心跳算离线")
    ap.add_argument("--contact-phone", default=os.environ.get("CARE_CONTACT_PHONE"), help="被看护人电话（不写进日志）")
    ap.add_argument("--demo", action="store_true", help="开放 POST /v1/dev/fall 演示接口（跳过等待直接生成一条提醒）")
    a = ap.parse_args(argv)
    with open(a.seed, encoding="utf-8") as f:
        seed = json.load(f)
    app = App(seed, Store(a.db), offline_sec=a.offline_sec, contact_phone=a.contact_phone)
    adapter = None
    if a.radar:
        adapter = RadarAdapter(app, a.radar, a.radar_device, accept_test=a.radar_accept_test,
                               ack_on_recover=not a.no_radar_ack_on_recover)
        adapter.start()
    srv = QuietServer((a.host, a.port), make_handler(app, adapter, a.demo))
    srv.daemon_threads = True
    log(f"家人看护后端 http://{a.host}:{a.port}/v1  数据库 {a.db}  演示接口{'开' if a.demo else '关'}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    sys.exit(main())
