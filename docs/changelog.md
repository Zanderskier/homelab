# Changelog

Notable changes to the lab, newest first: what changed, how, and what it fixed. Details live in
the linked pages; small updates (Renovate bumps) are in the Git history.

## 2026-12-22: database dumps for Paperless and Mealie, rollback docs fixed

- **Paperless and Mealie had no safe database backup.** Their Postgres files are on `/mnt/main-drive`,
  which PBS doesn't cover, and `rsync-data` copied them while the databases were running, so a copy
  might not have started. `rsync-data` now takes a `pg_dumpall` of each first, checks it's complete,
  keeps the newest 7, and copies them with everything else. Restore steps:
  [P16](disaster-recovery/procedures.md#p16-put-paperlesss-or-mealies-database-back-from-a-dump).
- **Mealie's dump is off for now:** the first dry run showed Mealie isn't running. It will be set up from
  scratch, and its dump turned on then (`rsync_data_db_dumps` in little-skynet's host_vars).
- **Rollback steps corrected.** Immich's still moved the old database folder on the share, so the dump
  would have been loaded over the live database. For Paperless, Mealie and Vaultwarden, the docs said to
  restore the container from PBS, which doesn't hold their data ([ci-cd.md](ci-cd.md#rolling-back)).
- **Outdated statements fixed:** how Portainer updates deploy, what's monitored, which machines are
  patched weekly, and where cloudflared runs.

## 2026-12-21: audiobooks in the nightly copy (USB disk only)

- **skynet's audiobooks are copied every night** to little-skynet's USB disk
  (`/mnt/temp-mnt/audiobookshelf`), by `rsync-data`, with the same 30 days of `_versions`. Not to the
  Pi: the books can be downloaded again and are ~700 GB. Movies and TV are still not copied.
- **How it pulls:** a key on little-skynet, and on skynet a passwordless `media-backup` account whose
  key only runs read-only rsync (`rrsync -ro`) of that one folder, only from little-skynet.
  See [ansible/README.md](../ansible/README.md#critical-data-copies-rsync-data).
- **Why now:** the USB disk held an old, hand-made copy of the library (`audio-book-shelf`, 910 GB,
  last changed in April) and of the *arr settings (`arr-stack`, July), outside any job. Before they
  were deleted, a book-by-book comparison found three books that only that copy had in playable
  form. They were copied back to skynet (checksums matched), then both old folders were deleted.

## 2026-12-21: Immich on Postgres 19

- **Immich's database moved onto the VM's own disk** (`/opt/immich/postgres`, still Postgres 14), then
  **converted to Postgres 19** by Immich's `-upgrade` image, then switched to the plain image. Search
  needed one `immich-server` restart: the conversion drops the `vchord` extension, and the server
  re-creates it and rebuilds the search indexes only when it starts.
- The database is now in VM 103's nightly PBS backup, on top of Immich's own dumps.
  [ansible/README.md](../ansible/README.md#postgres-19-with-the-database-on-the-vms-own-disk)

## 2026-12-20: PBS 3.4 → 4.2

- **Proxmox Backup Server 3.4 → 4.2** (Debian 12 → 13, kernel 6.8 → 7.0), on the same laptop. Right
  after it, a backup from little-skynet and a read of an older one worked; the first night, every guest
  and both Proxmox hosts' folders were backed up. How it was done, for the next major upgrade:
  1. All backups checked from the night before. JetKVM moved onto PBS, its Kuma monitor paused.
  2. `pbs3to4 --full` until it was clean: `systemd-boot` removed (PBS boots through shim and GRUB, so
     the package was unused and would break the upgrade), the network card's name pinned by MAC
     (`/etc/systemd/network/10-pbs-lan.link`) so the new kernel can't rename it.
  3. Rollback ready: an LVM snapshot of the root volume (`lvcreate -s -L 15G -n pre-pbs4 pbs/root`,
     using the volume group's free space) plus tar copies of `/boot/efi` and `/etc/proxmox-backup`.
  4. The datastore in read-only maintenance mode; the apt sources moved to `trixie`; `apt dist-upgrade`
     in tmux, keeping the current config files; `sshd -t` before the reboot.
  5. After the reboot: kernel, network, mount and `pbs3to4` checked, maintenance mode off, a backup and
     a read from little-skynet. The snapshot was kept for one night, then removed.
- **The old `Backup-control-account@pbs`** (disabled since 2026-12-01) is deleted.

## 2026-12-20: Immich v4

- **Immich 3.4 → 4.0** with v4's compose file, the database kept on Postgres 14 (v4 still supports it).
  v4's new cache folder is left out of the backups. Phone apps older than v3 stop working: update them.
- **The move to Postgres 19 failed safely and was reverted:** Postgres 19's image refuses a data folder
  on a VM shared folder (virtiofs), and Immich's is on one. It stopped before touching the data. The
  fix (move the database onto the VM's disk first) is planned:
  [ansible/README.md](../ansible/README.md#postgres-19-with-the-database-on-the-vms-own-disk).

## 2026-12-07: a runbook that works without help

- The [disaster-recovery runbook](disaster-recovery/README.md) now starts with a symptom table, and has
  an [inventory](disaster-recovery/inventory.md) of every machine, drive, schedule and login, and
  [procedures](disaster-recovery/procedures.md) for each step, written to be followed by hand. New
  scenarios: power cut, Pi-hole down, backup Pi lost. Known gaps listed at the end.

## 2026-12-06: Docker hosts mask nftables.service

- **qBittorrent was down for a day after the weekly patch run.** apt upgraded `nftables` on arr-stack,
  the package restarted `nftables.service`, and its stock config (`flush ruleset`) wiped Docker's
  iptables-nft chains. The VPN lost its NAT, and Docker couldn't start the container again.
  Fixed with `systemctl restart docker`. `docker.yml` now masks the service on every Docker host
  whose `/etc/nftables.conf` is the stock, empty one.

## 2026-12-01: PBS split finished, test D done

- **First night on the per-host PBS tokens:** every guest and both hosts backed up. The old all-powerful
  account is disabled, and unused PBS users and permissions are gone.
- **The Pi's backup share has one writer** (`backup-writer`); the personal login is read-only.
  [hardening.md](hardening.md#the-pis-copy-one-writer)
- **PBS backs up its own config** nightly (host-backup, its own token and monitor), restored and compared.
- **Test D (host rebuild on paper) done:** installers with checked hashes, secrets in Vaultwarden, a fresh
  export in the safe. [Findings](disaster-recovery/README.md#test-d-done-on-paper).

## 2026-11-30: PBS access split per host

- **One PBS token per host**, for guest backups and for host-backup. Before, either host could delete
  every backup and read the other's host secrets. Tested both ways.
  [hardening.md](hardening.md#pbs-one-token-per-host-and-no-host-can-delete-backups)
- **Storage health checks** for both hosts and PBS (disk health, missing or read-only drives, space),
  one Kuma monitor per machine. [monitoring.md](monitoring.md#storage-check-storage)
- **An old rsync daemon on little-skynet turned off** (port 873, root, writable).
- **Unused skynet guests deleted:** VM 104, 106, 502 and CT 201. None was in a backup job.
- **Rebuild steps for both hosts**, and a "PBS is lost" scenario, in the
  [runbook](disaster-recovery/README.md). Not tested.

## 2026-11-29: restore tests, Vaultwarden's file permissions

- **Restore tests A, B, B3 and C passed:** single files, whole drives, a Gitea dump, and Vaultwarden
  from backups alone. Results: [disaster-recovery/README.md](disaster-recovery/README.md).
- **Vaultwarden's files were world-readable** (`755`/`644`, signing key included), live and in every
  copy. Now root-only on little-skynet, and two stale copies are deleted. The Pi's own share is
  still open to its SMB group. [hardening.md](hardening.md#vaultwardens-files-are-root-only)
- **A push URL on the wrong monitor** hid which job was reporting. The playbooks now refuse shared
  tokens. [monitoring.md](monitoring.md#2026-11-26-a-push-url-on-the-wrong-monitor)
- **Test D (host rebuild on paper) started:** no Proxmox installer exists, and the PBS secrets and
  `secrets.yml` aren't in Vaultwarden. Half of skynet's guests would survive its boot disk.
  [Findings](disaster-recovery/README.md#test-d-done-on-paper).
- **Found, not fixed yet:** both hosts share one PBS token, so each can read the other's host backups.

## 2026-11-24 – 2026-11-25: hardening, patching, alerting

It started as disaster-recovery discovery (step 2: find hand-made host config) and turned into
fixing what the discovery found: `777` permissions everywhere, drives that could block a boot,
host config in no backup, and nothing that alerted on a failure.

### Permissions ([hardening.md](hardening.md))

- **`/root` on both hosts** was `777` (skynet) or owned by the admin account (little-skynet),
  including a script root's cron ran nightly. Now `root:root 700`, credential files `600`.
- **Media drive (skynet `/mnt/media`):** 2899 world-writable items. One shared group (`smbshare`,
  1001) for every writer: folders `2775` (setgid), files `664`, app configs `2770`, and a default
  ACL so new files stay group-writable whatever umask an app uses. The writers were changed in
  their compose files (`PGID 1001`, `UMASK 002`, `user: 1000:1001`) and Samba got
  `force group` + masks. **How:** saved the old permissions with `getfacl -R`, stopped the apps,
  fixed ownership on disk, then merged the compose changes (Portainer redeploys on merge, so the
  order matters). Tested with a download, imports, Windows SMB and Plex.
- **Per-guest bind mounts:** Gitea, Authentik and the CI runner each mounted the whole
  `/mnt/nvme1`. Now each mounts only its own folder (`pct set ... -mpN`); the paths inside the
  containers didn't change.
- **Backup disk (little-skynet `/mnt/temp-mnt`)** could be written from Windows and from a
  container. The SMB share is read-only, the container mount is gone, only root's rsync writes.
- **Executables on the media drive** (one malware `.scr`, seven RARBG `.exe` files) deleted with
  `find ... -print -delete`; qBittorrent now refuses those file types.
- **Secrets in a Proxmox Notes field** moved to Vaultwarden and rotated.

### Drives and boot ([hardening.md](hardening.md#drives-and-boot))

- **`nofail,x-systemd.device-timeout=30s`** on every data drive, so a dead drive can't stop a boot.
- **Immutable mount points** (`chattr +i`, done through `mount --bind / /run/rootview` with no
  downtime), so nothing writes into an empty folder while its drive is missing. This found 731 old
  config files hidden under skynet's `/mnt/media`, archived and deleted.
- **`is_mountpoint yes`** on the Proxmox directory storage on a data drive.
- **Tested** with real reboots of both hosts after patching.
- **Tailscale removed** from both hosts and a container; DNS set through `pvesh`.

### Backups

- **Host config into PBS:** `host-backup` now also sends `/etc`, `/etc/pve` (its own archive:
  pmxcfs is a separate filesystem the client won't cross), `/root` and root's crontab.
- **`rsync-data` into Ansible:** the hand-made `/root/rsync-data.sh` + cron line became
  `playbooks/rsync-data.yml`: the same jobs from host_vars, a systemd timer, and a fix for the
  Pi's automount (the autofs placeholder counted as "mounted" even with the Pi off).
- **Backup times** in the docs were swapped (little-skynet 03:00, skynet 03:30) and are fixed.

### Patching and the GPU ([gpu.md](gpu.md))

- **All three Proxmox machines patched and rebooted** (both PVE hosts on kernel 7.0.14-30, PBS
  on 6.8.12-43). PBS is still 3.4: the upgrade to 4 is on the roadmap.
- **Plex had been transcoding on the CPU since 2026-11-21:** CT 103's NVIDIA libraries (from
  apt) had moved to 580.196 while the host driver (from NVIDIA's `.run` installer) stayed at
  580.178. **How it was fixed:** found how each side is installed, simulated the downgrade
  (`apt-get install -s`), downgraded to the host's version, `apt-mark hold`. Plex shows
  `Transcode (hw)` again.
- **`patch-hosts` now checks DKMS** built the driver for the new kernel and says "DO NOT REBOOT"
  if not. Its read-only tasks also run in dry runs now.
- **little-skynet's unused NVIDIA driver** (25 leftover packages, a failing unit) purged.

### Monitoring and alerts ([monitoring.md](monitoring.md))

- **ntfy** for phone push notifications, on the public server with a random topic kept as a secret.
- **Uptime Kuma push monitors** for `rsync-data` and `host-backup` (per host): each run reports
  `up` or `down`, and 25 hours of silence alerts too (a dead man's switch). `host-backup` reports
  from an `EXIT` trap, so a missing drive is reported as well.
- **Proxmox VE and PBS** send failed jobs to ntfy through a webhook (topic as a webhook secret,
  title only, errors only).
- **Uptime Kuma** checks every app and host (health endpoints, a DNS check of Pi-hole, a TCP check
  of the Pi's SMB port, one public URL through the tunnel), with 2 retries.
- **`health-check`:** a 5-minute check runner with one push monitor per check. The first check is
  Plex's GPU, which alerts after two failures in a row.

### Repository

- **Branch → PR → merge** for every change, written up in [ci-cd.md](ci-cd.md#making-a-change-branch--pr--merge),
  including how to recover when work lands on `main` by mistake (revert, then rebuild the branch
  with a cherry-pick, which happened once).
- **Cleanup:** merged branches deleted, old stashes dropped, `fetch.prune` turned on.
- **New docs:** [hardening.md](hardening.md), [gpu.md](gpu.md), [monitoring.md](monitoring.md),
  [disaster-recovery/README.md](disaster-recovery/README.md) (runbook outline), this changelog.

### Next

Disaster-recovery restore tests, starting with restoring single files from the host-backup
archives into a scratch folder.
