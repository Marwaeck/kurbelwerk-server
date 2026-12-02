#!/usr/bin/env python3
"""Testfahrer: fährt auf dem Kurbelwerk-Server mit, damit man die Online-Funktion allein
ausprobieren kann. Er meldet sich dreimal pro Sekunde wie die App und fährt mit gleichmäßigem
Tempo die Strecke hinauf.

  python3 fake_rider.py --server http://localhost:8080 --route "climb:Mont Ventoux" [--name Testfahrer]
          [--start 0] [--speed 4.5] [--watts 240] [--seconds 600]

--route ist der Fahrt-Schlüssel der App: climb:<Anstieg>, track:<Bahn>, circuit:<Rennstrecke>,
route:<eRoute> oder free. --result <sekunden> meldet zusätzlich eine Bergzeit (route = climb:<Anstieg>:<Meter>).

Gruppenfahrt (Server ab Version 4):
  --group-host 90   legt auf --route eine Gruppenfahrt an, Start in 90 s
  --group-join      wartet auf eine Gruppenfahrt (auf --route, mit --route any auf irgendeiner) und tritt bei
Bis zum Start steht der Testfahrer am Anfang der Strecke, dann fährt er los.
"""
import argparse, json, signal, time, urllib.request, uuid

ap = argparse.ArgumentParser()
ap.add_argument("--server", default="http://localhost:8080")
ap.add_argument("--route", default="free")
ap.add_argument("--name", default="Testfahrer")
ap.add_argument("--start", type=float, default=0)
ap.add_argument("--speed", type=float, default=4.5)
ap.add_argument("--watts", type=float, default=240)
ap.add_argument("--weight", type=float, default=72)
ap.add_argument("--seconds", type=float, default=600)
ap.add_argument("--result", type=float, help="nur eine Bergzeit melden (Sekunden) und beenden")
ap.add_argument("--group-host", type=float, help="Gruppenfahrt anlegen, Start in so vielen Sekunden")
ap.add_argument("--group-join", action="store_true", help="einer Gruppenfahrt beitreten")
ap.add_argument("--result-route", help="Bestenliste, z. B. climb:Mont Ventoux:21400")
a = ap.parse_args()
signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))  # beenden wie Strg+C
rid = "test-" + uuid.uuid5(uuid.NAMESPACE_DNS, a.name).hex[:16]

def post(path, body):
    req = urllib.request.Request(a.server.rstrip("/") + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.loads(r.read())

if a.result:
    print(post("/api/result", {"id": rid, "name": a.name, "route": a.result_route, "routeName": a.result_route.split(":")[1],
                               "seconds": a.result, "avgPower": a.watts, "wkg": a.watts / a.weight}))
    raise SystemExit

def get(path):
    with urllib.request.urlopen(a.server.rstrip("/") + path, timeout=3) as r:
        return json.loads(r.read())

start_at = None  # Gruppenfahrt: Startzeit nach der Uhr dieses Rechners
if a.group_host:
    g = post("/api/group/create", {"id": rid, "name": a.name, "route": a.route, "routeName": a.route.split(":", 1)[-1], "startIn": a.group_host})["group"]
    start_at = time.time() + g["startIn"]
    print(f"{a.name}: Gruppenfahrt {g['routeName']} angelegt, Start in {g['startIn']:.0f} s")
elif a.group_join:
    print(f"{a.name}: warte auf eine Gruppenfahrt …", flush=True)
    while True:
        gl = [g for g in get("/api/groups")["groups"] if g["startIn"] > 0 and (a.route == "any" or g["route"] == a.route)]
        if gl:
            g = post("/api/group/join", {"id": rid, "name": a.name, "group": gl[0]["id"]})["group"]
            a.route = g["route"]; start_at = time.time() + g["startIn"]
            print(f"{a.name}: Gruppenfahrt {g['routeName']} von {g['hostName']} beigetreten, Start in {g['startIn']:.0f} s")
            break
        post("/api/hello", {"id": rid, "name": a.name}); time.sleep(1)
if start_at is not None:
    a.start = 0
    try:
        while time.time() < start_at:
            post("/api/ride", {"id": rid, "name": a.name, "route": a.route, "routeName": a.route.split(":", 1)[-1],
                               "dist": 0, "speed": 0, "power": 0, "cadence": 0, "wkg": 0})
            print(f"\r{a.name}: am Start · noch {start_at - time.time():4.0f} s ", end="", flush=True)
            time.sleep(0.5)
    except KeyboardInterrupt:
        post("/api/group/leave", {"id": rid}); post("/api/leave", {"id": rid}); raise SystemExit
    print(f"\n{a.name}: los!")

t0 = time.time(); dist = a.start
try:
    while time.time() - t0 < a.seconds:
        r = post("/api/ride", {"id": rid, "name": a.name, "route": a.route, "routeName": a.route.split(":", 1)[-1],
                               "dist": dist, "speed": a.speed, "power": a.watts, "cadence": 88, "wkg": a.watts / a.weight})
        print(f"\r{a.name}: {dist:7.0f} m · sieht {len(r['riders'])} andere", end="", flush=True)
        time.sleep(0.33); dist += a.speed * 0.33
except KeyboardInterrupt:
    pass
finally:
    if start_at is not None:
        post("/api/group/leave", {"id": rid})
    post("/api/leave", {"id": rid}); print()
