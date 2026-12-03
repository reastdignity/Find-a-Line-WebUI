#!/usr/bin/env bash
# Find-a-Line: set up, update and check the public site on a VPS with Ubuntu 26.04 LTS
# (docs/deployment.md: the script runs the commands of its sections). From the checkout, as root
# through sudo (as your own user: that user's SSH key is checked before passwords are turned off):
#   sudo deploy/vps.sh setup --site findaline.example.org --email you@example.org [--my-ip 203.0.113.7]
#   sudo deploy/vps.sh update
#   sudo deploy/vps.sh check
#
# setup: packages and Docker (section 1), SSH with a key only and the firewall (2), the DNS check
# (3), nginx and the certificate (4), fail2ban (5), automatic security updates (6), the settings
# and secrets (8: asks for the sign-in apps' values of section 7 when run in a terminal), the
# start and the OpenStreetMap data (9), the weekly renewal of the USA's 1 m index (13), the daily backup when
# /etc/findaline-backup.env exists (11), the monitoring (15: asks
# for the healthchecks.io ping URLs and the ntfy topic when run in a terminal), then check. Every
# step looks at what is there first, so setup can run again: after a stop (it says what is missing,
# e.g. DNS not pointing here yet), or to apply changed options.
# update: the CI of the new commits (GitHub's check runs), git pull, the files of deploy/ again
# where they changed (nginx reloaded, fail2ban restarted, ufw reloaded), the disk image's direct I/O unit
# (section 1, when the server has the image), the image built again and
# the services restarted (section 13), the OpenStreetMap data not there yet (9), the cached tiles in the
# current encoding and the weekly renewal of the USA's 1 m index (13), then the monitoring's timers and
# containers (15).
# check: the checks of sections 2, 12, 13 and 15 that can run on the server.
#
# Options:
#   --site NAME      the site's name (setup; later read from FINDALINE_PUBLIC_URL in findaline.env)
#   --email ADDRESS  Let's Encrypt's expiry notices (setup, for the first certificate) and, unless
#                    --contact, FINDALINE_CONTACT
#   --contact TEXT   FINDALINE_CONTACT (an e-mail address or URL for the data services' operators)
#   --my-ip ADDRESS  your own fixed address: SSH only from it, never banned by fail2ban
#   --data-root DIR  Docker's data root on a mounted volume of its own (section 1, Disk; only
#                    before the site's volumes exist)
#   --disk-image SIZE  without a block volume: a file of SIZE (e.g. 200G) on the system disk with
#                    a file system of its own, mounted at --data-root (default /srv/docker)
#   --skip-ci        update without checking the CI
#   --yes            answer yes to the questions (SSH without a recent key login, --my-ip not
#                    seen among the current logins, a CI that has not passed)
set -euo pipefail

