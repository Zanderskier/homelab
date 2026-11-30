# Disaster recovery runbook

What to do when something breaks, from the smallest failure to the worst. **Restore first, from
Proxmox Backup Server. Rebuild from this repo only when there is nothing to restore.**

Status: outline. Sections marked **TODO** still need a tested procedure. Each scenario gets
"tested on <date>" once it has been done for real.

## Before anything else

1. **Passwords offline.** Vaultwarden runs in the lab, so it may be down. The Bitwarden apps keep an
   offline copy (unlock works without the server). If no device has it: the encrypted vault export
   on the USB sticks in the safe, imported into a fresh Bitwarden client.
2. **Write down what you see** before changing anything: which host, which guest, the error, the
   time. Take a photo of the console.
3. **Don't make it worse.** Never run `fsck`, `mkfs`, `pvecm` or a restore that overwrites onto a
   disk you're not sure about. Restore to a **new** guest ID first (e.g. 9xx), check it, then swap.

## Recovery order (tiers)

| Tier | What | Why first |
|---|---|---|
| 0 | Offline passwords · DNS (Pi-hole, 192.168.50.2) · PBS reachable (192.168.50.76:8007) | Nothing else can be restored without them |
| 1 | Vaultwarden (little-skynet CT 101) · Immich (little-skynet VM 103) · File Browser (little-skynet CT 100) | Needed the same day. All on little-skynet, so **little-skynet is the critical host** |
| 2 | Gitea (CT 107) · Ansible (CT 110) · cloudflared (little-skynet CT 102) · Portainer (little-skynet CT 101) | Brings back GitOps, remote access and automation |
| 3 | Everything else (Plex, *arr, Authentik, Kiwix, runners) | Can wait days |

## Where things are backed up

