#!/usr/bin/env python3
"""Kurbelwerk-Server: gemeinsam fahren und Bestenlisten der Anstiege.

Nur Python-Standardbibliothek (läuft so im Docker-Container python:3.12-slim).

Die App schickt während einer Fahrt etwa dreimal pro Sekunde ihren Stand (POST /api/ride) und
bekommt die anderen Fahrer derselben Strecke zurück. Wer 8 s nichts schickt, gilt als weg.
Am Gipfel eines Anstiegs meldet sie ihre Zeit (POST /api/result); die Bestenlisten liegen in
SQLite (/data/kurbelwerk.db). Einstellungen der Fahrer speichert der Server nicht.

Umgebung:
  KURBELWERK_PORT  Port (Standard 8080)
  KURBELWERK_DATA  Ordner der Datenbank (Standard /data, sonst ./data)
"""
import json
import os
import socketserver
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

# Version des Servers; die App zeigt sie an und weist auf eine neuere hin (Online.ServerLatest).
# 1: Fahrten und Bestenlisten · 2: Freunde online (/api/hello) · 3: Icon, Version in /api/hello
# 4: Gruppenfahrten (/api/group/…, Einladungen in /api/hello)
# 5: Sprints und Etappen (kurze Zeiten ab 1 s; Etappen „seg:…“ nicht in /api/routes ohne prefix)
# 6: Aktivitäten (öffentliche Fahrten: /api/activity, /api/activity/delete, /api/activities),
#    Platzierungen eines Fahrers (/api/rider/boards)
# 7: eigene Zeiten löschen (/api/result/delete; Leerfahrten ohne echte Leistung)
VERSION = 7
MAX_ACTIVITIES = 200      # je Abfrage höchstens
GONE_AFTER = 8.0          # s ohne Meldung: Fahrer gilt als weg
PRESENT_GONE = 15.0       # s ohne Lebenszeichen: Fahrer gilt als offline
MAX_BODY = 16 * 1024      # Bytes je Anfrage
MAX_RIDERS = 200
MAX_GROUPS = 50
GROUP_MIN_START, GROUP_MAX_START = 30, 600  # s bis zum Start einer Gruppenfahrt (App: 1–10 min)
GROUP_KEEP = 120.0        # s nach dem Start: so lange bleibt eine Gruppenfahrt sichtbar

riders = {}               # id -> dict (letzter Stand)
present = {}              # id -> {"id", "name", "t"}: App offen und online, auch ohne Fahrt
groups = {}               # Gruppen-id -> {"id", "route", "routeName", "host", "hostName", "startAt", "members": {id: name}}
lock = threading.Lock()


