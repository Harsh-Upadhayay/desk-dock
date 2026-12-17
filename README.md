# desk-dock — the status screen on the desk tablet

One page that shows how everything is doing and lets you start work on any of it with a tap.
It runs on the cluster. The tablet only displays it, so the face camera on the same tablet
keeps its 30 fps. The same page opens on the Mac and phone at **dock.in.neovara.uk**.

```
          sources (read-only)                    dock pod (namespace dock, worker-3)
Prometheus · Alertmanager ─┐
Proxmox API (PVEAuditor) ──┤                ┌─ refresher: one thread per tile, cached
Claude usage (Claude token)┤                │
Gmail over IMAP ───────────┼──────────────▶ ├─ SQLite: sessions, system design, job ledger
kiroku · job-hunt (cluster)┤                │
LeetCode · GitHub · YouTube┤                └─ HTTP :8080 ─── dock.in.neovara.uk
Open-Meteo ────────────────┘                               (tablet, Mac, phone: all on the tailnet)
                                     tap a tile ─▶ session starts ─▶ ntfy "desk" ─▶ phone + Mac
```

## Tiles

| Tile | From | Tap takes you to |
|---|---|---|
| Claude limit | Claude Code's usage endpoint with the subscription token (unofficial: if it changes, the tile goes grey) | claude.ai |
| Japanese | kiroku's synced state: N5 day, words, cards due, streak | kiroku |
| LeetCode | public profile: solved by difficulty, today, this week, daily question | today's daily problem |
| System design | the dock's own checklist (34 topics), ticked at `/sysdesign` | the next topic |
| Job hunt | Gmail: each company's furthest stage (applied, test, interview, offer, closed), plus today's S/A matches from job-hunt | Gmail search |
| Homelab servers | node-exporter: CPU, memory, disk per VM | Grafana |
| Proxmox cluster | each host's web UI answering; with the optional token, the Proxmox API's quorum, VMs and storage | Proxmox UI |
| k8s cluster | kube-state-metrics, Argo CD app health, firing alerts | Argo CD |
| Content pipeline | content-pipeline's pods, CronJob runs, disk | YouTube Studio |
| Face cam | RTSP DESCRIBE against the tablet's camera app | |
| Storage, GPU, Internet, Stream, GitHub, YouTube, Weather, Focus today, Today | Longhorn, DCGM, latency and a 10 MB download every 6 h, the channel's public /live page, GitHub, the channel feed, Open-Meteo, the dock's sessions, the clock | each service |

Border colour: green fine, amber needs you, red broken, grey not set up or no data.

## Starting work from the tablet

Tapping Japanese, LeetCode, System design, Job hunt, a homelab tile or the pipeline starts a
timed session (shown in a blue bar, counted in Focus today) and sends a push through the
dock's own ntfy server with that work's link. Open the push on the phone or Mac and you're in.
On the Mac or phone, tapping a tile opens its link directly.

Nothing is installed on the Mac. To receive pushes there, open
`https://ntfy.in.neovara.uk/desk` once in the browser and allow notifications. On the phone,
install ntfy and subscribe to topic `desk` on server `https://ntfy.in.neovara.uk`.

## One-time setup

Everything that needs no password works out of the box. Credentials can't go in this public
repo, so they come from AWS SSM through External Secrets, like every other app here:

- **Claude limit** reuses the token content-pipeline already stores. Nothing new.
- **One** SecureString, `/neovara/homeinfra/dock`, with a JSON object. Leave out any key you
  don't want; only its tile goes grey.

```json
{"GMAIL_USER": "you@gmail.com", "GMAIL_APP_PASSWORD": "abcd efgh ijkl mnop",
 "KIROKU_EMAIL": "you@...", "PVE_TOKEN": "dock@pve!dock=<secret>"}
```

The Gmail [app password](https://myaccount.google.com/apppasswords) is used read-only over
IMAP. `PVE_TOKEN` is optional: without it the Proxmox tile only checks that each host answers.

Proxmox token, on any node:

```
pveum user add dock@pve --comment "desk-dock, read-only"
pveum acl modify / --users dock@pve --roles PVEAuditor
pveum user token add dock@pve dock --privsep 0
```

## The tablet

The tablet is on the tailnet. A kiosk app opens `https://dock.in.neovara.uk/?kiosk=1` full screen, keeps the screen on and
starts on boot. The page is server-rendered, about 10 KB, and redraws its grid every 30 s.

## Develop

```
PYTHONPATH=src python -m unittest discover -s tests
DOCK_DATA_DIR=/tmp/dock PYTHONPATH=src python -m dock.main   # http://localhost:8080
```

Standard library only. Release: merge to main, then pin CI's `sha-<short>` tag in
`deploy/kustomization.yaml`.