| What | Where | How to get it back |
|---|---|---|
| Guest disks (coverage of every guest not yet checked, see [test D](#test-d-in-progress-paper-walk-through)) | PBS, nightly (little-skynet 03:00, skynet 03:30), namespace per host | Proxmox UI → storage `PBS` → Backups → Restore |
| Bind-mounted data (`/mnt/nvme1`, `/mnt/nvme0`, `/mnt/second-drive`) | PBS namespace `hosts`, `host/<host>`, nightly | `proxmox-backup-client restore`, see [ansible/README.md](../../ansible/README.md#host-folder-backups-host-backup) |
| Host config (`/etc`, `/etc/pve`, `/root`, crontabs) | Same snapshot: `etc`, `pve`, `root`, `crontabs` archives | Same. Single files: PBS UI → snapshot → archive → Download |
| Vaultwarden, documents, photos (little-skynet) | `/mnt/temp-mnt` (USB, ext4) and the Pi 4 (CIFS), 01:00 nightly | Copy back with rsync. **Use the USB copy first**: the Pi copy loses Linux owners |
| Gitea DB | `/mnt/nvme1/db-dumps/` (in the `nvme1` archive) | `gunzip -c ... \| psql -U gitea` into a fresh `gitea-db` |
| Immich DB | Immich's nightly dumps in `immich/library/backups` (in little-skynet's `immich` archive) | Immich's restore procedure |
| This repo | Gitea, mirrored to GitHub | Clone from GitHub if Gitea is gone |
| `/mnt/media` (movies, TV) | **Not backed up** (accepted risk) | Re-download |

## Restoring files from host-backup

As root on the host whose files you want. Restore to a **new, root-only folder** on a drive that isn't
backed up, never over the live files: the archives hold secrets (`/etc/shadow`, `/etc/pve/priv`).
The parentheses keep the PBS token out of your session.

```bash
(
set -u; set -a; . /etc/host-backup.env; set +a
T=/mnt/nvme2/restore-test                          # skynet's spare drive; must not exist yet
mountpoint -q /mnt/nvme2 && mkdir -m 700 "$T" || exit 1
proxmox-backup-client snapshot list --ns hosts     # pick one; times are UTC
SNAP=host/skynet/<time>
# a whole archive
proxmox-backup-client restore $SNAP pve.mpxar "$T/pve" --ns hosts
# only some files out of a big archive
proxmox-backup-client restore $SNAP nvme1.mpxar "$T/nvme1" --ns hosts --pattern '**/db-dumps/*.sql.gz'
)
```

Compare with the live file (`cmp`), copy back what you need, then delete the folder.

**Tested 2026-11-29 on skynet** (test A, snapshot `2026-11-29T10:30:23Z`):

| Restored | Time | Result |
|---|---|---|
| `pve` (whole) | 0.1 s | `storage.cfg` and 4 guest configs identical to live, owner and mode included. `priv/` is in the backup |
| `etc` (whole) | 0.5 s | `fstab`, `smb.conf`, `interfaces`, `shadow` identical, owner and mode included |
| `nvme1`, only `db-dumps/*.sql.gz` | 1 s | 3 Gitea dumps identical to live, `gzip -t` OK, pg_dumpall's end marker present |

**Loading a Gitea dump, tested 2026-11-29** (test B3): a dump restored from PBS, loaded into a throwaway
`postgres:16` in CT 107 with the live user and database names (`gitea`/`gitea`), as a rebuild would:

```bash
# on skynet, with a fresh, empty gitea-db container running in CT 107
zcat <dump>.sql.gz | pct exec 107 -- docker exec -i gitea-db psql -q -U gitea -d postgres >/dev/null
```

It took 15 s. The only errors were `role "gitea" already exists` and `database "gitea" already exists`,
which are expected: the new container has already created both. Compared with live: 117 tables, 2
repositories and 3 users matched, and 94 of 98 issues/PRs (the other 4 were opened after the dump).
Row contents weren't compared, and Gitea wasn't started on it.

**Not covered yet:** starting Gitea on restored files plus a restored database, and a host that doesn't
have `/etc/host-backup.env` yet (scenario 3).

## Scenario 1: one data drive fails

Signs: the host boots, but a guest can't find its data; `findmnt /mnt/<drive>` prints nothing;
host-backup logs `ERROR: /mnt/... is not a mounted drive`.

1. Confirm: `findmnt /mnt/<drive>`, `lsblk -o NAME,SIZE,SERIAL,MODEL,UUID,MOUNTPOINTS`,
   `journalctl -b | grep -i -E 'nvme|sd[a-z]|I/O error'`. The empty folder is immutable, so nothing
   has been written into it.
2. Stop the guests that use it (`grep -l /mnt/<drive> /etc/pve/lxc/*.conf`).
3. Replace the drive, partition and format it (ext4), and put its **new UUID** in fstab, keeping
   `nofail,x-systemd.device-timeout=30s`. Then `systemctl daemon-reload && mount /mnt/<drive>`.
4. Restore the data from host-backup (bind-mount drives) or the rsync copy (little-skynet), then
   fix ownership (see [hardening.md](../hardening.md)).
5. Start the guests and check the apps.

**Tested 2026-11-29** (test B): skynet's data drives restored from PBS to the spare `/mnt/nvme2`, then
compared with the live drives by `rsync -naAXHi --checksum` (contents, owners, modes, ACLs, xattrs).

| Drive | Size | Restore | Result |
|---|---|---|---|
| `nvme0` (Kiwix) | 125 GiB, 29 items | **50 min** (43 MiB/s) | Identical to live, owners included |
| `nvme1` (Gitea, DB dumps) | 110 MB, 5,875 items | 1 s | No unexplained differences. 455 items had changed on live since the backup, so they couldn't be compared |

Estimate for Immich (214 GiB) at that speed: **about 1.5 hours**, possibly longer because it's many small
files. Not tested: it's too tight a fit on the spare drive. Steps 3 and 5 (replacing a drive, starting
the guests on restored data) haven't been tested either.

## Scenario 2: one guest is broken

Signs: an app is down and the container or VM won't start, or its data is damaged.

1. Check whether it's the guest or its bind-mounted drive (scenario 1).
2. Restore the newest good backup **to a new ID**: Proxmox UI → `PBS` storage → Backups → pick the
   guest → Restore → VM/CT ID `9xx`, "Start after restore" off.
3. Before starting it, check its config (`pct config 9xx`): the same bind mounts as the original mean
   both would use the same data. Remove or change them if the original is still running.
4. Stop the original, start the restore, test. When it's good: delete the original and restore
   again to the original ID (or change the ID), so DHCP reservations, backups and Ansible still
   match.

Tested 2026-11-23: CT 101 restored as CT 901 (26 GB in 6 min), containers started.

### Isolate a test restore before its first start

A copy of a Docker guest starts **every** container in it. For CT 101 that's a second Portainer (which
deploys from Git), a second Uptime Kuma, and every app writing to the **live** bind mounts. So, before
starting a restored copy while the original still runs:

