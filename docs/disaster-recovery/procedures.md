# Procedures: the building blocks of every recovery

Each procedure is one job, step by step, for doing it by hand. The scenarios in
[README.md](README.md) say which ones to use, in which order. Commands run as **root** unless they
say otherwise. **Tested** means it was done for real; everything else is written from how the lab is
set up and should be read before running.

## P1. Get the passwords

1. **A phone or laptop that has the Bitwarden app** already has an offline copy: open it, unlock with
   the master password. It works without the server (tested 2026-11-30, phone in airplane mode).
2. **No device has it:** the encrypted export on the USB stick in the safe. On any computer, make a
   free account at bitwarden.com, open its web vault → Tools → **Import data** → format "Bitwarden
   (json)" → the file, and enter the export's password. Delete that account once Vaultwarden is back.
3. The list of what must be there: [inventory.md](inventory.md#must-be-in-vaultwarden-and-in-the-safes-export).

## P2. Get to a console

| Situation | Way in |
|---|---|
| The host runs and its web UI loads | Proxmox UI → the node → **Shell** (root) |
| The web UI doesn't load, the network works | `ssh alex@<ip>`, then `sudo -i` |
| No network, or the host doesn't boot | The JetKVM's web page (192.168.50.150 or .18): its screen, keyboard and **virtual media** (the installer ISOs are stored on it) |
| The JetKVM doesn't work either | A monitor and keyboard on the machine |
| PBS | Its own screen and keyboard (it's a laptop) |

The commands in this folder assume a shell like `sudo -i` or the web UI's Shell. A plain `su` leaves
`/usr/sbin` out of `PATH`: use `su -`, or write `/usr/sbin/pct` and so on.

## P3. Read this repo when Gitea is down

- **On any device:** https://github.com/Zanderskier/homelab (public mirror; may be a few hours behind).
- **To work from it:** `git clone https://github.com/Zanderskier/homelab.git`.
- **A printed copy** of this folder (README, inventory, procedures) belongs in the safe next to the
  vault export. Reprint it after big changes.

## P4. Restore a guest from PBS

**In the Proxmox UI** (the usual way):
1. The host → storage **PBS** → **Backups**. Pick the guest and the newest good date.
2. **Restore**. CT/VM ID: the **original** ID if the guest is gone, or a free `9xx` ID to test first.
   Storage: `local-lvm`, or on skynet `nvme3` for the guests that lived there
   ([inventory.md](inventory.md#guests)). **"Start after restore": off.**
3. Before starting it: **Resources** and **Options** look right? If the original still runs, remove
   the copy's network device and bind mounts first (`pct config <id>`; see the README's "Isolate a test
   restore").
4. Start it, check the app, then check the next night's backup includes it.

**From a shell** (same result):
```bash
pvesm list PBS | grep '/101/'                                         # pick a time from this list
pct restore 101 PBS:backup/ct/101/2026-12-01T11:00:14Z --storage local-lvm      # a container
qmrestore PBS:backup/vm/103/2026-12-01T11:03:20Z 103 --storage local-lvm         # a VM
```
`pct restore` refuses an ID that is in use. Never pass `--force` unless you mean to overwrite a guest.

Tested: CT 101 to CT 901 on 2026-11-23 and 2026-11-29 (about 6 minutes for 32 GB).

## P5. Restore files or folders from host-backup

For data on the hosts' own drives (`/mnt/nvme0`, `/mnt/nvme1`, `/mnt/second-drive`) and the hosts'
config (`etc`, `pve`, `root`, `crontabs`). **Tested 2026-11-29** (single files and whole drives).

- **One file, by mouse:** PBS UI → Datastore `pbs-external-wd` → Content → namespace **hosts** → `host/<host>`
  → a snapshot → the archive (e.g. `pve.mpxar`) → browse → **Download**.
- **A folder or a whole drive:** the README's "Restoring files from host-backup". Always into a new empty
  folder, never over live files.
- **On a freshly installed host** (no `/etc/host-backup.env` yet): scenario 3, step 3.

## P6. Put Vaultwarden's data back from the nightly copy

When Vaultwarden's data is damaged but CT 101 itself is fine. The copy is from 01:00, so anything saved
after that is lost. (Restoring the CT and the copy into a test container was tested on 2026-11-29; doing
it over the live folder wasn't.)

```bash
# on little-skynet
S=/mnt/temp-mnt/vaultwarden_backup            # the Pi's copy is /mnt/data-backup/vaultwarden_backup
sqlite3 "file:$S/db.sqlite3?immutable=1" 'PRAGMA integrity_check;'           # must say: ok
pct exec 101 -- docker stop vaultwarden
mv /mnt/main-drive/vaultwarden /mnt/main-drive/vaultwarden.broken-$(date +%F)   # keep until it works
rsync -aAX "$S/" /mnt/main-drive/vaultwarden/
chown root:root /mnt/main-drive/vaultwarden && chmod 700 /mnt/main-drive/vaultwarden
pct exec 101 -- docker start vaultwarden
```
Then log in on the web vault and check a recent item. Older versions of the copy are in
`/mnt/temp-mnt/_versions/vaultwarden_backup/<date>/` (30 days).

## P7. Bring Gitea back

1. **CT 107 itself:** if `nvme3` survived, its disk is still there (scenario 3); otherwise P4.
2. **Its data** (`/mnt/nvme1/gittea`): if `/mnt/nvme1` is gone, P5 (archive `nvme1`).
3. **Its database:** the dumps are in `/mnt/nvme1/db-dumps/`. Loading one into an empty `gitea-db` was
   tested (README, test B3); starting Gitea on it wasn't.
4. **If Gitea can't be restored:** the code is on GitHub (P3). Create a new Gitea, push the clone to
   it, and re-register the runners (`docs/ci-cd.md`).

## P8. Run a playbook by hand (no Gitea Actions)

The Gitea Actions tab is the normal way. Without it, on CT 110:
```bash
sudo -iu runner
cd ~/homelab/ansible 2>/dev/null || { git clone http://192.168.50.124:3000/alex/homelab.git ~/homelab && cd ~/homelab/ansible; }
# Gitea down: git clone https://github.com/Zanderskier/homelab.git ~/homelab instead
git pull
export PATH=~/.venvs/ansible/bin:$PATH
CHECK_MODE=true bash run-playbook.sh ping "by hand"                 # dry run
LIMIT=little-skynet bash run-playbook.sh host-backup "by hand"      # real run on one host
```
`run-playbook.sh` adds `/ansible_config/secrets.yml` and prints what it will touch first. The same
settings as the Actions form: `CHECK_MODE`, `LIMIT`, `ALLOW_REBOOT`, `EXTRA_VARS`.

**CT 110 is gone too:** restore it from PBS (P4). It holds the SSH key, the runner and `secrets.yml`,
so nothing else needs redoing. Without any backup of it: `ansible/README.md` → "One-time setup" builds a
new one, and `secrets.yml` comes from Vaultwarden.

## P9. DNS when Pi-hole is down

Every machine asks Pi-hole (192.168.50.2) for names. If it's down, updates, Docker pulls and the tunnel
fail with "could not resolve".

1. **The hosts, for now:** `pvesh set /nodes/$(hostname)/dns --search home --dns1 1.1.1.1`
   (skynet and little-skynet). Guests inherit nothing from this: set their DNS by hand if needed.
2. **Every other device:** router → LAN → DHCP Server → DNS Server: `1.1.1.1` for now. Devices pick
   it up when they renew their lease (or reconnect them).
3. **Fix the Pi.** A new SD card: Raspberry Pi OS Lite, same hostname and IP, then Pi-hole and Unbound.
   **CHECK:** Pi-hole's own settings aren't backed up anywhere yet. Pi-hole → Settings → Teleporter makes
   an export file: keep a current one in Vaultwarden.
4. **Afterwards set everything back** to 192.168.50.2 (`--dns1 192.168.50.2` and the router).

## P10. After a power cut

The hosts may not start by themselves (**CHECK** the BIOS "AC Recovery" setting). Then, in order:

1. Power on: the router, then PBS and the Pis, then **little-skynet**, then skynet.
2. On each Proxmox host: `findmnt /mnt/<each drive>`; `systemctl --failed`; `pct list; qm list`.
   Guests start by themselves if their "Start at boot" option is on.
3. On PBS: `findmnt /mnt/backups` (PBS boots without the drive, but has no backups without it).
4. On the Pi 4: `findmnt /mnt/data`.
5. Uptime Kuma (http://192.168.50.81:3001): everything green within 10 minutes. The 25-hour backup
   monitors only show the next night whether that night's jobs ran.
6. If a drive is missing: scenario 1.

## P11. Check the backups are healthy

Do this every week, and after any change:
```bash
# both Proxmox hosts: newest backup of every guest (times are UTC)
pvesm list PBS | awk 'NR>1{split($1,a,"/"); k=a[2]"/"a[3]; if(a[4]>l[k])l[k]=a[4]} END{for(k in l)print k,l[k]}' | sort
pct list; qm list; grep -E '^\s*(vmid|all)' /etc/pve/jobs.cfg       # every guest that matters is in the job
journalctl -u host-backup.service --since yesterday | grep -E 'ERROR|RESULT'
journalctl -u rsync-data.service --since yesterday | grep -E 'ERROR|RESULT'     # little-skynet
```
Then Uptime Kuma: every monitor in the Backups and Storage groups green.

## P12. Immich's database

Since 2026-12-21 the database (Postgres 19) lives on the VM's own disk, `/opt/immich/postgres`, so it
comes back with VM 103's PBS backup (P4). If only the database is broken, restore from a dump:
- Immich's own nightly dumps: `/mnt/second-drive/immich/library/backups/` (in host-backup and rsync-data).
- The dumps taken before every upgrade: `/mnt/immich/immich/pre-update-dumps/` on the VM.

The steps are in [ansible/README.md](../../ansible/README.md#rolling-back-a-bad-upgrade). Use the Immich
version the dump was made with. Not tested.

## P13. A Docker app (Portainer stack)

- **The app is broken, its data is fine:** Portainer (https://192.168.50.81:9443) → the environment →
  Stacks → the stack → **Pull and redeploy**.
- **The stack is gone:** Stacks → Add stack → Repository: the Gitea URL, `refs/heads/main`, compose
  path `stacks/<host>/<app>/compose.yaml`, the variables from its `.env.example` (values in
  Vaultwarden), GitOps polling 5 minutes.
- **Portainer itself is broken:** `ansible/README.md` → "Rolling back the server", or restore CT 101 (P4).

## P14. The Cloudflare tunnel

CT 102 (little-skynet) runs `cloudflared`. If the apps can't be reached from outside but work on the LAN:
1. `pct exec 102 -- docker ps` and `docker logs` of the cloudflared container.
2. Cloudflare dashboard → Zero Trust → Networks → Tunnels: is the tunnel **Healthy**?
3. Token lost or leaked: in the same place, refresh the token, then put it in Portainer's
   `TUNNEL_TOKEN1` for the cloudflared stack and in Vaultwarden.

## P15. Rebuild the Cisco Modeling Labs VM

VM 104 `cml` on skynet is **not backed up on purpose**: its disk is set to `backup=0`, so PBS keeps only
its settings. If skynet's boot SSD (`local-lvm`) dies, or CML breaks, build it again. Nothing else
depends on it, and the labs aren't lost: the study app (repo `alex/ccna-prep`) holds them and imports
them again. About 2 hours, most of it the installer. Not tested.

**What it was (built 2026-12-03):** CML-Free 2.11.0, UEFI (OVMF) with Secure Boot keys **off**, CPU
type `host`, 6 cores, 12 GB fixed (no ballooning), 64 GB on `local-lvm`, VirtIO SCSI single, VirtIO
network on `vmbr0` with MAC `BC:24:11:0C:4D:01` (the router's DHCP reservation gives it
**192.168.50.132**), no autostart.

1. **The installers.** Look for them first on skynet: `pvesm list nvme3 --content iso | grep -E 'cml2|refplat'`
   (`nvme3` survives a dead boot disk). If they're gone: sign in at software.cisco.com with the free
   Cisco account, open the **CML-Free** downloads, and get the **ISO** zips (not the OVA or package):
   `cml2_f_2.11.0-4_amd64-4-iso.zip` and `refplat-...-free-iso.zip`. Unzip both (the ISO inside the
   first is named `cml2_2.11.0-4_amd64-4.iso`) and upload the two ISOs to skynet → `nvme3` → ISO Images.
2. **Remove what's left of the old VM**, if it still exists and its disk is gone or broken:
   `qm stop 104; qm destroy 104 --purge`. Don't restore it from PBS: that brings back a VM with no disk.
3. **Create the VM.** The script `infra/create-cml-vm.sh` in the `ccna-prep` repo (or on the study PC's
   copy, `c:\git\ccna-study`) checks everything first. On skynet: `bash create-cml-vm.sh` (checks only),
   then `bash create-cml-vm.sh --yes`. Without the script, the same thing by hand (fill in the two ISO
   names from step 1):

   ```bash
   qm create 104 --name cml --ostype l26 --machine q35 --bios ovmf --cpu host --sockets 1 --cores 6 \
     --memory 12288 --balloon 0 --onboot 0 --scsihw virtio-scsi-single \
     --efidisk0 local-lvm:1,efitype=4m,pre-enrolled-keys=0 \
     --scsi0 local-lvm:64,discard=on,ssd=1,iothread=1,backup=0 \
     --net0 virtio=BC:24:11:0C:4D:01,bridge=vmbr0 \
     --ide2 nvme3:iso/<cml2_2.11...iso>,media=cdrom --ide0 nvme3:iso/<refplat-...-free.iso>,media=cdrom \
     --boot 'order=scsi0;ide2'
   ```

   The CPU needs nested virtualization: `cat /sys/module/kvm_intel/parameters/nested` must say `Y`.
   Keep the same MAC, or the router gives it a different address.
4. **Install.** Start VM 104 and open its console. The empty disk fails to boot, so the installer CD
   starts. It finds the reference platform on the second CD by itself. Options: OpenSSH, PATty and
   AuthRateLimiter **on**; the **MCP server off** (it would show an AI assistant the labs you're
   troubleshooting). Choose the admin login and save it in Vaultwarden.
5. **Check.** https://192.168.50.132 opens and the login works. In the study app: Settings → CML address
   and login → **Save and test**, then start one lab from the Labs page. To check every lab:
   `python tools/test_cml_labs.py` in the study app's folder.
6. Afterwards, `qm set 104 --delete ide0,ide2` removes the CDs, and the inventory's VM 104 line gets the
   new date.

## P16. Put Paperless's or Mealie's database back from a dump

When the database is broken, or an update has to be undone (revert the update first and let Portainer
redeploy, [ci-cd.md](../ci-cd.md#rolling-back)). `rsync-data` dumps the database at 01:00; anything
saved after the dump is lost. Not tested. (Mealie is stopped since before 2026-12-22 and has no dumps
until it's set up again and turned on in `rsync_data_db_dumps`.)

- The newest 7 of each: `/mnt/main-drive/db-dumps/` on little-skynet.
- Copies: `/mnt/temp-mnt/file-browser-data/db-dumps/` (USB) and `/mnt/data-backup/file-browser-data/db-dumps/`
  (Pi). Older ones, 30 days: `/mnt/temp-mnt/_versions/file-browser-data/<date>/db-dumps/`.

If `/mnt/main-drive` itself was lost, first copy the app's folder back from the USB copy (`paperless-ngx`
holds the documents, `mealie` the pictures). Then, as root on little-skynet, one block at a time:

```bash
# 1. Which app: keep one of these two lines
N=paperless; APP=/main/paperless-ngx/data; DB=/main/paperless-ngx/pgdata
N=mealie;    APP=/main/mealie/mealie-data; DB=/main/mealie/mealie-pgdata

# 2. Pick the dump, and check it's readable and complete
ls -l /mnt/main-drive/db-dumps/$N-*
F=/mnt/main-drive/db-dumps/$N-<date>.sql.gz
gunzip -c "$F" | tail -n 5              # must include: PostgreSQL database cluster dump complete

# 3. Find the two containers: each must print exactly one ID
A=$(pct exec 101 -- docker ps -aq --filter volume=$APP); echo "app: $A"
D=$(pct exec 101 -- docker ps -aq --filter volume=$DB);  echo "database: $D"

# 4. Stop both, set the old database aside, start an empty one
pct exec 101 -- docker stop $A $D
pct exec 101 -- mv $DB $DB.broken-$(date +%F)
pct exec 101 -- mkdir $DB
pct exec 101 -- docker start $D
until pct exec 101 -- docker exec $D pg_isready -h 127.0.0.1 -U $N; do sleep 2; done

# 5. Load the dump, then start the app
gunzip -c "$F" | pct exec 101 -- docker exec -i $D psql -q -U $N -d postgres
pct exec 101 -- docker start $A
```

- `role "..." already exists` and `database "..." already exists` are normal: the empty database comes
  with both. Any other error isn't: stop and read it.
- **Check:** log in, and open a recent document or recipe. Documents added to Paperless after the dump
  are still files in `paperless-ngx/media`, but Paperless doesn't know them: add them again.
- **To undo:** stop both, move `$DB` away and `$DB.broken-<date>` back, start both.
- When it has worked for a few days, delete the `.broken-<date>` folder: it's in the nightly copy too.
