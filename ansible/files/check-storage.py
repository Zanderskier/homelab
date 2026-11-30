#!/usr/bin/env python3
# Installed by Ansible (playbooks/health-check.yml). Edit ansible/files/check-storage.py in the repo.
#
# One pass over this machine's storage. Prints "STORAGE OK" and exits 0, or prints one "PROBLEM: ..."
# line per problem and exits 1. health-check runs it every few minutes. By hand: check-storage -v
#
# Limits come from /etc/check-storage.json (check_storage in host_vars):
#   mounts      {folder: max % used}. Also a problem: not mounted, or read-only (ext4 turns a
#               drive read-only when it hits errors)
#   thin_pools  {vg/lv: max % used}, data and metadata. df doesn't show these
# Every physical disk is checked with SMART; a disk that can't be read is a problem too.
import json
import math
import os
import re
import subprocess
import sys

SETTINGS = os.environ.get("CHECK_STORAGE_SETTINGS", "/etc/check-storage.json")
# A plain "su" leaves /usr/sbin out of PATH, and smartctl and lvs live there.
os.environ["PATH"] = os.environ.get("PATH", "/usr/bin:/bin") + ":/usr/sbin:/sbin"
WEAR_MAX = 90                                        # NVMe "Percentage Used"
ATA_MUST_BE_ZERO = {5: "reallocated sectors", 197: "pending sectors", 198: "uncorrectable sectors"}

problems, details = [], []


def run(*cmd):
    """Exit code (or why it didn't run) and output. A missing or hung command never crashes the check."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=20, check=False)
        return p.returncode, p.stdout
    except subprocess.TimeoutExpired:
        return "timed out", ""
    except OSError as e:
        return e.strerror, ""


def check_mount(path, limit):
    if not os.path.ismount(path):
        problems.append(f"{path} is not mounted")
        return
    s = os.statvfs(path)
    if s.f_flag & os.ST_RDONLY:
        problems.append(f"{path} is read-only")
    used, avail = s.f_blocks - s.f_bfree, s.f_bavail
    percent = math.ceil(100 * used / (used + avail)) if used + avail else 100    # as df counts it
    details.append(f"{path}: {percent}% (max {limit}%)")
    if percent > limit:
        problems.append(f"{path} is {percent}% full (max {limit}%)")


def check_thin_pool(pool, limit):
    rc, out = run("lvs", "--noheadings", "-o", "data_percent,metadata_percent", pool)
    try:
        data, meta = (float(x) for x in out.split())
    except ValueError:
        problems.append(f"thin pool {pool} can't be read (lvs: {rc})")
        return
    details.append(f"{pool}: data {data}%, metadata {meta}% (max {limit}%)")
    for what, value in (("data", data), ("metadata", meta)):
        if value > limit:
            problems.append(f"thin pool {pool} {what} is {value}% full (max {limit}%)")


def list_disks():
    rc, out = run("lsblk", "-dnro", "NAME,TYPE,SIZE")
    disks = [line.split() for line in out.splitlines() if rc == 0]
    # sdX and nvmeXnY only: no loop, zram, zd, nbd or rbd. 0B = an empty card reader.
    return [d[0] for d in disks
            if len(d) == 3 and d[1] == "disk" and d[2] != "0B" and re.match(r"(sd[a-z]+|nvme\d+n\d+)$", d[0])]


def check_disk(name):
    # -n standby: don't wake a sleeping disk just to check it (NVMe has no such state)
    quiet = [] if name.startswith("nvme") else ["-n", "standby"]
    rc, out = run("smartctl", "-j", "-i", "-H", "-A", *quiet, "/dev/" + name)
    if rc == 2 and re.search(r"STANDBY|SLEEP", out):
        details.append(f"{name}: asleep, not checked")
        return
    try:
        info = json.loads(out)
    except ValueError:
        info = {}
    passed = info.get("smart_status", {}).get("passed")
    model = info.get("model_name", "unknown model")
    label = f"{name} ({model})"
    if passed is None:
        problems.append(f"{label}: SMART can't be read (smartctl: {rc})")
        return
    if not passed:
        problems.append(f"{label}: SMART health FAILED")

    notes = []
    for a in info.get("ata_smart_attributes", {}).get("table", []):
        what = ATA_MUST_BE_ZERO.get(a.get("id"))
        if what:
            value = a["raw"]["value"]
            notes.append(f"{what} {value}")
            if value > 0:
                problems.append(f"{label}: {value} {what}")
        if a.get("when_failed") == "now":
            problems.append(f"{label}: attribute {a.get('name')} below its threshold")

    n = info.get("nvme_smart_health_information_log", {})
    if n:
        warn, errors = n.get("critical_warning", 0), n.get("media_errors", 0)
        wear, spare = n.get("percentage_used", 0), n.get("available_spare", 100)
        notes.append(f"warning {warn}, media errors {errors}, wear {wear}%, spare {spare}%")
        if warn:
            problems.append(f"{label}: NVMe critical warning {warn}")
        if errors:
            problems.append(f"{label}: {errors} media errors")
        if wear >= WEAR_MAX:
            problems.append(f"{label}: {wear}% worn")
        if spare < n.get("available_spare_threshold", 10):
            problems.append(f"{label}: only {spare}% spare left")
    details.append(f"{label}: {'passed' if passed else 'FAILED'}" + (f" ({', '.join(notes)})" if notes else ""))


def main():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            settings = json.load(f)
        for path, limit in settings.get("mounts", {}).items():
            check_mount(path, limit)
        for pool, limit in settings.get("thin_pools", {}).items():
            check_thin_pool(pool, limit)
    except (OSError, ValueError) as e:
        problems.append(f"{SETTINGS}: {e}")
    disks = list_disks()
    if not disks:
        problems.append("no disks found")
    for name in disks:
        check_disk(name)

    for p in problems:
        print("PROBLEM:", p)
    if "-v" in sys.argv:
        print("\n".join(details))
    if problems:
        return 1
    print("STORAGE OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