```bash
pct restore 901 <PBS volume> --storage local-lvm --unique 1 --hostname dr-test-c --onboot 0
pct set 901 --delete mp0,mp3,net0 --memory 2048       # whatever mp*/net* lines its config has
pct config 901 | grep -E '^(mp|net)[0-9]+:'           # must print nothing
pct mount 901                                         # now edit its disk at /var/lib/lxc/901/rootfs
sed -i -E 's/("RestartPolicy":\{"Name":")[^"]*"/\1no"/' /var/lib/lxc/901/rootfs/var/lib/docker/containers/*/hostconfig.json
rsync -aAX /mnt/temp-mnt/vaultwarden_backup/ /var/lib/lxc/901/rootfs/main/vaultwarden/   # data from a backup copy
pct unmount 901
pct start 901; pct exec 901 -- docker start vaultwarden
```

Afterwards check the hostname, then `pct stop 901; pct destroy 901 --purge`. Do it before that night's
PBS job, so the test guest isn't backed up.

**With no working network, Docker starts 5 minutes late and nothing says why.**
`ifupdown-wait-online` waits for an `eth0` that isn't there and `docker.service` queues behind it;
`docker` commands hang meanwhile. Expect the same in a real recovery if the bridge or DHCP isn't up.
See it with `pct exec <id> -- systemctl list-jobs`. It gives up by itself after 5 minutes.

**Tested 2026-11-29** (test C): CT 101 from PBS plus Vaultwarden's data from the USB rsync copy, isolated
as above. Restored twice: 31.8 GiB in 6 min 23 s and 4 min 57 s. The copy passed `integrity_check`, with
1484 items (the same as that night's snapshot log) and 2 users. No files were missing except SQLite's
`-shm`/`-wal`. Vaultwarden 1.37.5 started, healthy, `/alive` answered. **Not tested:** logging in (the
guest had no network). Reading the vault from the copy, offline, passed on 2026-11-23.

## Scenario 3: one Proxmox host is lost (PBS is fine)

Signs: the host won't boot, or its boot disk is gone. The data drives may be fine.

1. **Reinstall Proxmox VE** on the boot disk: the same hostname, IP (192.168.50.8 or .220) and
   version. **There is no installer yet** (test D): no stick, and no ISO on either host.
2. **Get the old config back** from host-backup (the `pve` and `etc` archives). Restore them to a
   folder, **don't copy them over the new install**:
   `proxmox-backup-client restore --ns hosts host/<host>/<time> pve.mpxar /root/old-pve`.
   TODO: proxmox-backup-client on a fresh host needs the PBS fingerprint and token. Write down how.
   Don't copy the old `/etc/network/interfaces` either: the card may get another name (skynet uses
   `nic0`, little-skynet `enp0s31f6`). Set the IP in the installer.