REPO=${REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
DEPLOY=$REPO/deploy
SITE=${SITE:-}
EMAIL=
CONTACT=
MY_IP=
DATA_ROOT=
DISK_IMAGE=
IMAGE_FILE=/srv/findaline-docker.img
SKIP_CI=0
# The CI job whose result does not decide the workflow's run (ci.yml: the part with continue-on-error, the ring's
# 3D page tests, which stall on some hosted runners: docs/known-bugs.md), as GitHub names its check run: ci_passed
# reports it and does not count it. tests/test_deploy.py holds the name to ci.yml's
CI_NOT_COUNTED="view3d ring (windows-latest)"
YES=0
PULLED=0
CHANGED=0
SETTINGS_READY=0
TODO=()
# The secrets of Grafana (deploy/monitoring/compose.yaml), readable by its uid 472; every other file of
# deploy/secrets.example is the app's (compose.yaml), readable by uid 10001 (secrets/README.md)
GRAFANA_SECRETS=(grafana_admin_password ntfy_url)

step() { printf '\n== %s\n' "$*"; }
note() { printf '   %s\n' "$*"; }
warn() { printf 'WARNING: %s\n' "$*" >&2; }
die() { printf 'STOP: %s\n' "$*" >&2; exit 1; }
todo() { TODO+=("$*"); warn "$*"; }

# A question for the operator: yes with --yes, no without a terminal
ask() {
    local answer
    [ "$YES" = 1 ] && return 0
    [ -t 0 ] || return 1
    read -r -p "$1 [y/N] " answer
    [[ $answer == [yY]* ]]
}

# Puts stdin into the file $1 with mode $2 when its content differs; sets CHANGED=1 if it did
put() {
    local target=$1 mode=$2 tmp
    tmp=$(mktemp)
    cat > "$tmp"
    if [ -f "$target" ] && cmp -s "$tmp" "$target"; then
        rm -f "$tmp"
        return 0
    fi
    install -m "$mode" "$tmp" "$target"
    rm -f "$tmp"
    CHANGED=1
    note "wrote $target"
}

# A variable of findaline.env or .env (the last assignment; empty if none)
env_get() {
    if [ -f "$1" ]; then
        sed -n "s/^$2=//p" "$1" | tail -n 1
    fi
}

# Sets a variable in findaline.env or .env: replaces its assignment, else its commented example
# ("#KEY="), else appends it
env_set() {
    python3 - "$1" "$2" "$3" <<'PY'
import sys
path, key, value = sys.argv[1:]
with open(path, encoding="utf-8") as f:
    lines = f.read().splitlines()
set_at = [i for i, line in enumerate(lines) if line.startswith(key + "=")]
example_at = [i for i, line in enumerate(lines) if line.startswith("#" + key + "=")]
if set_at:
    lines[set_at[-1]] = f"{key}={value}"
elif example_at:
    lines[example_at[0]] = f"{key}={value}"
else:
    lines.append(f"{key}={value}")
with open(path, "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")
PY
    note "$(basename "$1"): $2 set"
}

# The checkout belongs to a user (git refuses a repository of another user to root)
owner() { stat -c %U "$REPO"; }
as_owner() { sudo -u "$(owner)" -H -- "$@"; }
compose() { docker compose --project-directory "$REPO" -f "$REPO/compose.yaml" "$@"; }
web_port() { local port; port=$(env_get "$REPO/.env" WEB_PORT); echo "${port:-8765}"; }
public_ip() { curl -4fsS --max-time 10 https://ifconfig.me; }
secret_set() { [ -s "$1" ] && [ -n "$(tr -d '[:space:]' < "$1")" ]; }
# The uid of the container reading a secret of deploy/secrets.example (its file name)
secret_uid() { if [[ " ${GRAFANA_SECRETS[*]} " == *" $1 "* ]]; then echo 472; else echo 10001; fi; }

# Every file of deploy/secrets.example in secrets/: a missing one (a secret added since, e.g. a key of a
# new source) made empty, as compose refuses to start without the file and an empty one means "not
# used"; each owned by the uid of its container, mode 0400. With "quiet" no note of the new ones.
secret_files() {
    local file name uid
    for file in "$DEPLOY"/secrets.example/*; do
        name=${file##*/}
        if [ ! -e "$REPO/secrets/$name" ]; then
            install -m 600 /dev/null "$REPO/secrets/$name"
            [ "${1:-}" = quiet ] || note "secrets/$name: a new, empty one (secrets/README.md)"
        fi
        uid=$(secret_uid "$name")
        chown "$uid:$uid" "$REPO/secrets/$name"
        chmod 400 "$REPO/secrets/$name"
    done
}

# The site's name: --site, or the host of FINDALINE_PUBLIC_URL
site_name() {
    if [ -z "$SITE" ]; then
        SITE=$(env_get "$REPO/findaline.env" FINDALINE_PUBLIC_URL | sed -E 's#^https://##; s#/.*$##')
    fi
    if [ -z "$SITE" ] || [ "$SITE" = findaline.example.org ]; then
        die "the site's name: --site <name> (it goes into FINDALINE_PUBLIC_URL of findaline.env)"
    fi
    [[ $SITE =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ ]] || die "not a host name: $SITE"
}

# --- Section 1 ---------------------------------------------------------------------------------

check_system() {
    step "The system (section 1)"
    [ "$(id -u)" = 0 ] || die "run it as root: sudo $0 ..."
    # shellcheck source=/dev/null
    . /etc/os-release
    [ "${ID:-}" = ubuntu ] || die "made for Ubuntu, this is ${PRETTY_NAME:-unknown}"
    [ "${VERSION_ID:-}" = 26.04 ] || warn "made for Ubuntu 26.04, this is $PRETTY_NAME"
    [ "$(stat -fc %T /sys/fs/cgroup)" = cgroup2fs ] || die "cgroup v2 is needed (section 1)"
    note "$PRETTY_NAME, cgroup v2, $(nproc) cores, $(free -g | awk '/^Mem:/ {print $2}') GB"
}

install_packages() {
    step "Packages (sections 1, 4, 5, 6)"
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq git sqlite3 restic nginx certbot fail2ban unattended-upgrades ufw \
        curl ca-certificates python3 bind9-dnsutils >/dev/null
    note "git, sqlite3, restic, nginx $(nginx -v 2>&1 | sed 's#.*/##'), certbot, fail2ban, ufw"
}

install_docker() {
    step "Docker (section 1)"
    if ! command -v docker >/dev/null; then
        # docs.docker.com/engine/install/ubuntu: Docker's repository, not Ubuntu's docker.io
        dpkg -s docker.io >/dev/null 2>&1 && die "Ubuntu's docker.io is installed: remove it first"
        # shellcheck source=/dev/null
        . /etc/os-release
        install -m 0755 -d /etc/apt/keyrings
        curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
        chmod a+r /etc/apt/keyrings/docker.asc
        put /etc/apt/sources.list.d/docker.sources 644 <<EOF
Types: deb
URIs: https://download.docker.com/linux/ubuntu
Suites: ${UBUNTU_CODENAME:-$VERSION_CODENAME}
Components: stable
Signed-By: /etc/apt/keyrings/docker.asc
EOF
        apt-get update -qq
        apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin \
            docker-compose-plugin >/dev/null
    fi
    local version
    version=$(docker version --format '{{.Server.Version}}')
    [ "${version%%.*}" -ge 28 ] || die "Docker Engine $version: at least 28 is needed (section 1)"
    docker info 2>/dev/null | grep -qi 'firewall backend: *nftables' \
        && die "Docker runs its nftables firewall: the rules of section 2 need its iptables one"
    note "Docker Engine $version, $(docker compose version --short 2>/dev/null | sed 's/^/Compose /')"

    local root
    root=$(docker info --format '{{.DockerRootDir}}')
    if [ -n "$DATA_ROOT" ] && [ "$root" != "$DATA_ROOT" ]; then
        mountpoint -q "$DATA_ROOT" || die "$DATA_ROOT is not a mounted file system (section 1, Disk)"
        docker volume ls -q | grep -q '^findaline_' \
            && die "the site's volumes are already under $root: move Docker's data root by hand"
        CHANGED=0
        python3 - "$DATA_ROOT" <<'PY'
import json, os, sys
path = "/etc/docker/daemon.json"
config = json.load(open(path)) if os.path.exists(path) else {}
config["data-root"] = sys.argv[1]
with open(path, "w") as f:
    json.dump(config, f, indent=2)
    f.write("\n")
PY
        systemctl restart docker
        root=$(docker info --format '{{.DockerRootDir}}')
        note "Docker's data root: $root"
    elif [ "$(df --output=target "$root" | tail -n 1)" = / ]; then
        warn "Docker's data root $root is on the system disk (section 1, Disk: --data-root or --disk-image)"
    fi
    # A data root on a file system of its own: Docker starts only once it is mounted (with
    # `nofail` the boot goes on without it, and Docker would start on an empty folder)
    if mountpoint -q "$root"; then
        CHANGED=0
        mkdir -p /etc/systemd/system/docker.service.d
        put /etc/systemd/system/docker.service.d/findaline-data-root.conf 644 <<EOF
[Unit]
RequiresMountsFor=$root
EOF
        if [ "$CHANGED" = 1 ]; then systemctl daemon-reload; fi
    fi
}

# Bytes of the disk image that are not allocated (holes)
image_holes() {
    local size blocks unit
    read -r size blocks unit < <(stat -c '%s %b %B' "$IMAGE_FILE")
    echo $((blocks * unit >= size ? 0 : size - blocks * unit))
}

# Without a block volume: a file of $DISK_IMAGE on the system disk with an ext4 of its own,
# mounted at $DATA_ROOT (section 1, Disk). The file is allocated whole (fallocate, not a sparse
# file), so the searches can fill it but never the system disk.
disk_image() {
    step "Disk image (section 1, Disk)"
    if awk -v dir="$DATA_ROOT" '$1 !~ /^#/ && $2 == dir { found = 1 } END { exit !found }' /etc/fstab; then
        mountpoint -q "$DATA_ROOT" || mount "$DATA_ROOT"
        note "$DATA_ROOT: $(df -h --output=size "$DATA_ROOT" | tail -n 1 | tr -d ' ') (in /etc/fstab already)"
        if [ -f "$IMAGE_FILE" ]; then
            if [ "$(image_holes)" -gt 0 ]; then
                note "$IMAGE_FILE: $(numfmt --to=iec "$(image_holes)") of holes filled again"
                fallocate -l "$(stat -c %s "$IMAGE_FILE")" "$IMAGE_FILE"
            fi
            disk_direct_io
        fi
        return 0
    fi
    mountpoint -q "$DATA_ROOT" && die "$DATA_ROOT is mounted already, not from /etc/fstab"
    [ -d "$DATA_ROOT" ] && [ -n "$(ls -A "$DATA_ROOT")" ] && die "$DATA_ROOT is not empty"
    local bytes free
    bytes=$(numfmt --from=iec "$DISK_IMAGE") || die "--disk-image: a size such as 200G"
    if [ -e "$IMAGE_FILE" ]; then
        # Left by a setup that stopped: used only if it holds a file system already
        [ "$(blkid -o value -s TYPE "$IMAGE_FILE" || true)" = ext4 ] \
            || die "$IMAGE_FILE exists without a file system: remove it by hand"
    else
        mkdir -p "$(dirname "$IMAGE_FILE")"
        free=$(df -B1 --output=avail "$(dirname "$IMAGE_FILE")" | tail -n 1 | tr -dc 0-9)
        # At least 10 GB stay for the system: updates, logs, Docker's images go to the image
        [ $((free - bytes)) -ge $((10 * 1024 ** 3)) ] \
            || die "--disk-image $DISK_IMAGE leaves less than 10 GB of $(numfmt --to=iec "$free") free"
        fallocate -l "$bytes" "$IMAGE_FILE"
        chmod 600 "$IMAGE_FILE"
        # nodiscard: mkfs would punch holes in the file, making it sparse again; no lazy init:
        # the kernel would zero the inode tables after mounting, which the loop device does by
        # punching holes (about 1.5% of the file)
        mkfs.ext4 -q -E nodiscard,lazy_itable_init=0,lazy_journal_init=0 -L findaline-docker "$IMAGE_FILE"
        note "made $IMAGE_FILE ($DISK_IMAGE, ext4)"
    fi
    mkdir -p "$DATA_ROOT"
    # X-fstrim.notrim: Ubuntu's weekly fstrim.timer would punch the freed blocks out of the file
    printf '%s %s ext4 loop,nofail,X-fstrim.notrim 0 0\n' "$IMAGE_FILE" "$DATA_ROOT" >> /etc/fstab
    systemctl daemon-reload
    mount "$DATA_ROOT"
    note "$DATA_ROOT mounted from $IMAGE_FILE (added to /etc/fstab)"
    disk_direct_io
}

# The disk image's loop devices without direct I/O, one a line; "none" when it has no loop device (not mounted)
image_without_direct_io() {
    local loops
    loops=$(losetup -n -O NAME,DIO -j "$IMAGE_FILE" 2>/dev/null) || true
    if [ -z "$loops" ]; then
        echo none
    else
        echo "$loops" | awk '$2 != 1 { print $1 }'
    fi
}

# Direct I/O on the disk image's loop device (section 1, Disk): without it the loop device keeps a second copy of every
# page it reads or writes in the page cache (the image file's, beside the page of the file system in the image). No
# option of /etc/fstab's `loop` asks for it, and every mount makes a new device without it, so a oneshot unit switches
# it on after the mount of $DATA_ROOT and before Docker starts, on every device of the image (a second one: attached
# by hand). setup's disk_image and update write it, enable it and start it (a mounted device takes it live, without a
# reboot or a stop of the site). A device that refuses it (an older kernel, a file system without direct I/O under the
# image) fails the unit alone: Docker is only ordered after it and starts all the same, setup and update go on, check
# says FAIL. TimeoutStartSec (a oneshot unit has no start timeout of its own): a losetup that hangs at a boot does not
# hold Docker for ever; after 2 minutes systemd ends it (SIGTERM, then SIGKILL after TimeoutStopSec: systemd.service(5)),
# the unit fails and Docker starts. The switch first writes the device's unwritten pages, which a boot has few of;
# 2 minutes leave room for a slow disk. A unit the operator masked is left alone.
DIRECT_IO=findaline-disk-direct-io
disk_direct_io() {
    local unit=$DIRECT_IO.service mount
    if is_masked "$UNITS/$unit"; then
        note "$unit is masked: left alone"
        return 0
    fi
    mount=$(systemd-escape -p --suffix=mount "$DATA_ROOT")
    CHANGED=0
    put "$UNITS/$unit" 644 <<EOF
[Unit]
Description=Find-a-Line: direct I/O on the loop device of $IMAGE_FILE (docs/deployment.md, section 1)
Requires=$mount
After=$mount
Before=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
TimeoutStartSec=2min
ExecStart=/bin/sh -c 'devices=\$\$(losetup -n -O NAME -j $IMAGE_FILE); [ -n "\$\$devices" ] || { echo "no loop device of $IMAGE_FILE" >&2; exit 1; }; failed=0; for dev in \$\$devices; do losetup --direct-io=on "\$\$dev" || failed=1; done; exit \$\$failed'

[Install]
WantedBy=multi-user.target
EOF
    if [ "$CHANGED" = 1 ]; then systemctl daemon-reload; fi
    systemctl is-enabled -q "$unit" || systemctl enable -q "$unit" \
        || todo "$unit could not be enabled: direct I/O is lost at the next reboot (journalctl -u $unit)"
    if [ -n "$(image_without_direct_io)" ]; then
        # restart: an active oneshot unit (a mount made again by hand) runs its command again only so
        if systemctl restart "$unit" && [ -z "$(image_without_direct_io)" ]; then
            note "$IMAGE_FILE: direct I/O switched on ($unit)"
        else
            todo "$IMAGE_FILE: its loop device without direct I/O (journalctl -u $unit; section 1, Disk)"
        fi
    elif systemctl is-active -q "$unit"; then
        note "$IMAGE_FILE: its loop device with direct I/O ($unit)"
    else
        # Switched on by hand before the unit existed: the unit is started too (the device keeps direct I/O), so that
        # its state says what the device has
        if systemctl start "$unit"; then
            note "$IMAGE_FILE: its loop device with direct I/O ($unit started)"
        else
            todo "$unit could not be started (journalctl -u $unit; section 1, Disk)"
        fi
    fi
}

# update's part of the disk image (section 1, Disk): a server set up before with --disk-image gets the unit of
# disk_direct_io from update, its mount point read from the image's line in /etc/fstab (update has no --data-root).
# Without the image (a block volume, or no volume of its own) nothing runs and nothing is printed.
FSTAB=/etc/fstab
disk_direct_io_update() {
    [ -f "$IMAGE_FILE" ] || return 0
    local root
    root=$(awk -v image="$IMAGE_FILE" '$1 !~ /^#/ && $1 == image { print $2; exit }' "$FSTAB")
    [ -n "$root" ] || return 0
    DATA_ROOT=$root
    disk_direct_io
}

# --- Section 2 ---------------------------------------------------------------------------------

ssh_key_only() {
    step "SSH with a key only (section 2)"
    local conf=/etc/ssh/sshd_config.d/10-key-only.conf
    local want=$'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin no'
    if [ -f "$conf" ] && [ "$(cat "$conf")" = "$want" ]; then
        note "already: $conf"
        return
    fi
    local user=${SUDO_USER:-} home
    if [ -z "$user" ] || [ "$user" = root ]; then
        todo "SSH still takes passwords: run setup with sudo as your own user (not root), whose key is in ~/.ssh/authorized_keys"
        return
    fi
    home=$(getent passwd "$user" | cut -d: -f6)
    if ! grep -qE '^(ssh-|ecdsa-|sk-)' "$home/.ssh/authorized_keys" 2>/dev/null; then
        todo "SSH still takes passwords: $home/.ssh/authorized_keys holds no key"
        return
    fi
    id -nG "$user" | grep -qw sudo || { todo "SSH still takes passwords: $user is not in the group sudo"; return; }
    # A login with that key in the last week (sshd-session logs it since OpenSSH 9.8)
    if ! { journalctl -q -t sshd -t sshd-session --since -7d 2>/dev/null; cat /var/log/auth.log 2>/dev/null; } \
            | grep -q "Accepted publickey for $user from"; then
        if ! ask "$user has not logged in with a key in the last week. Turn SSH passwords off anyway?"; then
            todo "SSH still takes passwords: log in as $user with your key, then run setup again"
            return
        fi
    fi
    CHANGED=0
    put "$conf" 644 <<<"$want"
    sshd -t || { rm -f "$conf"; die "sshd -t failed: $conf removed again"; }
    systemctl try-reload-or-restart ssh
    sshd -T | grep -qx 'passwordauthentication no' \
        || warn "sshd still takes passwords: another file in /etc/ssh/sshd_config.d sorts before 10-key-only.conf"
    note "passwords and root's login off. Keep this session open and log in again from another terminal now"
}

# The blocks of deploy/firewall in ufw's files: the old block out (from its first line, a comment
# "# Find-a-Line:", to its last line), the current one in
ufw_files() {
    local after=/etc/ufw/after.rules before=/etc/ufw/before.rules tmp
    [ -f "$after.bak" ] || cp -p "$after" "$after.bak"
    [ -f "$before.bak" ] || cp -p "$before" "$before.bak"

    tmp=$(mktemp)
    sed '/^# Find-a-Line:/,/^COMMIT/d' "$after" > "$tmp"
    cat "$DEPLOY/firewall/ufw-after.rules" >> "$tmp"
    [ "$(grep -c '^COMMIT' "$tmp")" = "$(grep -c '^COMMIT' "$after")" ] \
        || [ "$(grep -c '^COMMIT' "$tmp")" = "$(( $(grep -c '^COMMIT' "$after") + 1 ))" ] \
        || die "$after: unexpected content; restore $after.bak (section 2)"
    put "$after" 640 < "$tmp"

    sed '/^# Find-a-Line:/,/-i br-fal-+ -j DROP/d' "$before" > "$tmp"
    if grep -q '^# ok icmp codes for INPUT' "$tmp"; then
        sed -i "/^# ok icmp codes for INPUT/e cat '$DEPLOY/firewall/ufw-before.rules'" "$tmp"
    elif grep -q -- '-A ufw-before-input -m conntrack --ctstate INVALID -j DROP' "$tmp"; then
        sed -i "/-A ufw-before-input -m conntrack --ctstate INVALID -j DROP/r $DEPLOY/firewall/ufw-before.rules" "$tmp"
    else
        rm -f "$tmp"
        die "$before has neither '# ok icmp codes for INPUT' nor the INVALID rule: put the rule of deploy/firewall/ufw-before.rules in by hand (section 2)"
    fi
    [ "$(grep -c '^COMMIT' "$tmp")" = "$(grep -c '^COMMIT' "$before")" ] \
        || die "$before: the old block of Find-a-Line has lost its rule; restore $before.bak (section 2)"
    put "$before" 640 < "$tmp"
    rm -f "$tmp"
}

firewall() {
    step "The firewall (section 2)"
    ufw default deny incoming >/dev/null
    ufw default allow outgoing >/dev/null
    local ssh_open=1
    if [ -n "$MY_IP" ]; then
        if ss -Htn state established '( sport = :22 )' | awk '{sub(/:[0-9]+$/, "", $NF); print $NF}' | grep -qxF "$MY_IP" \
                || ask "No login from $MY_IP now. Open SSH to $MY_IP only anyway?"; then
            ufw allow from "$MY_IP" to any port 22 proto tcp >/dev/null
            ufw show added | grep -qx 'ufw allow OpenSSH' && ufw delete allow OpenSSH >/dev/null
            ssh_open=0
            note "SSH from $MY_IP only (keep the provider's web console at hand)"
        else
            todo "SSH stays open to everyone: --my-ip $MY_IP has no SSH connection to the server now"
        fi
    fi
    [ "$ssh_open" = 1 ] && ufw allow OpenSSH >/dev/null
    ufw allow 80/tcp >/dev/null
    ufw allow 443/tcp >/dev/null

    CHANGED=0
    ufw_files
    ufw insert 1 deny in on br-fal-web >/dev/null
    ufw insert 1 deny in on br-fal-worker >/dev/null
    ufw --force enable >/dev/null
    [ "$CHANGED" = 1 ] && ufw reload >/dev/null
    # iptables -S prints a rule's options in its own order (-d before -i), not the file's
    local rules range bridge
    rules=$(iptables -S DOCKER-USER)
    for bridge in br-fal-web br-fal-worker br-fal-mon; do
        grep -qxF -- "-A DOCKER-USER -i $bridge -o $bridge -j RETURN" <<< "$rules" \
            || die "DOCKER-USER lacks the rules of ufw-after.rules ($bridge; iptables -S DOCKER-USER)"
    done
    for range in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10; do
        grep -qxF -- "-A DOCKER-USER -d $range -i br-fal-+ -j DROP" <<< "$rules" \
            || die "DOCKER-USER lacks the rules of ufw-after.rules ($range; iptables -S DOCKER-USER)"
    done
    iptables -S ufw-before-input | grep -q -- '-i br-fal-+ -j DROP' \
        || die "ufw-before-input lacks the rule of ufw-before.rules"
    note "ufw active: $(ufw status | grep -c ALLOW) rules allow, the containers kept from the host and private addresses"
}

# --- Sections 3 and 4 --------------------------------------------------------------------------

# The site's A record points here and there is no AAAA (section 3)
dns_ready() {
    local here there
    here=$(public_ip) || { warn "the server's public address is unknown (ifconfig.me)"; return 1; }
    there=$(dig +short A "$SITE" @1.1.1.1 | grep -E '^[0-9.]+$' | sort | tr '\n' ' ')
    dig +short AAAA "$SITE" @1.1.1.1 | grep -q : \
        && warn "$SITE has an AAAA record: remove it (section 3, IPv4 only for now)"
    if [ "${there% }" != "$here" ]; then
        todo "DNS: the A record of $SITE says '${there% }', the server is $here (section 3); run setup again once it points here"
        return 1
    fi
    note "$SITE → $here"
}

# www.<site> has an A record pointing here (section 3: optional, so no record is no warning)
www_ready() {
    local here there
    there=$(dig +short A "www.$SITE" @1.1.1.1 | grep -E '^[0-9.]+$' | sort | tr '\n' ' ')
    [ -n "$there" ] || return 1
    here=$(public_ip) || return 1
    if [ "${there% }" != "$here" ]; then
        warn "the A record of www.$SITE says '${there% }', the server is $here (section 3): www is left out of the certificate"
        return 1
    fi
    dig +short AAAA "www.$SITE" @1.1.1.1 | grep -q : \
        && warn "www.$SITE has an AAAA record: remove it (section 3, IPv4 only for now)"
    note "www.$SITE → $here"
}

# The site's certificate holds www.<site>
cert_has_www() {
    { openssl x509 -noout -ext subjectAltName -in "/etc/letsencrypt/live/$SITE/fullchain.pem" 2>/dev/null; echo ,; } \
        | tr -d ' \n' | grep -qF "DNS:www.$SITE,"
}

# The nginx files of deploy/nginx with the site's name, the upstream at WEB_PORT, the site of port
# 443 enabled once its certificate exists; sets CHANGED=1 if anything changed
nginx_files() {
    put /etc/nginx/conf.d/findaline-http.conf 644 \
        < <(sed "s/server 127\.0\.0\.1:8765;/server 127.0.0.1:$(web_port);/" "$DEPLOY/nginx/findaline-http.conf")
    put /etc/nginx/snippets/findaline-tls.conf 644 < "$DEPLOY/nginx/findaline-tls.conf"
    local name
    for name in findaline-acme findaline; do
        put "/etc/nginx/sites-available/$name" 644 \
            < <(sed "s/findaline\.example\.org/$SITE/g" "$DEPLOY/nginx/$name.conf")
    done
    if [ -e /etc/nginx/sites-enabled/default ]; then
        rm -f /etc/nginx/sites-enabled/default
        CHANGED=1
    fi
    mkdir -p /var/www/letsencrypt
    enable_site findaline-acme
    [ -f "/etc/letsencrypt/live/$SITE/fullchain.pem" ] && enable_site findaline
    return 0
}

enable_site() {
    if [ "$(readlink "/etc/nginx/sites-enabled/$1" 2>/dev/null)" != "/etc/nginx/sites-available/$1" ]; then
        ln -sfn "/etc/nginx/sites-available/$1" "/etc/nginx/sites-enabled/$1"
        CHANGED=1
        note "enabled the site $1"
    fi
}

nginx_reload() {
    nginx -t 2>/dev/null || { nginx -t; die "nginx -t failed: nginx keeps its old configuration (section 14)"; }
    systemctl reload nginx
}

nginx_and_certificate() {
    step "nginx and the certificate (sections 3, 4)"
    CHANGED=0
    nginx_files
    [ "$CHANGED" = 1 ] && nginx_reload
    # The names: the site, and www.<site> once its A record points here; a certificate without www
    # is issued again when the record appears (certbot's account exists then: no e-mail needed)
    local names=(-d "$SITE") mail=()
    if [ -f "/etc/letsencrypt/live/$SITE/fullchain.pem" ]; then
        note "certificate: $(openssl x509 -noout -enddate -in "/etc/letsencrypt/live/$SITE/fullchain.pem")"
        if cert_has_www || ! www_ready; then
            return 0
        fi
        names+=(-d "www.$SITE")
        note "the certificate is issued again with www.$SITE"
    else
        dns_ready || return 0
        if [ -z "$EMAIL" ]; then
            todo "the certificate: run setup again with --email <address> (Let's Encrypt's expiry notices)"
            return
        fi
        mail=(-m "$EMAIL")
        if www_ready; then
            names+=(-d "www.$SITE")
        fi
    fi
    certbot certonly --non-interactive --webroot -w /var/www/letsencrypt --cert-name "$SITE" \
        "${names[@]}" "${mail[@]}" --agree-tos --no-eff-email --deploy-hook 'systemctl reload nginx'
    CHANGED=0
    nginx_files
    nginx_reload
    certbot renew --dry-run --cert-name "$SITE" >/dev/null 2>&1 || warn "certbot renew --dry-run failed: sudo certbot renew --dry-run"
    systemctl is-active -q certbot.timer || warn "certbot.timer is not active: the certificate would not be renewed"
    note "certificate for $SITE, renewed by certbot.timer"
}

# --- Sections 5 and 6 --------------------------------------------------------------------------

fail2ban_files() {
    put /etc/fail2ban/filter.d/findaline.conf 644 < "$DEPLOY/fail2ban/findaline.conf"
    put /etc/fail2ban/jail.d/findaline.local 644 < "$DEPLOY/fail2ban/findaline.local"
    if [ -n "$MY_IP" ]; then
        put /etc/fail2ban/jail.d/00-ignore.local 644 \
            < <(printf '# Find-a-Line setup (--my-ip): never banned, by any jail\n[DEFAULT]\nignoreip = 127.0.0.1/8 ::1 %s\n' "$MY_IP")
    fi
}

fail2ban() {
    step "fail2ban (section 5)"
    CHANGED=0
    fail2ban_files
    if [ "$CHANGED" = 1 ] || ! fail2ban-client ping >/dev/null 2>&1; then
        fail2ban-client --test >/dev/null || die "fail2ban's configuration: fail2ban-client --test"
        systemctl restart fail2ban
    fi
    local i
    for i in $(seq 15); do
        fail2ban-client status findaline >/dev/null 2>&1 && break
        [ "$i" = 15 ] && die "the jail findaline does not run: journalctl -u fail2ban"
        sleep 1
    done
    note "jails: $(fail2ban-client status | sed -n 's/.*Jail list:\s*//p')"
}

security_updates() {
    step "Automatic security updates (section 6)"
    if ! grep -qs 'Unattended-Upgrade "1"' /etc/apt/apt.conf.d/20auto-upgrades; then
        echo 'unattended-upgrades unattended-upgrades/enable_auto_updates boolean true' | debconf-set-selections
        dpkg-reconfigure -f noninteractive unattended-upgrades
    fi
    note "unattended-upgrades on"
    [ -f /var/run/reboot-required ] && todo "a reboot is pending (/var/run/reboot-required): sudo reboot"
    return 0
}

# --- Sections 7 and 8 --------------------------------------------------------------------------

# Asks for a sign-in app's client id and secret (section 7), when there is a terminal and none set
ask_provider() {
    local provider=$1 label=$2 env=$REPO/findaline.env secret=$REPO/secrets/findaline_$1_client_secret id value
    local key=FINDALINE_${provider^^}_CLIENT_ID
    [ -n "$(env_get "$env" "$key")" ] && secret_set "$secret" && return
    [ -t 0 ] || return 0
    read -r -p "   Client ID of the $label app (section 7; empty: no sign-in with $label): " id
    [ -n "$id" ] || return 0
    read -r -s -p "   Client secret of the $label app: " value
    echo
    [ -n "$value" ] || { warn "no secret: $label is not set"; return; }
    env_set "$env" "$key" "$id"
    chmod 600 "$secret"
    printf '%s\n' "$value" > "$secret"
}

settings() {
    step "Settings and secrets (sections 7, 8)"
    local env=$REPO/findaline.env compose_env=$REPO/.env user group
    user=$(owner)
    group=$(id -gn "$user")
    [ -f "$compose_env" ] || install -m 644 -o "$user" -g "$group" "$REPO/.env.example" "$compose_env"
    [ -n "$(env_get "$env" FINDALINE_TRUSTED_PROXY)" ] || env_set "$env" FINDALINE_TRUSTED_PROXY 172.30.0.1
    [ -z "$CONTACT" ] && [ "$(env_get "$env" FINDALINE_CONTACT)" = you@example.org ] && CONTACT=$EMAIL
    [ -n "$CONTACT" ] && [ "$(env_get "$env" FINDALINE_CONTACT)" != "$CONTACT" ] \
        && env_set "$env" FINDALINE_CONTACT "$CONTACT"

    # The worker's resources: all cores but one, the memory but 2 GB (web, nginx, the system) on a
    # smaller server than compose.yaml's default of 8 GB assumes
    if [ -z "$(env_get "$compose_env" WORKER_CPUS)" ]; then
        env_set "$compose_env" WORKER_CPUS "$(( $(nproc) > 1 ? $(nproc) - 1 : 1 ))"
    fi
    local memory_mb
    memory_mb=$(free -m | awk '/^Mem:/ {print $2}')
    if [ -z "$(env_get "$compose_env" WORKER_MEMORY)" ] && [ "$memory_mb" -lt 10240 ]; then
        [ "$memory_mb" -ge 4096 ] || warn "only $memory_mb MB of memory: the searches will be small"
        env_set "$compose_env" WORKER_MEMORY "$(( memory_mb > 4096 ? memory_mb - 2048 : 2048 ))m"
    fi

    install -d -m 755 -o "$user" -g "$group" "$REPO/secrets"
    secret_files quiet
    if ! secret_set "$REPO/secrets/findaline_session_secret"; then
        chmod 600 "$REPO/secrets/findaline_session_secret"
        python3 -c "import secrets; print(secrets.token_urlsafe(48))" > "$REPO/secrets/findaline_session_secret"
        note "secrets/findaline_session_secret: a new one"
    fi
    ask_provider github GitHub
    ask_provider google Google
    ask_provider microsoft Microsoft
    if [ -z "$(env_get "$env" FINDALINE_ADMINS)" ] && [ -t 0 ]; then
        local login id
        read -r -p "   GitHub login or numeric id of the administrator (empty: none yet; Google, Microsoft: section 8): " login
        if [ -n "$login" ]; then
            [[ $login =~ ^[A-Za-z0-9-]+$ ]] || die "not a GitHub login: $login"
            # A number is an id (/user/<id>), anything else a login (/users/<login>)
            local url="https://api.github.com/users/$login"
            [[ $login =~ ^[0-9]+$ ]] && url="https://api.github.com/user/$login"
            id=$(curl -fsS --max-time 20 "$url" \
                | python3 -c 'import json, sys; u = json.load(sys.stdin); print(u["id"], u["login"])') \
                || die "no GitHub user $login"
            note "GitHub user ${id#* } (id ${id%% *})"
            env_set "$env" FINDALINE_ADMINS "github:${id%% *}"
        fi
    fi
    # Each secret readable by its container's user only, also those just written (secrets/README.md)
    secret_files quiet

    local missing=() provider
    [ "$(env_get "$env" FINDALINE_CONTACT)" = you@example.org ] && missing+=("FINDALINE_CONTACT in findaline.env (--contact)")
    local providers=0 ids=0
    for provider in github google microsoft; do
        if [ -n "$(env_get "$env" "FINDALINE_${provider^^}_CLIENT_ID")" ]; then
            ids=$((ids + 1))
            if secret_set "$REPO/secrets/findaline_${provider}_client_secret"; then
                providers=$((providers + 1))
            else
                missing+=("secrets/findaline_${provider}_client_secret (sudo nano; FINDALINE_${provider^^}_CLIENT_ID is set)")
            fi
        fi
    done
    [ "$ids" -gt 0 ] \
        || missing+=("a sign-in app (section 7): FINDALINE_GITHUB_CLIENT_ID, _GOOGLE_ or _MICROSOFT_ in findaline.env, its secret in secrets/")
    [ -n "$(env_get "$env" FINDALINE_ADMINS)" ] || warn "FINDALINE_ADMINS is empty: nobody is an administrator (section 8)"
    if [ "${#missing[@]}" -gt 0 ]; then
        local item
        for item in "${missing[@]}"; do todo "missing: $item"; done
        return
    fi
    SETTINGS_READY=1
    note "findaline.env, .env and secrets/ ready (sign-in providers: $providers)"
}

# --- Sections 9 and 11 -------------------------------------------------------------------------

start() {
    step "Start (section 9)"
    compose build --pull
    compose up -d --wait --wait-timeout 180 || { compose ps; compose logs --tail 30; die "the services did not become healthy"; }
    docker image prune -f >/dev/null
    local gateway proxy
    gateway=$(docker network inspect findaline_web --format '{{(index .IPAM.Config 0).Gateway}}')
    proxy=$(env_get "$REPO/findaline.env" FINDALINE_TRUSTED_PROXY)
    [ "$gateway" = "$proxy" ] \
        || todo "the network findaline_web has the gateway $gateway, FINDALINE_TRUSTED_PROXY is $proxy: docker compose down, then setup again (section 14)"
    compose ps
}

# The Geofabrik extracts osm_data leaves out (docs/deployment.md, section 9): the US (12 GB),
# Canada (6.5 GB), Nunavut (1.4 GB, the source nunavut's region) and British Columbia (1.2 GB, the
# source british_columbia's): the features of their themes, Alaska's, the Arctic's and the fjords'
# long coastlines, would be loaded by every search process that builds a theme tile there, and
# their sea comes from the world file anyway
OSM_EXTRACTS_SKIP=(us canada nunavut british-columbia)

osm_data() {
    step "OpenStreetMap data (section 9)"
    # The world's water polygons: the sea of every search without Overpass (coast.world_polygons
    # downloads them once, about 900 MB)
    compose exec -T worker python -c 'import coast; print(coast.world_polygons("/data/cache"))' >/dev/null \
        || { todo "the OSM water polygons could not be downloaded: sudo $DEPLOY/vps.sh update, later"; return; }
    note "the OSM water polygons (world): there"
    # The extracts of the catalogue's countries and regions (osm.catalogue_extracts), those not there yet
    local wanted have region missing=()
    wanted=$(compose exec -T worker python -c 'import osm; print(*osm.catalogue_extracts("/data/cache")[0])') \
        || { todo "the list of OSM extracts could not be read (Geofabrik's index): sudo $DEPLOY/vps.sh update, later"; return; }
    have=$(compose exec -T worker python -c 'import osmextract; print(*[r for r, _ in osmextract.extracts("/data/cache")])') || have=
    for region in $wanted; do
        [[ " ${OSM_EXTRACTS_SKIP[*]} " == *" $region "* ]] && continue
        [[ " $have " == *" $region "* ]] && continue
        missing+=("$region")
    done
    if [ "${#missing[@]}" -eq 0 ]; then
        note "the OSM extracts of the catalogue: there ($have)"
        return
    fi
    note "downloading the OSM extracts ${missing[*]} (about 10 GB at the first setup, minutes each)"
    for region in "${missing[@]}"; do
        compose exec -T worker python findaline.py osm download "$region" \
            || todo "the OSM extract $region could not be downloaded: sudo $DEPLOY/vps.sh update, later"
    done
}

# The cached elevation tiles still in the encoding of before (docs/deployment.md, section 13): a
# search converts those it reads, this converts the rest at once, so the disk is freed now. With
# nothing left it only reads the tiles' headers
cache_migrate() {
    step "Cached tiles in the current encoding (section 13)"
    compose exec -T worker python findaline.py cache migrate \
        || todo "some cached tiles were not converted: sudo $DEPLOY/vps.sh update, later (a search converts those it reads)"
}

backups() {
    step "Backups (section 11)"
    local env=/etc/findaline-backup.env
    if [ ! -f "$env" ]; then
        todo "no daily backup: /etc/findaline-backup.env (section 11), then setup again"
        return
    fi
    # shellcheck source=/dev/null
    if ! (set -a; . "$env"; restic cat config >/dev/null 2>&1); then
        todo "the restic repository of $env cannot be opened: restic init (section 11)"
        return
    fi
    local on_failure=
    if [ -f "$NOTIFY_FAILURE" ]; then
        on_failure='OnFailure=notify-failure@%N.service'
    else
        warn "no notify-failure@.service (section 11): a failed backup goes unnoticed"
    fi
    CHANGED=0
    put /etc/systemd/system/findaline-backup.service 644 <<EOF
[Unit]
Description=Find-a-Line backup (SQLite copies + restic)
Wants=network-online.target
After=network-online.target docker.service
$on_failure

[Service]
Type=oneshot
EnvironmentFile=$env
EnvironmentFile=-$MONITORING_ENV
ExecStart=$DEPLOY/backup.sh
EOF
    put /etc/systemd/system/findaline-backup.timer 644 <<'EOF'
[Unit]
Description=Daily Find-a-Line backup

[Timer]
OnCalendar=*-*-* 03:30
RandomizedDelaySec=30m
Persistent=true

[Install]
WantedBy=timers.target
EOF
    [ "$CHANGED" = 1 ] && systemctl daemon-reload
    systemctl enable -q --now findaline-backup.timer
    note "$(systemctl list-timers findaline-backup.timer --no-legend | awk '{print "next backup:", $1, $2, $3}')"
}

# --- The USA's 1 m index every week, what is older than 28 days (section 13) -------------------

# The folder of the host's units (tests: one of their own), and the unit the operator's message of a failed backup comes
# from (section 11): a unit names it in OnFailure= when the host has it
UNITS=/etc/systemd/system
NOTIFY_FAILURE=$UNITS/notify-failure@.service
USA_RENEWAL=findaline-usa-renewal
# When the timer looks for what is due (the user's answer of 2026-11-23: "Weekly check, the 28 days decide"), the one
# place of the interval (systemd.time(7)): every Wednesday at 04:15 of the server's clock, after the backup (03:30 and
# up to 30 minutes), then a delay of up to 4 hours that systemd fixes per machine (FixedRandomDelay), so the
# installations do not ask at the same minute and one server keeps its hour. `cache update usa` asks only what is
# older than 28 days (the user's D3a, "every month", and W3): what the timer renewed is renewed again at its fifth run,
# 35 days later, what a search cached or a run by hand renewed at the first run after its 28 days; a failed run is
# tried again a week later. A weekday, so a failure's message reaches the operator on a working day.
# A server's own schedule is a drop-in (`systemctl edit`), which update leaves alone.
USA_RENEWAL_CALENDAR='Wed *-*-* 04:15'
# The bound of one run: the listing about 10 minutes, a wait for another process's listing 45 at most, then one
# request per cached index answer (the whole USA cached: about 4 hours, the session's estimate). Inside the container
# (coreutils' timeout: a `docker compose exec` that systemd kills leaves its process running there), systemd's
# TimeoutStartSec 10 minutes longer
USA_RENEWAL_BOUND=6h

# Whether a unit file is masked (a link to /dev/null: `systemctl mask`)
is_masked() { [ -L "$1" ] && [ "$(readlink "$1")" = /dev/null ]; }

# findaline-usa-renewal.service and .timer: `findaline.py cache update usa` in the worker's container once a week, as
# cache_migrate runs its command (update.py: what of the USA is older than its interval; sources/renewal.py: the list
# of the 1 m files the index does not list and the 1 m answers after 28 days, the blocks whose files changed). No
# cached data of the USA: one line, nothing asked. The worker not running: compose's one line, the unit failed, the
# next week tries again. The timer is enabled at its first install, which ends with the marker
# $MONITORING_DIR/usa-renewal.enabled (the host's state folder of the script's units): a run that stopped before the
# enable is finished by the next one, a timer file removed by hand is written and enabled again, and a timer the
# operator disabled (marker there, file there) stays off. A unit the operator masked is left alone.
usa_renewal() {
    step "The USA's 1 m index every week, what is older than 28 days (section 13)"
    local on_failure='' marker=$MONITORING_DIR/usa-renewal.enabled
    if is_masked "$UNITS/$USA_RENEWAL.timer" || is_masked "$UNITS/$USA_RENEWAL.service"; then
        note "$USA_RENEWAL is masked: left alone (sudo systemctl unmask $USA_RENEWAL.timer $USA_RENEWAL.service, then update)"
        return 0
    fi
    if [ -f "$NOTIFY_FAILURE" ]; then
        on_failure='OnFailure=notify-failure@%N.service'
    else
        warn "no notify-failure@.service (section 11): a failed renewal of the USA's index shows only in deploy/vps.sh check"
    fi
    local first=0
    if [ ! -f "$UNITS/$USA_RENEWAL.timer" ] || [ ! -f "$marker" ]; then first=1; fi
    CHANGED=0
    put "$UNITS/$USA_RENEWAL.service" 644 <<EOF
[Unit]
Description=Find-a-Line: the USA's 1 m index, what is older than 28 days (cache update usa)
Wants=network-online.target
After=network-online.target docker.service
$on_failure

[Service]
Type=oneshot
ExecStart=/usr/bin/docker compose --project-directory $REPO -f $REPO/compose.yaml exec -T worker timeout $USA_RENEWAL_BOUND sh -c '[ -d /data/cache/usa ] || { echo "No cached data of the USA: nothing to renew"; exit 0; }; exec python findaline.py cache update usa'
TimeoutStartSec=$USA_RENEWAL_BOUND 10min
EOF
    put "$UNITS/$USA_RENEWAL.timer" 644 <<EOF
[Unit]
Description=Find-a-Line: the USA's 1 m index every week, what is older than 28 days

[Timer]
OnCalendar=$USA_RENEWAL_CALENDAR
RandomizedDelaySec=4h
FixedRandomDelay=true
Persistent=true

[Install]
WantedBy=timers.target
EOF
    if [ "$CHANGED" = 1 ]; then systemctl daemon-reload; fi
    if [ "$first" = 1 ]; then
        if ! systemctl enable -q --now "$USA_RENEWAL.timer"; then
            rm -f "$marker"   # also one of before (a timer file removed by hand): the next run tries again
            todo "$USA_RENEWAL.timer could not be enabled (journalctl -u $USA_RENEWAL.timer): sudo $DEPLOY/vps.sh update, later"
            return 0
        fi
        install -d -m 755 "$MONITORING_DIR"
        date -u '+%Y-%m-%dT%H:%M:%SZ' > "$marker"
    fi
    if systemctl is-enabled -q "$USA_RENEWAL.timer"; then
        # Enabled but stopped (its service was masked at an elapse, then unmasked): started again
        systemctl is-active -q "$USA_RENEWAL.timer" || systemctl start "$USA_RENEWAL.timer" \
            || todo "$USA_RENEWAL.timer could not be started (journalctl -u $USA_RENEWAL.timer): sudo $DEPLOY/vps.sh update, later"
        note "$(systemctl list-timers "$USA_RENEWAL.timer" --no-legend | awk '{print "next renewal:", $1, $2, $3}')"
    else
        note "$USA_RENEWAL.timer is off (sudo systemctl enable --now $USA_RENEWAL.timer turns it on)"
    fi
}

# check's lines for the renewal (section 13): the timer's state and the service's last run (a failed one shows here
# until a run succeeds: the next week, or a start by hand)
# shellcheck disable=SC2015  # "A && ok || bad": ok never fails
check_usa_renewal() {
    # The service masked by the operator: the timer stops at its next elapse, the operator's choice (a note)
    if [ "$(systemctl is-enabled "$USA_RENEWAL.service" 2>/dev/null)" = masked ]; then
        note "$USA_RENEWAL.service: masked by the operator (section 13)"
    else
        case $(systemctl is-enabled "$USA_RENEWAL.timer" 2>/dev/null) in
            enabled) systemctl is-active -q "$USA_RENEWAL.timer" && ok "$USA_RENEWAL.timer" \
                         || bad "$USA_RENEWAL.timer is enabled but not active: sudo systemctl start $USA_RENEWAL.timer (section 13)" ;;
            disabled) if [ -f "$MONITORING_DIR/usa-renewal.enabled" ]; then
                          note "$USA_RENEWAL.timer: turned off (section 13)"
                      else
                          bad "$USA_RENEWAL.timer was installed but never enabled: sudo deploy/vps.sh update (section 13)"
                      fi ;;
            masked) note "$USA_RENEWAL.timer: masked by the operator (section 13)" ;;
            *) bad "$USA_RENEWAL.timer is not installed: sudo deploy/vps.sh update (section 13)" ;;
        esac
    fi
    if systemctl is-failed -q "$USA_RENEWAL.service"; then
        bad "$USA_RENEWAL.service: its last run failed: journalctl -u $USA_RENEWAL.service -n 30 (section 13)"
    fi
}

