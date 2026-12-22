# Inventory: what exists, where, and how to reach it

Everything you need to find a machine during a recovery. Last checked **2026-12-07**, updated **2026-12-21**. Lines marked
**CHECK** weren't confirmed when this was written; confirm them the next time you're at the machine.

## Machines

| Machine | IP | Hardware | Console when the network or OS is down |
|---|---|---|---|
| **skynet** (Proxmox VE 9) | 192.168.50.8 | Dell Precision 5810 | JetKVM, or screen + keyboard |
| **little-skynet** (Proxmox VE 9) | 192.168.50.220 | Dell OptiPlex 7050 | JetKVM, or screen + keyboard |
| **PBS** (Proxmox Backup Server 4.2, Debian 13) | 192.168.50.76 | Toshiba Qosmio laptop (2013) | Its own screen and keyboard |
| **Pi-hole + Unbound** (Pi 2) | 192.168.50.2 | Raspberry Pi 2 | Screen + keyboard, or pull the SD card |
| **Backup Pi** (Pi 4) | 192.168.50.75 | Raspberry Pi 4 + 2 TB SSD | Screen + keyboard |
| JetKVM #1 / #2 | 192.168.50.150 / .18 | JetKVM | #1 (.150) is on **skynet**, #2 (.18) on **little-skynet** |
| Router | 192.168.50.1 | ASUS RT-AX1800S | Web UI; DHCP reservations, OpenVPN |

LAN `192.168.50.0/24`. Every address is a DHCP reservation in the router.

## Guests

**Where the disk lives matters:** a guest on `local-lvm` is lost with its host's boot disk and must come
back from PBS. A guest on skynet's `nvme3` survives a dead boot disk.

### skynet