3. **Data drives:** put the old fstab lines back (`/root/old-etc/fstab`), mount, and re-apply the
   immutable folders (see [hardening.md](../hardening.md#drives-and-boot)).
4. **Storage:** re-create the entries from the old `storage.cfg` (PBS storage with its fingerprint,
   directory storages with `is_mountpoint yes`). On little-skynet also re-create the directory mapping
   `immich-m2` (old `/etc/pve/mapping/directory.cfg`), or the Immich VM (103) won't start.
5. **Guests:** restore each from PBS, tier by tier, **to their original IDs**. Their bind mounts come
   back with the config. **Skynet's guests on `nvme3` are the exception:** if that drive is fine, their
   disks are too, newer than any backup. They need only their old `.conf` file, not a PBS restore
   (untested).
6. **Host config** that isn't in a guest or in Ansible: Samba (`/etc/samba/smb.conf`), root's
   crontab, scripts in `/root`, the NVIDIA driver on skynet (must match Plex's CT, see
   [gpu.md](../gpu.md)). Take each from the old archives.
7. **Ansible:** re-run `users`, `harden-ssh`, `host-backup`, and on little-skynet `rsync-data`, on
   skynet `health-check` (and the runner hosts). Update `known_hosts` for the new host key. The
   push monitors in Uptime Kuma turn green once the jobs run again.

TODO: the order of steps 4–6 for skynet, where Gitea and the Ansible runner are themselves guests.

### Test D: in progress (paper walk-through)

Started 2026-11-29: could a host with a dead boot disk be rebuilt from what exists today?

| | skynet | little-skynet |
|---|---|---|
| Boot disk (holds Proxmox and `local-lvm`) | WD 2 TB SATA SSD | WD 1 TB NVMe |
| Guests lost with it (need PBS) | CT 100, 102 (template), 109, 110 (Ansible), 201; VM 104, 106 | All: CT 100, 101, 102; VM 103, 104 (template) |
| Guests that survive it | On `nvme3`: CT 101, 103, 105 (template), 107 (Gitea), 108; VM 502 | None. The data drives survive |
| Firmware | UEFI boot, BIOS settings untouched | UEFI boot, BIOS settings untouched |

Gaps found:

- [ ] **No installer.** Plan: the Proxmox VE ISO in both JetKVMs' storage plus a labelled USB stick, and
  the PBS ISO (3.4 until the upgrade).
- [ ] **The PBS secrets and `secrets.yml` aren't in Vaultwarden**, so they'd be lost with skynet.
  Plan: PBS root password, storage account password, fingerprint and `secrets.yml` in Vaultwarden,
  opened once on a phone in airplane mode, then a fresh encrypted export for the safe. Until then:
  reset PBS's root password at its console and make new tokens.
- [ ] **Backup coverage not checked:** which guests PBS really holds, skynet's VM 104, VM 106 and CT 201
  (disks not active) above all.
- [ ] **Hand-made files outside the archives** (`/usr/local`) not checked. host-backup doesn't send it.
- [ ] **Both hosts use one PBS account** for guest backups. What it may do isn't checked yet.
- [ ] **No scenario for losing PBS itself.**
- [ ] **BIOS "AC Recovery":** check at the next reboot that the hosts come back after a power cut.

## Scenario 4: both hosts lost (PBS is fine)

1. Tier 0: offline passwords, DNS (Pi-hole runs on the Pi, so it should be up), PBS reachable.
2. **little-skynet first** (scenario 3): it holds every tier 1 service.
3. Then skynet. Gitea and Ansible come back from PBS, so the repo and automation return with them.
   If Gitea's restore fails: clone this repo from GitHub.
4. Re-point anything that broke: Portainer agents, the Cloudflare tunnel (CT 102), runners.

TODO: a full timed run.

## Scenario 5: the house is lost (PBS too)

Today there is **no off-site copy**, so this scenario can only rebuild, not restore:

- The repo (GitHub mirror) rebuilds the stacks, Ansible and docs.
- Passwords: the encrypted export on the USB sticks, if they survived (they're in the house).
- Photos and documents: **lost** unless they're somewhere else.

Fix before this runbook can cover it: an encrypted off-site copy of PBS (or at least Vaultwarden,
Immich and Paperless). The host-backup archives contain secrets, so an off-site copy must be
encrypted.

## How you'd find out

Most failures announce themselves on the phone (ntfy): a failed or missing backup run, a failed
Proxmox/PBS job, an app or host down, Plex's GPU. See [monitoring.md](../monitoring.md). If
**little-skynet** is down, Uptime Kuma is down with it and nothing alerts: a silent phone plus
unreachable apps means start with little-skynet.

## After any recovery

- Run host-backup and a PBS backup of the restored guests, then check they succeeded.
- Note what went wrong and what was missing in this page, with the date.
