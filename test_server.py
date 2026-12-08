#!/usr/bin/env python3
"""Prüft den Kurbelwerk-Server: startet ihn auf einem freien Port mit leerer Datenbank und spielt
Fahrten und Zeiten durch. Aufruf: python3 test_server.py"""
import json, os, socket, subprocess, sys, tempfile, time, urllib.request

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

port = free_port()
data = tempfile.mkdtemp()
env = dict(os.environ, KURBELWERK_PORT=str(port), KURBELWERK_DATA=data)
srv = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "kurbelwerk_server.py")], env=env)
base = f"http://127.0.0.1:{port}"

def call(path, body=None):
    req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=3) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read())

try:
    for _ in range(50):
        try: call("/api/health"); break
        except OSError: time.sleep(0.1)
    st, h = call("/api/health"); assert st == 200 and h["ok"], h
    a = {"id": "aaaaaaaa-1", "name": "Anna", "route": "climb:Alpe:5000", "routeName": "Alpe", "dist": 100, "speed": 5, "power": 200, "look": {"build": 1}}
    b = dict(a, id="bbbbbbbb-2", name="Ben", dist=80)
    c = dict(a, id="cccccccc-3", name="Cem", route="track:Oval")
    st, r = call("/api/ride", a); assert st == 200 and r["riders"] == [], r
    call("/api/ride", c)
    st, r = call("/api/ride", b); assert [x["name"] for x in r["riders"]] == ["Anna"], r
    assert r["riders"][0]["look"] == {"build": 1} and r["online"] == 3
    st, o = call("/api/online"); assert len(o["riders"]) == 3 and "look" not in o["riders"][0]
    st, r = call("/api/ride", dict(a, id="kurz")); assert st == 400
    call("/api/leave", {"id": "cccccccc-3"})
    st, o = call("/api/online"); assert len(o["riders"]) == 2
    # Zeiten: je Fahrer zählt die beste
    res = lambda who, sec, wk=47: call("/api/result", dict(who, seconds=sec, week=wk, avgPower=250, wkg=3.5, length=5000, ascent=400))
    st, r = res(a, 1500); assert st == 200 and r["rank"] == 1 and r["of"] == 1 and r["personalBest"], r
    st, r = res(b, 1400); assert r["rank"] == 1 and r["of"] == 2, r
    st, r = res(a, 1600); assert r["rank"] == 2 and not r["personalBest"] and r["best"] == 1500, r
    st, r = res(a, 1300, 48); assert r["rank"] == 1 and r["personalBest"], r
    st, lb = call("/api/leaderboard?route=climb:Alpe:5000"); assert [(x["name"], x["seconds"]) for x in lb["rows"]] == [("Anna", 1300), ("Ben", 1400)], lb
    st, lb = call("/api/leaderboard?route=climb:Alpe:5000&week=47"); assert [(x["name"], x["seconds"]) for x in lb["rows"]] == [("Ben", 1400), ("Anna", 1500)], lb
    st, r = call("/api/result", dict(a, seconds=5)); assert st == 400
    st, rt = call("/api/routes"); assert rt["routes"][0]["riders"] == 2
    call("/api/result", dict(a, route="climb:Other:900", seconds=300, week=47))
    st, rt = call("/api/routes?prefix=climb:Alpe:"); assert [x["route"] for x in rt["routes"]] == ["climb:Alpe:5000"], rt
    st, rt = call("/api/routes?week=48"); assert [x["route"] for x in rt["routes"]] == ["climb:Alpe:5000"], rt
    # Umbenennen gilt für alle Zeiten
    call("/api/result", dict(a, name="Anna B.", seconds=2000, week=47))
    st, lb = call("/api/leaderboard?route=climb:Alpe:5000"); assert lb["rows"][0]["name"] == "Anna B.", lb
    # Version 5: Sprints und Etappen mit kurzen Zeiten; Etappen nicht in der Liste ohne prefix
    st, r = call("/api/result", dict(a, route="sprint:Welt:Kirchheim", routeName="Sprint Kirchheim", seconds=12.4)); assert st == 200 and r["rank"] == 1, r
    st, r = call("/api/result", dict(a, route="seg:climb:Alpe:5000#2", routeName="Alpe · Etappe 2", seconds=95)); assert st == 200, r
    st, r = call("/api/result", dict(a, route="sprint:Welt:Kirchheim", seconds=0.5)); assert st == 400
    st, rt = call("/api/routes"); assert "seg:climb:Alpe:5000#2" not in [x["route"] for x in rt["routes"]], rt
    assert "sprint:Welt:Kirchheim" in [x["route"] for x in rt["routes"]], rt
    st, rt = call("/api/routes?prefix=seg:climb:Alpe:"); assert [x["route"] for x in rt["routes"]] == ["seg:climb:Alpe:5000#2"], rt
    # Version 6: Platzierungen eines Fahrers (ohne Etappen)
    st, mb = call("/api/rider/boards?rider=bbbbbbbb-2"); assert st == 200, mb
    assert [(x["route"], x["rank"], x["riders"], x["seconds"], x["best"]) for x in mb["boards"]] == [("climb:Alpe:5000", 2, 2, 1400, 1300)], mb
    st, mb = call("/api/rider/boards?rider=aaaaaaaa-1")
    assert sorted(x["route"] for x in mb["boards"]) == ["climb:Alpe:5000", "climb:Other:900", "sprint:Welt:Kirchheim"], mb
    assert all(x["rank"] == 1 for x in mb["boards"]), mb
    st, mb = call("/api/rider/boards?rider=kurz"); assert st == 400
    # eigene Zeiten löschen (Leerfahrten): nur die des Fahrers, Etappen über prefix
    call("/api/result", dict(b, route="sprint:Welt:Kirchheim", routeName="Sprint Kirchheim", seconds=11.0))
    st, r = call("/api/result/delete", {"id": "aaaaaaaa-1", "routes": ["sprint:Welt:Kirchheim"], "prefixes": ["seg:climb:Alpe:5000#", "climb:"]})
    assert st == 200 and r["deleted"] == 2, r
    st, lb = call("/api/leaderboard?route=sprint:Welt:Kirchheim"); assert [x["name"] for x in lb["rows"]] == ["Ben"], lb
    st, rt = call("/api/routes?prefix=seg:climb:Alpe:"); assert rt["routes"] == [], rt
    st, lb = call("/api/leaderboard?route=climb:Alpe:5000"); assert len(lb["rows"]) == 2, lb
    # Anwesenheit: online ohne Fahrt, Fahrt wird mitgeliefert, bye meldet ab
    st, r = call("/api/hello", {"id": "dddddddd-4", "name": "Dora"}); assert st == 200, r
    names = {f["name"]: f for f in r["friends"]}
    assert names["Anna B."]["riding"] if "Anna B." in names else names["Anna"]["riding"], r
    assert "Dora" not in names
    st, r = call("/api/hello", {"id": "eeeeeeee-5", "name": "Emil"})
    names = {f["name"]: f for f in r["friends"]}
    assert names["Dora"]["riding"] is False and names["Dora"]["route"] == "", r
    assert names["Ben"]["route"] == "climb:Alpe:5000", r
    call("/api/bye", {"id": "dddddddd-4"})
    st, r = call("/api/hello", {"id": "eeeeeeee-5", "name": "Emil"})
    assert "Dora" not in {f["name"] for f in r["friends"]}, r
    st, h = call("/api/health"); assert h["version"] == 7 and h["online"] >= 3, h
    # Gruppenfahrten: anlegen, beitreten, verlassen, abfragen
    st, r = call("/api/group/create", {"id": "eeeeeeee-5", "name": "Emil", "route": "track:Oval", "routeName": "Oval", "startIn": 120})
    assert st == 200 and r["group"]["hostName"] == "Emil" and 118 < r["group"]["startIn"] <= 120, r
    gid = r["group"]["id"]
    st, r = call("/api/group/create", {"id": "eeeeeeee-5", "name": "Emil", "route": ""}); assert st == 400, r
    st, r = call("/api/group/join", {"id": "ffffffff-6", "name": "Fritz", "group": gid})
    assert st == 200 and [m["name"] for m in r["group"]["members"]] == ["Emil", "Fritz"], r
    st, r = call("/api/group/join", {"id": "ffffffff-6", "name": "Fritz", "group": "gibtsnicht"}); assert st == 404, r
    st, r = call("/api/hello", {"id": "ffffffff-6", "name": "Fritz"})
    assert r["version"] == 7 and [g["id"] for g in r["groups"]] == [gid], r
    st, r = call("/api/groups"); assert len(r["groups"]) == 1 and len(r["groups"][0]["members"]) == 2, r
    # Startzeit wird begrenzt (30 s bis 10 min); eine neue Gruppe verlässt die alte
    st, r = call("/api/group/create", {"id": "ffffffff-6", "name": "Fritz", "route": "free", "startIn": 5000})
    assert r["group"]["startIn"] <= 600, r
    st, r = call("/api/groups"); assert {g["route"]: len(g["members"]) for g in r["groups"]} == {"track:Oval": 1, "free": 1}, r
    # Gastgeber geht: der Nächste übernimmt; leer: Gruppe weg
    call("/api/group/join", {"id": "ffffffff-6", "name": "Fritz", "group": gid})
    call("/api/group/leave", {"id": "eeeeeeee-5"})
    st, r = call("/api/groups"); assert [(g["hostName"], len(g["members"])) for g in r["groups"]] == [("Fritz", 1)], r
    call("/api/bye", {"id": "ffffffff-6"})
    st, r = call("/api/groups"); assert r["groups"] == [], r
    # Aktivitäten (Version 6): öffentlich machen, erneuern, alle sehen, wieder privat
    act = lambda who, ride, start, **kw: call("/api/activity", {**dict(id=who, name="Anna", ride=ride, title="Fjordufer", routeName="Fjordufer",
                                                                      sport="bike", start=start, duration=3600, distance=30000, avgPower=200), **kw})
    st, r = act("aaaaaaaa-1", "ride-0001", 1000); assert st == 200 and r["ok"], r
    st, r = act("aaaaaaaa-1", "ride-0002", 3000); assert st == 200
    st, r = act("bbbbbbbb-2", "ride-0001", 2000, name="Ben"); assert st == 200
    st, r = act("aaaaaaaa-1", "ride-0001", 1000, avgPower=210); assert st == 200  # dieselbe Fahrt: ersetzt
    st, r = call("/api/activity", dict(id="aaaaaaaa-1", ride="x")); assert st == 400, r
    st, r = call("/api/activities"); assert [(a["name"], a["start"]) for a in r["activities"]] == [("Anna", 3000), ("Ben", 2000), ("Anna", 1000)], r
    assert r["activities"][2]["avgPower"] == 210, r
    st, r = call("/api/activities?limit=1&before=3000"); assert [a["name"] for a in r["activities"]] == ["Ben"], r
    st, r = call("/api/activity/delete", dict(id="aaaaaaaa-1", ride="ride-0002")); assert r["deleted"] == 1, r
    st, r = call("/api/activities"); assert len(r["activities"]) == 2, r
    with urllib.request.urlopen(base + "/icon.png", timeout=3) as r:
        assert r.status == 200 and r.headers["Content-Type"] == "image/png" and r.read(4) == b"\x89PNG"
    print("Server-Test: alles in Ordnung")
finally:
    srv.terminate(); srv.wait()