# --- Section 15 --------------------------------------------------------------------------------

MONITORING_DIR=/var/lib/findaline-monitoring
MONITORING_ENV=/etc/findaline-monitoring.env
MONITORING_TIMERS=(findaline-facts.timer findaline-check.timer findaline-heartbeat.timer)
# D4: the notice of an SSH login (deploy/monitoring/ssh-login.sh) and its line in sshd's PAM stack
SSH_LOGIN_SCRIPT=/usr/local/sbin/findaline-ssh-login
SSH_LOGIN_PAM="session optional pam_exec.so quiet $SSH_LOGIN_SCRIPT"
# Grafana's one plugin, VictoriaLogs' data source, from Grafana's catalogue (a package signed by
# Grafana Labs): pinned by version and sha256, unpacked into a folder Grafana reads read-only
# (deploy/monitoring/compose.yaml), so Grafana itself fetches nothing. To update it: the version
# and the sha256 of https://grafana.com/api/plugins/<id>/versions (packages.any.sha256).
GRAFANA_PLUGINS_DIR=/var/lib/findaline-grafana-plugins
GRAFANA_PLUGIN=victoriametrics-logs-datasource
GRAFANA_PLUGIN_VERSION=0.33.1
GRAFANA_PLUGIN_SHA256=73e7ce379ae9a9ce6fdb978e5d6d43f67029b4c3e4d970f1ca8f7f4617f331c5
# Telegraf on the host (docs/monitoring.md, "Decisions"): InfluxData's package of this version from
# dl.influxdata.com, pinned by sha256 (no apt repository, so nothing updates it unasked); its
# signature was checked once with InfluxData's package key (24C9 75CB A61A 024E E1B6 3178 7C3D 5715
# 9FC2 F927, https://repos.influxdata.com/influxdata-archive.key). To update it: the version and
# the sha256 of each architecture's .deb, after checking its .asc the same way.
TELEGRAF_VERSION=1.40.2-1
TELEGRAF_SHA256_AMD64=08968d96e764819cb7c16649e8e9e13d4f24b641edb9883b06b8daf321c9e877
TELEGRAF_SHA256_ARM64=0214c0837a6bc504e53957e95a62620530e8725c18b9ed10dbed4400186f91b6
TELEGRAF_DROPIN=/etc/systemd/system/telegraf.service.d/findaline.conf

