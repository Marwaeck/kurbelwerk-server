# Kurbelwerk-Server: gemeinsam fahren und Bestenlisten

Der Server zur Rollentrainer-App **Kurbelwerk**, als Docker-Image für Unraid, NAS, Mac und Raspberry Pi.

Ein kleiner Server, den **du selbst betreibst**: auf deinem Mac, einem NAS oder einem Raspberry
Pi, in Docker. Kurbelwerk verbindet sich damit für drei Dinge:

1. **Gemeinsam fahren**: Wer dieselbe Strecke fährt, sieht die anderen als Fahrer in der 3D-Welt
   und in der Fahrerliste (mit dem Hinweis „Online“). Das gilt für denselben Anstieg, dieselbe
   Bahn, dieselbe Rennstrecke, dieselbe eRoute oder die freie Fahrt. Am Berg sehen sich auch
   Fahrer auf dem Gipfelstück und auf dem ganzen Berg an der richtigen Stelle.
2. **Gruppenfahrten mit gemeinsamem Start** (ab Server-Version 4): Einer lädt auf einer Strecke
   ein, die Freunde treten bei, alle stehen am Start und fahren nach demselben Countdown los.
3. **Bestenlisten**: Wer einen Anstieg bis zum Gipfel fährt (Berg der Woche oder einen auf der
   Seite „Klettern“), meldet seine Zeit. Es zählt die beste Zeit je Fahrer. Der Berg der Woche hat
   zusätzlich eine eigene Wochen-Bestenliste. Ab Server-Version 5 kommen dazu die Bergwertungen
   der Strecken, die Sprints und Ortsschild-Sprints und die Etappenzeiten der Anstiege. Die App
   schickt dabei jede eigene Bestzeit, die der Server noch nicht hat, auch ältere, die du vor dem
   Einschalten von Online gefahren bist (diese Zeilen zeigen keine Leistung).
4. **Aktivitäten** (ab Server-Version 6): Nach jeder Fahrt wählst du in Kurbelwerk „Öffentlich“
   (vorgewählt) oder „Privat“. Öffentliche Fahrten sehen alle auf diesem Server unter Community ›
   Aktivitäten (Titel, Zeit, Strecke, Leistung, W/kg, kJ). Stellst du eine Fahrt im Verlauf auf
   Privat, verschwindet sie wieder vom Server. Fahrten von vor dieser Version bleiben privat.
   Ebenfalls ab Version 6: `GET /api/rider/boards?rider=…` liefert alle Bestenlisten eines Fahrers mit
   Platz und Rückstand (für die Seite Community › Bestenlisten).
5. **Leerfahrten bereinigen** (ab Server-Version 7): `POST /api/result/delete` nimmt eigene Zeiten
   von den Bestenlisten, die aus Testfahrten ohne echte Leistung vom Trainer stammen
   (Kurbelwerk › Einstellungen › Allgemein › Leerfahrten bereinigen).

**Was der Server erfährt:** deinen Namen, dein Aussehen (Trikot, Rad …), welche Strecke du
fährst, deine Position, Leistung, Trittfrequenz, W/kg, am Gipfel deine Zeit und deine Bestzeiten
(Anstiege, Bergwertungen, Sprints, Etappen) und die Werte der Fahrten, die du öffentlich machst. **Nicht** auf den
Server kommen deine Einstellungen, FTP, dein Gewicht, Trainings und dein Verlauf. Das bleibt auf
deinem Computer. Die Bestenlisten liegen in `data/kurbelwerk.db (bzw. im gemounteten Ordner `/data`)`.

Der Server prüft keine Werte. Wer bei Gewicht oder Trainer schummelt, steht weiter vorne. Er ist
deshalb für dich und Leute gedacht, denen du vertraust, nicht für das offene Internet.

---

## 1. Server starten (einmalig)

Das fertige Image liegt auf GitHub: `ghcr.io/marwaeck/kurbelwerk-server` (für Intel/AMD und ARM,
also auch Raspberry Pi und Apple-Silicon-Macs). Bei jeder Änderung hier baut GitHub es neu.

### Auf Unraid (mit der Vorlage)

1. Unraid › **Docker**: ganz unten im Feld **Template Repositories** diese Adresse in eine eigene
   Zeile eintragen und **Save**:
   ```
   https://github.com/Marwaeck/kurbelwerk-server
   ```