def data_dir():
    d = os.environ.get("KURBELWERK_DATA") or ("/data" if os.path.isdir("/data") else os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
    os.makedirs(d, exist_ok=True)
    return d


DB_PATH = None
db_lock = threading.Lock()


def db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db_lock, db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS results (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rider TEXT NOT NULL, name TEXT NOT NULL,
            route TEXT NOT NULL, route_name TEXT NOT NULL,
            week INTEGER, seconds REAL NOT NULL,
            avg_power REAL, wkg REAL, length_m REAL, ascent_m REAL,
            at REAL NOT NULL)""")
        con.execute("CREATE INDEX IF NOT EXISTS results_route ON results(route, seconds)")
        # Aktivitäten: die Fahrten, die ein Fahrer öffentlich gemacht hat (je Fahrer und Fahrt eine Zeile)
        con.execute("""CREATE TABLE IF NOT EXISTS activities (
            rider TEXT NOT NULL, ride TEXT NOT NULL, name TEXT NOT NULL,
            title TEXT NOT NULL, route_name TEXT NOT NULL, sport TEXT NOT NULL,
            start REAL NOT NULL, duration REAL, distance REAL, ascent REAL,
            avg_power REAL, np REAL, wkg REAL, kj REAL, avg_cadence REAL,
            at REAL NOT NULL, PRIMARY KEY (rider, ride))""")
        con.execute("CREATE INDEX IF NOT EXISTS activities_start ON activities(start)")


# ─── Hilfen ──────────────────────────────────────────────────────────

def text(v, n=60):
    return str(v if v is not None else "")[:n].strip()


def num(v, lo, hi, default=0.0):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if x != x:  # NaN
        return default
    return max(lo, min(hi, x))


def prune_present(now):
    for k in [k for k, p in present.items() if now - p["t"] > PRESENT_GONE]:
        del present[k]


def friends_of(rid, now):
    """Alle, die online sind (außer rid), mit ihrer Fahrt, falls sie gerade fahren."""
    out = {}
    for p in present.values():
        out[p["id"]] = {"id": p["id"], "name": p["name"], "riding": False, "route": "", "routeName": ""}
    for r in riders.values():
        f = out.setdefault(r["id"], {"id": r["id"], "name": r["name"]})
        f.update({"name": r["name"], "riding": True, "route": r["route"], "routeName": r["routeName"]})
    out.pop(rid, None)
    return sorted(out.values(), key=lambda f: f["name"].lower())


def prune_groups(now):
    """Vergangene und leere Gruppenfahrten weg; wer offline ist (App zu), fällt aus der Gruppe."""
    prune(now); prune_present(now)
    for g in groups.values():
        for m in [m for m in g["members"] if m not in present and m not in riders]:
            leave_groups(m)
    for k in [k for k, g in groups.items() if now - g["startAt"] > GROUP_KEEP or not g["members"]]:
        del groups[k]


def group_public(g, now):
    """Gruppenfahrt für die App; startIn statt Uhrzeit, damit die Uhren nicht stimmen müssen."""
    return {
        "id": g["id"], "route": g["route"], "routeName": g["routeName"], "host": g["host"], "hostName": g["hostName"],
        "startIn": round(g["startAt"] - now, 2), "startAt": g["startAt"],
        "members": [{"id": i, "name": n} for i, n in g["members"].items()],
    }


def groups_list(now):
    prune_groups(now)
    return sorted((group_public(g, now) for g in groups.values()), key=lambda g: g["startAt"])


def leave_groups(rid, except_gid=None):
    """rid verlässt alle Gruppenfahrten (außer except_gid); der Gastgeber geht an den Nächsten über."""
    for g in groups.values():
        if g["id"] == except_gid or rid not in g["members"]:
            continue
        del g["members"][rid]
        if g["host"] == rid and g["members"]:
            g["host"], g["hostName"] = next(iter(g["members"].items()))


def prune(now):
    for k in [k for k, r in riders.items() if now - r["t"] > GONE_AFTER]:
        del riders[k]


def public(r, now):
    return {
        "id": r["id"], "name": r["name"], "route": r["route"], "routeName": r["routeName"],
        "dist": r["dist"] + r["speed"] * min(1.0, now - r["t"]),  # kurz weitergerechnet
        "speed": r["speed"], "power": r["power"], "cadence": r["cadence"], "wkg": r["wkg"],
        "lane": r["lane"], "look": r["look"], "age": round(now - r["t"], 2),
    }


def activity_public(r):
    return {"rider": r["rider"], "ride": r["ride"], "name": r["name"], "title": r["title"], "routeName": r["route_name"],
            "sport": r["sport"], "start": r["start"], "duration": r["duration"], "distance": r["distance"], "ascent": r["ascent"],
            "avgPower": r["avg_power"], "np": r["np"], "wkg": r["wkg"], "kj": r["kj"], "avgCadence": r["avg_cadence"]}


def leaderboard(route, week=None, limit=20):
    """Bestzeit je Fahrer (schnellste Fahrt zählt), sortiert."""
    q = "SELECT rider, name, MIN(seconds) AS seconds, avg_power, wkg, at, route_name FROM results WHERE route = ?"
    args = [route]
    if week is not None:
        q += " AND week = ?"
        args.append(week)
    q += " GROUP BY rider ORDER BY seconds ASC LIMIT ?"
    args.append(limit)
    with db_lock, db() as con:
        rows = con.execute(q, args).fetchall()
    return [{"rank": i + 1, "rider": r["rider"], "name": r["name"], "seconds": r["seconds"], "avgPower": r["avg_power"],
             "wkg": r["wkg"], "at": r["at"], "routeName": r["route_name"]} for i, r in enumerate(rows)]


def rider_boards(rider):
    """Alle Bestenlisten, auf denen ein Fahrer steht: Platz, Teilnehmer, seine Zeit und die Bestzeit."""
    out = []
    with db_lock, db() as con:
        routes = [r["route"] for r in con.execute(
            "SELECT route, MAX(at) AS last FROM results WHERE rider = ? AND substr(route, 1, 4) != 'seg:' GROUP BY route ORDER BY last DESC LIMIT 200",
            [rider]).fetchall()]
        for route in routes:
            rows = con.execute("SELECT rider, MIN(seconds) AS seconds, route_name FROM results WHERE route = ? GROUP BY rider ORDER BY seconds ASC",
                               [route]).fetchall()
            for i, r in enumerate(rows):
                if r["rider"] == rider:
                    out.append({"route": route, "routeName": r["route_name"], "rank": i + 1, "riders": len(rows),
                                "seconds": r["seconds"], "best": rows[0]["seconds"]})
                    break
    return out


# ─── HTTP ────────────────────────────────────────────────────────────

class Handler(BaseHTTPRequestHandler):
    server_version = "Kurbelwerk/%d" % VERSION
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # nur Fehler ins Protokoll, nicht jede Positionsmeldung
        pass

    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BODY:
            return None
        try:
            v = json.loads(self.rfile.read(n).decode("utf-8"))
            return v if isinstance(v, dict) else None
        except (ValueError, UnicodeDecodeError):
            return None

    def do_GET(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        now = time.time()
        if u.path in ("/icon.png", "/favicon.ico"):
            # das Kurbelwerk-Symbol (für Unraid: Icon-URL http://<server>:<port>/icon.png)
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.png")
            if not os.path.isfile(path):
                return self.send_json({"error": "icon"}, 404)
            with open(path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(data)
            return
        if u.path in ("/", "/api/health"):
            with lock:
                prune(now); prune_present(now)
                n, m = len(riders), len(present.keys() | riders.keys())
            return self.send_json({"ok": True, "app": "Kurbelwerk", "version": VERSION, "riding": n, "online": m})
        if u.path == "/api/online":
            with lock:
                prune(now)
                lst = [public(r, now) for r in riders.values()]
            for r in lst:
                r.pop("look", None)
            lst.sort(key=lambda r: r["name"].lower())
            return self.send_json({"riders": lst})
        if u.path == "/api/groups":
            with lock:
                lst = groups_list(now)
            return self.send_json({"groups": lst})
        if u.path == "/api/activities":
            # die öffentlichen Fahrten aller, neueste zuerst (?limit=n, ?before=<start> zum Weiterblättern)
            limit = int(num((qs.get("limit") or [50])[0], 1, MAX_ACTIVITIES, 50))
            q, args = "SELECT * FROM activities", []
            before = qs.get("before")
            if before:
                q += " WHERE start < ?"
                args.append(num(before[0], 0, 1e12))
            q += " ORDER BY start DESC LIMIT ?"
            args.append(limit)
            with db_lock, db() as con:
                rows = con.execute(q, args).fetchall()
            return self.send_json({"activities": [activity_public(r) for r in rows]})
        if u.path == "/api/leaderboard":
            route = text((qs.get("route") or [""])[0], 200)
            if not route:
                return self.send_json({"error": "route"}, 400)
            week = qs.get("week")
            wk = int(num(week[0], 0, 10**7)) if week else None
            return self.send_json({"route": route, "week": wk, "rows": leaderboard(route, wk, int(num((qs.get("limit") or [20])[0], 1, 100, 20)))})
        if u.path == "/api/rider/boards":
            rider = text((qs.get("rider") or [""])[0], 40)
            if len(rider) < 8:
                return self.send_json({"error": "rider"}, 400)
            return self.send_json({"rider": rider, "boards": rider_boards(rider)})
        if u.path == "/api/routes":
            # Anstiege mit Zeiten (für die Auswahl der Bestenlisten)
            # ?prefix=climb:Name: nur die Varianten eines Anstiegs, ?week=n nur Zeiten dieser Woche
            prefix = text((qs.get("prefix") or [""])[0], 200)
            week = qs.get("week")
            q, args = "SELECT route, route_name, COUNT(DISTINCT rider) AS riders, MAX(at) AS last FROM results WHERE 1=1", []
            if prefix:
                q += " AND substr(route, 1, ?) = ?"
                args += [len(prefix), prefix]
            else:
                q += " AND substr(route, 1, 4) != 'seg:'"  # Etappen nur mit prefix=seg:…
            if week:
                q += " AND week = ?"
                args.append(int(num(week[0], 0, 10**7)))
            q += " GROUP BY route ORDER BY last DESC LIMIT 100"
            with db_lock, db() as con:
                rows = con.execute(q, args).fetchall()
            return self.send_json({"routes": [{"route": r["route"], "routeName": r["route_name"], "riders": r["riders"], "last": r["last"]} for r in rows]})
        return self.send_json({"error": "pfad"}, 404)

    def do_POST(self):
        u = urlparse(self.path)
        body = self.read_json()
        if body is None:
            return self.send_json({"error": "json"}, 400)
        rid = text(body.get("id"), 40)
        if len(rid) < 8:
            return self.send_json({"error": "id"}, 400)
        now = time.time()

        if u.path == "/api/ride":
            route = text(body.get("route"), 200)
            look = body.get("look")
            if not isinstance(look, dict) or len(json.dumps(look)) > 4000:
                look = None
            me = {
                "id": rid, "name": text(body.get("name"), 24) or "Fahrer", "route": route,
                "routeName": text(body.get("routeName"), 80), "dist": num(body.get("dist"), -1000, 1e7),
                "speed": num(body.get("speed"), 0, 40), "power": num(body.get("power"), 0, 3000),
                "cadence": num(body.get("cadence"), 0, 250), "wkg": num(body.get("wkg"), 0, 30),
                "lane": num(body.get("lane"), -5, 5), "look": look, "t": now,
            }
            with lock:
                prune(now)
                if rid not in riders and len(riders) >= MAX_RIDERS:
                    return self.send_json({"error": "voll"}, 503)
                riders[rid] = me
                present[rid] = {"id": rid, "name": me["name"], "t": now}
                others = [public(r, now) for r in riders.values() if r["id"] != rid and r["route"] == route and route]
                n = len(riders)
            return self.send_json({"riders": others, "online": n})

        if u.path == "/api/hello":
            # Lebenszeichen der App (alle paar Sekunden, auch ohne Fahrt); Antwort: wer sonst online ist
            name = text(body.get("name"), 24) or "Fahrer"
            with lock:
                prune(now); prune_present(now)
                if rid not in present and len(present) >= MAX_RIDERS:
                    return self.send_json({"error": "voll"}, 503)
                present[rid] = {"id": rid, "name": name, "t": now}
                friends = friends_of(rid, now)
                gl = groups_list(now)
            return self.send_json({"friends": friends, "version": VERSION, "groups": gl})

        if u.path == "/api/group/create":
            # Gruppenfahrt anlegen: Strecke und Start in `startIn` Sekunden (30 s bis 10 min)
            route = text(body.get("route"), 200)
            if not route:
                return self.send_json({"error": "route"}, 400)
            name = text(body.get("name"), 24) or "Fahrer"
            start_in = num(body.get("startIn"), GROUP_MIN_START, GROUP_MAX_START, 300)
            with lock:
                prune_groups(now)
                if len(groups) >= MAX_GROUPS:
                    return self.send_json({"error": "voll"}, 503)
                present[rid] = {"id": rid, "name": name, "t": now}
                leave_groups(rid)
                gid = os.urandom(6).hex()
                groups[gid] = {"id": gid, "route": route, "routeName": text(body.get("routeName"), 80), "host": rid,
                               "hostName": name, "startAt": now + start_in, "members": {rid: name}}
                g = group_public(groups[gid], now)
            return self.send_json({"group": g})

        if u.path == "/api/group/join":
            gid = text(body.get("group"), 40)
            name = text(body.get("name"), 24) or "Fahrer"
            with lock:
                prune_groups(now)
                present[rid] = {"id": rid, "name": name, "t": now}
                g = groups.get(gid)
                if g is None:
                    return self.send_json({"error": "gruppe"}, 404)
                if now > g["startAt"] + 60:
                    return self.send_json({"error": "gestartet"}, 409)
                leave_groups(rid, gid)
                g["members"][rid] = name
                out = group_public(g, now)
            return self.send_json({"group": out})

        if u.path == "/api/group/leave":
            with lock:
                leave_groups(rid)
                prune_groups(now)
            return self.send_json({"ok": True})

        if u.path == "/api/bye":
            with lock:
                riders.pop(rid, None)
                present.pop(rid, None)
                leave_groups(rid)
                prune_groups(now)
            return self.send_json({"ok": True})

        if u.path == "/api/leave":
            with lock:
                riders.pop(rid, None)
            return self.send_json({"ok": True})

        if u.path == "/api/activity":
            # eine Fahrt öffentlich machen (oder ihre Werte erneuern): je Fahrer und Fahrt-id eine Zeile
            ride = text(body.get("ride"), 40)
            if len(ride) < 8:
                return self.send_json({"error": "fahrt"}, 400)
            name = text(body.get("name"), 24) or "Fahrer"
            row = (rid, ride, name, text(body.get("title"), 80) or "Fahrt", text(body.get("routeName"), 80),
                   text(body.get("sport"), 20), num(body.get("start"), 0, 1e12, now), num(body.get("duration"), 0, 86400 * 2),
                   num(body.get("distance"), 0, 1e7), num(body.get("ascent"), 0, 1e5), num(body.get("avgPower"), 0, 3000),
                   num(body.get("np"), 0, 3000), num(body.get("wkg"), 0, 30), num(body.get("kj"), 0, 1e5),
                   num(body.get("avgCadence"), 0, 250), now)
            with db_lock, db() as con:
                con.execute("""INSERT OR REPLACE INTO activities (rider, ride, name, title, route_name, sport, start, duration, distance,
                               ascent, avg_power, np, wkg, kj, avg_cadence, at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", row)
                con.execute("UPDATE activities SET name = ? WHERE rider = ?", (name, rid))  # Umbenennen gilt für alle
            return self.send_json({"ok": True})

        if u.path == "/api/activity/delete":
            # wieder privat: die Fahrt verschwindet vom Server
            ride = text(body.get("ride"), 40)
            with db_lock, db() as con:
                n = con.execute("DELETE FROM activities WHERE rider = ? AND ride = ?", (rid, ride)).rowcount
            return self.send_json({"ok": True, "deleted": n})

        if u.path == "/api/result/delete":
            # eigene Zeiten zurückziehen (Leerfahrten ohne echte Leistung): ganze Bestenlisten
            # („routes“) und Etappenzeiten („prefixes“, nur „seg:…“)
            routes = [text(r, 200) for r in (body.get("routes") or [])[:200] if isinstance(r, str)]
            prefixes = [text(p, 200) for p in (body.get("prefixes") or [])[:200] if isinstance(p, str)]
            prefixes = [p for p in prefixes if p.startswith("seg:") and len(p) > 6]
            n = 0
            with db_lock, db() as con:
                for r in routes:
                    if r:
                        n += con.execute("DELETE FROM results WHERE rider = ? AND route = ?", (rid, r)).rowcount
                for p in prefixes:
                    n += con.execute("DELETE FROM results WHERE rider = ? AND substr(route, 1, ?) = ?", (rid, len(p), p)).rowcount
            return self.send_json({"ok": True, "deleted": n})

        if u.path == "/api/result":
            route = text(body.get("route"), 200)
            seconds = num(body.get("seconds"), 0, 86400 * 2)
            # Anstiege ab 30 s; Sprints („sprint:…“) und Etappen („seg:…“) sind kürzer
            short = route.startswith("sprint:") or route.startswith("seg:")
            if not route or seconds < (1 if short else 30):
                return self.send_json({"error": "ergebnis"}, 400)
            week = body.get("week")
            wk = int(num(week, 0, 10**7)) if week is not None else None
            name = text(body.get("name"), 24) or "Fahrer"
            with db_lock, db() as con:
                con.execute("""INSERT INTO results (rider, name, route, route_name, week, seconds, avg_power, wkg, length_m, ascent_m, at)
                               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                            (rid, name, route, text(body.get("routeName"), 80), wk, seconds, num(body.get("avgPower"), 0, 3000),
                             num(body.get("wkg"), 0, 30), num(body.get("length"), 0, 1e6), num(body.get("ascent"), 0, 1e5), now))
                # der Name gilt für alle Zeiten dieses Fahrers (Umbenennen in der App)
                con.execute("UPDATE results SET name = ? WHERE rider = ?", (name, rid))
            rows = leaderboard(route, None, 1000)
            mine = next((r for r in rows if r["rider"] == rid), None)
            best = mine is not None and abs(mine["seconds"] - seconds) < 1e-6
            return self.send_json({"rank": mine["rank"] if mine else None, "of": len(rows), "personalBest": best,
                                   "best": mine["seconds"] if mine else seconds})

        return self.send_json({"error": "pfad"}, 404)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # ohne den Namensabruf von HTTPServer (getfqdn), der in manchen Netzen lange hängt
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "kurbelwerk", self.server_address[1]


def main():
    global DB_PATH
    DB_PATH = os.path.join(data_dir(), "kurbelwerk.db")
    init_db()
    port = int(os.environ.get("KURBELWERK_PORT", "8080"))
    srv = Server(("", port), Handler)
    print(f"Kurbelwerk-Server läuft auf Port {port}, Daten in {DB_PATH}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