# Telegraf's package (TELEGRAF_VERSION, checked against its sha256), our configuration
# (/etc/telegraf/telegraf.conf, readable by the group telegraf only) and the sandbox of its drop-in
# with the checkout's path; restarted when any of them changed, started when it is not running.
# Warns and returns 1 when the package cannot be had.
telegraf_install() {
    local arch sha tmp deb changed=0
    arch=$(dpkg --print-architecture)
    case $arch in
        amd64) sha=$TELEGRAF_SHA256_AMD64 ;;
        arm64) sha=$TELEGRAF_SHA256_ARM64 ;;
        *) warn "Telegraf: no package pinned for $arch"; return 1 ;;
    esac
    if [ "$(dpkg-query -W -f '${Version}' telegraf 2>/dev/null)" != "$TELEGRAF_VERSION" ]; then
        tmp=$(mktemp -d)
        deb=$tmp/telegraf_${TELEGRAF_VERSION}_$arch.deb
        if ! curl -fsSL --max-time 600 -o "$deb" "https://dl.influxdata.com/telegraf/releases/${deb##*/}"; then
            rm -rf "$tmp"
            warn "Telegraf $TELEGRAF_VERSION could not be downloaded"
            return 1
        fi
        if ! echo "$sha  $deb" | sha256sum -c --quiet - >/dev/null 2>&1; then
            rm -rf "$tmp"
            warn "Telegraf $TELEGRAF_VERSION: not the sha256 of deploy/vps.sh"
            return 1
        fi
        # A fresh install enables the unit without starting it; an update restarts a running one
        if ! DEBIAN_FRONTEND=noninteractive dpkg -i "$deb" >/dev/null; then
            rm -rf "$tmp"
            warn "Telegraf $TELEGRAF_VERSION could not be installed (dpkg -i)"
            return 1
        fi
        rm -rf "$tmp"
        changed=1
        note "Telegraf $TELEGRAF_VERSION installed"
    fi
    CHANGED=0
    put /etc/telegraf/telegraf.conf 640 < "$DEPLOY/monitoring/telegraf.conf"
    chown root:telegraf /etc/telegraf/telegraf.conf
    install -d -m 755 "${TELEGRAF_DROPIN%/*}"
    put "$TELEGRAF_DROPIN" 644 < <(sed "s#@REPO@#$REPO#g" "$DEPLOY/monitoring/systemd/telegraf.service.d/findaline.conf")
    [ "$CHANGED" = 1 ] && changed=1
    systemctl daemon-reload
    systemctl enable -q telegraf
    if [ "$changed" = 1 ]; then
        systemctl restart telegraf
    else
        systemctl start telegraf
    fi
}