2. Unten **Add Container** › **Template** › **Kurbelwerk-Server** wählen. Port (8095) und Datenordner
   (`/mnt/user/appdata/kurbelwerk/data`) sind schon eingetragen.

   Ohne Template-Repository geht es auch von Hand: **Add Container**, Ansicht **Advanced View**,
   dann

   | Feld | Wert |
   |---|---|
   | Name | `kurbelwerk-server` |
   | Repository | `ghcr.io/marwaeck/kurbelwerk-server:latest` |
   | Network Type | `Bridge` |
   | Port (Container `8080`, TCP) | Host `8095` (oder ein anderer freier Port; 8080 ist auf Unraid oft belegt) |
   | Path (Container `/data`) | Host `/mnt/user/appdata/kurbelwerk/data` |

3. **Apply**. Im Container-Log steht dann „Kurbelwerk-Server läuft auf Port 8080“. Prüfen:
   ```bash
   curl http://DEIN-UNRAID.local:8095/api/health
   ```
   (`DEIN-UNRAID` = Name deines Unraid-Servers, steht oben rechts in der Unraid-Oberfläche; sonst seine IP.)
4. In Kurbelwerk als Server `DEIN-UNRAID.local:8095` eintragen (oder die IP mit `:8095`). Den Port
   immer dazuschreiben, wenn er nicht 8080 ist.

**Update:** Unraid › Docker › **Check for Updates**, dann beim Container **apply update**. Die
Bestenlisten bleiben in `appdata/kurbelwerk/data` (wird vom Unraid-Backup von appdata mit
erfasst). Gruppenfahrten selbst liegen nur im Speicher: Ein Neustart beendet offene Einladungen.

**Umstieg von der alten Einrichtung** (Container `python:3.12-slim` mit dem Skript in
`appdata/kurbelwerk`): Container bearbeiten, **Repository** auf
`ghcr.io/marwaeck/kurbelwerk-server:latest` ändern, die **Post Arguments** leeren und den Pfad
`/app` entfernen; der Pfad `/data` bleibt. **Apply**. Die Bestenlisten bleiben erhalten.

### Mit Docker Compose (Mac, NAS, Raspberry Pi)

Du brauchst **Docker Desktop** (Mac/Windows) oder Docker auf dem NAS bzw. Raspberry Pi. In einem
leeren Ordner die Datei `docker-compose.yml` aus diesem Repository ablegen, dann:

```bash
docker compose up -d
```

Er läuft danach immer weiter, auch nach einem Neustart von Docker (`restart: unless-stopped`).
Prüfen:

```bash
curl http://localhost:8080/api/health
```

Kommt `{"ok":true,...}` zurück, läuft er.

| Was | Befehl (im Ordner mit `docker-compose.yml`) |
|---|---|
| Anhalten | `docker compose down` |
| Update | `docker compose pull && docker compose up -d` |
| Version prüfen | `curl http://localhost:8080/api/health` (Feld `version`); die App zeigt sie unter Einstellungen › Online und auf der Seite Gruppenfahrten, mit Hinweis, wenn es eine neuere gibt |
| Protokoll ansehen | `docker compose logs -f` |
| Bestenlisten sichern | Ordner `data` kopieren |

Nur Docker ohne Compose:

```bash
docker run -d --name kurbelwerk-server --restart unless-stopped -p 8080:8080 -v "$PWD/data:/data" ghcr.io/marwaeck/kurbelwerk-server:latest
```

Ohne Docker geht es auch direkt mit Python 3 (keine Zusatzpakete):
`python3 kurbelwerk_server.py` (Port mit `KURBELWERK_PORT`, Datenordner mit `KURBELWERK_DATA`).

**Tailscale auf Unraid, ohne den Server selbst zu teilen:** Teile nicht den Unraid-Server
(dann erreichen Freunde alle seine Dienste), sondern gib dem Kurbelwerk-Container ein eigenes
Tailscale-Gerät (ab Unraid 7):

1. Container bearbeiten › **Use Tailscale** einschalten › Hostname `kurbelwerk` › Apply (Post Arguments bleiben leer). Beim ersten Start steht im Log
   (Docker › Logs) ein Anmeldelink von Tailscale, den einmal öffnen und bestätigen.
   In der Tailscale-Verwaltung erscheint ein neues Gerät `kurbelwerk`. Auf ihm läuft nur der
   Kurbelwerk-Server.
