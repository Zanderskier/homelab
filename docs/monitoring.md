# Monitoring and alerts

Every alert ends up as a push notification on the phone, through **ntfy**. Two things feed it:
**Uptime Kuma** (for the lab's own scripts and for uptime checks) and the **built-in notification
system of Proxmox VE and PBS** (for their backup, verify and prune jobs).

```
rsync-data, host-backup ──(each run: up / down)──► Uptime Kuma push monitors ─┐
HTTP / ping checks of the apps and hosts ────────► Uptime Kuma monitors ──────┤
PVE backup jobs (both hosts) ──(severity error)──► PVE webhook ───────────────┼──► ntfy.sh ──► phone
PBS verify / prune / GC ───────(severity error)──► PBS webhook ───────────────┘
```

## What alerts, and when

| What | Source | Alerts when |
|---|---|---|
| `rsync-data` (little-skynet, 01:00) | Kuma push monitor, heartbeat 25 h | A run fails (at once), or no run for 25 h |
| `host-backup` (PBS 02:15, skynet 02:30, little-skynet 02:45) | One Kuma push monitor per machine, heartbeat 25 h | A run fails, a drive isn't mounted (at once), or no run for 25 h |
| Guest backups (little-skynet 03:00, skynet 03:30) | PVE notifications on each host | A job ends with an error |
| PBS verify, prune, garbage collection | PBS notifications | A job ends with an error |
| Plex can use the GPU (skynet, every 5 min) | `health-check` → Kuma push monitor, heartbeat 15 min | Two failed checks in a row (10 min), or no check for 15 min |
| Storage (skynet, little-skynet, PBS; every 5 min) | `health-check` → one Kuma push monitor per machine, heartbeat 15 min | Two failed checks in a row: a disk's SMART health, a drive missing or read-only, or a drive or thin pool too full |
| Apps and hosts up | Kuma HTTP/ping monitors, 2 retries | Three failed checks in a row |

## How the push monitors work (a dead man's switch)

A **push monitor** waits for the job to report in, instead of Kuma checking the job. Each run ends by
calling its monitor's URL:

- `?status=up&msg=OK` when the run ended with `RESULT: OK`,
- `?status=down&msg=...` when it failed, which alerts at once.

If **nothing** calls the URL for 25 hours, Kuma alerts too. That covers what an "on failure" hook
can't: a timer that stopped, a host that was off, a script that was removed. This pattern is called a
**dead man's switch**.

The scripts never let the report change the job's result: `curl -fsS -m 10 --retry 3`, and if Kuma
can't be reached they log a warning and carry on. Dry runs (`DRY=1`) report nothing, so a dry run
can't hide a night without a backup.

- `rsync-data` reports at its end. `host-backup` reports from an `EXIT` trap, so the early exit
  for a missing drive is reported too.
- Code: [rsync-data.sh.j2](../ansible/templates/rsync-data/rsync-data.sh.j2),
  [host-backup.sh.j2](../ansible/templates/host-backup/host-backup.sh.j2).

## Proxmox VE and PBS notifications

Set up by hand in each machine's UI (skynet, little-skynet: Datacenter → Notifications; PBS:
Configuration → Notifications):

- **Target** `ntfy`: a webhook, `POST https://ntfy.sh/{{ secrets.topic }}`. The topic is a
  **webhook secret**: it isn't shown in the UI, and it's stored in the root-only private file
  (PVE: `/etc/pve/priv/notifications.cfg`, PBS: `notifications-priv.cfg`) instead of the readable
  `notifications.cfg`. The private file is still in host-backup's `pve` archive, which is one more
  reason those archives must be encrypted before any off-site copy. Headers: `Title: {{ title }}`,
  `Priority: 4`, `Tags: warning`.
- **The body is a fixed sentence, not the job log.** A failed job's message holds guest names,
  storage names and error details, and ntfy.sh is a public server. The title says what failed and
  where; the details are in the UI.
- **Matcher** `failures-to-phone`: severity `error` → `ntfy`. Warnings and info (e.g. available
  updates) aren't sent, so the phone only buzzes for something to fix.
- The backup jobs use "global notification settings", and the PBS datastore's notification mode is
  "Notification system". In the legacy email mode, jobs never reach the matcher.
- The default matcher (`mail-to-root`) is left in place. There's no mail relay, so that mail stays
  on the host.

## ntfy

