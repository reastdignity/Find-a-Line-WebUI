# Deployment on a VPS

How to run the public site of Find-a-Line (`findaline.py web --public` and `worker --public`, in
Docker) on a virtual server with Ubuntu 26.04 LTS that runs nothing else on the web: nginx from
Ubuntu's packages on the host is the reverse proxy (with certbot for the certificate and fail2ban),
and the two services of compose.yaml run behind it. Follow the sections in order; every command is
meant to be copied.

Throughout, replace:
- `findaline.example.org` with the address of the site (set `SITE=` once in the shell where it is
  used: section 4);
- `/srv/find-a-line-webui` with the folder of the checkout;
- `203.0.113.7` with a fixed address of your own (your home or office), where it is optional.

What the site needs from the outside, and what stays closed:

| From | To | What |
| --- | --- | --- |
| the internet | nginx on the host (80, 443) | the site; nginx sends it to `web` on `127.0.0.1:8765` |
| Telegraf on the host | `web` on `127.0.0.1:8766` | the application's metrics (section 15); never through nginx |
| the internet | the host (22) | SSH, with a key only |
| `web` | the internet (HTTPS) | sign-in: the token endpoints of GitHub, Google and Microsoft, Google's and Microsoft's OpenID metadata and keys |
| `worker` | the internet (HTTP/HTTPS) | the data services, Nominatim, Overpass, OpenStreetMap extracts, the project's data server (section 17) |
| Telegraf on the host | the project's data server (HTTPS) | its list of datasets every minute and its certificate (section 15) |
| `web`, `worker` | the host, private addresses (the provider's private network, its metadata service), other containers | nothing: the firewall rules of section 2 |
| `worker` | `web` | nothing: they share no network (they talk through the data volume) |

**The script.** `deploy/vps.sh` runs the commands of these sections on the server; the sections
say what each step does and why, and remain the way to do it by hand. Left to you: the server
and, if the provider has them, a block volume for Docker (section 1), the DNS record (3), the sign-in apps at GitHub and
Google (7), the restic repository (11), the checks that need a browser or another network
(12), and the two checks at healthchecks.io and the ntfy topic of the monitoring (15). After
cloning the checkout (section 1):

```sh
cd /srv/find-a-line-webui
sudo deploy/vps.sh setup --site findaline.example.org --email you@example.org --my-ip 203.0.113.7
```

Run it with `sudo` as your own user, not as root: SSH passwords are turned off only once this
user has a key in `~/.ssh/authorized_keys` and has logged in with it in the last week. `setup`
installs Docker from Docker's repository and the packages (section 1), turns SSH passwords and
root's login off and sets up `ufw` with the containers' rules (2), checks the DNS record (3),
installs nginx and, once the A record points at the server, the certificate (4), fail2ban (5)
and the automatic updates (6), writes `findaline.env`, `.env` (the worker's cores and, on a
server with less than 10 GB, its memory) and the secrets (8; in a terminal it asks for the
sign-in apps' client ids and secrets and for the GitHub login or id of the administrator), builds and
starts the site (9), installs the weekly renewal of the USA's 1 m index (13), the daily backup once
`/etc/findaline-backup.env` exists (11),
sets up the monitoring (15; in a terminal it asks for the healthchecks.io ping URLs and the ntfy
topic) and runs the checks of `deploy/vps.sh check`. Each step looks at what is already there,
so run it again after it stops: it ends with a list of what is still missing (the DNS record, a
secret, a reboot). Options:
- `--site`, the site's name (afterwards read from `FINDALINE_PUBLIC_URL`);
- `--email`, for Let's Encrypt's expiry notices and, without `--contact`, `FINDALINE_CONTACT`;
- `--my-ip`, a fixed address of your own: SSH from it only (`allow OpenSSH` is removed; the
  script asks first unless an SSH connection from it is open now) and never banned by fail2ban
  (`/etc/fail2ban/jail.d/00-ignore.local`); leave it out without a fixed address;
- `--data-root /srv/docker`, Docker's data on a volume of its own (section 1, *Disk*; only
  before the site's volumes exist);
- `--disk-image 200G`, without a block volume: a file of that size on the system disk with a file
  system of its own, mounted at `--data-root` (default `/srv/docker`) and made Docker's data root
  (section 1, *Disk*; only before the site's volumes exist);
- `--yes`, yes to its questions.

Later: `sudo deploy/vps.sh update` (section 13) and `sudo deploy/vps.sh check` (sections 2, 12,
13 and 15: the answers of nginx, the firewall from inside the containers, the jail, the certificate's
timer, SSH, the free disk, the disk image's holes and direct I/O, the monitoring; a timer runs it
daily, section 15).

## 1. Prerequisites
- A VPS with Ubuntu 26.04 LTS and a public IPv4 address, with Docker Engine and the Compose plugin
  from Docker's repository (docs.docker.com/engine/install/ubuntu; `docker compose version`), at
  least Docker Engine 28 (`docker version`): since 28.0 Docker drops packets that other machines
  route to the ports a container publishes on `127.0.0.1` (on a VPS, those of other customers in
  the provider's network could otherwise reach the web service past nginx). Also git, `sqlite3`,
  `restic`: `sudo apt install git sqlite3 restic`.
- **cgroup v2** (the default of Ubuntu): `stat -fc %T /sys/fs/cgroup` must say `cgroup2fs`, and
  `docker info` `Cgroup Version: 2`. The worker reads its container's memory and CPU limits from
  cgroup v2 to size the searches; under cgroup v1 it reads only the CPU quota (the threads follow
  it), not the memory limit, and warns at start (`docker compose logs worker`): a search could then
  plan for the whole machine's memory and be killed at the memory limit.
- Cores and memory for the searches: the worker takes `WORKER_CPUS` cores (all but one) and
  `WORKER_MEMORY` (8 GB by default), the web service 1 core and 1 GB (`WEB_CPUS`, `WEB_MEMORY`;
  its environment in compose.yaml holds `MALLOC_ARENA_MAX: "2"`, which keeps its memory level:
  docs/performance.md, "Two memory arenas for the web process"); nginx needs little. By
  default the worker computes one search at a time and downloads the data of the next one
  meanwhile. One computing search keeps only about 1.5 cores busy (docs/performance.md), so a
  larger machine runs several: `WORKER_COMPUTE_SLOTS` and `WORKER_DOWNLOAD_SLOTS` in `.env`.
  With more than one compute slot each search gets an equal share of the memory free at the
  worker's start, after about 1.8 GB for the quick lane (a profile measured on a map) and 0.8 GB
  per download slot: the largest public search (a tile of 64 million pixels and 3 million
  lines, with the sectors of its spots) needs about 6.6 GB, and the worker warns at its start
  (`docker compose logs worker`) when it does not fit into a slot: with three compute slots in
  `WORKER_MEMORY=20g` (20 GiB; about 6.0 GB each) it warns, and the largest searches at the public line limit are
  refused for memory. For the 8-core, 24 GB VPS: `WORKER_CPUS=7`, `WORKER_MEMORY=20g`,
  `WORKER_COMPUTE_SLOTS=2` (about 9.0 GB each), `WORKER_DOWNLOAD_SLOTS=2`; each computing search
  keeps all `WORKER_CPUS` numba threads (`NUMBA_NUM_THREADS`), which only its line search uses.
  Each user's oldest waiting search goes first when that user has the fewest searches running,
  so one user's queue does not hold the others back.
  With more than one compute slot the slots also share one memory budget: the memory they divide
  (the same room, taken once at the worker's start) is what all computing searches together may
  reserve, each 3.0 GB plus 45 bytes per pixel of its whole grid
  (`FINDALINE_LIMIT_MEMORY_FIXED_GB`, `..._MEMORY_PIXEL_BYTES` in `findaline.env`: the public
  values, sized from the worker's memory measured on this server and in the worker's container
  shape; docs/performance.md, "The worker's shared memory budget"). The next search starts
  computing when its reservation fits
  beside those computing, or when none computes (a search alone always starts); until then it
  waits "ready" with a note on its card, and no search behind it in the queue starts first. The
  queue's order is the one of every start, taken anew each time (the user with the fewest
  searches downloading or computing, then the one added earliest): a held search is passed only by one that
  ranks ahead of it then, of a user with fewer searches active (so only while its own user has
  another one downloading or computing) or one added earlier, and that one starts if it fits. So
  in the example above (a room of about 18.1 GB) two searches compute at once while their
  reservations fit together (grids of up to about 268 Mpx together, such as two of 134 Mpx), and a search
  whose grid is over about 268 Mpx computes alone: another search reserves at least 3.0 GB, and over
  about 335 Mpx its own reservation is the whole room; a search still gets its slot's share for its tiles, whatever
  the budget. A smaller worker whose room is at most twice the fixed part (6.0 GB; compose's default
  `WORKER_MEMORY=8g` leaves less, with one or two download slots) never fits two searches together:
  its second compute slot never computes beside the first (computed). `none` for either value,
  or one compute slot, claims as before. The metrics show the held searches and the reserved bytes
  against the room (docs/monitoring.md).
  The worker's environment in compose.yaml holds `GLIBC_TUNABLES: glibc.malloc.hugetlb=1`: glibc
  then asks the kernel for transparent huge pages for the memory it hands out itself (numba's
  kernels' own arrays; glibc's heap and its large blocks), which makes a search a little quicker
  with the same results (docs/performance.md, "Huge pages for the worker's own memory"). It has an
  effect only where the host's setting is "madvise" (Ubuntu's default): with "always" the kernel
  gives huge pages anyway and the line changes nothing, with "never" there are none. Read the
  setting with `cat /sys/kernel/mm/transparent_hugepage/enabled` (the value in brackets is the one
  in force). After a deploy, watch `grep -E 'thp_fault_fallback|compact_stall' /proc/vmstat` while
  searches run: counters that grow fast mean the kernel has to make room for huge pages (it compacts
  memory or falls back to small pages), which can cost seconds instead of winning them. To take the
  line out, remove it from compose.yaml in a commit of the repository, together with the test that
  pins it (`tests/test_deploy.py::test_compose_huge_pages`), and run `sudo deploy/vps.sh update`
  (it starts the worker again with its new environment; an edit of the server's checkout alone
  would stop the update's `git merge --ff-only` once compose.yaml changes upstream).
- **Disk.** The data volume holds the cache of elevation data, orthophotos and OpenStreetMap
  extracts and the saved runs; it grows with every new area searched. The site accepts no new
  searches below 30 GB free (`FINDALINE_LIMIT_FREE_DISK_GB_MIN`), but the cache has no automatic
  eviction yet (planned: docs/roadmap.md), and a search or download already running may still
  fill the disk. On the system disk a full disk takes the system down with it (logs, nginx,
  Docker itself). Give the site a filesystem of its own before the first `docker compose up`,
  mounted (e.g. at `/srv/docker`) and made Docker's data root (`"data-root": "/srv/docker"` in
  `/etc/docker/daemon.json`, then `sudo systemctl restart docker`):
  - a block volume of the provider (it can usually grow later), formatted and mounted in
    `/etc/fstab` with `nofail` (`--data-root /srv/docker` of the script);
  - without one, a disk image: a file on the system disk with an ext4 of its own
    (`--disk-image 200G` of the script). The searches can fill the image, never the rest of the
    disk; leave the system at least 10 GB beside it. By hand:
    ```sh
    sudo fallocate -l 200G /srv/findaline-docker.img   # allocated whole, not a sparse file
    sudo chmod 600 /srv/findaline-docker.img
    sudo mkfs.ext4 -E nodiscard,lazy_itable_init=0,lazy_journal_init=0 -L findaline-docker /srv/findaline-docker.img
    sudo mkdir -p /srv/docker
    echo '/srv/findaline-docker.img /srv/docker ext4 loop,nofail,X-fstrim.notrim 0 0' | sudo tee -a /etc/fstab
    sudo systemctl daemon-reload && sudo mount /srv/docker
    ```
    The image must stay allocated whole: a hole gives its space back to the system disk, and once
    that is full, writes into the image fail. The loop device zeroes ranges of the image by
    punching holes in the file: `mkfs` would discard the whole image without `nodiscard`, the
    kernel would zero the inode tables after the first mount without the two `lazy_..._init=0`
    (about 1.5% of the image), Ubuntu's weekly `fstrim.timer` would trim it without
    `X-fstrim.notrim`; never run `fstrim` on it by hand. ext4 still zeroes small ranges now and
    then: `deploy/vps.sh check` reports more than 1 GiB of holes, and
    `sudo fallocate -l 200G /srv/findaline-docker.img` (the image's size; `setup` does it too) fills
    them again, safely while it is mounted. To grow it later, online: `sudo fallocate -l 300G /srv/findaline-docker.img`,
    then with `D=$(findmnt -no SOURCE /srv/docker)`: `sudo losetup -c $D && sudo resize2fs $D`.

    The image's loop device gets **direct I/O** from `findaline-disk-direct-io.service`, a unit
    that switches it on after the mount and before Docker starts: without it, the loop device keeps
    a second copy of every page it reads or writes in the page cache (the image file's, beside the
    file system's own), and the containers' memory is charged for both. No option of `/etc/fstab`
    asks for it, and every mount makes a new device without it. `setup` installs the unit, and on a
    server set up before `sudo deploy/vps.sh update` does (a mounted device takes it live, without a
    reboot or a stop of the site); `deploy/vps.sh check` says whether the device has it and whether
    the unit keeps it. Measured on the public server: the page cache of a search's disk work,
    smaller with it; its seconds were not compared like for like, so whether it costs time is not
    known.

  With `nofail` the server boots without the file system, so Docker must wait for it, or it would
  start on the empty folder below it with no volumes:
  `/etc/systemd/system/docker.service.d/findaline-data-root.conf` with `[Unit]` and
  `RequiresMountsFor=/srv/docker`, then `sudo systemctl daemon-reload` (the script writes it
  whenever Docker's data root is a mount point). Watch the disk: `df -h /srv/docker` (or
  `/var/lib/docker`) and the free disk in the *Admin* tab. To free space by hand, delete old
  folders under the volume's `cache/` while no search runs (they are downloaded again when
  needed).
- A domain whose DNS you manage (section 3).
- An e-mail address or URL where the operators of Nominatim, Overpass and the data services can
  reach you (`FINDALINE_CONTACT`, sent in the User-Agent together with the site's address).
- The checkout: `sudo git clone https://github.com/<you>/Find-a-Line-WebUI.git /srv/find-a-line-webui`
  (or your own remote), owned by your user: `sudo chown -R $USER: /srv/find-a-line-webui`.

## 2. SSH and the firewall
A VPS is on the internet from its first minute: do this first.

**SSH with a key only.** Log in as a user with `sudo` and your public key in
`~/.ssh/authorized_keys` (the provider's image often starts with `root` and your key: create the
user with `sudo adduser <name>`, `sudo usermod -aG sudo <name>`, copy the key to it). Check that
you can log in with your key (`ssh -o PasswordAuthentication=no <name>@<server>` from another
terminal), then turn passwords and root's login off:

```sh
printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin no\n' \
  | sudo tee /etc/ssh/sshd_config.d/10-key-only.conf
sudo sshd -t && sudo systemctl reload ssh
```

and, keeping the current session open, log in again from another terminal before going on.

**The host** (incoming traffic denied by default; SSH, HTTP and HTTPS open):

```sh
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
```

With a fixed address of your own, open SSH to it only: `sudo ufw allow from 203.0.113.7 to any
port 22 proto tcp` instead of `allow OpenSSH` (keep the provider's web console at hand in case
that address changes). fail2ban's `sshd` jail (section 5) bans addresses that keep failing to log
in. If the provider has a firewall of its own in front of the server, allow 22, 80 and 443
there too (and nothing else): a second layer that does not depend on the host.

nginx runs on the host, so `ufw` applies to its ports as to any other service. Docker publishes
the web service on `127.0.0.1:8765` and its metrics on `127.0.0.1:8766` only (compose.yaml), which nothing outside the host can reach
(Docker 28+, section 1); `ufw` does not see Docker's own rules, which is why the containers have
the rules below.

**The containers** may reach the internet only. They sit on the bridges `br-fal-web` and
`br-fal-worker` (named in compose.yaml), the monitoring's on `br-fal-mon` (section 15). Two sets
of rules:
- forwarded traffic (`DOCKER-USER`): nothing from these bridges to 10.0.0.0/8, 172.16.0.0/12
  (other Docker networks; traffic within each bridge stays allowed), 192.168.0.0/16 (the
  provider's private networks are usually in these three), 169.254.0.0/16 (link local: the provider's metadata
  service at 169.254.169.254, which may hand out the server's own credentials or startup data) and
  100.64.0.0/10 (carrier-grade NAT, Tailscale);
- traffic from these bridges to the host itself (`INPUT`, `ufw`): nothing, its public address
  included (SSH, nginx). A `ufw deny in on br-fal-...` rule alone is not enough: the stock
  `/etc/ufw/before.rules` accepts ICMP echo, the DHCP client, mDNS and SSDP (UPnP) before any user
  rule. The rule of `deploy/firewall/ufw-before.rules` drops everything from the bridges to the host
  ahead of those accepts (only replies to connections the host opened pass: nginx's connections to
  the web service); it goes into `before.rules`, which `ufw` loads at every start.

```sh
sudo cp /etc/ufw/after.rules /etc/ufw/after.rules.bak
sudo cp /etc/ufw/before.rules /etc/ufw/before.rules.bak
cat /srv/find-a-line-webui/deploy/firewall/ufw-after.rules | sudo tee -a /etc/ufw/after.rules
sudo sed -i '/^# ok icmp codes for INPUT/e cat /srv/find-a-line-webui/deploy/firewall/ufw-before.rules' /etc/ufw/before.rules
sudo grep -n -B3 -A1 'br-fal' /etc/ufw/before.rules
sudo ufw insert 1 deny in on br-fal-web
sudo ufw insert 1 deny in on br-fal-worker
sudo ufw enable        # answer y: the SSH rule above keeps your session
sudo ufw reload
sudo iptables -S DOCKER-USER
sudo iptables -S ufw-before-input | head -8
sudo ufw status numbered
```

`grep` must show the rule after the `INVALID` lines and before `# ok icmp codes for INPUT`
(if that line is missing in your `before.rules`, put the rule by hand after the line
`-A ufw-before-input -m conntrack --ctstate INVALID -j DROP`); `iptables -S ufw-before-input`
lists `-A ufw-before-input -i br-fal-+ -j DROP` before the first `-p icmp` rule.

`iptables -S DOCKER-USER` must list the rules of `ufw-after.rules` (if Docker is not installed yet,
the chain appears once it is, and `ufw reload` fills it). The block empties the chain on every
reload; rules of your own in it go into the block. The rules persist: `ufw` loads them at boot,
before Docker starts, and Docker leaves `DOCKER-USER` alone. They need Docker's default iptables
firewall (not the experimental nftables one, `docker info | grep -i firewall`).

**DNS.** Docker's embedded DNS server (127.0.0.11 in every container) forwards names it does not
know to the host's resolvers, and it sends those queries from the container's own network, so
they pass the rules above (with systemd-resolved's `127.0.0.53`, Ubuntu's default, it uses the
servers behind it: often the provider's, on a private or link-local address that the rules
block). compose.yaml therefore gives both services public resolvers (`dns:` 9.9.9.9 and 1.1.1.1,
`CONTAINER_DNS_1`/`_2` in `.env` to change them). To use the provider's resolver anyway, set
`CONTAINER_DNS_1` to its address and uncomment the two port-53 lines in `/etc/ufw/after.rules`
(with that address), then `sudo ufw reload`.

**IPv6.** The networks of compose.yaml have no IPv6 (`enable_ipv6: false`), so the containers have
no IPv6 address and no IPv6 route. If you ever enable it, add the same block for IPv6 to
`/etc/ufw/after6.rules` (`fc00::/7`, `fe80::/10` instead of the IPv4 ranges). The host's own IPv6
is covered by `ufw` as above (it applies the same rules to IPv6 by default).

**Test from inside the containers** (after section 9, while the site runs):

```sh
cd /srv/find-a-line-webui
PUBLIC=$(curl -4s https://ifconfig.me)   # the server's public address
for service in web worker; do docker compose exec -e PUBLIC=$PUBLIC $service python -c "
import os, socket, urllib.request
for host, port in [(os.environ['PUBLIC'], 22), (os.environ['PUBLIC'], 443), ('172.30.0.1', 8765), ('172.17.0.1', 22),
                   ('169.254.169.254', 80), ('10.0.0.1', 80), ('192.168.0.1', 80)]:
    try:
        socket.create_connection((host, port), 3); print(host, port, 'REACHABLE: check the rules')
    except OSError as e:
        print(host, port, 'blocked', type(e).__name__)
print('internet:', urllib.request.urlopen('https://nominatim.openstreetmap.org/status', timeout=10).status)
"; done
```

Add the addresses of the provider's private network, if the server has one (`ip -4 addr`). Every
address must say `blocked` with `TimeoutError` (a `ConnectionRefusedError` means the packet reached
a host that answered), the internet `200`. Also: `docker compose exec worker python -c "import
socket; socket.create_connection(('web', 8765), 3)"` must fail (`gaierror`: the worker does not
even see the name).

**IPv6 for the site later** (an option, not needed to start). The site starts with an A record
only (section 3). nginx on the host sees IPv6 visitors with their own addresses, but one visitor
usually holds a whole /64: before an AAAA record is published, the limit zones should count per
/64 rather than per address (a `map` of the address in `findaline-http.conf`), and fail2ban
should ban the /64. This is planned (docs/roadmap.md), not part of the files here.

## 3. DNS
Create an A record for `findaline.example.org` with the server's public IPv4 address, and **no
AAAA record** (section 2, *IPv6 for the site later*). A CNAME to a name that has an AAAA record
brings the AAAA along: use an A record then. Check: `dig +short A findaline.example.org` prints the
server's address and `dig +short AAAA findaline.example.org` nothing.

Optionally the same A record for `www.findaline.example.org` (again no AAAA): visitors who type
the `www` are then sent to `https://findaline.example.org/`. The certificate holds the `www` name
only while its record points at the server; `deploy/vps.sh setup` checks it and, when the record
appears after the certificate was issued, issues the certificate again with both names. Without
the record, the `www` name reaches nothing.

If your DNS provider proxies traffic (Cloudflare's orange cloud), turn the proxy off for these names:
otherwise every request reaches nginx from the provider's addresses, the per-address limits and
fail2ban would hit everyone at once, and the provider would buffer the event stream.

## 4. nginx and the certificate
The files are in `deploy/nginx/` of the checkout:
- `findaline-http.conf` → `/etc/nginx/conf.d/`: the upstream (`127.0.0.1:8765`), the rate limit
  zones, the masked log format, the metrics log's format and route groups, the timeouts for slow
  clients, and a server of nginx's `stub_status` on `127.0.0.1:8081` only (section 15). Ubuntu's
  `nginx.conf` includes `conf.d/*.conf` inside its `http` block before `sites-enabled/*`;
- `findaline-tls.conf` → `/etc/nginx/snippets/`: the TLS settings (Mozilla's "intermediate":
  TLS 1.2 and 1.3);
- `findaline-acme.conf` → `/etc/nginx/sites-available/findaline-acme`: port 80, certbot's
  challenges (also of the `www` name) and a redirect to https (`www` to the site's name); works
  before the certificate exists;
- `findaline.conf` → `/etc/nginx/sites-available/findaline`: the site on port 443, and the `www`
  name's redirect to it, enabled once the certificate exists.

The two site files name `findaline.example.org`; `sed` puts your name in while copying.

```sh
sudo apt install nginx certbot
SITE=findaline.example.org
cd /srv/find-a-line-webui
sudo cp deploy/nginx/findaline-http.conf /etc/nginx/conf.d/
sudo cp deploy/nginx/findaline-tls.conf /etc/nginx/snippets/
sed "s/findaline\.example\.org/$SITE/g" deploy/nginx/findaline-acme.conf | sudo tee /etc/nginx/sites-available/findaline-acme >/dev/null
sed "s/findaline\.example\.org/$SITE/g" deploy/nginx/findaline.conf | sudo tee /etc/nginx/sites-available/findaline >/dev/null
sudo rm -f /etc/nginx/sites-enabled/default
sudo ln -s /etc/nginx/sites-available/findaline-acme /etc/nginx/sites-enabled/
sudo mkdir -p /var/www/letsencrypt
sudo nginx -t && sudo systemctl reload nginx
```

`nginx -t` must say `syntax is ok` and `test is successful`. Then the certificate from Let's
Encrypt (your e-mail for expiry notices; `-d www.$SITE` only with the `www` record of section 3),
the site, and a test of the renewal:

```sh
sudo certbot certonly --webroot -w /var/www/letsencrypt --cert-name $SITE -d $SITE -d www.$SITE \
  -m you@example.org --agree-tos --no-eff-email --deploy-hook 'systemctl reload nginx'
sudo ln -s /etc/nginx/sites-available/findaline /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot renew --dry-run
systemctl list-timers certbot.timer
```

certbot keeps the settings (webroot, the deploy hook) in `/etc/letsencrypt/renewal/`, and its
timer renews the certificate when it nears its end, then reloads nginx. Until the site runs
(section 9), nginx answers 502 for it. To add the `www` name to an existing certificate later, run
the `certbot certonly` line again with both `-d` (the same `--cert-name`; `-m` is not needed then)
and reload nginx.

What the configuration sets: `client_max_body_size 2m`; 10 s instead of nginx's 60 s for a slow
client's request headers and body (in the `http` block, so for every server: the headers of an
HTTP/1.1 request are read before nginx knows which site they are for); 400 for any request with an
`Upgrade` header (the app has no WebSockets); per client address 20 requests/s with a burst of 200
and 40 connections, for orthophoto tiles (`/cache/`) 100 requests/s with a burst of 1000 and 100
connections (zooming a map asks for a few hundred tiles within seconds), 10 requests/minute with a
burst of 10 for `/login/` and `/auth/` (beyond them: 429); `/api/events` (the live event stream)
without buffering and with a read timeout of an hour, other requests 620 s (an estimate may wait
for the worker's quick lane); gzip for scripts, JSON, CSS and CSV (a run's `data.js` of before shrank about
4.7 times) and for a run's store (`lines.arrow`, `profiles.arrow`, `application/vnd.apache.arrow.file`: about 2.3
times, BAH's 207.8 MB to 89.5 MB, docs/performance.md "From the store"); HTTP/2; HSTS; no nginx version in the `Server` header; `www.` + the site's name sent
to the site's name with 301 (on port 80 directly to https). A request for any other name (or
for the bare address of the server) gets no answer: port 80 closes the connection, port 443
refuses the TLS handshake, so scanners of the address never see the site's certificate.

**Security headers.** The app sends its own (Content-Security-Policy, X-Frame-Options,
Referrer-Policy, X-Content-Type-Options, Permissions-Policy, Cross-Origin-Opener-Policy and
-Resource-Policy); nginx adds `Strict-Transport-Security` at the server level of
`findaline.conf`. nginx passes `add_header` of the server level to a location only if the location
has none of its own: a header added to one location must be added to the others there too, and
HSTS repeated in it.

**What the logs of this site contain** (`/var/log/nginx/`, readable by root and the group `adm`;
Ubuntu's logrotate rotates them daily and keeps 14, compressed):
- `findaline.access.log`, one line per request: the client's address, the time, the request line
  with the token of a share link replaced by `<token>` and the query of `/auth/...` replaced by
  `<query>` (other queries stay: the app's own carry no secrets), the status, the size, the
  Referer masked the same way and the User-Agent. No cookies, no other headers. The requests of
  port 80 (redirects) are logged the same way.
- `findaline.error.log`, level `error` and above (not nginx's default `warn`): failures of the
  upstream (the web service down, refusing, timing out, an invalid answer), with the client's
  address, the request line and the Referer **unmasked**. Requests under `/s/` (share links),
  `/login/` and `/auth/` (sign-in), and `/cache/` (orthophoto tiles, which a shared map asks for)
  log only `crit`, which a proxied request never reaches, so their addresses never appear there.
  A request a shared map's page makes carries at most the origin as its Referer, never the token
  (the page's `Referrer-Policy: strict-origin`, which the app sets on every answer: web.py
  `SECURITY_HEADERS`): its tiles, its `/favicon.ico`, and since line volume's round 7
  `/app/manifest.webmanifest` and its icons (every page's head links them). Warnings (an answer buffered to a temporary file) and the refusals of the
  limits (`info`) are not logged.
- `findaline.metrics.log`, one JSON line per request of the site on port 443, for the monitoring
  (section 15): the time, the route group (`api`, `events`, `patch` (the 3D view's terrain: slow,
  large answers kept apart from `api`), `cache`, `share`, `auth`, `app`, `page`), the method, the status, the response times, the size and whether a rate limit let it
  through. No address, no path or query, no Referer, no User-Agent.
- `access.log` gets the requests for other names (masked the same way), `error.log` what nginx
  logs before a request is matched to a site (TLS handshakes, malformed requests).

## 5. fail2ban
```sh
sudo apt install fail2ban
sudo cp /srv/find-a-line-webui/deploy/fail2ban/findaline.conf /etc/fail2ban/filter.d/
sudo cp /srv/find-a-line-webui/deploy/fail2ban/findaline.local /etc/fail2ban/jail.d/
sudo systemctl restart fail2ban
sudo fail2ban-client status
sudo fail2ban-client status findaline
```

The jail `findaline` reads the site's own log and bans an address with more than 100 refusals
(401 sign-in required, 403 forbidden, 429 too many requests) in 10 minutes for an hour, on ports 80
and 443 of the host (Ubuntu's ban action, nftables; SSH stays open to it). That is far above normal
use: an expired session or an account waiting for approval gives a few 401/403 per page load, the
app's own limits a few 429 a minute. The 429 of orthophoto tiles (`/cache/`) are not counted
(`ignoreregex` of the filter): zooming a map quickly may still exceed their limit, and the map
takes a refused tile from the orthophoto's service instead, as one that is not in the cache.
Ubuntu's package also enables the jail `sshd` (failed SSH logins, read from the journal). Only the host itself is never banned: to keep your own fixed
address out of both jails, uncomment `ignoreip` in `/etc/fail2ban/jail.d/findaline.local` (with
your address) for the site, or set it under `[DEFAULT]` in a file of your own,
`/etc/fail2ban/jail.d/00-ignore.local`, for all jails, then `sudo systemctl restart fail2ban`.

## 6. Automatic security updates
```sh
sudo apt install unattended-upgrades
sudo dpkg-reconfigure -plow unattended-upgrades
```
(answer *Yes*). The security updates of the system, nginx, certbot and fail2ban included, then
install daily. Docker's own packages come from Docker's repository; to include them, add
`"origin=Docker";` to `Unattended-Upgrade::Origins-Pattern` in
`/etc/apt/apt.conf.d/50unattended-upgrades` (an upgrade restarts the daemon, and the containers
restart with it). Some updates (the kernel) need a reboot: `cat /var/run/reboot-required` says so,
or set `Unattended-Upgrade::Automatic-Reboot "true";` there (with `-Time "04:00"`). The image of
Find-a-Line is updated by section 13.

## 7. Sign-in: GitHub, Google and Microsoft
The site keeps no passwords: visitors sign in with GitHub, Google or Microsoft (one of them is
enough).
The callback addresses must match exactly.

**GitHub** (no scopes: the site reads the public user id and name):
1. github.com, *Settings*, *Developer settings*, *OAuth Apps*, *New OAuth App* (not *GitHub
   Apps*, the entry above it: its form asks for a *Redirect URI*, a webhook and permissions).
2. *Application name* `Find-a-Line`, *Homepage URL* `https://findaline.example.org`,
   *Authorization callback URL* `https://findaline.example.org/auth/github`; leave *Enable
   Device Flow* off. *Register application*.
3. Copy the *Client ID* (it goes into `findaline.env` as `FINDALINE_GITHUB_CLIENT_ID`), then
   *Generate a new client secret* and copy it at once (it goes into
   `secrets/findaline_github_client_secret`).

**Google** (scopes `openid` and `profile`: an id and a name, no e-mail address):
1. console.cloud.google.com: create a project (e.g. `find-a-line`).
2. *Google Auth Platform* (*APIs & Services*, *OAuth consent screen*): *Get started*; app name
   `Find-a-Line`, a support e-mail; *Audience* *External*; your contact e-mail; agree.
3. *Branding*: the home page `https://findaline.example.org`, the privacy policy
   `https://findaline.example.org/privacy`, the authorized domain `example.org`. No logo (a
   logo needs Google's brand verification).
4. *Data Access*, *Add or remove scopes*: `openid` and `.../auth/userinfo.profile`; save.
5. *Audience*: *Publish app* (*In production*). In *Testing* only the listed test users can
   sign in. With these two non-sensitive scopes Google asks for no verification.
6. *Clients*, *Create client*: *Web application*, name `Find-a-Line`, *Authorized redirect
   URIs* `https://findaline.example.org/auth/google` (no JavaScript origins). *Create*, then
   copy the *Client ID* (`FINDALINE_GOOGLE_CLIENT_ID`) and the *Client secret*
   (`secrets/findaline_google_client_secret`).

**Microsoft** (personal accounts: Outlook.com, Hotmail, Xbox, Skype; scopes `openid` and
`profile`: an id and a name, no e-mail address). The app is registered in a Microsoft Entra
tenant (the one of an Azure account, or any work tenant you administer):
1. entra.microsoft.com, *Entra ID*, *App registrations*, *New registration*: name `Find-a-Line`,
   *Supported account types* *Personal Microsoft accounts only* (the site asks the `consumers`
   endpoint: work or school accounts cannot sign in), *Redirect URI* platform *Web*,
   `https://findaline.example.org/auth/microsoft`. *Register*.
2. *Overview*: copy the *Application (client) ID* (`FINDALINE_MICROSOFT_CLIENT_ID`).
3. *Certificates & secrets*, *Client secrets*, *New client secret*, the longest expiry (24
   months); copy its *Value* at once (not the *Secret ID*) into
   `secrets/findaline_microsoft_client_secret`. The secret expires: put a reminder in the
   calendar and make a new one before (then `docker compose up -d`). After its end the sign-in
   with Microsoft fails, the other providers go on.
4. *Branding & properties*: the home page `https://findaline.example.org`, the privacy statement
   `https://findaline.example.org/privacy`. *API permissions*: the default `User.Read` of
   Microsoft Graph is not needed (*Remove permission*); `openid` and `profile` need no entry.

## 8. Settings and secrets
```sh
cd /srv/find-a-line-webui
cp findaline.env.example findaline.env
cp .env.example .env
cp -n deploy/secrets.example/* secrets/
python3 -c "import secrets; print(secrets.token_urlsafe(48))" > secrets/findaline_session_secret
```

- `findaline.env` (both services): `FINDALINE_PUBLIC_URL=https://findaline.example.org`,
  `FINDALINE_TRUSTED_PROXY=172.30.0.1` (as in the example: the gateway of the network `web` of
  compose.yaml, the address nginx's connections arrive from; only its `X-Forwarded-For` is
  believed), `FINDALINE_CONTACT`, `FINDALINE_GITHUB_CLIENT_ID`,
  `FINDALINE_GOOGLE_CLIENT_ID` and/or `FINDALINE_MICROSOFT_CLIENT_ID`, `FINDALINE_ADMINS` (below), `FINDALINE_SIGNUP` (`approval` by
  default: new accounts wait for an administrator; `open`: approved at once, the accounts still
  waiting approved when `web` starts, and the sign-in page's note leaves out the wait), the limits ([public-site.md](public-site.md), *Limits of the web app*).
  The public site has time limits by default: an hour for a search's download, two hours for
  its computing and for an OpenStreetMap extract, two minutes for an estimate or a profile
  (`FINDALINE_LIMIT_DOWNLOAD_SECONDS=3600`, `..._COMPUTE_SECONDS=7200`, `..._OSM_SECONDS=7200`,
  `..._QUICK_SECONDS=120`); set one in `findaline.env` only to change it (`none` removes it).
  The size of a search and each user's quotas have public values the same way: the largest
  radius, resolution, area, bounding box and grid over that box (`..._RADIUS_MAX=3500`, `..._RESOLUTION_MAX=30`,
  `..._AREA_KM2_MAX=200`, `..._BBOX_KM_MAX=75`, `..._BOX_MPX_MAX=550`), searches, km² and MB a day per user
  (`..._DOWNLOAD_MB_DAY_MAX=50000`) and the request rates (`..._JOB_RATE=10/minute;60/hour`), also those of
  a share link's visitors, all of a link together (`..._LINK_PROFILE_RATE=30/minute;500/hour`,
  `..._LINK_PATCH_RATE=10/minute;120/hour`, `..._LINK_REACH_RATE=12/minute;200/hour`: a user's values, settings
  of their own); public-site.md's table lists all of them. `FINDALINE_3D_RING` is unset (off) by default: `on` shows the 3D view's coarse
  ring of terrain from Mapterhorn's tiles (public-site.md,
  *The 3D view's terrain ring*); `web` reads it at its start.
- `.env` (compose itself): `WORKER_CPUS` (the number of cores minus one, a whole number: it is
  also the worker's `NUMBA_NUM_THREADS`; `nproc` tells them),
  `WORKER_MEMORY`, `WORKER_COMPUTE_SLOTS`/`WORKER_DOWNLOAD_SLOTS` (section 1, 1 and 1 by
  default; they set `FINDALINE_LIMIT_COMPUTE_SLOTS`/`_DOWNLOAD_SLOTS`, which `findaline.env`
  then cannot), `FINDALINE_MIRROR_DIR` (section 10), `CONTAINER_DNS_1`/`_2` (section 2),
  `WEB_PORT` (the host's port of the web service, 8765; the upstream in `findaline-http.conf`
  names it too).
- `secrets/` (secrets/README.md): the client secrets into their files (`nano
  secrets/findaline_github_client_secret`, the value alone), the file of a provider you do
  not use left empty, `opentopography_api_key` with an OpenTopography key for `--source
  nasadem` (administrators only) or empty. OpenTopography's terms allow one user per key: put
  your own key here only when you are the only administrator in `FINDALINE_ADMINS`, otherwise
  leave the file empty. `datafordeler_api_key` with an API key of Datafordeler for `--source
  denmark` (Danmarks Højdemodel; empty: Denmark falls back to `europe`): a free Datafordeler user
  (e-mail or MitID Erhverv) and in it an "IT-system" with an API key, the server's public IP address
  on that IT-system's IP allowlist (Datafordeler refuses an API key from other addresses). The key
  is valid for 2 years: renew it in Datafordeler's self-service before then, put the new key in
  the file and `docker compose up -d --force-recreate worker`; `lantmateriet_user`,
  `lantmateriet_password` and `nls_api_key` stay empty for now (Sweden and Finland's
  orthophoto, not used yet). `esri_api_key` with an API key of ArcGIS Location Platform for the
  maps' satellite layer, Esri World Imagery (empty: no such layer, and the about page does not
  name it): an ArcGIS Location Platform account with pay-as-you-go left off, and in it an API key
  credential of the kind "Public application" with the Basemaps privilege only, its referrer
  restricted to the site's https address (the browsers send it with every tile) and an expiry of
  at most one year. Esri did not enforce the referrer list for World Imagery tiles when checked on 2026-11-01 (a tile came for
  another site's referrer and for none), so a key copied from the page works elsewhere: prefer a short expiry
  (e.g. three months), keep the second key slot for rotation, watch the usage in the dashboard and revoke the key
  if it jumps; with pay-as-you-go off the worst case is the satellite layer stopping until the next month. Renew it yearly before it expires, put the new key in the file and
  `docker compose up -d --force-recreate web`. Each service gets only its own: the sign-in
  secrets and the satellite map's key the web service, the keys of data services the worker.
  They must be readable by the containers' user (uid 10001) and nobody else:
  ```sh
  sudo chown 10001:10001 secrets/findaline_* secrets/opentopography_api_key secrets/datafordeler_api_key secrets/lantmateriet_* secrets/nls_api_key secrets/esri_api_key
  sudo chmod 400 secrets/findaline_* secrets/opentopography_api_key secrets/datafordeler_api_key secrets/lantmateriet_* secrets/nls_api_key secrets/esri_api_key
  ```

**Administrators** (`FINDALINE_ADMINS`, comma-separated): `github:<numeric id>`, the id from
`curl -s https://api.github.com/users/<your login> | grep '"id"'` (the first `"id"`), and/or
`google:<sub>`, `microsoft:<sub>`. Google and Microsoft show the `sub` nowhere (Microsoft's is
made for this app alone): start the site with GitHub as administrator (or with
`FINDALINE_ADMINS` empty), sign in with Google or Microsoft once (the account waits for
approval, unless `FINDALINE_SIGNUP=open`), and read it:

```sh
docker compose exec web python -c "
import sqlite3
for row in sqlite3.connect('/accounts/accounts.sqlite').execute('SELECT id, provider, subject, name, status FROM users'):
    print(row)"
```

Then add `google:<subject>` (or `microsoft:<subject>`) to `FINDALINE_ADMINS`, `docker compose up -d` (the web service is
created again with the new settings) and sign in again: administrators are approved at sign-in.
The first administrator also owns the runs from before the public mode.


## 9. Start
```sh
cd /srv/find-a-line-webui
docker compose build --pull
docker compose up -d
docker compose ps
docker compose logs --tail 20
```

`web` must become `healthy` within a minute, the worker says `Find-a-Line worker ... is running
on /data`. From the host, `curl -s -o /dev/null -w '%{http_code}\n' -H "Host: $SITE"
http://127.0.0.1:8765/` says `200`. Open `https://findaline.example.org/`: the sign-in page. Sign
in as the administrator: the *Admin* tab shows the worker, the free disk and the queue.

**The OpenStreetMap data.** The public Overpass server asks an application to stay below 100
queries a day, summed over all its users (the OSM wiki, *Overpass API*); the app sends at most 75
a UTC day per data folder (`osm.OVERPASS_DAY_MAX`, `FINDALINE_OVERPASS_DAY_MAX` in
`findaline.env` changes it), and over that a search near the sea takes the Copernicus water mask
and a coast or cliffs area is refused until the next day. So the site keeps the data that make
Overpass rarely needed, in the data volume, downloaded once by the worker's own commands:
```sh
cd /srv/find-a-line-webui
# The world's water polygons (about 900 MB): the sea of every search, never from Overpass
docker compose exec -T worker python -c 'import coast; print(coast.world_polygons("/data/cache"))'
# The Geofabrik extracts of the countries and regions of the sources: the coastline and cliffs
docker compose exec -T worker python -c 'import osm; print(*osm.catalogue_extracts("/data/cache")[0])'
docker compose exec -T worker python findaline.py osm download poland   # one by one, each of the list
```
`osm.catalogue_extracts` takes the countries of the catalogue's sources (`Source.countries`, a
source with regions its `Source.regions`) and finds each in Geofabrik's index by its ISO code;
the regions Geofabrik keeps without a code are named in `osm.GEOFABRIK_OF_CODE` (`gb-eng` →
`england`, `de-he` → `hessen`, `it-bz` → `nord-est`, `ax` → `finland`, ...) and
`osm.GEOFABRIK_OF_SOURCE` (`spain_canarias` → `canary-islands`). On 2026-11-01 that is poland,
switzerland, liechtenstein, slovakia, malta, canary-islands, spain, us/puerto-rico,
us/us-virgin-islands, austria, wales, england, hessen, mecklenburg-vorpommern, sachsen-anhalt,
niedersachsen, nord-est, luxembourg, denmark and finland, and since batch 2 of the new sources (2026-11-02) norway
(1.4 GB), new-zealand (0.4 GB), czech-republic (0.95 GB), sachsen (0.27 GB), baden-wuerttemberg (0.65 GB) and france
(5.1 GB, kept: the user, 2026-11-02), bayern (0.86 GB), rheinland-pfalz (0.27 GB), scotland (0.33 GB),
nordrhein-westfalen (0.92 GB) and tasmania (0.05 GB), and since batch 3 (2026-11-03) slovenia (0.31 GB), brandenburg
(0.30 GB, Berlin's too), schleswig-holstein (0.16 GB), queensland (0.20 GB), greenland (0.03 GB) and iceland
(0.06 GB; Svalbard and Jan Mayen are in norway's), and since batch 4 (2026-11-03) saarland (0.05 GB): about 22.9 GB
of extracts (France 5.1 GB, Poland 2.1 GB, England
1.7 GB, Spain 1.5 GB, Norway 1.4 GB, the rest below 1 GB each) and the world file's 1.2 GB unpacked; at Geofabrik's usual speed the downloads take
some minutes each and reading the themes from an extract about 10 s per 2 GB. Left out
(`OSM_EXTRACTS_SKIP` of `deploy/vps.sh`): the US (12.2 GB), Canada (6.5 GB), Nunavut (1.4 GB) and British Columbia
(1.2 GB, 2026-11-04): the features of their themes, Alaska's, the Arctic's and the fjords' long coastlines, would be
read by every search process
building a theme tile there, and their sea comes from the world file anyway; a coast or cliffs
area there still asks Overpass. `deploy/vps.sh` does all of this after the start
(`osm_data`, in `setup` and `update`): it downloads only what is not there yet, so it costs
nothing once done. The extracts are kept up to date with Geofabrik's daily diffs by
`docker compose exec -T worker python findaline.py osm update` (or the *OSM* page of the
administrator, which also downloads further regions).

Batch 6 of the new sources (2026-11-15/16, not deployed) adds reunion, mayotte, hamburg, bremen,
kanto (Tokyo, 500 MB), chubu (Shizuoka, 495 MB), hong-kong (38 MB) and ontario to the list. A
suggestion waiting for the user's word, not made: leave the large ones (kanto, chubu, ontario) out
as British Columbia's, in `OSM_EXTRACTS_SKIP` of `deploy/vps.sh` and its pin in `tests/test_deploy.py`.

The containers' logs are rotated by Docker (10 MB, 5 files each: compose.yaml, `logging`).

## 10. The volumes and a local copy of the mirror
What the site keeps is in two named volumes (under `/var/lib/docker/volumes/` on the host):
- `findaline_data`, both services, at `/data`: `cache/` (downloaded data, re-downloadable),
  `runs/` (the users' runs), `work/` (temporary), `jobs.sqlite` (the queue, through which the
  two services talk), `audit.sqlite`, `countries/<id>/cube/` (the highline explorer's cubes,
  copied from a PC by `deploy/push-cube.sh`, below);
- `findaline_accounts`, the web service only, at `/accounts`: `accounts.sqlite` (the users and
  their sessions).

Both services run as uid 10001; SQLite in WAL mode needs the volumes on a local file system (no
NFS or SMB).

**What each service can write.** The worker runs the searches: it parses data from many outside
services, so it is the likelier one to be compromised by a bug in a parser; the web service
faces the visitors. Neither may plant what the other trusts:
- the accounts and sessions are not in the shared volume: a compromised worker cannot add a
  user, an administrator or a session (the web service alone mounts `findaline_accounts`);
- numba's compiled code (pickles, loaded by every search process), the home folder and
  matplotlib's settings are in each service's own `/tmp` (a tmpfs, `HOME`, `NUMBA_CACHE_DIR`,
  `MPLCONFIGDIR` in compose.yaml): a compromised web service cannot leave code for the worker to
  load, and the worker compiles its code again after each start of its container (about 40 s on
  the VPS: `warmup.py` does it at the worker's start, in a process of its own, while the jobs
  are already claimed; `FINDALINE_WARM_UP=0` leaves it to the first search).

An accepted residual risk: the worker writes the runs, including each run's `map.html` and store, which
its map page shows and reads. A compromised worker can therefore change what the map of a run
shows or does in the visitor's browser (its own origin, with the page's Content-Security-Policy),
and change or delete the runs, the cache and the queue. The viewer itself (its scripts and
styles) comes from the image, not from the volume. Keeping the worker from being compromised
(the image's updates, section 13) and its network isolation (section 2) are the defence here.

Our own tiles of Slovakia, Madeira, its islets and Valle d'Aosta (`tools/sk_tiles.py`, `tools/mirror_tiles.py`)
come from the project's data server (section 17): the worker downloads them like any source's
tiles, with nothing to set (`FINDALINE_MIRROR_URL` stays unset in `findaline.env`; `off` would
turn the data server off). A local copy on the server is optional: copy the mirror folder (the
folder above `slovakia/`) to the server, e.g. `/srv/findaline-mirror`, make it readable
(`sudo chmod -R a+rX /srv/findaline-mirror`), set `FINDALINE_MIRROR_DIR=/srv/findaline-mirror`
in `.env` and `docker compose up -d`. The worker sees it read-only at `/mirror` and reads a
dataset the folder holds from there, asking the data server for nothing of it. Without the folder
and with the data server not answering when a search starts, `--source auto` takes the next
source of the place (`europe` for Slovakia): section 16. The site's own copy, kept while the data
server is new, is taken out of `.env` and then deleted on the operator's word (the specification's
rollout, docs/mirror-hosting/spec.md section 11).

**Country cubes (the highline explorer).** The page `#layer` (on the public site for every
approved user, or for the administrators only with `FINDALINE_LAYER=admins`) reads `/data/countries/<id>/cube/` of the data volume. The server never counts countries
(`findaline.py country run` is a job for a strong PC), so copy a built cube from the machine that
counted it (Slovakia's 4.9 GB with the layer's profile) after each build:

    deploy/push-cube.sh <ssh-target> slovakia [<data folder>]

The script holds no address, user or key: `<ssh-target>` is whatever your `ssh` takes (a `Host`
of `~/.ssh/config`), with your agent; on Windows with Git Bash `SSH=/c/Windows/System32/OpenSSH/ssh.exe`
uses the OpenSSH that has the agent. It copies `cube.json`, `area.geojson` and the build folder
`cube.json` names (each build writes its arrays into a folder of its own, `build-<UTC start>-<random>/`;
an earlier build's folder still on the PC stays there), or for a cube built before the build
folders the `lines_<L>.npy` and `spots_<L>.npy` beside `cube.json`, into the worker's container
(uid 10001, `FINDALINE_CONTAINER`), swaps them in next to the old cube and compares the sha256 of
every file it copied (exit 1 with a diff otherwise). The web service memory-maps the arrays and
loads a cube when its `cube.json` changes: no restart (a request computing on the old cube answers
from the new one). **Code from before the build folders (2026-11-13) does not find the arrays of a
cube built since: its explorer answers errors, so update the server (section 13) before pushing
such a cube.** `backup.sh` does not include `countries/` (the PC that counted it is the original): a
lost cube is copied again.

## 11. Backups
`deploy/backup.sh` (run as root):
1. copies each database with SQLite's backup API (consistent while the site runs) into
   `/var/backups/findaline/` and checks each copy (`PRAGMA integrity_check`): from the data
   volume `jobs.sqlite`, `audit.sqlite` and `cache/osm/nominatim.sqlite` (its answers save
   requests to Nominatim), with `cache/LAYOUT`, into `data/`; from the accounts volume
   `accounts.sqlite`, into `accounts/`. The copies are made in a throwaway container of the
   site's image (`findaline:local`) that mounts both volumes, runs as uid 10001 and has no
   network: on the host that uid cannot even enter Docker's root folder (`/var/lib/docker` is
   `0710 root`), and SQLite run as root could leave `-wal`/`-shm` files in the volumes that the
   site can no longer open;
2. backs up these copies and `runs/` (read by root from the data volume's folder) with
   [restic](https://restic.net/) (encrypted, deduplicated) to a repository outside the VPS,
   then forgets old snapshots (7 daily, 5 weekly, 12 monthly) and checks the repository;
3. at the end of every run, also a failed one, writes
   `/var/lib/findaline-monitoring/backup.json` for the monitoring (the time, success, the time of
   the last success, the duration, what the run added, the repository's size and number of
   snapshots) and, when `BACKUP_PING_URL` is set in `/etc/findaline-monitoring.env`, pings that
   check of healthchecks.io (its `/fail` address after a failure; section 15).

Any failure (a copy that fails its check, restic) ends the script with an error before the next
step, and the systemd unit below reports it.

The cache is not backed up (it is downloaded again), nor the Slovak mirror.

**The repository** (one of restic's backends: an SFTP server, S3-compatible storage such as
Backblaze B2, a rest-server at home...), at another provider than the VPS: a backup must survive
the loss of the server and of its provider's account. Snapshots of the whole server by the
provider are a useful addition (a quick way back after a failed upgrade), not a replacement: they
are not consistent copies of the databases and live with the same provider. Settings in `/etc/findaline-backup.env`:

```sh
sudo install -m 600 /dev/null /etc/findaline-backup.env
sudo install -m 600 /dev/null /etc/findaline-restic-password
openssl rand -base64 32 | sudo tee /etc/findaline-restic-password >/dev/null
sudo tee /etc/findaline-backup.env >/dev/null <<'EOF'
RESTIC_REPOSITORY=s3:https://s3.eu-central-003.backblazeb2.com/<bucket>/findaline
RESTIC_PASSWORD_FILE=/etc/findaline-restic-password
AWS_ACCESS_KEY_ID=<key id>
AWS_SECRET_ACCESS_KEY=<key>
EOF
sudo bash -c 'set -a; . /etc/findaline-backup.env; restic init'
```

Keep a copy of the password outside the server (a password manager): without it the backup
cannot be read. A first run by hand:

```sh
sudo bash -c 'set -a; . /etc/findaline-backup.env; /srv/find-a-line-webui/deploy/backup.sh'
```

**Daily, with a systemd timer**, and a message when it fails: a backup that stops working is
noticed only when it is needed, so `OnFailure=` starts another unit when a run fails. The
example sends it with [ntfy](https://ntfy.sh) (a push message to your phone; pick a topic name
nobody can guess, or use your own ntfy server, and `sudo apt install curl`); any command works
the same way in its `ExecStart` (`mail` if the host can send mail, a webhook of your chat):

```sh
sudo tee /etc/systemd/system/notify-failure@.service >/dev/null <<'EOF'
[Unit]
Description=Report the failure of %i

[Service]
Type=oneshot
ExecStart=/usr/bin/curl -fsS -m 30 -H "Title: %H: %i failed" -d "journalctl -u %i on %H" https://ntfy.sh/<your secret topic>
EOF
sudo tee /etc/systemd/system/findaline-backup.service >/dev/null <<'EOF'
[Unit]
Description=Find-a-Line backup (SQLite copies + restic)
Wants=network-online.target
After=network-online.target docker.service
OnFailure=notify-failure@%N.service

[Service]
Type=oneshot
EnvironmentFile=/etc/findaline-backup.env
EnvironmentFile=-/etc/findaline-monitoring.env
ExecStart=/srv/find-a-line-webui/deploy/backup.sh
EOF
sudo tee /etc/systemd/system/findaline-backup.timer >/dev/null <<'EOF'
[Unit]
Description=Daily Find-a-Line backup

[Timer]
OnCalendar=*-*-* 03:30
RandomizedDelaySec=30m
Persistent=true

[Install]
WantedBy=timers.target
EOF
sudo systemctl daemon-reload
sudo systemctl start notify-failure@findaline-backup.service   # a test message
sudo systemctl enable --now findaline-backup.timer
systemctl list-timers findaline-backup.timer
```

`journalctl -u findaline-backup` shows each run. The same `OnFailure=` line fits any other unit
of yours. The second `EnvironmentFile=` (its `-`: optional) gives `backup.sh` the ping URL of the
monitoring (section 15); the backup check of healthchecks.io also reports a backup that does not
run at all, which `OnFailure=` cannot. (With cron instead: `30 3 * * * root set -a;
. /etc/findaline-backup.env; /srv/find-a-line-webui/deploy/backup.sh` in
`/etc/cron.d/findaline-backup`; cron mails a failed run's output to root only if the host can
send mail.)

**Test a restore** (once now, then every few months):

```sh
sudo bash -c 'set -a; . /etc/findaline-backup.env; restic snapshots; restic restore latest --target /tmp/findaline-restore'
sudo find /tmp/findaline-restore/var/backups/findaline -name '*.sqlite' -exec sh -c 'echo "$1: $(sqlite3 "$1" "PRAGMA integrity_check")"' _ {} \;
sudo ls /tmp/findaline-restore/var/lib/docker/volumes/findaline_data/_data/runs | head
```

Each database must say `ok`, and `runs` must list the runs.

**Restore for real** (the site stops meanwhile):

```sh
cd /srv/find-a-line-webui
docker compose stop
V=/var/lib/docker/volumes/findaline_data/_data
A=/var/lib/docker/volumes/findaline_accounts/_data
R=/tmp/findaline-restore
B=$R/var/backups/findaline
sudo rm -f $V/jobs.sqlite* $V/audit.sqlite* $A/accounts.sqlite*   # with their -wal/-shm
sudo cp $B/data/jobs.sqlite $B/data/audit.sqlite $V/
sudo cp $B/accounts/accounts.sqlite $A/
sudo mkdir -p $V/cache/osm
sudo rm -f $V/cache/osm/nominatim.sqlite*
sudo cp $B/data/cache/osm/nominatim.sqlite $V/cache/osm/
sudo cp -n $B/data/cache/LAYOUT $V/cache/
sudo rsync -a $R$V/runs/ $V/runs/
sudo chown -R 10001:10001 $V $A
sudo chmod 644 $V/*.sqlite $V/cache/osm/nominatim.sqlite $A/accounts.sqlite
docker compose up -d
```

(Paths of a Docker root other than `/var/lib/docker`: `docker volume inspect findaline_data
--format '{{.Mountpoint}}'`.)

Remove the old `-wal`/`-shm` files before copying a database in: SQLite would apply them to the
restored file.


## 12. Checks after start-up
From a computer outside the server, on a network whose address is not in `ignoreip` where it says
so (section 5).

1. **Headers**, once each, with HSTS:
   ```sh
   curl -sS -o /dev/null -D - https://findaline.example.org/
   ```
   `HTTP/2 200`, one each of `content-security-policy`, `x-frame-options: DENY`,
   `referrer-policy`, `x-content-type-options`, `permissions-policy`, `cross-origin-opener-policy`,
   `cross-origin-resource-policy`, `strict-transport-security: max-age=63072000`, and `server: nginx`
   without a version. (Use GET as above: the app answers `HEAD /` with 405.) Then
   `https://securityheaders.com` and SSL Labs (grade A expected).
2. **gzip**:
   ```sh
   curl -sS -o /dev/null -D - -H 'Accept-Encoding: gzip' https://findaline.example.org/app/app.js | grep -i content-encoding
   ```
   says `content-encoding: gzip`.
3. **The masked log**: open a share link (*Runs*, *share link*), then
   `sudo tail -n 5 /var/log/nginx/findaline.access.log` shows `GET /s/<token>/map.html`, never the
   token.
4. **The event stream arrives live**: start a search and watch its progress move in *Queue*
   without reloading; or copy the value of the cookie `__Host-findaline` from the browser's
   developer tools and
   `curl -sN -H 'Cookie: __Host-findaline=<value>' https://findaline.example.org/api/events`
   prints `: ping` every 15 seconds.
5. **Rate limits and the jail** (from an address not in `ignoreip`):
   ```sh
   seq 400 | xargs -P 16 -I{} curl -s -o /dev/null -w '%{http_code}\n' https://findaline.example.org/api/schema | sort | uniq -c
   ```
   about 200 answers `401`, the rest `429`; `sudo fail2ban-client status findaline` then lists the
   address as banned, and the site no longer answers it for an hour (SSH still does). Unban:
   `sudo fail2ban-client set findaline unbanip <address>`.
6. **Memory**: start a search as large as the limits allow (an area of 200 km² at 1 m) and watch
   `docker stats findaline-worker-1`; afterwards
   `docker inspect -f '{{.State.OOMKilled}}' findaline-worker-1` says `false` and the search
   finished (the search sizes its tiles from the container's memory limit).
7. **Sign-in** with the real GitHub app (and Google, Microsoft): the account of an administrator lands in
   the app, another one on *waiting for approval*; approve it in *Admin* (with `FINDALINE_SIGNUP=open` it lands
   in the app at once, and the sign-in page does not mention a wait).
8. **The firewall test** of section 2, and a **restore test** of section 11.
9. **The monitoring**: the checks of section 15.
10. **The visitors' real addresses**: open the site from a phone on mobile data, look up the
   phone's public address (a "what is my IP" page), then
   `sudo tail -n 5 /var/log/nginx/findaline.access.log`: the lines start with that address. The app
   sees the same address only if it trusts nginx: `FINDALINE_TRUSTED_PROXY` must be the gateway of
   the network `web` (section 14, *Everyone shares one rate limit*).

## 13. Updates
`sudo deploy/vps.sh update` does the steps below: it checks the CI of the new commits (GitHub's
check runs of the newest one; a private repository's are not readable without a token, so it
asks, and `--skip-ci` leaves the check out), pulls them, installs the files of `deploy/` again
where they changed (nginx reloaded, fail2ban restarted, the blocks of `ufw`'s files replaced and
`ufw` reloaded), installs the disk image's direct I/O unit when the server has the image (section
1, Disk), makes the file of every secret added since (empty, so its service or source is off; owned by its container's uid, mode 0400: secrets/README.md), builds the image, restarts the services, downloads the OpenStreetMap data not there yet
(section 9), converts the cached elevation tiles still in an older encoding (`cache_migrate`:
`findaline.py cache migrate` in the worker, see below), installs the weekly renewal of the USA's 1 m
index (below; the first `update` after it reached `main` installs and enables its timer), installs the
monitoring's units and
pulls and starts its containers (section 15; a failure there is listed at the end and leaves the
site running) and warns when the examples of the settings changed. By hand:

1. Check the CI first: the commit you are about to deploy must have passed GitHub Actions (tests
   on Linux and Windows, the audits and the Docker job, which also runs nginx and fail2ban with
   these files), on the repository's *Actions* page or `gh run list --limit 5`.
2. Then:
   ```sh
   cd /srv/find-a-line-webui
   git pull --ff-only
   # a secret added since: compose refuses to start without its file (made empty: not used)
   sudo bash -c '. deploy/vps.sh && secret_files'
   docker compose build --pull
   docker compose up -d
   docker compose ps
   docker compose logs --tail 30
   docker image prune -f
   ```
   A search running at that moment is stopped by the restart of the worker and marked
   interrupted (a large area resumes when it is run again, unless the update brought a new results
   version, `search.RESULTS_DIGESTS`: then it starts from the beginning). The monitoring (section 15):
   ```sh
   docker compose -f deploy/monitoring/compose.yaml pull
   docker compose -f deploy/monitoring/compose.yaml up -d --wait
   ```
3. Read the commit messages for changes to `deploy/` (`deploy/vps.sh update` installs them) (copy the nginx files again with the commands
   of section 4 from `SITE=` on, without the certificate, then `sudo nginx -t && sudo systemctl
   reload nginx`; the fail2ban files of section 5 and `sudo systemctl restart fail2ban`; the
   firewall files of section 2: restore the `.bak` copies and add the block and the rule again),
   to `findaline.env.example` and `.env.example` (new settings) and for migrations of stored data
   (they run automatically at start; each commit says so).

**The cache's tile encoding.** The elevation tiles in `cache/` are written as LERC_ZSTD within
5 mm since 2026-11-06 (deflate before). A search converts the older tiles it reads before it reads
them, so nothing has to be done by hand; `docker compose exec -T worker python findaline.py cache
migrate` converts all the others at once and so frees their disk space right away (`--dry-run`
only counts them; `cache status` says how many are left). It can run while the site is used and
be stopped at any tile; with nothing left it only reads the tiles' headers. `deploy/vps.sh update`
runs it after the services started; a failure is listed at the end and leaves the site running.

**The USA's 1 m index, every week what is older than 28 days.** USGS publishes new lidar projects all
the time, and the site caches the answers of its index per 0.25° tile, which a search never asks again
(data.md, "Keeping the cache up to date"). So `deploy/vps.sh` (`setup` and `update`) installs a timer:
`findaline-usa-renewal.timer` starts `findaline-usa-renewal.service` every Wednesday at 04:15 of the
server's clock (after the backup), plus a delay of up to 4 hours that systemd fixes per server
(`RandomizedDelaySec`, `FixedRandomDelay`: installations do not ask USGS at the same minute). The
service runs `findaline.py cache update usa` in the worker's container, as the script runs `cache
migrate`, and that asks only what is older than its interval:
- the list of the 1 m files USGS's index does not list, and every cached 1 m answer, after 28 days
  (one request per answer): what the timer itself renewed is renewed again at its fifth run, 35 days
  later, and what a search cached mid-week or a run by hand renewed at the first run after its 28 days
  (so 28 to 35 days); a failed run is tried again a week later; the cached answers of the lidar surveys' own
  DEMs (OPR) and USGS's table of surveys (WESM) after the same 28 days; Alaska's IfSAR answers after 180 days;
- the USA's tiles of the 10 m DEM (1/3 arc-second) and of the orthophoto after 2 years, and tiles
  recorded as missing (where a service had no data) after 90 days;
- the blocks of the 1 m DEM whose files changed are read again and the older ones deleted; cached OPR blocks
  under full 1 m blocks are deleted (docs/usa-data.md, "OPR in `usa`'s terrain: the stack").

On a site that never searched the USA it prints one line and asks nothing. Nothing runs at install:
the first run is the timer's first elapse after it (the next Wednesday, with the delay), and where US
1 m answers are cached it makes the whole list then (about 1,700 requests, 0.7 GB, 10 minutes: a site
has no cached list, and the copy shipped with the code does not count). A week missed while the server
was off is caught up once after the next boot, at the boot plus the same fixed delay (`Persistent=true`).
- It runs beside the searches: it is another process in the worker's container (its memory and cores
  count toward `WORKER_MEMORY` and `WORKER_CPUS`; it takes none of the worker's slots), shares the
  data servers' download slots with the searches' downloads (`cache/locks/hosts`), and replaces an
  answer or the list in one move under the tile's lock: a search reads the old or the new one, and
  one asking USGS for a tile the renewal holds waits for that one request. Like a second search over
  the same area, it may delete a block another search listed a moment earlier (docs/known-bugs.md,
  "a reader can find its block pruned").
- Memory: the listing peaks at about 0.3-0.4 GiB (estimated from its data structures, not measured
  on a real listing), and reading changed blocks again costs what a download process does; none of it
  is reserved in the worker's limit. With one compute slot a search started while it runs sizes itself
  from the memory free then (with several, each slot's share leaves room for the download slots only);
  only a search whose lines grow near `WORKER_MEMORY` could meet the limit, and then the kernel ends the
  largest process, that search's phase.
- One run at a time: systemd never starts a second run of a service still running. A run is bounded
  to 6 hours inside the container (`timeout`) and by systemd 10 minutes later; a run stopped or ended
  by systemd's bound alone leaves its process running in the container (seen with Docker Desktop's
  client on Windows), so the bound inside is the one that ends it.
- A run fails when the command ends with an error: the list could not be made or USGS refused it
  (the cached list stays in use; the cache waits a day before any process tries again, and the timer's
  next try is the next week), an answer could not be asked (its cached one stays), or the worker is not
  running (one line: `service "worker" is not running`). The site goes on as before. What a person
  sees: `deploy/vps.sh check` (daily, by `findaline-check.timer`) prints `FAIL:
  findaline-usa-renewal.service: its last run failed` until a run succeeds, which reaches Grafana's
  alert D3 on every host; with `notify-failure@.service` (section 11) the failed run also sends its
  message to the ntfy topic at once. Grafana's D1 watches the timer (failed or not loaded), not the runs.

```sh
systemctl list-timers findaline-usa-renewal.timer          # the next run and the last
journalctl -u findaline-usa-renewal -n 30                  # what the last runs printed
sudo systemctl start findaline-usa-renewal.service         # a run now (waits until it ends)
docker compose exec -T worker python findaline.py cache status usa   # the list's age and what is due
```

Another day or hour on one server: `sudo systemctl edit findaline-usa-renewal.timer` with
`[Timer]`, an empty `OnCalendar=` and the new one (e.g. `OnCalendar=Sun *-*-* 02:00`): the drop-in
stays when `update` writes the unit again. For every installation: `USA_RENEWAL_CALENDAR` of
`deploy/vps.sh`. Off: `sudo systemctl disable --now findaline-usa-renewal.timer` (later updates leave
it off, `deploy/vps.sh check` notes it; `update` enables the timer only at its first install, which
ends with `/var/lib/findaline-monitoring/usa-renewal.enabled`); on again: `sudo systemctl enable --now
findaline-usa-renewal.timer`. A timer or service the operator masked (`systemctl mask`) is left alone
by `update` and noted by `check`. A timer that was only stopped (`systemctl stop`) and is still enabled is
started again by `update`, as a reboot would start it: to keep it off, disable it.

**Old runs: removed in two deploys** (store wave 4, docs/line-volume/spec-store.md section 2; the user's word of
2026-11-14, "old runs removed - both on server and on this pc"). Since the first deploy a new run keeps its lines
only in its store (`lines.arrow`, `profiles.arrow`, with `map.html`, `ATTRIBUTION.txt`, `run.json`), and the page
still reads the `data.js` of the runs saved before, so every run opens. The old runs (every run without a store of
the current format with the result view's columns) are then removed **only on the user's word, after the user has
seen the list**; `deploy/vps.sh update` never removes a run:
```sh
docker compose exec -T worker python findaline.py runs remove-old --dry-run   # the list: deletes nothing
docker compose exec -T worker python findaline.py runs remove-old --yes       # on the user's word
```
The list names each old run by its id, its time, its lines, its size, its owner's user id (never a name or an
e-mail), whether it is shared or a demo and how many favourite lines point into it, with the totals. `--yes`
deletes those folders with their rows (their share links and demo marks go with them) and their favourite lines;
the searches that saved them leave their owners' list on Home (an administrator still sees them, marked); jobs,
reports, folders of favourites, quotas and the cache stay. A user who wants to keep favourite lines saves them first
with *Export for the trip*. Then the **demo** is made again: an administrator runs the demo search with the new code
and marks its run (`POST /api/runs/<id>/demo`, the admin page), since the sign-in page shows no demo until then.
Only after the removal on this server does the **second deploy** (store wave 4's item 5: the page without the
reader of `data.js`, `web.RUN_FILES` without the text files) come here; until then old runs must stay readable. Its
update is the usual `deploy/vps.sh update` once `main` holds it, and nothing more: no data changes, and a run of
before left on the server (one the removal skipped: a file held, a store it could not read) shows on its map that its
data could not be loaded, and its share link the same; run `runs remove-old --dry-run` again to list it.

**Moving the checkout** (e.g. after the repository was renamed): stop the services
(`docker compose down`, the volumes stay), move the folder, point `git remote set-url origin` at
the new address and run `sudo deploy/vps.sh setup` from the new place: it writes the backup's unit
(`ExecStart` names the path of `backup.sh`) and the USA's weekly renewal (it names the checkout's
`compose.yaml`) again and starts the services; a backup run by cron
instead (section 11) needs its line in `/etc/cron.d/findaline-backup` changed by hand. Docker's
project (`name: findaline` in compose.yaml), its volumes and the other files in `/etc` do not
depend on the folder's name.

## 14. Troubleshooting
- **502 Bad Gateway**: the web service is not running or does not answer on `127.0.0.1:8765`.
  `docker compose ps` (healthy?), `curl -s -o /dev/null -w '%{http_code}\n' -H "Host: $SITE"
  http://127.0.0.1:8765/` on the host (must say 200), `sudo tail /var/log/nginx/findaline.error.log`.
  With `WEB_PORT` in `.env`, the upstream of `findaline-http.conf` must name the same port.
- **400 Bad Request ("Invalid host header")**: the address in the browser is not the host of
  `FINDALINE_PUBLIC_URL`.
- **`nginx -t`: `unknown log format "findaline"`** or **`no "ssl_certificate" is defined`**:
  `conf.d/findaline-http.conf` is missing, or the site of port 443 was enabled before the
  certificate existed (`sudo certbot certificates`). **`"..." directive is duplicate`**: a
  directive that Ubuntu's `nginx.conf` sets in its `http` block (`server_tokens`, `ssl_protocols`,
  `gzip`) was added to `conf.d/`; set it per server.
- **certbot fails** (`Timeout during connect`, `unauthorized`): the A record does not point at the
  server yet (`dig +short A $SITE`), port 80 is closed (`ufw`, the provider's firewall), or
  `findaline-acme` is not enabled (`curl http://$SITE/.well-known/acme-challenge/x` must say 404
  from nginx, not time out).
- **Everyone shares one rate limit, or sign-in refuses with "too many sign-in attempts"**: the
  app does not believe nginx's `X-Forwarded-For`. `FINDALINE_TRUSTED_PROXY` must be the gateway of
  the network `web`: `docker network inspect findaline_web --format '{{(index .IPAM.Config 0).Gateway}}'`
  says `172.30.0.1` (a network created by an older compose.yaml keeps its old subnet: `docker
  compose down` and `up -d` create it again), then `docker compose up -d`.
- **Sign-in fails with `redirect_uri_mismatch` / "The redirect_uri is not associated with this
  application"**: the callback in the provider's settings differs from
  `https://findaline.example.org/auth/<provider>` (scheme, host, no trailing slash).
- **`--public needs these settings`** in `docker compose logs web`: a setting or secret is
  missing or wrong (the message names it); **`Permission denied`** on a secret: its owner
  (section 8).
- **The page says the worker is not running**: `docker compose logs worker`.
- **Progress appears only after reloading the page**: something buffers `/api/events`: another
  proxy in front of nginx (Cloudflare), or a changed location in `findaline.conf`.
- **Searches fail with DNS or connection errors**: the firewall (section 2): DNS to the provider's
  resolver while `CONTAINER_DNS_1` is that resolver, or a public resolver blocked by the provider.
  `docker compose exec worker python -c "import socket; print(socket.gethostbyname('nominatim.openstreetmap.org'))"`.
- **`deploy/vps.sh check`: the loop device of the disk image without direct I/O, or its unit
  missing** (section 1, Disk): `losetup -l -O NAME,BACK-FILE,DIO` lists the image's devices with
  `DIO`, `systemctl status findaline-disk-direct-io.service` the unit (failed: `journalctl -u
  findaline-disk-direct-io.service`). The FAIL names the line that fixes it: `sudo deploy/vps.sh
  update` when the unit is missing or not enabled, else `sudo systemctl restart
  findaline-disk-direct-io.service`; that also covers a unit still active after the file system
  was unmounted and mounted again by hand, whose new device has no direct I/O (`systemctl start`
  does nothing then). By hand, until the next reboot: `sudo losetup --direct-io=on /dev/loopN`
  for each device (it writes the device's unwritten pages first: best while no search runs). To
  undo: the same with `--direct-io=off`, and `sudo systemctl disable
  findaline-disk-direct-io.service` (a later `update` enables it again; to keep it off, remove
  the unit's file and `sudo systemctl mask findaline-disk-direct-io.service`).
- **A search ends as killed, `OOMKilled` true**: raise `WORKER_MEMORY` in `.env` (and
  `docker compose up -d`), lower `WORKER_COMPUTE_SLOTS`, or lower the limits of searches.
- **You banned yourself**: over SSH, `sudo fail2ban-client set findaline unbanip <address>`; then
  `ignoreip` (section 5).
- **`no Docker volume findaline_...` in the backup**: the volumes are named after the folder of
  compose.yaml's project (`name: findaline`); `docker volume ls` lists them, and
  `FINDALINE_DATA_VOLUME`/`FINDALINE_ACCOUNTS_VOLUME` in `/etc/findaline-backup.env` name others.
  **`Unable to find image 'findaline:local'`**: the site was never built on this host
  (section 9), or `FINDALINE_IMAGE` names another image.

## 15. Monitoring
What is watched, why and with which thresholds is planned in [monitoring.md](monitoring.md): the
server (CPU, memory, disks), the containers, nginx's requests and the certificate, the systemd
units, fail2ban, the backup, the site seen from outside, the application (its queue, searches,
outside services, routes, housekeeping and coverage), SSH logins and the logs of `web`, `worker`
and nginx's error log. Alerts arrive as push messages through a secret [ntfy](https://ntfy.sh)
topic, the channel of a failed backup (section 11). Nothing new is open to the internet:
everything listens on the host's loopback. Telegraf also asks the project's data server (section 17)
for its list of datasets every minute and reads its certificate (rows C7 and C8: an alert after 45 minutes
without a good answer, and below 14 days).

| Part | Where | What it does |
| --- | --- | --- |
| Telegraf | the host: `telegraf.service` of InfluxData's package (the version and sha256 pinned in `deploy/vps.sh`), our configuration in `/etc/telegraf/telegraf.conf` (from `deploy/monitoring/telegraf.conf`) and the sandbox of `/etc/systemd/system/telegraf.service.d/findaline.conf` | Reads the host, the containers, nginx, the certificate and the files below (see the next row); runs as the package's user `telegraf` in the group `adm` (nginx's logs), without capabilities, with the file system read-only and `/home` hidden. Its own messages: `journalctl -u telegraf`. |
| VictoriaMetrics, VictoriaLogs, Grafana, a Docker socket proxy | compose project `findaline-monitoring` (`deploy/monitoring/compose.yaml`); VictoriaMetrics on `127.0.0.1:8428`, VictoriaLogs on `127.0.0.1:9428`, Grafana on `127.0.0.1:3000`, the proxy on `127.0.0.1:2375` | Telegraf reads the host, the containers (through the proxy: a few GET requests only, and the output of `web` and `worker`), nginx, the certificate and the files below every 30 s or 5 min into VictoriaMetrics, which keeps the samples without a time limit (about 1–2 GB a year, in a volume on Docker's data root), and the log lines into VictoriaLogs (30 days, its own volume); Grafana shows them (dashboards *VPS*, *Site*, *Find-a-Line* and *Logs*) and sends its alerts to the ntfy topic. Their network is the bridge `br-fal-mon` (section 2). |
| The logs | VictoriaLogs; dashboard *Logs* | The lines of `web` and `worker` (their stdout and stderr, from Docker's logs) and of `findaline.error.log` (section 4), each with its source, container, stream and a level (error, warning, info) that Telegraf derives from the line. Before a line is stored Telegraf masks every IPv4 and IPv6 address (`client: <address>`), the token of a share link (`/s/<token>`) and the query of a sign-in's callback (`/auth/...?<query>`), as the access log does; a line may still name the place of a search (the privacy page says so). Deleted after 30 days (`-retentionPeriod=30d`); Docker's own copy of the containers' output is rotated at 50 MB (compose.yaml). Grafana reads them with VictoriaMetrics' logs data source plugin, which `deploy/vps.sh` puts in `/var/lib/findaline-grafana-plugins` (a version and a sha256 pinned in the script; Grafana itself fetches nothing). |
| The SSH login notice | `/usr/local/sbin/findaline-ssh-login` (from `deploy/monitoring/ssh-login.sh`), one line at the end of `/etc/pam.d/sshd` | Every successful SSH login sends "SSH login: <user> from <address> on <server>" to the ntfy topic of `secrets/ntfy_url` (in the background, 5 s at most) and counts the login in `/var/lib/findaline-monitoring/ssh.json` (the last time and the total; no user or address), which the dashboard *Site* shows. `session optional pam_exec.so quiet ...`: when the script fails, is missing or ntfy cannot be reached, the login goes on as before. |
| nginx | `/var/log/nginx/findaline.metrics.log`; `http://127.0.0.1:8081/nginx_status` | A second access log of the site, one JSON line per request without any address (section 4); nginx's connection counts (`stub_status`) on the loopback only. |
| `findaline-facts.timer` | the host, as root, every 5 minutes | `deploy/monitoring/facts.sh`: fail2ban's counts per jail (never the addresses), the holes of the disk image (section 1), the pending updates (and those of the security pocket) into `/var/lib/findaline-monitoring/facts.json`. |
| `findaline-check.timer` | the host, as root, daily at 06:00 (± 15 min) | `deploy/vps.sh check` (sections 2, 12, 13, 15); the numbers of its ok and FAIL lines into `check.json` there. Its output is in `journalctl -u findaline-check`. |
| The application's metrics | `web` (`findaline.py web --public --metrics-port 8766`, the default), published on `127.0.0.1:8766` (`METRICS_PORT` in `.env`; Telegraf's URL in `deploy/monitoring/telegraf.conf` stays 8766, so change both or neither) | `metrics.py`: the queue and the worker, finished jobs by result and error, the times of their phases, the quick lane, accounts by status and by the country of their time zone, sessions, audit events and refusals of the last hour, reports, runs, favourites, the cache by folder (measured by the worker's housekeeping every 6 hours into `work/cache-sizes.json` of the data volume), the free disk, the searched km² and searches by country. Aggregates only: no user ids, addresses, titles or paths. Telegraf reads `http://127.0.0.1:8766/metrics` every 30 s for the dashboard *Find-a-Line* and its alert rules. nginx never proxies to it: on the site's port `/metrics` is a 404. |
| `findaline-backup.service` | the host (section 11) | `backup.sh` writes `backup.json` there after every run and pings the backup check of healthchecks.io. |
| `findaline-heartbeat.timer` | the host, every minute, as a throwaway user | `deploy/monitoring/heartbeat.sh`: `https://<site>/` through nginx on the host (its certificate checked) and, when it answers 200, a ping of the heartbeat check of healthchecks.io. |
| [healthchecks.io](https://healthchecks.io) | outside | Reports a missing ping to the ntfy topic: the server, nginx or the site down, or the backup not run; Grafana on the same server could not report its own loss. |

**What `deploy/vps.sh` does** (step *Monitoring* of `setup` and `update`): creates
`/var/lib/findaline-monitoring` (0755) and `/etc/findaline-monitoring.env` (root, 0600) with
`HEARTBEAT_URL=` and `BACKUP_PING_URL=` (empty: not configured, listed among the TODOs at the end;
`setup` in a terminal asks for them); writes `secrets/grafana_admin_password` (random) and creates
`secrets/ntfy_url` (`setup` in a terminal asks for the topic's URL), both owned by Grafana's user
(uid 472, mode 0400); installs the units of `deploy/monitoring/systemd/` with the checkout's path
into `/etc/systemd/system`, enables the three timers and runs the facts once; installs the SSH
login notice (the script with the checkout's path, root's, 0755, and its line in
`/etc/pam.d/sshd`, added once); writes `deploy/monitoring/.env` (`DOCKER_GID`: the group of
Docker's socket); downloads Grafana's logs plugin from Grafana's
catalogue when `/var/lib/findaline-grafana-plugins` does not hold the pinned version, checks its
sha256 and unpacks it there (Grafana restarted after the containers are up); then `docker compose
-f deploy/monitoring/compose.yaml pull` and `up -d --wait --remove-orphans` (a Telegraf container
of before goes); then Telegraf (`telegraf_install`): InfluxData's package of the pinned version
from `dl.influxdata.com` when it is not installed, checked against its sha256 and installed with
`dpkg -i` (an `apt upgrade` does not touch it: no repository), the configuration and the drop-in
written, Telegraf restarted when any of them changed. To update Telegraf: `TELEGRAF_VERSION` and
the sha256 of each architecture in `deploy/vps.sh`, then `update`. Every part
is left as it is when it is already so. A failure of the monitoring's containers is listed at the
end and leaves the site running. The backup's unit (section 11) gets
`EnvironmentFile=-/etc/findaline-monitoring.env`.

**The ntfy topic.** Pick a topic name nobody can guess (it is the only protection of a topic on
ntfy.sh; or use your own ntfy server) and subscribe to it in ntfy's app on your phone; the topic
of `notify-failure@.service` (section 11) is fine. Its whole URL goes into `secrets/ntfy_url`
(`setup` asks for it), one line ending in LF, and Grafana reads it when it starts (until then
alerts go nowhere):

```sh
cd /srv/find-a-line-webui
echo 'https://ntfy.sh/<your secret topic>' | sudo tee secrets/ntfy_url >/dev/null
sudo chown 472:472 secrets/ntfy_url && sudo chmod 400 secrets/ntfy_url
docker compose -f deploy/monitoring/compose.yaml up -d --force-recreate grafana
```

**healthchecks.io.** Sign up (the free plan is enough), then in *Integrations* add *ntfy* with the
same topic URL, and create two checks, each sending to that integration:
- **heartbeat**: period 1 minute, grace 5 minutes (a missing ping is reported after about 6
  minutes: the server, nginx or the site down, or the timer stopped);
- **backup**: period 1 day, grace 3 hours (the backup starts between 03:30 and 04:00; a failed one
  pings its `/fail` address and is reported at once).

Copy each check's ping URL (`https://hc-ping.com/<uuid>`) into `/etc/findaline-monitoring.env`
(`setup` asks for them; the units read the file at every start, so nothing needs a restart):

```sh
sudo nano /etc/findaline-monitoring.env
#   HEARTBEAT_URL=https://hc-ping.com/<uuid of the heartbeat check>
#   BACKUP_PING_URL=https://hc-ping.com/<uuid of the backup check>
sudo systemctl start findaline-heartbeat.service    # the check turns green
```

**Grafana** through an SSH tunnel, from your computer:

```sh
ssh -L 3000:127.0.0.1:3000 you@findaline.example.org
```

then open `http://localhost:3000` and sign in as `admin` with the password of
`sudo cat /srv/find-a-line-webui/secrets/grafana_admin_password`. The home page is the dashboard
*Overview*: a tile for every alerting row (red needs attention; a click opens its dashboard: VPS,
Site, Searches, Use, Data and computing, Logs, all in the folder *Find-a-Line*) and the alerts
firing (docs/monitoring.md, "Dashboards"). Its dashboards, alert rules and
contact point come from `deploy/monitoring/grafana/` in the checkout (changes made in Grafana's
interface to them are not kept). The password counts when Grafana makes its database (the first
start); to change it later: `docker compose -f deploy/monitoring/compose.yaml exec grafana grafana
cli admin reset-admin-password <new>`. A test message: *Alerting*, *Contact points*, *Test*.

**Check it** (also part of `sudo deploy/vps.sh check`: VictoriaMetrics, VictoriaLogs, Grafana and
`stub_status` answer, the timers are active, `facts.json` is younger than 15 minutes, the
heartbeat's URL is set, the SSH login notice is installed and up to date, Grafana's plugin and
Telegraf are the pinned versions, Telegraf runs and its samples of the last 2 minutes are in
VictoriaMetrics):

```sh
cd /srv/find-a-line-webui
docker compose -f deploy/monitoring/compose.yaml ps        # all healthy
systemctl status telegraf --no-pager                       # active (running)
systemd-analyze security telegraf | tail -n 1              # its sandbox's rating
systemctl list-timers 'findaline-*'
cat /var/lib/findaline-monitoring/facts.json /var/lib/findaline-monitoring/check.json
cat /var/lib/findaline-monitoring/backup.json             # after the first backup
sudo tail -n 3 /var/log/nginx/findaline.metrics.log       # JSON, no addresses
curl -s http://127.0.0.1:8081/nginx_status
curl -s http://127.0.0.1:8766/metrics | grep -E '^findaline_(build_info|workers_alive|jobs)'  # the app's
journalctl -u findaline-heartbeat -n 5                     # nothing: each minute's run was fine
cat /var/lib/findaline-monitoring/ssh.json                 # after your next SSH login (ntfy got a message)
curl -s http://127.0.0.1:9428/select/logsql/query -d 'query=source:nginx' -d limit=3   # no addresses
```

**The logs** are best read in Grafana (dashboard *Logs*: by source, level and a word; or *Explore*
with the data source *VictoriaLogs* and [LogsQL](https://docs.victoriametrics.com/victorialogs/logsql/),
e.g. `source:worker level:error`, `"internal error, ref"`), or on the server with `curl` as above.
The application's tracebacks are one line each; a reference that a user reports ("internal
error, ref <id>") finds its lines with that id.

To see an alert arrive: `curl -fsS https://hc-ping.com/<uuid of the heartbeat check>/fail` (the
check turns red and ntfy gets the message; the next minute's ping makes it green again).

The four containers and Telegraf may take about 2.3 GB of memory together (their limits; Grafana's 1.25 GB): `WORKER_MEMORY` in `.env`
(section 8) must leave that room. To stop the monitoring without touching the site:
`docker compose -f deploy/monitoring/compose.yaml down` (the samples and logs stay in their
volumes) and `sudo systemctl disable --now telegraf findaline-facts.timer findaline-check.timer
findaline-heartbeat.timer`; the SSH login notice stops when its line is removed from
`/etc/pam.d/sshd` (`setup` and `update` add it again).

## 16. Our own datasets: the data server and a local copy
Our own tiles of six sources: Slovakia (`slovakia/`, `tools/sk_tiles.py`), Madeira (`madeira/dtm/2m`),
Valle d'Aosta (`aosta/dtm/2m`) and, since batch 6, Madeira's other island groups: Porto Santo
(`porto-santo/dtm/5m`), the Desertas (`desertas/dtm/5m`) and the Selvagens (`selvagens/dtm/5m`).
All but Slovakia's are cut by `tools/mirror_tiles.py`: Madeira and Valle d'Aosta from one file each
(about 0.33 and 1.46 GB, 2026-11-15), the three islets from DROTe's 5 m ZIP (3.5 MB of tiles
and indexes in all, final and verified, 2026-11-16). The worker takes a dataset from the first place that
holds it: the folder of `FINDALINE_MIRROR` (compose.yaml sets `/mirror`, the folder that
`FINDALINE_MIRROR_DIR` in `.env` mounts read-only, section 10), then the project's data server
(section 17), which serves a dataset once it is published there (`tools/mirror_publish.py`, only a
dataset with its approved row in `PUBLISHABLE`: all seven have one). A local
copy keeps the mirror's layout; copy the folders you want next to `slovakia/` and make them
readable as in section 10.

What the cutting tool leaves: in a product's folder (`<dataset>/<product>/<res>m/`) the tiles,
`index.json`, `inputs.jsonl` (the rasters the cut read) and, once `verify` ran, `verify.json`;
the dataset's card `README.md` beside its products. A product's folder appears only when the
product is cut whole (the tool cuts in a staging folder and renames it in one step), so a
dataset's folder is ready to copy as it is. `.locks/` and `.staging/` at the mirror's root are the
tool's own folders, not datasets: never copy them. To cut on another machine, run the tool in a
container of the project's image with the clone's `tools/` mounted (`.dockerignore` keeps it out
of the image; the tool's docstring has the command); the image has no 7-Zip, which a Deflate64
ZIP would need.

When no folder holds the dataset, the first planning of a search reads the data server's list of
published datasets (`/v1/datasets.json`, kept 300 s). A dataset the list does not name (one not yet
published: none once the six are, a dataset cut later until it is) is unavailable, as without
a data server: "<layer>: <product's folder>
is not published on the data server at mirror.findaline.lukawski.org, and no local copy is set up"; a
source named with `--source` is refused with that text, and `sources check` shows it with that note,
not as a failure. No list (no answer, a 5xx, a 404 of the list, a list that cannot be read) makes
the source unavailable too ("... does not answer (...)"). Either way `--source auto` takes the next
available source of the place: Valle d'Aosta TINITALY (10 m), Madeira and Slovakia `europe` (30 m),
Porto Santo, the Desertas and the Selvagens Madeira's source when its dataset is available (listed,
or in the local copy), else `europe`. That is the catalogue's order (Madeira's source covers their
region and follows them): its tiles do not reach the islets, so the gap filling (`europe`) fills
the area, and the run names Madeira's source. Later phases of the same
search keep the source chosen at its start and fail if a tile still missing cannot be downloaded
(running it again resumes from the cache). On 2026-11-15 the VPS's local copy holds `slovakia/`
only. The regression entries R80, R81, R86-R88 and R99 are skipped without their folders (`needs_path`)
unless `tests/regression.py --mirror-url` names a data server.

The public site reads the mirror's datasets through the data server once they are published there
(the rollout: docs/mirror-hosting/spec.md, section 11): all six, the islets after Madeira. A dataset
cut later needs its `PUBLISHABLE` row with the user's approval first. Portugal's is to be fetched and cut on the
user's server (not built yet); Wallonia's was fetched there and is cut on the PC that holds the master at its own
0.5 m (2026-11-26), its row approved 2026-11-22 (at 0.5 m 2026-11-26) (docs/new-sources-6/spec.md, section 2). Hong Kong
(`hong_kong`) is read from its provider and never a mirror dataset on today's terms (a copy needs
CEDD's written yes).

## 17. The project's data server (the mirror machine)
The tiles of section 16 are served by a data server of the project at
`https://mirror.findaline.lukawski.org`, on the home server, not on the VPS: a compose project of
its own behind the home server's SWAG, and a second one, the SFTP door the PC publishes through
(docs/mirror-hosting/spec.md). How to install it, attach SWAG to its network, add its name to
SWAG's certificate in a planned stop, set up the door and check it all: `deploy/mirror/README.md`.
Publishing a dataset from the PC that holds the master: `tools/mirror_publish.py` (`deploy/mirror/README.md`,
"Publishing"). A first publish of a dataset leaves "directory not found" lines in
rclone's log (`--log`): the tool checks folders before it makes them; they are no fault. The VPS
watches it (section 15: C7 when it gives no good answer for 45
minutes, C8 for its certificate); its request log holds the addresses of the installations that
download, for at most 14 days (data.md's privacy note). Set the data server up and see it answer
before the VPS gets the update whose Telegraf checks it: otherwise "Mirror down" pages after its
45 minutes (the rollout's order, docs/mirror-hosting/spec.md section 11).

**The monthly item** (nothing reminds of it):
1. The base images: the file server's (`deploy/mirror/Dockerfile`, `ARG NGINX_IMAGE`) and the
   door's (`deploy/mirror/publish/Dockerfile`, `ARG ALPINE_IMAGE`) are pinned by digest, so they
   get no automatic updates. Check each for a newer digest, change it in the repository with the
   test images that go with it (`.claude/rules/deploy.md`), let CI's workflow `mirror`
   (`.github/workflows/mirror.yml`) pass, then
   rebuild on the home server (`deploy/mirror/README.md`, "Updating").
2. On the PC, with the rclone config file that holds the remote (`<file>`: deploy/mirror/README.md,
   "The rclone remote on the PC"):
   `python tools/mirror_publish.py stats --config <file> --from findaline-mirror:/mirror/logs`
   (requests and bytes per day and dataset, refusals per limit, client versions; no address) and
   `python tools/mirror_publish.py clean --config <file> --to findaline-mirror:/mirror` (the trash
   of replaced datasets older than 7 days).
3. After every update of SWAG (and whenever C7 fires): attach SWAG to the mirror's network again
   (`docker network connect findaline-mirror_mirror swag`) and run the README's check (it prints
   `NOT ATTACHED` when the attachment is missing): a recreated SWAG container loses its second
   network. A scheduled job of the home server can do it instead (deploy/mirror/README.md, "SWAG").