2. **Nur dieses Gerät** mit den Freunden teilen (Machines › `kurbelwerk` › Share).
3. Freunde tragen als Server die **100er-Adresse** dieses Geräts ein (oder den vollen Namen
   `kurbelwerk.<dein-tailnet>.ts.net`; der kurze Name `kurbelwerk` geht bei geteilten Geräten
   nicht). Port 8080 ist Standard und muss nicht angegeben werden. Der Host-Port gilt nur im
   Heimnetz.
4. Zusätzlich die Ports für geteilte Nutzer in der Zugriffsregel begrenzen (Access controls),
   siehe „Nur einen Port freigeben“ unten.

Ältere Unraid-Versionen: der Community-Container „Tailscale-Docker“ als Begleiter, oder den
Unraid-Server teilen und mit der Zugriffsregel unten auf Port 8095 begrenzen.

### Nur einen Port freigeben (Tailscale-Zugriffsregel)

Ohne eigene Regel gilt bei Tailscale „alles erlaubt“, auch für Leute, mit denen du ein Gerät
teilst: Sie erreichen dann **jeden Port** dieses Geräts. In login.tailscale.com › **Access
controls** die erlaubende Regel so ändern, dass nur deine eigenen Leute alles dürfen und
geteilte Nutzer nur den Kurbelwerk-Port:

```json
"grants": [
  { "src": ["autogroup:member"], "dst": ["*"],  "ip": ["*"] },
  { "src": ["autogroup:shared"], "dst": ["*"],  "ip": ["8080"] }
]
```

Diese Regel ersetzt die bisherige Allow-all-Regel (`"src": ["*"]`), sie kommt nicht dazu. Beim
geteilten Unraid-Server statt eigenem Gerät `8095` statt `8080` eintragen. Nutzt du Tags für
Geräte, die untereinander sprechen, brauchen die eine eigene Zeile. Vorher die alte Regel
kopieren, damit du sie wiederherstellen kannst.

## 2. Kurbelwerk verbinden

In Kurbelwerk: **Einstellungen › Online**

1. **An** wählen.
2. Bei **Server** die Adresse des Rechners eintragen, auf dem der Container läuft:
   - derselbe Mac: `localhost`
   - anderer Rechner im WLAN: sein Name, z. B. `mac-mini.local`, oder seine IP
   - über Tailscale (siehe unten): der Tailscale-Name, z. B. `mac-mini`, oder die `100.x.y.z`-Adresse
   
   Ohne Port setzt Kurbelwerk automatisch `:8080` dahinter.
3. **Verbindung prüfen**. Grüner Punkt und „Verbunden“ heißt: Es klappt.

Dein Name in den Bestenlisten ist der Name unter **Einstellungen › Fahrer**. Änderst du ihn, gilt
der neue Name auch für deine alten Zeiten.

## 3. Benutzung

- **Startseite**: oben „Online“ (grüner Punkt) oder „Offline“, dazu wie viele Freunde online sind
  und wer wo fährt. Ein Klick führt zu den Gruppenfahrten. Links in der Seitenleiste steht die
  Zahl der Freunde online an „Community“.
- **Benachrichtigungen** unten rechts: „Anna ist online“, „Anna ist offline“, „Anna fährt
  Rotkopf“ mit **Mitfahren**. In einer Fahrt erscheinen sie als kurze Meldung. Online heißt:
  Kurbelwerk ist offen und Online eingeschaltet (Lebenszeichen alle 4 s, nach 15 s ohne gilt man
  als offline; beim Beenden sofort).
- **Community › Gruppenfahrten** zeigt:
  - **Jetzt unterwegs**: wer gerade fährt und wo. Mit **Mitfahren** startest du dieselbe Strecke.
    Am Berg fährst du dabei die Länge, die du selbst eingestellt hast (Gipfelstück oder ganz).
  - **Berg der Woche**: die Bestenliste dieser Woche.
  - **Alle Bestenlisten**: jeder Anstieg, jede Bergwertung und jeder Sprint, für den jemand
    eine Zeit hat (Sprints mit Zehntelsekunden). Etappenzeiten liegen auf dem Server
    (`/api/routes?prefix=seg:`), erscheinen hier aber nicht als eigene Liste.