[ntfy](https://ntfy.sh) is an open-source push service with a phone app. The lab uses the public
server with one topic for everything.

- **The topic name is the password.** Anyone who knows it can read the alerts or send fake ones.
  It's a long random name, kept in Vaultwarden, the Kuma notification and the PVE/PBS webhook
  secrets, never in this repo. If it leaks: make a new topic, update those three places,
  resubscribe the phone.
- **Messages say what failed and where, nothing more:** no paths, IPs or secrets. ntfy.sh keeps
  messages for a few hours.
- Kuma's ntfy notification uses priority 4 (high), so a down alert breaks through.

## Where the secrets live

| Secret | Lives in | Used by |
|---|---|---|
| ntfy topic | Vaultwarden; Kuma's notification; the `topic` secret of each PVE/PBS webhook | Everything that alerts |
| `rsync_data_push_url` | `/ansible_config/secrets.yml` → `/etc/rsync-data.env` (0600) on little-skynet | `rsync-data` |
| `host_backup_push_urls` (one per host) | `/ansible_config/secrets.yml` → `/etc/host-backup.env` (0600) on each host | `host-backup` |

A push URL is the URL **without** Kuma's example query: it ends in `/api/push/<token>`. The
scripts add their own `?status=...`. Anyone with a push URL can mark that job healthy, so each one
is treated as a secret.

## Health checks (`health-check`)

For things that can break between nightly jobs, the Proxmox hosts and PBS run `/usr/local/sbin/health-check`
every 5 minutes (`health-check.timer`). Each check is a few lines of `health_checks` in the host's
host_vars, with its own push monitor:

```yaml
health_checks:
  - name: plex_gpu                                  # letters, digits, _
    command: [pct, exec, "103", --, nvidia-smi, -L] # run as a list of words, no shell, 60 s limit
    expect: Quadro P2200                            # must be in the output, and exit code 0
    problem: Plex GPU unusable in CT 103            # the alert text (goes through ntfy.sh)
```

- **Pass:** push `up`. **One failure:** nothing (a reboot or a slow moment shouldn't wake anyone).
  **Two in a row:** push `down`, so the phone buzzes within about 10 minutes. The journal only
  gets failures and recoveries.
- **Kuma side:** a push monitor per check, heartbeat 900 s (15 min), retries 0. Its URL is
  `health_check_push_urls.<name>` in `/ansible_config/secrets.yml`, installed in
  `/etc/health-check.env` (0600).
- **Adding a check:** add an entry, a push monitor and its URL, then run `health-check`.
- **Run by hand:** `/usr/local/sbin/health-check` in a terminal prints every result. `NOT REPORTED` means
  the check has no push URL: look for its name **indented under** `health_check_push_urls:`. (On
  2026-11-30 three URLs were at the top level of `secrets.yml`, so the checks passed and reported to nobody.)

### Storage (`check-storage`)

One check per machine, so Kuma shows one line each: `storage_skynet`, `storage_little_skynet`,
`storage_pbs`. The alert says which machine; `check-storage -v` on it says what (as root, read-only).

| Checked | Problem when |
|---|---|
| Every physical disk (found by itself) | SMART health failed or unreadable; any reallocated, pending or uncorrectable sector (ATA); a critical warning, media errors, 90% wear or low spare (NVMe) |
| Each folder in `check_storage.mounts` | Not mounted, read-only, or over its limit: 85%, PBS's datastore 80%, `/mnt/media` 95% |
| Each pool in `check_storage.thin_pools` | Data or metadata over 85% (`df` doesn't show these) |

A sleeping disk isn't woken. The Pi's share isn't checked here: a hung network mount would block the
check, and rsync-data already fails loudly if it's full or missing.

## Adding a push monitor for a new job

1. Kuma → Add New Monitor → **Push**. Heartbeat: the job's interval plus slack (daily: `90000` s),
   retries `0`, notification `ntfy phone`. Copy the push URL up to the token.
2. Put the URL in `/ansible_config/secrets.yml` and have the playbook install it in a root-only
   (`0600`, `no_log`) env file on the host.
3. In the job's script: a `push()` like the ones above, called with `up` or `down` on every way
   out (an `EXIT` trap is the safest).
4. Import `tasks/check-push-urls.yml` in the playbook (and add the new variable to it). It stops the
   run before anything is installed if a URL doesn't end at the token, or if two jobs share one.
5. Test both directions by hand, **watching that monitor in Kuma**. `{"ok":true}` only means the token
   belongs to *some* monitor (see the 2026-11-26 note below):
   `curl -fsS "$PUSH_URL?status=down&msg=test"`, then `status=up`.

## 2026-11-26: a push URL on the wrong monitor

little-skynet's `host-backup` had been given `rsync-data`'s push URL. The backups ran fine, but
reported to the rsync-data monitor, so host-backup's own monitor went down after 25 hours. Worse, a
night when rsync-data didn't run would have looked healthy, because host-backup's 02:45 "up" landed on
its monitor. The test on the day passed because Kuma answers `{"ok":true}` for any valid token. Found
by comparing token fingerprints (`sha256sum | cut -c1-8`), which are safe to paste.
`tasks/check-push-urls.yml` now refuses shared tokens.

## Gaps

- **Kuma runs on little-skynet** (CT 101). If little-skynet is down, nothing alerts about anything,
  including about little-skynet. Accepted for now; the fix is a separate monitoring device (see the
  roadmap).
- **A disabled or deleted PVE/PBS job stays silent.** Their notifications only fire when a job runs
  and fails.
- **Not watched yet:** failed `patch-guests` runs, the Pi's own disk, disk temperatures, space inside the
  guests.
