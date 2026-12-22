# Disaster recovery runbook

What to do when something breaks, from the smallest failure to the worst, **by hand**: every step is
here, with no tools beyond a shell and a web browser. **Restore first, from Proxmox Backup Server. Rebuild
from this repo only when there is nothing to restore.**

| Page | What's in it |
|---|---|
| This page | Where to start, the scenarios, what has been tested |
| [inventory.md](inventory.md) | Every machine, guest, drive, schedule and login: where things are |
| [procedures.md](procedures.md) | The steps the scenarios use (P1 to P16): restore a guest, get passwords, DNS... |

**Keep a copy outside the lab.** This folder is in Gitea, which may be down, and on GitHub
(https://github.com/Zanderskier/homelab, public). Keep a printed copy of these three pages in the safe
with the vault export, and reprint it after big changes.

## Start here

1. **Breathe, then write down what you see:** which machine, which app, the error, the time. A photo of
   the screen is enough.
2. **Get the passwords** (P1). Vaultwarden runs in the lab, so it may be down; the Bitwarden app on
   your phone has an offline copy.
3. **Don't make it worse.** Never run `fsck`, `mkfs`, `wipefs`, `pvecm` or a restore with `--force` on
   a disk or guest you aren't sure about. Restore to a **new** ID (9xx) first, check it, then swap. Don't
   reinstall anything until you've read the scenario.
4. **Find the symptom below,** and follow that scenario from its first step.

| What you see | Most likely | Go to |
|---|---|---|
| Everything went down at once, then the power came back | A power cut | Scenario 0 |
| One app is down, the rest work | The app, its guest, or its drive | Scenario 2 |
| Several guests on one host fail; `findmnt` shows a drive missing | A data drive | Scenario 1 |
| A whole Proxmox host is unreachable, even its web UI (:8006) | The host | Check its JetKVM/screen first (P2). Won't boot: scenario 3 |
| Both hosts are down | Power, network or both hosts | Scenario 0, then 4 |
| Websites load on the LAN but not from outside | The Cloudflare tunnel | P14 |
| "Could not resolve", nothing finds any name | Pi-hole (192.168.50.2) | Scenario 7 |
| Kuma or the phone says a backup job failed, the apps work | The backup path | Scenario 6 if PBS is down, else read the job's log (P11) |
| The phone is silent but apps don't load | little-skynet (Uptime Kuma runs there) | Scenario 3 for little-skynet |
| PBS (192.168.50.76:8007) is unreachable | PBS | Scenario 6 |
| CML (192.168.50.132) is gone or won't boot, after skynet was restored | Its disk isn't backed up | P15 |
| The house is lost | | Scenario 5 |

## Recovery order (tiers)

| Tier | What | Why first |
|---|---|---|
| 0 | Offline passwords · DNS (Pi-hole, 192.168.50.2) · PBS reachable (192.168.50.76:8007) | Nothing else can be restored without them |
| 1 | Vaultwarden (little-skynet CT 101) · Immich (little-skynet VM 103) · File Browser (little-skynet CT 100) | Needed the same day. All on little-skynet, so **little-skynet is the critical host** |
| 2 | Gitea (CT 107) · Ansible (CT 110) · cloudflared (little-skynet CT 102) · Portainer (little-skynet CT 101) | Brings back GitOps, remote access and automation |
| 3 | Everything else (Plex, *arr, Authentik, Kiwix, runners, the AI agent VM 106) | Can wait days |
| — | Cisco Modeling Labs (skynet VM 104): not backed up, by choice | Rebuilt from scratch when needed ([P15](procedures.md#p15-rebuild-the-cisco-modeling-labs-vm)) |

## Where things are backed up

| What | Where | How to get it back |
|---|---|---|
| Every running guest's disk (checked 2026-11-30; skynet's VM 104 (CML) and VM 106 confirmed 2026-12-21, except CML's disk, left out on purpose: rebuild it with [P15](procedures.md#p15-rebuild-the-cisco-modeling-labs-vm)) | PBS, nightly (little-skynet 03:00, skynet 03:30), namespace per host | Proxmox UI → storage `PBS` → Backups → Restore |
| Bind-mounted data (`/mnt/nvme1`, `/mnt/nvme0`, `/mnt/second-drive`) | PBS namespace `hosts`, `host/<host>`, nightly | `proxmox-backup-client restore`, see [ansible/README.md](../../ansible/README.md#host-folder-backups-host-backup) |
| Host config (`/etc`, `/etc/pve`, `/root`, crontabs) | Same snapshot: `etc`, `pve`, `root`, `crontabs` archives | Same. Single files: PBS UI → snapshot → archive → Download |
| Vaultwarden, documents, photos (little-skynet) | `/mnt/temp-mnt` (USB, ext4) and the Pi 4 (CIFS), 01:00 nightly | Copy back with rsync. **Use the USB copy first**: the Pi copy loses Linux owners |
| Gitea DB | `/mnt/nvme1/db-dumps/` (in the `nvme1` archive) | `gunzip -c ... \| psql -U gitea` into a fresh `gitea-db` |
| Paperless DB (and Mealie's, once it's set up again) | Nightly dumps in `/mnt/main-drive/db-dumps/`, copied to `file-browser-data/db-dumps/` on the USB disk and the Pi. Not in PBS | [P16](procedures.md#p16-put-paperlesss-or-mealies-database-back-from-a-dump). Don't use the copied `pgdata` folders |
| Immich DB | On VM 103's disk (its PBS backup). Also Immich's nightly dumps in `immich/library/backups` (in little-skynet's `immich` archive) | [P12](procedures.md#p12-immichs-database) |
| This repo | Gitea, mirrored to GitHub | Clone from GitHub if Gitea is gone |
| PBS's own config (`/etc/proxmox-backup`) | PBS namespace `hosts`, `host/proxmox-backup`, nightly | Scenario 6 |
| The AI agent's database (VM 106) | Its own nightly dump in `/srv/financial-advisor-ai/backups`, carried by VM 106's PBS backup | [ansible/README.md](../../ansible/README.md#financial-advisor-ai-financial-advisor) |
| Pi-hole's settings, the router's settings, the Pis' SD cards | **Not backed up** (see the gaps at the end) | Rebuild by hand |
| Audiobooks (skynet `/mnt/media/audio-book-shelf`, with Audiobookshelf's settings) | `/mnt/temp-mnt/audiobookshelf` on little-skynet (USB, ext4) only, 01:00 nightly. Not on the Pi, by choice | Copy back with rsync ([ansible/README.md](../../ansible/README.md#critical-data-copies-rsync-data)) |
| The rest of `/mnt/media` (movies, TV) | **Not backed up** (accepted risk) | Re-download |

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

## Scenario 0: after a power cut

Use **P10** in [procedures.md](procedures.md#p10-after-a-power-cut). Most problems after a power cut are
a drive that didn't mount (scenario 1) or a guest that didn't start (scenario 2).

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
**Written from what the hosts look like on 2026-11-30. Not tested by doing it.**

### Both hosts

1. **Disconnect the data drives**, or be certain of the boot disk's model in the installer (table under
   test D): the installer erases the disk you pick.
2. **Install Proxmox VE 9** (ISO in the JetKVM's storage, or on the USB stick) with the same hostname and IP (192.168.50.8 or .220, gateway
   192.168.50.1, DNS 192.168.50.2). Set the network in the installer. Don't copy the old
   `interfaces` file: the card may get another name (skynet uses `nic0`, little-skynet
   `enp0s31f6`). skynet also has an empty bridge, `vmbr1`. Reconnect the drives and patch.
3. **Get the old config.** A fresh Proxmox host should already have `proxmox-backup-client`. The
   fingerprint is `pbs_fingerprint` in [all.yml](../../ansible/inventory/group_vars/all.yml) (also on
   GitHub); the token secret is `pbs_host_backup_secrets.<host>`. If it's lost, use
   `root@pam@192.168.50.76:pbs-external-wd` as the repository, with PBS's root password.

   ```bash
   (
   read -rsp 'Token secret: ' PBS_PASSWORD; export PBS_PASSWORD; echo
   export PBS_REPOSITORY='host-backup@pbs!<host>@192.168.50.76:pbs-external-wd'
   export PBS_FINGERPRINT='<pbs_fingerprint>'
   proxmox-backup-client snapshot list --ns hosts
   mkdir -m 700 /root/old
   for a in pve etc root; do
     proxmox-backup-client restore host/<host>/<time> $a.mpxar /root/old/$a --ns hosts
   done
   )
   ```

   **Never copy `/root/old/etc` or `/root/old/pve` over the new install.** Take single files.
4. **SSH host keys:** copy `/root/old/etc/ssh/ssh_host_*` back and restart `ssh`. The committed
   `known_hosts` then still matches.
5. **Users for the drives:** user `1000`, and on skynet the group `smbshare` (`1001`), must have their
   old numbers. Compare with the old `passwd` and `group` before creating them.
6. **Data drives:** put the old fstab data lines back, `systemctl daemon-reload`, `mount -a`, check with
   `findmnt`, then the immutable folders ([hardening.md](../hardening.md#drives-and-boot)).
   Credential files for SMB mounts are in the old `root` archive.
7. **PBS storage:** add it in the UI with the values from the old `storage.cfg`, including its
   **namespace** (`skynet` or `little-skynet`). Username `pve@pbs!<host>`, password = that token's secret
   (Vaultwarden).

### little-skynet, then

8. Re-create the directory mapping `immich-m2` (`/mnt/second-drive`), or VM 103 won't start.
9. Restore from PBS to the original IDs: **CT 101** (Vaultwarden, Portainer, Kuma), **VM 103**
   (Immich), **CT 100** (File Browser), **CT 102** (tunnel), VM 104 (template). Start each and check
   its app. Local snapshots aren't in PBS.

### skynet, then

8. **If `nvme3` is fine, don't restore its guests from PBS.** Their disks are still on it, and newer.
   Add the storage first (`/mnt/nvme3`, `is_mountpoint yes`). Then, for each guest, check that the disk
   its config names exists, copy the config and start it:

   ```bash
   id=107                                                         # Gitea first
   grep -E '^(rootfs|mp)' /root/old/pve/lxc/$id.conf; ls /mnt/nvme3/images/$id
   cp /root/old/pve/lxc/$id.conf /etc/pve/lxc/ && pct start $id
   ```

   Order: **107** Gitea, **108** Authentik, **101** Kiwix (first its `.fw` file in
   `/etc/pve/firewall` and the Datacenter firewall), **103** Plex after step 11. If `nvme3` is gone
   too, restore them from PBS instead.
9. **CT 110 (Ansible) from PBS.** It brings back `secrets.yml`, the SSH key and the runner that runs the
   playbooks. Run `/root/old/root/bootstrap-ssh.sh self` on the host so Ansible can log in.
10. **CT 109** (runner) and **CT 100** (arr-stack) from PBS, plus templates 102 and 105 if wanted.
11. **NVIDIA driver:** the installer is in the old `root` archive, `NVIDIA-Linux-x86_64-580.178.04.run`.
    It must match CT 103's libraries ([gpu.md](../gpu.md)). CT 103 won't start while `/dev/nvidia*` is
    missing. Take `nvidia-devnodes.service` and `modules-load.d/nvidia.conf` from the old `etc`.

### Both hosts, last

12. **Not in host-backup, re-create:** Samba's passwords (`/var/lib/samba`, use `smbpasswd -a`) and
    installed packages. Take `smb.conf` from the old `etc`.
13. **Proxmox settings** from the old `pve`: backup job (`jobs.cfg`), notifications (`notifications.cfg`,
    and the ntfy topic), users (`user.cfg`), firewall.
14. **Ansible:** `users`, `harden-ssh`, `host-backup`, and `rsync-data` (little-skynet) or
    `health-check` (skynet). `/usr/local/sbin` holds only what these install.
15. Run host-backup and a guest backup, see Kuma turn green, then delete `/root/old` (it holds secrets).

### Test D: done on paper

2026-11-29 to 2026-12-01: could a host with a dead boot disk be rebuilt from what exists today?

| | skynet | little-skynet |
|---|---|---|
| Boot disk (holds Proxmox and `local-lvm`) | WD 2 TB SATA SSD | WD 1 TB NVMe |
| Guests lost with it (need PBS) | CT 100, 102 (template), 109, 110 (Ansible) | All: CT 100, 101, 102; VM 103, 104 (template) |
| Guests that survive it | On `nvme3`: CT 101, 103, 105 (template), 107 (Gitea), 108 | None. The data drives survive |
| Firmware | UEFI boot, BIOS settings untouched | UEFI boot, BIOS settings untouched |

Gaps found:

- [x] **No installer.** Now the ISOs are on both JetKVMs and on USB, with their SHA256 checked, and they
  booted on a spare laptop (2026-12-01). Not yet booted through a JetKVM on a host.
- [x] **The PBS secrets and `secrets.yml` weren't in Vaultwarden.** Now they are: PBS's root password, the
  tokens and `secrets.yml`, and opening them on a phone offline worked (2026-11-30).
- [x] **A fresh encrypted export** of the vault for the safe, made after that (2026-11-30).
- [x] **Backup coverage checked (2026-11-30):** every running guest has a backup from that night, and so
  do skynet's templates 102 and 105 and little-skynet's 104. skynet's VM 104, VM 106, VM 502 and CT 201
  weren't in any job: they were unused, and were deleted on 2026-11-30.
- [x] **Hand-made files outside the archives:** none in `/usr/local` on either host.
- [ ] **Samba's passwords** (`/var/lib/samba`) aren't in host-backup: accept it or add them.
- [x] **PBS's own config** (`/etc/proxmox-backup`) is in host-backup since 2026-12-01. A restored copy was
  identical to the live one, owners and modes included. Putting it on a new PBS is untested.
- [x] **Both hosts used one PBS account** that could delete every backup. Now one token per host, each
  limited to its own backups (2026-11-30).
- [x] **A scenario for losing PBS itself:** scenario 6.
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
- **The Pi's SSD is the one thing to grab on the way out:** photos, documents and Vaultwarden as of
  01:00 that night. It's a plain ext4 disk: plug it into any Linux machine. The vault's items are still
  encrypted with the master password, but the documents and photos aren't.
- Photos and documents: **lost** if neither that nor another copy made it out.

Fix before this runbook can cover it: an encrypted off-site copy of PBS (or at least Vaultwarden,
Immich and Paperless). The host-backup archives contain secrets, so an off-site copy must be
encrypted.

## Scenario 6: PBS is lost

Nothing in the lab stops working, but until it's back there are **no new backups and nothing to restore
from**. Vaultwarden, photos and documents still have the USB and Pi copies. **Not tested.**

**PBS's boot disk died, the backup drive is fine:**

1. Install the **same major version** (PBS 4 since 2026-12-20) with the same hostname and IP
   (192.168.50.76), without the backup drive connected. The PBS 4 ISO is on both JetKVMs. With only a
   3.4 installer, upgrade it to 4 before step 4, as in the [changelog](../changelog.md#2026-12-20-pbs-34--42).
2. Connect it and mount it at `/mnt/backups` by UUID, with `nofail`. **Never format it.**
3. UI → Add Datastore: name `pbs-external-wd`, path `/mnt/backups`, Advanced → **Reuse existing
   datastore**.
4. **Try PBS's own backup first** (host-backup, untested). On the new PBS, restore the `etc` archive and copy
   back `/etc/proxmox-backup`: users, tokens with their secrets, permissions, jobs and the certificate, so
   the hosts need no change. Then skip to step 7.

   ```bash
   mkdir -m 700 /root/old
   proxmox-backup-client snapshot list --ns hosts --repository root@pam@localhost:pbs-external-wd
   proxmox-backup-client restore host/proxmox-backup/<time> etc.mpxar /root/old/etc --ns hosts --repository root@pam@localhost:pbs-external-wd
   systemctl stop proxmox-backup-proxy proxmox-backup
   cp -a /root/old/etc/proxmox-backup/. /etc/proxmox-backup/
   systemctl start proxmox-backup proxmox-backup-proxy
   ```

   **If that isn't possible,** re-create the users, tokens and permissions **with the same names**: each backup group belongs to the
   user or token that made it. A new token gets a new secret. The users and roles are in
   [hardening.md](../hardening.md#pbs-one-token-per-host-and-no-host-can-delete-backups).
5. Re-create the prune jobs (one per namespace: 7 daily, 4 weekly, 6 monthly), the verify job, garbage
   collection and the ntfy webhook.
6. The certificate is new, so **the fingerprint is too**: update it in the PBS storage on both hosts and
   in `all.yml`, put the new token secret in `secrets.yml`, and re-run `host-backup`.
7. Run every backup once, then a verify.

**The backup drive died:** the history is gone. Put in a new drive, make a new datastore with the same
name and namespaces, and run every backup **the same day**. Until that finishes, don't patch or change
anything on the hosts.

## Scenario 7: Pi-hole (DNS) is down

Signs: "could not resolve" everywhere; the apps work by IP address. DNS is tier 0: almost nothing can be
updated or restored while it's down.

1. Point the hosts and the router at a public DNS server for now: **P9** steps 1 and 2.
2. Check the Pi itself: power, screen (P2). A dead SD card is the most likely cause.
3. Rebuild it (P9 step 3), then set everything back (P9 step 4).

## Scenario 8: the backup Pi (Pi 4) is lost

Nothing stops working: it holds the **second** nightly copy. rsync-data reports `FAILED` (the Pi is
missing) and the USB copy on little-skynet carries on.

1. Rebuild the Pi: Raspberry Pi OS, same hostname (`Skynet-Data-Recover`) and IP 192.168.50.75.
2. Mount the SSD at `/mnt/data` with `nofail,x-systemd.device-timeout=30s`. If the SSD survived,
   its data is still there.
3. Samba share `[data-backup]` as in [hardening.md](../hardening.md#the-pis-copy-one-writer):
   `read only = yes`, `write list = backup-writer`, users `backup-writer` and `alex` in group `smbshare`.
4. Run `rsync-data` once on little-skynet (`systemctl start rsync-data.service`) and check it ends
   `RESULT: OK`.

## How you'd find out

Most failures announce themselves on the phone (ntfy): a failed or missing backup run, a failed
Proxmox/PBS job, an app or host down, Plex's GPU. See [monitoring.md](../monitoring.md). If
**little-skynet** is down, Uptime Kuma is down with it and nothing alerts: a silent phone plus
unreachable apps means start with little-skynet.

## After any recovery

- Run host-backup and a PBS backup of the restored guests, then check they succeeded (P11).
- Change any password that was typed somewhere it shouldn't have been, and update Vaultwarden.
- Note what went wrong and what was missing in this page, with the date.

## Keep this runbook working

| When | What |
|---|---|
| Every week | P11: every guest has last night's backup, Kuma is green |
| Every 3 months | Restore one guest to a 9xx ID and start it isolated (scenario 2); restore one file with P5; check the Vaultwarden list in [inventory.md](inventory.md#must-be-in-vaultwarden-and-in-the-safes-export) |
| After adding a guest | Add it to its host's backup job, the inventory, and the tiers above |
| After changing `secrets.yml` | Refresh its copy in Vaultwarden, then the safe's export |
| Every 6 months, or after big changes | Reprint these pages for the safe; refresh the vault export |

## Known gaps

- [ ] **No off-site copy** (scenario 5), **no UPS**.
- [ ] **Not backed up at all:** Pi-hole's settings (Teleporter export), the router's settings (ASUS →
  Administration → Restore/Save/Upload Setting), the Pis' SD cards, the JetKVMs' settings. Save the first
  two into Vaultwarden as attachments.
- [x] VM 106 and the Cisco Modeling Labs VM (104) are in skynet's backup job (2026-12-21). CML's disk
  is left out on purpose (`backup=0`, the loss is accepted): [P15](procedures.md#p15-rebuild-the-cisco-modeling-labs-vm) rebuilds it.
- [x] JetKVM .150 is on skynet, .18 on little-skynet. Put a label on each.
- [ ] **CHECK:** BIOS "AC Recovery" on both hosts (do they start after a power cut?).
- [ ] **Never done for real:** a host rebuild (scenario 3), a PBS rebuild (scenario 6), Immich's database
  restore (P12), Gitea started on restored data (P7).