- **In der Fahrt** erscheinen die anderen wie Bots, in der Fahrerliste aber mit **Online**
  markiert. „Anna fährt mit“ und „Anna hat die Fahrt verlassen“ werden kurz eingeblendet.
  Bots kannst du zusätzlich mitnehmen oder auf 0 stellen.
- **Am Gipfel** steht im Fenster „Fahrt beendet“ dein Platz, z. B. „Platz 2 von 5 · neue
  persönliche Bestzeit!“. Gezählt wird die Fahrzeit ohne Pausen.
- **Gruppenfahrt** (Server ab Version 4): Auf der Seite Gruppenfahrten unter „Gruppenfahrt
  starten“ eine Strecke und den Start (in 1 bis 10 Minuten) wählen. Du kommst sofort in die Fahrt
  und stehst am Start; in der Mitte läuft der Countdown, darunter wer dabei ist. Deine Freunde
  bekommen unten rechts „Einladung von Anna“ mit **Beitreten** (die Gruppenfahrt
  steht auch oben auf der Seite Gruppenfahrten). Wer beitritt, steht ebenfalls am Start mit
  demselben Countdown. Bei 0 heißt es „Los!“ und alle fahren gleichzeitig los. Am Berg ist eine
  Gruppenfahrt immer der ganze Anstieg, damit alle unten starten. Bots kommen nicht mit. Wer die
  Fahrt vor dem Start beendet, verlässt die Gruppe; geht der Gastgeber, übernimmt der Nächste.
- Ohne Gruppenfahrt startet jeder für sich. Jeder sieht die anderen dort, wo sie wirklich sind.
  Wer später startet, sieht die anderen vor sich.
- Gipfelstück und ganzer Berg haben getrennte Bestenlisten, weil das Gipfelstück von der eigenen
  FTP abhängt. Für einen fairen Vergleich unter Freunden „Ganzer Anstieg“ wählen.

## 4. Freunde von außerhalb: Tailscale

Im eigenen WLAN genügt Schritt 2. Damit Freunde **von zu Hause** mitfahren können, muss dein
Server für sie erreichbar sein, aber eben **nur für sie**. Dafür ist **Tailscale** gut geeignet.

**Was Tailscale ist:** Ein privates Netz über das Internet, nur für Geräte, die du einlädst. Jedes
Gerät bekommt eine feste Adresse (`100.x.y.z`) und einen Namen. Die Verbindungen sind
verschlüsselt (WireGuard). Am Router musst du **nichts** freigeben, und für den Rest des Internets
bleibt dein Server unsichtbar. Für private Zwecke ist es kostenlos (Tarif „Personal“; die aktuellen Grenzen
stehen auf tailscale.com/pricing).

### Einrichten (du, einmalig)

1. Auf **tailscale.com** ein Konto anlegen (Anmeldung z. B. mit Google, Apple oder GitHub).
2. **Tailscale auf dem Server-Rechner installieren** (Mac: App Store oder tailscale.com/download;
   NAS: Synology/QNAP haben ein Tailscale-Paket; Raspberry Pi: Installationsbefehl von der Website)
   und dort anmelden.
3. In der Tailscale-Verwaltung (login.tailscale.com › Machines) steht jetzt der Rechner mit Name
   und `100.x.y.z`-Adresse. Den Namen kannst du dort ändern, z. B. in `kurbelwerk`.
4. Tipp: Bei diesem Gerät **„Disable key expiry“** wählen, sonst musst du dich nach 180 Tagen neu
   anmelden.
5. Auf deinem eigenen Trainings-Mac ebenfalls Tailscale installieren und anmelden (wenn der Server
   ein anderer Rechner ist).

### Einen Freund einladen

Zwei Wege, beide in der Tailscale-Verwaltung:

- **Gerät teilen (empfohlen):** Machines › beim Server-Rechner „…“ › **Share** › Link erzeugen und
  dem Freund schicken. Er installiert Tailscale mit **seinem eigenen** Konto, öffnet den Link und
  sieht dann **nur diesen einen Rechner**, nicht deine anderen Geräte.
- **In dein Netz einladen:** Users › Invite. Dann sieht er grundsätzlich dein ganzes Netz; das
  lässt sich mit Zugriffsregeln (ACLs) einschränken. Für Kurbelwerk ist „Teilen“ einfacher.

### Der Freund trägt ein