# The units of deploy/monitoring/systemd with the checkout's path; sets CHANGED=1 if any changed
monitoring_units() {
    local file
    for file in "$DEPLOY"/monitoring/systemd/*.service "$DEPLOY"/monitoring/systemd/*.timer; do
        put "/etc/systemd/system/${file##*/}" 644 < <(sed "s#@REPO@#$REPO#g" "$file")
    done
}

# A ping URL of healthchecks.io ($1, the variable of /etc/findaline-monitoring.env; $2 its check):
# asked for when empty and $3 is "ask" in a terminal, a TODO while empty
ping_url() {
    local value
    value=$(env_get "$MONITORING_ENV" "$1")
    if [ -z "$value" ] && [ "$3" = ask ] && [ -t 0 ]; then
        read -r -p "   healthchecks.io ping URL of the $2 check (section 15; empty: later): " value
        if [ -n "$value" ]; then
            [[ $value =~ ^https://[^[:space:]]+$ ]] || die "not an https URL: $value"
            env_set "$MONITORING_ENV" "$1" "$value"
        fi
    fi
    [ -n "$value" ] || todo "no $2 ping: $1 in $MONITORING_ENV, a check of healthchecks.io (section 15)"
}

# The version of the plugin unpacked in $GRAFANA_PLUGINS_DIR (empty if none)
grafana_plugin_version() {
    python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["info"]["version"])' \
        "$GRAFANA_PLUGINS_DIR/$GRAFANA_PLUGIN/plugin.json" 2>/dev/null || true
}

# Grafana's plugin at the pinned version: downloaded, its sha256 checked, unpacked (the backend's
# programs made executable) and put in place at once; nothing done when it is there already.
# Sets CHANGED=1 when it put a new one (Grafana loads plugins at its start). Also run by CI's
# monitoring job (sourced, as root).
grafana_plugins() {
    local tmp dir=$GRAFANA_PLUGINS_DIR/$GRAFANA_PLUGIN
    install -d -m 755 "$GRAFANA_PLUGINS_DIR"
    [ "$(grafana_plugin_version)" = "$GRAFANA_PLUGIN_VERSION" ] && return 0
    tmp=$(mktemp -d)
    if ! curl -fsSL --max-time 300 -o "$tmp/plugin.zip" \
            "https://grafana.com/api/plugins/$GRAFANA_PLUGIN/versions/$GRAFANA_PLUGIN_VERSION/download"; then
        rm -rf "$tmp"
        warn "Grafana's plugin $GRAFANA_PLUGIN $GRAFANA_PLUGIN_VERSION could not be downloaded"
        return 1
    fi
    if ! echo "$GRAFANA_PLUGIN_SHA256  $tmp/plugin.zip" | sha256sum -c --quiet - >/dev/null 2>&1; then
        rm -rf "$tmp"
        warn "Grafana's plugin $GRAFANA_PLUGIN $GRAFANA_PLUGIN_VERSION: not the sha256 of deploy/vps.sh"
        return 1
    fi
    python3 -m zipfile -e "$tmp/plugin.zip" "$tmp/x"
    chmod -R u=rwX,go=rX "$tmp/x"
    chmod 755 "$tmp/x/$GRAFANA_PLUGIN"/*_backend_plugin_linux_*
    rm -rf "$dir.old"
    [ -d "$dir" ] && mv "$dir" "$dir.old"
    mv "$tmp/x/$GRAFANA_PLUGIN" "$dir"
    rm -rf "$dir.old" "$tmp"
    CHANGED=1
    note "Grafana's plugin $GRAFANA_PLUGIN $GRAFANA_PLUGIN_VERSION in $GRAFANA_PLUGINS_DIR"
}

# D4: the SSH login notice installed with the checkout's path, and its line at the end of sshd's
# PAM stack (`optional`: the script's failure never refuses a login)
ssh_login_notice() {
    put "$SSH_LOGIN_SCRIPT" 755 < <(sed "s#@REPO@#$REPO#g" "$DEPLOY/monitoring/ssh-login.sh")
    if ! grep -qxF "$SSH_LOGIN_PAM" /etc/pam.d/sshd; then
        printf '\n# Find-a-Line: a notice of every SSH login (deploy/monitoring/ssh-login.sh, section 15)\n%s\n' \
            "$SSH_LOGIN_PAM" >> /etc/pam.d/sshd
        note "wrote /etc/pam.d/sshd: $SSH_LOGIN_PAM"
    fi
}

# The monitoring (section 15): the facts, checks and heartbeat timers on the host, their settings
# and the secrets of Grafana, then the containers of deploy/monitoring/compose.yaml. With "ask"
# (setup, in a terminal) it asks for what is still empty. A failure here leaves the site as it is:
# it says what failed and goes on.
monitoring() {
    step "Monitoring (section 15)"
    local key value file user group
    install -d -m 755 "$MONITORING_DIR"
    [ -f "$MONITORING_ENV" ] || install -m 600 /dev/null "$MONITORING_ENV"
    for key in HEARTBEAT_URL BACKUP_PING_URL; do
        grep -q "^$key=" "$MONITORING_ENV" || printf '%s=\n' "$key" >> "$MONITORING_ENV"
    done
    ping_url HEARTBEAT_URL heartbeat "${1:-}"
    if [ -f /etc/systemd/system/findaline-backup.service ]; then
        ping_url BACKUP_PING_URL backup "${1:-}"
    fi

    # Grafana's secrets (secrets/README.md), readable by its uid (472) only
    user=$(owner)
    group=$(id -gn "$user")
    [ -d "$REPO/secrets" ] || install -d -m 755 -o "$user" -g "$group" "$REPO/secrets"
    for file in grafana_admin_password ntfy_url; do
        [ -e "$REPO/secrets/$file" ] || install -m 600 /dev/null "$REPO/secrets/$file"
    done
    if ! secret_set "$REPO/secrets/grafana_admin_password"; then
        python3 -c "import secrets; print(secrets.token_urlsafe(24))" > "$REPO/secrets/grafana_admin_password"
        note "secrets/grafana_admin_password: a new one (Grafana's user admin)"
    fi
    if ! secret_set "$REPO/secrets/ntfy_url" && [ "${1:-}" = ask ] && [ -t 0 ]; then
        read -r -p "   ntfy topic URL for the alerts, e.g. https://ntfy.sh/<secret topic> (section 15; empty: later): " value
        if [ -n "$value" ]; then
            [[ $value =~ ^https?://[^[:space:]]+$ ]] || die "not a URL: $value"
            printf '%s\n' "$value" > "$REPO/secrets/ntfy_url"
        fi
    fi
    secret_set "$REPO/secrets/ntfy_url" || todo "no alerts from Grafana: the ntfy topic's URL in secrets/ntfy_url (section 15)"
    chown 472:472 "$REPO/secrets/grafana_admin_password" "$REPO/secrets/ntfy_url"
    chmod 400 "$REPO/secrets/grafana_admin_password" "$REPO/secrets/ntfy_url"

    CHANGED=0
    monitoring_units
    [ "$CHANGED" = 1 ] && systemctl daemon-reload
    systemctl enable -q --now "${MONITORING_TIMERS[@]}"
    systemctl start findaline-facts.service || warn "findaline-facts.service failed: journalctl -u findaline-facts"
    note "timers: ${MONITORING_TIMERS[*]}"
    ssh_login_notice
    secret_set "$REPO/secrets/ntfy_url" && note "SSH logins: a notice to the ntfy topic and a count in $MONITORING_DIR/ssh.json"

    local compose_file=$DEPLOY/monitoring/compose.yaml docker_gid
    if [ ! -f "$compose_file" ]; then
        note "no $compose_file: the monitoring's containers are left out"
        return 0
    fi
    # The group of Docker's socket, the socket proxy's
    docker_gid=$(getent group docker | cut -d: -f3)
    if [ -z "$docker_gid" ]; then
        todo "the monitoring's containers: no group docker on this host"
        return 0
    fi
    put "$DEPLOY/monitoring/.env" 644 <<EOF
# Written by deploy/vps.sh (section 15): the host's group for deploy/monitoring/compose.yaml
DOCKER_GID=$docker_gid
EOF
    chown "$user:$group" "$DEPLOY/monitoring/.env"
    CHANGED=0
    if ! grafana_plugins; then
        todo "Grafana's plugin $GRAFANA_PLUGIN: the logs cannot be read in Grafana until setup or update gets it (section 15)"
        [ -d "$GRAFANA_PLUGINS_DIR/$GRAFANA_PLUGIN" ] || return 0
    fi
    local plugin_changed=$CHANGED
    if ! docker compose -f "$compose_file" pull --quiet; then
        todo "the monitoring's images could not be pulled: docker compose -f $compose_file pull"
        return 0
    fi
    # --remove-orphans: the Telegraf container of before (now on the host)
    if ! docker compose -f "$compose_file" up -d --wait --wait-timeout 180 --remove-orphans; then
        docker compose -f "$compose_file" ps
        docker compose -f "$compose_file" logs --tail 30
        todo "the monitoring's containers did not become healthy (above; section 15)"
        return 0
    fi
    if [ "$plugin_changed" = 1 ]; then
        docker compose -f "$compose_file" restart grafana >/dev/null && note "Grafana restarted: its new plugin"
    fi
    if telegraf_install; then
        note "Telegraf $TELEGRAF_VERSION on the host (journalctl -u telegraf)"
    else
        todo "Telegraf: not installed or not up to date, nothing is measured (above; section 15)"
    fi
    note "Grafana on 127.0.0.1:3000 (ssh -L 3000:127.0.0.1:3000 <server>; user admin, secrets/grafana_admin_password)"
}

# --- Checks (sections 2, 12) -------------------------------------------------------------------

FAILED=0
ok() { note "ok: $*"; }
bad() { printf 'FAIL: %s\n' "$*" >&2; FAILED=1; }

# shellcheck disable=SC2015  # "A && ok || bad": ok never fails
check() {
    step "Checks (sections 2, 12, 13, 15)"
    site_name
    local code headers name addresses service out
    code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 -H "Host: $SITE" "http://127.0.0.1:$(web_port)/") || true
    [ "$code" = 200 ] && ok "the web service answers on 127.0.0.1:$(web_port)" || bad "the web service: $code (section 14, 502)"
    headers=$(curl -sS --max-time 20 -o /dev/null -D - "https://$SITE/" 2>&1) || true
    if echo "$headers" | head -n 1 | grep -q '^HTTP/2 200'; then
        ok "https://$SITE/ over HTTP/2"
        for name in content-security-policy x-frame-options referrer-policy x-content-type-options \
                    permissions-policy cross-origin-opener-policy cross-origin-resource-policy \
                    strict-transport-security; do
            [ "$(echo "$headers" | grep -ci "^$name:")" = 1 ] || bad "the header $name is not there once"
        done
        echo "$headers" | grep -qi '^server: nginx\s*$' || bad "the Server header names a version"
    else
        bad "https://$SITE/: $(echo "$headers" | head -n 1)"
    fi
    curl -sS --max-time 20 -o /dev/null -D - -H 'Accept-Encoding: gzip' "https://$SITE/app/app.js" 2>/dev/null \
        | grep -qi '^content-encoding: gzip' && ok "gzip" || bad "app.js not compressed"
    if cert_has_www; then
        headers=$(curl -sS --max-time 20 -o /dev/null -D - "https://www.$SITE/app/?x=1" 2>&1) || true
        echo "$headers" | grep -qi "^location: https://$SITE/app/?x=1" \
            && ok "https://www.$SITE/ sent to https://$SITE/" || bad "https://www.$SITE/: $(echo "$headers" | head -n 1)"
    fi

    ufw status | grep -q '^Status: active' && ok "ufw active" || bad "ufw is not active"
    fail2ban-client status findaline >/dev/null 2>&1 && ok "the jail findaline" || bad "the jail findaline does not run"
    systemctl is-active -q certbot.timer && ok "certbot.timer" || bad "certbot.timer is not active"
    check_usa_renewal
    sshd -T 2>/dev/null | grep -qx 'passwordauthentication no' && ok "SSH with a key only" || bad "SSH takes passwords"
    local file wrong=()
    for file in "$DEPLOY"/secrets.example/*; do
        name=${file##*/}
        [ "$(stat -c '%u %a' "$REPO/secrets/$name" 2>/dev/null)" = "$(secret_uid "$name") 400" ] || wrong+=("$name")
    done
    [ ${#wrong[@]} = 0 ] && ok "the files of secrets/" \
        || bad "secrets/ ${wrong[*]}: missing, or not its container's uid with mode 0400 (sudo deploy/vps.sh update)"

    # The containers reach nothing but the internet: every address of the host (its public one,
    # private ones, the gateways of the Docker networks), the metadata service, private networks
    addresses=$( { public_ip || true; echo; ip -4 -o addr show scope global | awk '{sub(/\/.*/, "", $4); print $4}'; } | sort -u | grep . | tr '\n' ' ')
    for service in web worker; do
        out=$(compose exec -T -e ADDRESSES="$addresses" "$service" python -c "
import os, socket, urllib.request
targets = [(a, 22) for a in os.environ['ADDRESSES'].split()] + [(a, 443) for a in os.environ['ADDRESSES'].split()]
targets += [('172.30.0.1', 8765), ('172.30.0.1', 8766), ('169.254.169.254', 80), ('10.0.0.1', 80), ('192.168.0.1', 80), ('100.64.0.1', 80)]
for host, port in targets:
    try:
        socket.create_connection((host, port), 3).close()
        print('REACHED', host, port)
    except TimeoutError:
        pass
    except OSError as e:
        print('ANSWERED', host, port, type(e).__name__)
try:
    print('internet', urllib.request.urlopen('https://nominatim.openstreetmap.org/status', timeout=10).status)
except OSError as e:
    print('internet', e)
" 2>&1) || true
        if echo "$out" | grep -qE '^(REACHED|ANSWERED)'; then
            bad "$service reaches: $(echo "$out" | grep -E '^(REACHED|ANSWERED)' | tr '\n' ';') (section 2)"
        else
            ok "$service blocked from the host and private addresses"
        fi
        echo "$out" | grep -qx 'internet 200' && ok "$service reaches the internet" || bad "$service and the internet: $(echo "$out" | grep '^internet')"
    done
    out=$(compose exec -T worker python -c "import socket; socket.create_connection(('web', 8765), 3)" 2>&1) || true
    echo "$out" | grep -q gaierror && ok "the worker does not see web" || bad "the worker and web: $out"

    local free
    free=$(df -BG --output=avail "$(docker info --format '{{.DockerRootDir}}')" | tail -n 1 | tr -dc 0-9)
    [ "$free" -ge 20 ] && ok "$free GB free for Docker" || bad "$free GB free for Docker: the site accepts no searches below 20"
    if [ -f "$IMAGE_FILE" ]; then
        # Holes in the disk image (a trim, a copy) give its space back to the system disk, which
        # a full one would then need for writes into the image. ext4 in the image zeroes small
        # ranges now and then, which the loop device does by punching holes: up to 1 GiB is fine
        # (setup fills them again)
        local holes
        holes=$(image_holes)
        if [ "$holes" -le $((1024 ** 3)) ]; then
            ok "$IMAGE_FILE allocated whole$([ "$holes" -gt 0 ] && echo " but $(numfmt --to=iec "$holes")")"
        else
            bad "$IMAGE_FILE has $(numfmt --to=iec "$holes") of holes: sudo fallocate -l $(stat -c %s "$IMAGE_FILE") $IMAGE_FILE (section 1, Disk)"
        fi
        check_direct_io
    fi
    check_monitoring
    return "$FAILED"
}

# check's line for the disk image's direct I/O (section 1, Disk): every loop device of the image must report it (DIO 1)
# and the unit of disk_direct_io must be enabled, or a reboot loses it (a switch by hand); otherwise the one line that
# fixes it: update when the unit is missing or not enabled, else the unit's restart (it switches every device, also a
# new one after a mount made again by hand, where the active unit would not run again). A masked unit: a note.
check_direct_io() {
    local off unit=$DIRECT_IO.service
    off=$(image_without_direct_io)
    if is_masked "$UNITS/$unit"; then
        if [ -z "$off" ]; then
            ok "$IMAGE_FILE: its loop device with direct I/O"
        else
            note "$IMAGE_FILE: its loop device without direct I/O, $unit masked by the operator (section 1, Disk)"
        fi
    elif [ "$off" = none ]; then
        bad "$IMAGE_FILE has no loop device: not mounted (section 1, Disk)"
    elif ! systemctl is-enabled -q "$unit" 2>/dev/null; then
        if [ -z "$off" ]; then
            bad "$IMAGE_FILE: its loop device with direct I/O, but $unit is missing or not enabled: a reboot loses it (sudo deploy/vps.sh update; section 1, Disk)"
        else
            bad "the loop device of $IMAGE_FILE without direct I/O, $unit missing or not enabled: sudo deploy/vps.sh update (section 1, Disk)"
        fi
    elif [ -z "$off" ]; then
        ok "$IMAGE_FILE: its loop device with direct I/O"
    else
        bad "the loop device of $IMAGE_FILE without direct I/O: sudo systemctl restart $unit (section 1, Disk)"
    fi
}

# The monitoring (section 15): its containers answer, the timers run, the facts are fresh, the
# heartbeat reaches healthchecks.io, the SSH login notice is in place, Grafana has its plugin
# shellcheck disable=SC2015  # "A && ok || bad": ok never fails
check_monitoring() {
    local timer age=
    if [ -f "$DEPLOY/monitoring/compose.yaml" ]; then
        [ "$(curl -fsS --max-time 5 http://127.0.0.1:8428/health 2>/dev/null)" = OK ] \
            && ok "VictoriaMetrics" || bad "VictoriaMetrics does not answer on 127.0.0.1:8428 (section 15)"
        curl -fsS --max-time 5 http://127.0.0.1:3000/api/health 2>/dev/null | grep -q '"database": *"ok"' \
            && ok "Grafana" || bad "Grafana does not answer on 127.0.0.1:3000 (section 15)"
    fi
    curl -fsS --max-time 5 http://127.0.0.1:8081/nginx_status 2>/dev/null | grep -q '^Active connections:' \
        && ok "nginx's stub_status" || bad "nginx's stub_status does not answer on 127.0.0.1:8081 (sections 4, 15)"
    for timer in "${MONITORING_TIMERS[@]}"; do
        systemctl is-active -q "$timer" && ok "$timer" || bad "$timer is not active (section 15)"
    done
    [ -f "$MONITORING_DIR/facts.json" ] && age=$(( $(date +%s) - $(stat -c %Y "$MONITORING_DIR/facts.json") ))
    [ -n "$age" ] && [ "$age" -lt 900 ] && ok "facts.json written $((age / 60)) min ago" \
        || bad "$MONITORING_DIR/facts.json is ${age:+$((age / 60)) min }old or missing: journalctl -u findaline-facts"
    [ -n "$(env_get "$MONITORING_ENV" HEARTBEAT_URL)" ] && ok "the heartbeat's ping URL" \
        || bad "HEARTBEAT_URL is empty in $MONITORING_ENV: nobody hears when the server stops (section 15)"
    grep -qxF "$SSH_LOGIN_PAM" /etc/pam.d/sshd && sed "s#@REPO@#$REPO#g" "$DEPLOY/monitoring/ssh-login.sh" \
        | cmp -s - "$SSH_LOGIN_SCRIPT" && [ -x "$SSH_LOGIN_SCRIPT" ] && ok "the SSH login notice (D4)" \
        || bad "the SSH login notice: $SSH_LOGIN_SCRIPT or its line in /etc/pam.d/sshd missing or old (section 15)"
    if [ -f "$DEPLOY/monitoring/compose.yaml" ]; then
        [ "$(curl -fsS --max-time 5 http://127.0.0.1:9428/health 2>/dev/null)" = OK ] \
            && ok "VictoriaLogs" || bad "VictoriaLogs does not answer on 127.0.0.1:9428 (section 15)"
        [ "$(dpkg-query -W -f '${Version}' telegraf 2>/dev/null)" = "$TELEGRAF_VERSION" ] && systemctl is-active -q telegraf \
            && ok "Telegraf $TELEGRAF_VERSION" || bad "Telegraf is not $TELEGRAF_VERSION or not running: journalctl -u telegraf (section 15)"
        curl -fsS --max-time 5 'http://127.0.0.1:8428/api/v1/query?query=count_over_time(internal_agent_metrics_written%5B2m%5D)' \
            2>/dev/null | grep -q '"value"' && ok "Telegraf's samples of the last 2 min in VictoriaMetrics" \
            || bad "no samples of Telegraf in VictoriaMetrics for 2 min: journalctl -u telegraf (section 15)"
        [ "$(grafana_plugin_version)" = "$GRAFANA_PLUGIN_VERSION" ] && ok "Grafana's plugin $GRAFANA_PLUGIN $GRAFANA_PLUGIN_VERSION" \
            || bad "Grafana's plugin $GRAFANA_PLUGIN is not $GRAFANA_PLUGIN_VERSION in $GRAFANA_PLUGINS_DIR: sudo deploy/vps.sh update (section 15)"
    fi
}

# --- Updates (section 13) ----------------------------------------------------------------------

# GitHub's check runs of a commit (the CI of .github/workflows/ci.yml) must have passed; the one of
# CI_NOT_COUNTED is named when it failed or still runs, and decides nothing (as in the workflow's own result)
ci_passed() {
    local remote result
    remote=$(as_owner git -C "$REPO" remote get-url origin)
    result=$(python3 - "$remote" "$1" "$CI_NOT_COUNTED" <<'PY'
import json, re, sys, urllib.request
remote, commit, not_counted = sys.argv[1:]
match = re.match(r"(?:https://github\.com/|git@github\.com:)([^/]+/[^/]+?)(?:\.git)?/?$", remote)
if not match:
    sys.exit(f"not a GitHub remote: {remote}")
request = urllib.request.Request(
    f"https://api.github.com/repos/{match[1]}/commits/{commit}/check-runs?per_page=100",
    headers={"Accept": "application/vnd.github+json"})
try:
    runs = json.load(urllib.request.urlopen(request, timeout=20))["check_runs"]
except OSError as e:
    sys.exit(f"GitHub's API: {e} (a private repository needs a look at its Actions page)")
if not runs:
    sys.exit("no check runs (yet)")
aside = [r for r in runs if r["name"] == not_counted]
runs = [r for r in runs if r["name"] != not_counted]
if not runs:
    sys.exit("no check runs (yet)")
waiting = [r["name"] for r in runs if r["status"] != "completed"]
failed = [r["name"] for r in runs if r["status"] == "completed" and r["conclusion"] not in ("success", "skipped", "neutral")]
if waiting or failed:
    sys.exit("still running: " * bool(waiting) + ", ".join(waiting) + " failed: " * bool(failed) + ", ".join(failed))
noted = ["still running" if r["status"] != "completed" else r["conclusion"] for r in aside
         if r["status"] != "completed" or r["conclusion"] not in ("success", "skipped", "neutral")]
print(f"{len(runs)} check runs passed" + f"; not counted: {not_counted} ({', '.join(noted)})" * bool(noted))
PY
    ) && { note "CI: $result"; return 0; }
    warn "CI of ${1:0:8}: $result"
    return 1
}

update() {
    [ "$(id -u)" = 0 ] || die "run it as root: sudo $0 update"
    site_name
    if [ "$PULLED" = 0 ]; then
        step "New commits (section 13)"
        local old new
        as_owner git -C "$REPO" fetch --quiet
        old=$(as_owner git -C "$REPO" rev-parse HEAD)
        new=$(as_owner git -C "$REPO" rev-parse '@{upstream}')
        if [ "$old" = "$new" ]; then
            note "none: $(as_owner git -C "$REPO" log -1 --format='%h %s')"
        else
            as_owner git -C "$REPO" log --oneline "$old..$new"
            if [ "$SKIP_CI" = 0 ] && ! ci_passed "$new"; then
                ask "Deploy anyway?" || die "nothing changed; --skip-ci deploys without the CI"
            fi
            as_owner git -C "$REPO" merge --ff-only --quiet '@{upstream}'
            local changed
            changed=$(as_owner git -C "$REPO" diff --name-only "$old" "$new")
            if echo "$changed" | grep -qE '^(findaline\.env\.example|\.env\.example)$'; then
                warn "new or changed settings: git -C $REPO diff ${old:0:8} -- findaline.env.example .env.example"
            fi
            # The new version of this script does the rest
            exec bash "$DEPLOY/vps.sh" update --pulled
        fi
    fi

    step "The files of deploy/ (sections 2, 4, 5, 11)"
    CHANGED=0
    nginx_files
    if [ "$CHANGED" = 1 ]; then nginx_reload; note "nginx reloaded"; fi
    CHANGED=0
    fail2ban_files
    if [ "$CHANGED" = 1 ]; then systemctl restart fail2ban; note "fail2ban restarted"; fi
    CHANGED=0
    ufw_files
    if [ "$CHANGED" = 1 ]; then ufw reload >/dev/null; note "ufw reloaded"; fi
    [ -f /etc/systemd/system/findaline-backup.service ] && backups
    disk_direct_io_update
    # A secret added since (a sign-in provider, a key of a data service, Grafana's): compose needs its
    # file before the services start, an empty one is not used
    secret_files
    note "up to date"

    start
    compose logs --tail 20
    osm_data
    cache_migrate
    usa_renewal
    monitoring
    local item
    for item in "${TODO[@]}"; do note "- $item"; done
}

setup() {
    check_system
    install_packages
    [ -n "$DISK_IMAGE" ] && disk_image
    install_docker
    ssh_key_only
    firewall
    # The site's name first: nginx needs it, findaline.env keeps it
    step "The site"
    [ -f "$REPO/findaline.env" ] \
        || install -m 644 -o "$(owner)" -g "$(id -gn "$(owner)")" "$REPO/findaline.env.example" "$REPO/findaline.env"
    if [ -n "$SITE" ]; then
        site_name
        [ "$(env_get "$REPO/findaline.env" FINDALINE_PUBLIC_URL)" = "https://$SITE" ] \
            || env_set "$REPO/findaline.env" FINDALINE_PUBLIC_URL "https://$SITE"
    fi
    site_name
    note "$SITE"
    nginx_and_certificate
    fail2ban
    security_updates
    settings
    if [ "$SETTINGS_READY" = 1 ]; then
        start
        osm_data
        usa_renewal
        backups
        monitoring ask
        check || todo "some checks failed (above)"
    fi
    step "Summary"
    if [ "${#TODO[@]}" -eq 0 ]; then
        note "done: https://$SITE/ (the checks of section 12 that need a browser or another network: sign-in, rate limits, the jail)"
        return 0
    fi
    local item
    for item in "${TODO[@]}"; do note "- $item"; done
    note "then: sudo $DEPLOY/vps.sh setup"
    return 2
}

main() {
    local command=${1:-}
    shift || true
    while [ $# -gt 0 ]; do
        case $1 in
            --site) SITE=${2:?--site needs a name}; shift ;;
            --email) EMAIL=${2:?--email needs an address}; shift ;;
            --contact) CONTACT=${2:?--contact needs a value}; shift ;;
            --my-ip) MY_IP=${2:?--my-ip needs an address}; shift ;;
            --data-root) DATA_ROOT=${2:?--data-root needs a folder}; shift ;;
            --disk-image) DISK_IMAGE=${2:?--disk-image needs a size}; shift ;;
            --skip-ci) SKIP_CI=1 ;;
            --yes) YES=1 ;;
            --pulled) PULLED=1 ;;
            *) die "unknown option $1 (see the head of $0)" ;;
        esac
        shift
    done
    if [ -n "$DISK_IMAGE" ]; then
        DATA_ROOT=${DATA_ROOT:-/srv/docker}
        [[ $DATA_ROOT == /?* ]] || die "--data-root: an absolute path"
    fi
    if [ -n "$MY_IP" ]; then
        [[ $MY_IP =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || die "--my-ip: an IPv4 address"
    fi
    case $command in
        setup) setup ;;
        update) update ;;
        check) [ "$(id -u)" = 0 ] || die "run it as root: sudo $0 check"; check ;;
        *) sed -n '2,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 1 ;;
    esac
}

# Sourced (tests/nginx_check.sh), it only defines the functions
if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    main "$@"
fi