| ID | Name | IP | What | Disk | Tier |
|---|---|---|---|---|---|
| CT 100 | arr-stack | .199 | Sonarr, Radarr, qBittorrent, Audiobookshelf, Overseerr | local-lvm | 3 |
| CT 101 | survival | .131 | Kiwix offline library (data on `/mnt/nvme0`) | nvme3 | 3 |
| CT 102 | ubuntu-2404-lxc | — | Template | local-lvm | — |
| CT 103 | plex | .88 | Plex, NVIDIA GPU | nvme3 | 3 |
| CT 105 | debian-15-lxc | — | Template | nvme3 | — |
| CT 107 | gitea | .124 | Gitea (data on `/mnt/nvme1/gittea`) | nvme3 | 2 |
| CT 108 | authentik | .151 | Authentik SSO | nvme3 | 3 |
| CT 109 | gitea-runner | .90 | CI runner (lint, Renovate) | local-lvm | 3 |
| CT 110 | Ansible | .129 | Ansible control node and its runner, `secrets.yml` | local-lvm | 2 |
| VM 106 | fred | .57 | AI market-research agent and its database | local-lvm | 3 |
| VM 104 | cml | .132 | Cisco Modeling Labs | local-lvm, **disk not backed up on purpose** (`backup=0`): rebuild with [P15](procedures.md#p15-rebuild-the-cisco-modeling-labs-vm) | — |

### little-skynet (the critical host)

| ID | Name | IP | What | Disk | Tier |
|---|---|---|---|---|---|
| CT 101 | portainer | .81 | Vaultwarden, Portainer, Uptime Kuma, Paperless, Mealie, Homepage, Tautulli | local-lvm | **1** |
| VM 103 | immich | .106 | Immich (photos on `/mnt/second-drive`, shared in by virtiofs `immich-m2`; database on the VM's disk) | local-lvm | **1** |
| CT 100 | file-browser | .246 | File Browser (`/mnt/main-drive/cloud-data`) | local-lvm | **1** |
| CT 102 | cloudflared | .27 | The Cloudflare tunnel | local-lvm | 2 |
| VM 104 | ubuntu-template | — | Template | local-lvm | — |

To see the real list on a host: `pct list; qm list`. To see what the backup job includes:
`grep -E '^\s*(vmid|all)' /etc/pve/jobs.cfg`. **Every guest that matters must be in that list.**

## Drives

Identify drives by **model and serial**, never `/dev/sdX` or `/dev/nvmeXn1`: the numbering changes between
boots. `lsblk -o NAME,SIZE,SERIAL,MODEL,UUID,MOUNTPOINTS` shows them.

| Host | Folder | Drive | Holds | Backed up by |
|---|---|---|---|---|
| skynet | `/` and `local-lvm` | WD 2 TB SATA SSD (boot) | Proxmox, guests on local-lvm | host-backup (config), PBS (guests) |
| skynet | `/mnt/media` | Seagate 16 TB HDD | Movies, TV, audiobooks, *arr configs | Audiobooks only: rsync-data to little-skynet's USB disk. The rest: **nothing** (accepted risk) |
| skynet | `/mnt/nvme0` | Samsung 990 PRO 2 TB | Kiwix library | host-backup `nvme0` |
| skynet | `/mnt/nvme1` | Samsung 990 PRO 2 TB | Gitea, DB dumps | host-backup `nvme1` |
| skynet | `/mnt/nvme2` | Toshiba 256 GB NVMe | Empty: scratch space for restore tests | — |
| skynet | `/mnt/nvme3` | Samsung 990 PRO 2 TB | Proxmox storage `nvme3`: guest disks, ISOs | PBS (guests) |
| little-skynet | `/` and `local-lvm` | WD 1 TB NVMe (boot) | Proxmox, every guest | host-backup (config), PBS (guests) |
| little-skynet | `/mnt/main-drive` | WD Red Plus 4 TB HDD | Vaultwarden, documents, File Browser, app data, Paperless and Mealie databases and their dumps (`db-dumps`) | rsync-data (USB + Pi) |
| little-skynet | `/mnt/second-drive` | Samsung 990 PRO 2 TB | Immich photos (the database moved to VM 103's disk) | host-backup `immich`, rsync-data |
| little-skynet | `/mnt/temp-mnt` | Seagate 8 TB USB HDD | **The nightly copy** (rsync-data) | — (it is the backup) |
| PBS | `/mnt/backups` | WD My Passport 3 TB USB HDD | **Every PBS backup** | Nothing (no off-site copy yet) |
| Pi 4 | `/mnt/data` | 2 TB SSD | The second nightly copy | — (it is the backup) |

## Nightly schedule (Pacific time)

| Time | What | Where it shows a failure |
|---|---|---|
| 01:00 | `rsync-data`: dumps the Paperless and Mealie databases, then copies Vaultwarden, documents, photos → USB disk and Pi 4; skynet's audiobooks → USB disk only | Kuma `rsync-data (little-skynet)` |
| 02:15 | `host-backup` on PBS: PBS's own config | Kuma `host-backup (PBS)` |
| 02:30 | `host-backup` on skynet: `/mnt/nvme0`, `/mnt/nvme1`, config, Gitea DB dump | Kuma `host-backup (skynet)` |
| 02:40 | VM 106's database dump (7 nightly + 4 weekly kept on the VM) | Kuma `db_backup` |
| 02:45 | `host-backup` on little-skynet: `/mnt/second-drive`, config | Kuma `host-backup (little-skynet)` |
| 03:00 | little-skynet's guest backups → PBS | ntfy alert from Proxmox |
| 03:30 | skynet's guest backups → PBS | ntfy alert from Proxmox |
| daily | PBS prune, garbage collection, verify | ntfy alert from PBS |
| Sun 04:30 | `patch-guests`: OS updates on guests and Pis | The Gitea Actions log |
| every 5 min | `health-check`: Plex GPU, disks and space on skynet, little-skynet, PBS | Kuma `plex_gpu`, `storage (...)` |

## Logins

The secrets themselves are in **Vaultwarden**, never here.

| What | How |
|---|---|
| Proxmox web UI | https://192.168.50.8:8006 and https://192.168.50.220:8006, user `root`, realm Linux PAM |
| PBS web UI | https://192.168.50.76:8007, user `root`, realm Linux PAM |
| SSH to anything | As `alex` with the SSH key from the Bitwarden desktop app's SSH agent, then `sudo` |
| SSH without the key | The break-glass account (name and password in Vaultwarden). LAN or VPN only |
| Root shell on a Proxmox host | Web UI → the node → **Shell**, or the JetKVM / local console. Root SSH is off |
| Ansible | Only from CT 110 (its key never leaves it) |
| From outside the house | The router's OpenVPN, then the LAN addresses above |

## Must be in Vaultwarden (and in the safe's export)

Check this list against Vaultwarden once a quarter. A missing item turns a restore into a rebuild.

- [ ] Root password of skynet, little-skynet and PBS
- [ ] Break-glass account name and password; `alex`'s sudo password
- [ ] PBS tokens: `pve@pbs!skynet`, `pve@pbs!little-skynet`, `host-backup@pbs!<host>` (3)
- [ ] The whole `/ansible_config/secrets.yml` as a note (refresh it whenever the file changes)
- [ ] The Pi share login `backup-writer`, the Pi's `admin` and `alex` passwords
- [ ] Cloudflare account login, and the tunnel token (`TUNNEL_TOKEN1`)
- [ ] Every Portainer stack's variables (database passwords, API keys)
- [ ] The ntfy topic; Router admin; JetKVM passwords; Gitea admin; Authentik admin and recovery
- [ ] The SSH keys (the Bitwarden SSH agent holds them)

## Outside the house

| Service | Used for |
|---|---|
| Cloudflare | DNS for `failsafe.work` and the tunnel that publishes the apps |
| ntfy.sh | Phone alerts (topic in Vaultwarden) |
| GitHub `Zanderskier/homelab` | Public mirror of this repo: readable when Gitea is down |