In seinem Kurbelwerk: **Einstellungen › Online › Server** = die `100.x.y.z`-Adresse des geteilten
Geräts, oder sein voller Name `kurbelwerk.<dein-tailnet>.ts.net` (beides steht in der
Tailscale-Verwaltung bei dem Gerät). Der kurze Name allein funktioniert bei geteilten Geräten
nicht; der volle Name nur, wenn der Freund in seinem Tailscale MagicDNS an hat.

Beide müssen beim Fahren Tailscale eingeschaltet haben (Symbol in der Menüleiste: „Connected“).

### Wenn es nicht klappt

| Meldung in Kurbelwerk | Ursache |
|---|---|
| „Server nicht erreichbar“ | Läuft der Container (`docker compose ps` bzw. Unraid › Docker)? Ist Tailscale auf beiden Seiten an? Stimmt die Adresse? |
| Firewall auf dem Server-Mac | Systemeinstellungen › Netzwerk › Firewall: eingehende Verbindungen für Docker erlauben. |
| „Server antwortet mit 404“ | Die Adresse zeigt auf einen anderen Dienst. Port 8080 prüfen. |
| Freund sieht dich nicht in der Fahrt | Ihr müsst dieselbe Strecke fahren. Unter Gruppenfahrten steht, wer wo fährt. |

Andere Wege nach draußen (Portfreigabe am Router mit DynDNS, Cloudflare Tunnel) gehen auch, machen
den Server aber für das ganze Internet erreichbar. Der Server hat keine Anmeldung. Deshalb ist
davon abzuraten.

## 5. Ausprobieren ohne Freunde

`fake_rider.py` schickt einen Testfahrer auf den Server:

```bash
python3 fake_rider.py --server http://localhost:8080 --route "climb:Rotkopf" --name Anna --start 20 --speed 4
```

Den Schlüssel der Strecke (`climb:<Anstieg>`, `track:<Bahn>`, `circuit:<Rennstrecke>`,
`route:<eRoute>`, `free`) zeigt die Seite Gruppenfahrten nicht an. Am einfachsten startest du
selbst eine Fahrt und liest ihn ab mit:

```bash
curl http://localhost:8080/api/online
```

Gruppenfahrt mit zwei Testfahrern: Anna lädt auf einer Bahn ein (Start in 2 Minuten), Ben tritt
bei. Du trittst in Kurbelwerk über die Benachrichtigung bei.

```bash
python3 fake_rider.py --server http://localhost:8080 --route "track:Velodrom" --name Anna --group-host 120
```
```bash
python3 fake_rider.py --server http://localhost:8080 --route any --name Ben --group-join
```

Umgekehrt: Du lädst in Kurbelwerk ein, und die Testfahrer treten mit `--group-join` bei.

Prüfung des Servers: `python3 test_server.py`.

## Schnittstelle (für Neugierige)

| Aufruf | Zweck |
|---|---|
| `GET /api/health` | läuft er? wie viele fahren? |
| `POST /api/ride` | eigener Stand (etwa 3× pro Sekunde); Antwort: die anderen auf derselben Strecke |
| `POST /api/hello` | Lebenszeichen (alle 4 s, auch ohne Fahrt); Antwort: alle anderen online, mit Fahrt |
| `POST /api/bye` | App wird beendet |
| `POST /api/leave` | Fahrt beendet (sonst nach 8 s ohne Meldung) |
| `GET /api/online` | alle, die gerade fahren |
| `POST /api/result` | Zeit am Gipfel; Antwort: Platz, Anzahl, persönliche Bestzeit |
| `GET /api/leaderboard?route=…[&week=…]` | Bestenliste (beste Zeit je Fahrer) |
| `GET /api/routes[?prefix=…&week=…]` | Anstiege mit Zeiten |
| `POST /api/group/create` | Gruppenfahrt anlegen (`route`, `routeName`, `startIn` 30–600 s); man ist selbst dabei |
| `POST /api/group/join` | einer Gruppenfahrt beitreten (`group`); bis 60 s nach dem Start |
| `POST /api/group/leave` | Gruppenfahrt verlassen (geht der Gastgeber, übernimmt der Nächste) |
| `GET /api/groups` | alle Gruppenfahrten mit `startIn` (Sekunden bis zum Start) und Teilnehmern; auch in der Antwort von `/api/hello` |
