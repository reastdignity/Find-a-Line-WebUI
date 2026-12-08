"""tools/cdd_fetch.py, Spain: the name rule, the lists (a JNLP's request, an import), adopt, diff, plan, fetch and
check, against a fake CNIG of its own (the list's address and the file server). No test reaches CNIG: the module's
addresses are replaced by a dead one before every test, and the fake's by its own. The download id of the tests is
made up; a few real file names of CNIG's public products serve as examples."""

import datetime
import errno
import hashlib
import itertools
import json
import os
import re
import struct
import urllib.parse
import urllib.request

import pytest

from test_cdd_fetch import Fake, cf, nowhere, plenty_of_disk, tiff  # noqa: F401 (the autouse fixtures apply here)

REAL_LIST_URL, REAL_FILE_HOSTS, REAL_CODEBASE = cf.SPAIN_LIST_URL, cf.SPAIN_FILE_HOSTS, cf.SPAIN_CODEBASE
REAL_SCHEMES = {"https"}
CODE = "Zq7Lm2Xc9Kp4W"  # made up: letters and digits, too short and too mixed for the scrubber's token rule
MTIME = "Wed, 01 Oct 2025 10:00:00 GMT"

H30 = ["MDT50CM-ETRS89-H30-0458-2-8-COB3-V1.tif", "MDT50CM-ETRS89-H30-0458-2-7-COB3-V1.tif",
       "MDT50CM_ETRS89_H30_0459-1-1-COB3-V1.tif"]


class SpainFake(Fake):
    """CNIG as the tool meets it: GET /CentroDescargas/generarFichero.do?codLicencia=<id> answers `list_body` (or a
    fault: `list_action`), GET /ftp/.../<name> a file of `files` with Content-Length, Last-Modified, ETag and
    Content-Type image/tiff (faults by `actions[name]`: zeros, page, short, nolength, elsewhere, cookie, 500,
    stop). Every method is logged (HEAD, PUT, DELETE, OPTIONS, PATCH answer 404)."""

    def __init__(self):
        super().__init__()
        self.code = CODE
        self.list_body = b""
        self.list_action = "ok"
        self.files = {}
        fake = self
        for server in self.servers:
            methods = {"do_" + m: (lambda h, m=m: fake.handle(h, m)) for m in ("HEAD", "PUT", "DELETE", "OPTIONS",
                                                                                "PATCH")}
            server.RequestHandlerClass = type("AnyMethod", (server.RequestHandlerClass,), methods)

    def route(self, h, method, parts):
        path = parts.path
        if method == "GET" and path == "/CentroDescargas/generarFichero.do":
            code = dict(urllib.parse.parse_qsl(parts.query)).get("codLicencia")
            action, body = self.list_action, self.list_body
            if code != self.code:
                self.send(h, 404, ("no licence %s" % code).encode(), {"Content-Type": "text/plain"})
            elif action == "html":
                self.send(h, 200, ("<html><body>licence %s</body></html>" % code).encode(), {"Content-Type": "text/html"})
            elif action == "page":  # an HTML page said to be text
                self.send(h, 200, b"<!DOCTYPE html><html>error</html>", {"Content-Type": "text/plain"})
            elif action == "empty":
                self.send(h, 200, b"", {"Content-Type": "text/plain"})
            elif action == "short":
                self.send(h, 200, body[:len(body) // 2], {"Content-Type": "text/plain"}, length=len(body))
                h.close_connection = True
            elif action == "500":
                self.send(h, 500, ("error for licence %s" % code).encode(), {"Content-Type": "text/plain"})
            elif action == "429":
                self.send(h, 429, b"slow down", {"Content-Type": "text/plain", "Retry-After": "7"})
            elif action == "redirect":
                self.send(h, 302, headers={"Location": h.path})
            elif action == "down":
                h.close_connection = True
            elif action == "echo":  # a list that names the id itself
                self.send(h, 200, body + ("%s/ftp/MDT/x-%s.tif|0.01|1\r\n" % (self.base, code)).encode(),
                          {"Content-Type": "text/plain"})
            elif action == "cookie":  # the list with a session cookie set
                self.send(h, 200, body, {"Content-Type": "text/plain", "Set-Cookie": "JSESSIONID=list1; Path=/"})
            else:
                self.send(h, 200, body, {"Content-Type": "text/plain;charset=UTF-8"})
        elif method == "GET" and path.startswith("/ftp/"):
            name = path.rsplit("/", 1)[-1]
            body, action = self.files[name], self.next_action(name)
            headers = {"Content-Type": "image/tiff", "Last-Modified": MTIME,
                       "ETag": '"%s"' % hashlib.sha256(body).hexdigest()[:16]}
            if action == "zeros":
                self.send(h, 200, b"\x00" * len(body), headers)
            elif action == "page":  # an error page answered with 200
                self.send(h, 200, b"<!DOCTYPE html><html>maintenance</html>", {"Content-Type": "text/html"})
            elif action == "short":
                self.send(h, 200, body[:len(body) // 2], headers, length=len(body))
                h.close_connection = True
            elif action == "nolength":
                h.send_response(200)
                h.send_header("Content-Type", "image/tiff")
                h.end_headers()
                h.wfile.write(body)
                h.close_connection = True
            elif action == "elsewhere":
                self.send(h, 302, headers={"Location": self.other + path})
            elif action == "cookie":  # the file with a cookie set
                self.send(h, 200, body, dict(headers, **{"Set-Cookie": "served=%s; Path=/" % name[:8]}))
            elif action == "ok":
                self.send(h, 200, body, headers)
            else:
                self.serve_file(h, body, action)  # 500, stop ... as for Portugal's store
        else:
            super().route(h, method, parts)


@pytest.fixture(autouse=True)
def nowhere_in_spain(monkeypatch):
    """Every test: CNIG's addresses replaced by a dead one, with or without the fake."""
    monkeypatch.setattr(cf, "SPAIN_LIST_URL", "http://127.0.0.1:9/CentroDescargas/generarFichero.do")
    monkeypatch.setattr(cf, "SPAIN_FILE_HOSTS", {("http", "127.0.0.1:9")})


@pytest.fixture
def spain(monkeypatch):
    server = SpainFake()
    monkeypatch.setattr(cf, "SPAIN_LIST_URL", server.base + "/CentroDescargas/generarFichero.do")
    monkeypatch.setattr(cf, "SPAIN_FILE_HOSTS", {cf._host(server.base)})
    monkeypatch.setattr(cf, "REQUEST_PAUSE", 0)
    monkeypatch.setattr(cf, "CHUNK", 512)
    waits = []
    monkeypatch.setattr(cf, "_wait", lambda seconds: waits.append(seconds))
    server.waits = waits
    yield server
    server.close()
    cf.STOP.clear()


def run(out, *args):
    return cf.main([args[0], "--out", str(out), *args[1:]])


def add(fake, names, size=3000):
    for name in names:
        fake.files[name] = tiff(size, name)


def listing(fake, names, start=1000, sizes=None, folder="Huso30", ids=None):
    """A list answer naming `names` on the fake's file server: <URL>|<size text>|<number> (CNIG's number start + i,
    or ids[name])."""
    lines = []
    for i, name in enumerate(names):
        size = (sizes or {}).get(name) or "%.2f" % (len(fake.files.get(name, b"")) / 2 ** 20)
        lines.append("%s/ftp/MDT/%s/%s|%s|%d" % (fake.base, folder, name, size, (ids or {}).get(name, start + i)))
    return ("\r\n".join(lines) + "\r\n").encode()


def keep(tmp_path, out, data, taken, name="answer.txt"):
    path = tmp_path / ("in-" + taken.replace(":", "")) / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return run(out, "spain-lists", "--import", str(path), "--taken", taken)


def jnlp(folder, codebase=REAL_CODEBASE, code=CODE, extra=""):
    """A JNLP file of CNIG's client, named after its id (a path the tool must never print)."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ("%s.jnlp" % code)
    path.write_text('<?xml version="1.0" encoding="utf-8"?>\n<jnlp spec="1.0+" codebase="%s" href="x.jnlp">%s'
                    '<application-desc main-class="es.cnig.Descarga"><argument>es</argument><argument>%s</argument>'
                    '</application-desc></jnlp>' % (codebase, extra, code), encoding="utf-8")
    return path


def area(out):
    return out / "spain"


def rows(path):
    return [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]


def texts_of(folder):
    """{path below folder: text} of every file, and every path itself (names count too)."""
    found = {}
    for root, _, files in os.walk(folder):
        for name in files:
            path = os.path.join(root, name)
            with open(path, "rb") as f:
                found[os.path.relpath(path, folder)] = f.read().decode("utf-8", "replace")
    return found


def inventory_line(name, path, decode=None, sparse=0, failed=0, magic="tiff", sha=None, checked=4, checksum=0,
                   messages=(), **given):
    """A line of raster_inventory.py's format 1, version 2, built by hand; `decode` derived as the contract says
    unless given; `given` (header, error ...) replaces fields."""
    with open(path, "rb") as f:
        body = f.read()
    st = os.stat(path)
    if decode is None:
        decode = "failed" if failed or checksum else "sparse" if sparse else "ok"
    return dict({"v": 2, "name": name, "bytes": len(body),
                 "mtime": datetime.datetime.fromtimestamp(st.st_mtime, datetime.timezone.utc).strftime(
                     "%Y-%m-%dT%H:%M:%SZ"),
                 "magic": magic, "sha256": sha or hashlib.sha256(body).hexdigest(), "header": None,
                 "open_messages": list(messages),
                 "blocks": {"total": 4, "sparse": sparse, "failed": failed, "checked": checked, "checksum": checksum,
                            "zero": 0},
                 "values": {"min": 1.0, "max": 2.0, "valid_share": 1.0, "zero_share": 0.0},
                 "decode": decode, "error": "block 3: bad data" if decode == "failed" else None, "seconds": 0.1},
                **given)


def unread_line(name):
    return {"v": 2, "name": name, "bytes": None, "mtime": None, "magic": "unread", "sha256": None, "header": None,
            "open_messages": [], "blocks": None, "values": None, "decode": "skipped", "error": "locked",
            "seconds": 0.0}


def write_inventory(path, lines):
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return path


# the name rule

@pytest.mark.parametrize("name, product, zone, sheet, release", [
    ("MDT50CM-ETRS89-H29-0526-6-8-COB3-V1.tif", "mdt50", 29, "0526-6-8", 1),
    ("MDT50CM_REGCAN95_H28_1079-2-1-1-COB3-V1.tif", "mdt50", 28, "1079-2-1-1", 1),
    ("MDT50CM_REGCAN95_H28_1084-1_2-Bis-1-1-COB3-V1.tif", "mdt50", 28, "1084-1-2-BIS-1-1", 1),
    ("MDS50CM-ETRS89-H30_0458-2-8-COB3-V1.tif", "mds50", 30, "0458-2-8", 1),
    ("MDS50CM-REGCAN95-H28-1088-3_4-3-2-COB3-V1.tif", "mds50", 28, "1088-3-4-3-2", 1),
    ("MDS50CM-ETRS89-H29-0775B-8-5-COB3-V1.tif", "mds50", 29, "0775B-8-5", 1),
    ("MDT02-ETRS89-HU30-0914C-1-COB2.tif", "mdt02", 30, "0914C-1", None),
    ("MDT02_ETRS89_HU29_1033-1_extendida-COB2.tif", "mdt02", 29, "1033-1-EXTENDIDA", None),
    ("MDT02-ETRS89-HU30-1078-2_C-COB2.tif", "mdt02", 30, "1078-2-C", None),
    ("MDT02-REGCAN95-HU28-1096-3-4-COB2.tif", "mdt02", 28, "1096-3-4", None),
    ("MDS02_ETRS89_H30_PM-2_1053-4.tif", "mds02", 30, "1053-4", None),
    ("MDS02_REGCAN95_H28_PM-2_1084-1-2.tif", "mds02", 28, "1084-1-2", None),
    ("MDT50CM-REGCAN-H27-1105-2_1-2-COB3-V2.tif", "mdt50", 27, "1105-2-1-2", 2),  # the Canaries' V2
    ("MDT50CM-REGCAN-H28-1079-2_1-1-COB3-V2.tif", "mdt50", 28, "1079-2-1-1", 2),
    ("MDT02-WGS84-0961-3-COB2.tif", "mdt02", None, "0961-3", None),
    ("MDS02_WGS84_PM-2_0958-3.TIF", "mds02", None, "0958-3", None),
])
def test_the_name_rule_reads_cnigs_spellings(name, product, zone, sheet, release):
    found = cf.spain_name(name)
    assert (found["product"], found["zone"], found["sheet"], found["release"]) == (product, zone, sheet, release)
    assert found["collection"] == (None if zone is None else "%s-h%d" % (product, zone))
    assert found["folder"] == sheet[:3]
    assert cf.spain_name(name.upper()) == cf.spain_name(name.lower()) == found  # either case, the extension's too


def test_the_sheet_key_ignores_separators_and_case():
    v1 = cf.spain_name("MDT50CM_REGCAN95_H28_1084-1_2-Bis-1-1-COB3-V1.tif")
    for v2 in ("MDT50CM_REGCAN95_H28_1084-1_2-Bis-1-1-COB3-V2.tif", "MDT50CM-REGCAN-H28-1084-1_2-Bis-1-1-COB3-V2.tif", "mdt50cm-regcan95-h28-1084_1-2_BIS_1_1_cob3_v2.tif",
               "MDT50CM-REGCAN95-H28-1084-1-2-Bis-1-1-V2-COB3.tif"):
        found = cf.spain_name(v2)
        assert (found["product"], found["zone"], found["sheet"], found["release"]) == ("mdt50", 28, v1["sheet"], 2)


@pytest.mark.parametrize("name", [
    "MDT50CM-ETRS89-H29-0526-6-8-COB3-V1.zip",   # not a .tif
    "MDT05-ETRS89-HU30-0914-1-COB2.tif",          # another product
    "MDT50CM-ETRS89-H26-0526-6-8-COB3-V1.tif",   # a zone outside 27 to 31
    "MDT50CM-ETRS89-0526-6-8-COB3-V1.tif",       # no zone and not WGS84
    "MDT50CM-ED50-H30-0526-6-8-COB3-V1.tif",     # another datum
    "MDT50CM-ETRS89-H30-COB3-V1.tif",            # no sheet
    "MDT50CM-ETRS89-H30-52-6-8-COB3-V1.tif",     # a sheet number of two digits
    "MDT50CM-ETRS89-H30-0526-6-8-COB3-V1-V2.tif",  # two releases
    "MDT50CM-ETRS89-H30-0526-6-.tif",            # an empty part
    "../MDT50CM-ETRS89-H30-0526-6-8-COB3-V1.tif/x",
])
def test_a_name_the_rule_cannot_read_is_none(name):
    assert cf.spain_name(name) is None


def test_the_version_is_cnigs_id_and_the_size_text():
    assert cf.spain_version({"cnig_id": "123456", "size_text": "12.34"}) == "123456:12.34"
    assert cf.spain_version({"cnig_id": "123456", "size_text": "12,34"}) == "123456:12.34"  # a decimal comma


# the list: a JNLP's request

def test_the_real_addresses_hosts_and_headers(monkeypatch):
    """The constants as shipped (no request): the list on CNIG's https host, files on ftpcdd.cnig.es over http or
    https and nowhere else, with the shipped SCHEMES (https only); Java's two headers for Spain, AGENT for the
    others."""
    monkeypatch.setattr(cf, "SCHEMES", REAL_SCHEMES)
    assert REAL_CODEBASE == "https://centrodedescargas.cnig.es/CentroDescargas"
    assert REAL_LIST_URL == REAL_CODEBASE + "/generarFichero.do"
    assert REAL_FILE_HOSTS == {("http", "ftpcdd.cnig.es:80"), ("https", "ftpcdd.cnig.es:443")}
    assert cf.SPAIN_HEADERS == {"User-Agent": "Java/21.0.11", "Accept": "*/*"}
    files = cf.Http(cf.Scrub(), cf.SPAIN_HEADERS, REAL_FILE_HOSTS)
    listing_ = cf.Http(cf.Scrub(), cf.SPAIN_HEADERS, {cf._host(REAL_LIST_URL)}, redirects=False)
    assert files.opener.addheaders == [("User-Agent", "Java/21.0.11"), ("Accept", "*/*")]
    assert cf.Http(cf.Scrub()).opener.addheaders == [("User-Agent", cf.AGENT)]
    files.check("http://ftpcdd.cnig.es/MDT_Elevaciones/MDT50/Huso30/x.tif")
    files.check("https://ftpcdd.cnig.es:443/x.tif")
    listing_.check(REAL_LIST_URL + "?codLicencia=x")
    for url in ("http://ftpcdd.cnig.es:8080/x.tif", "ftp://ftpcdd.cnig.es/x.tif", "http://ftpcdd.cnig.es.example/x",
                "http://other.example/x.tif", "https://centrodedescargas.cnig.es/x.tif", "file:///etc/passwd"):
        with pytest.raises(cf.BadFile):
            files.check(url)
    for url in ("http://centrodedescargas.cnig.es/CentroDescargas/generarFichero.do", "https://ftpcdd.cnig.es/x"):
        with pytest.raises(cf.BadFile):
            listing_.check(url)
    with pytest.raises(cf.BadFile):  # Portugal's client: still https only
        cf.Http(cf.Scrub()).check("http://ftpcdd.cnig.es/x.tif")


def test_a_jnlp_asks_for_its_list_once_with_javas_headers(spain, tmp_path):
    add(spain, H30)
    spain.list_body = listing(spain, H30)
    assert run(tmp_path / "out", "spain-lists", "--jnlp", str(jnlp(tmp_path / "in"))) == 0
    assert [(m, p) for m, p, _ in spain.log] == [("GET", "/CentroDescargas/generarFichero.do")]
    headers = spain.headers[0][1]
    assert headers["user-agent"] == "Java/21.0.11" and headers["accept"] == "*/*" and "cookie" not in headers
    kept = rows(area(tmp_path / "out") / "lists.jsonl")
    assert len(kept) == 1 and kept[0]["origin"] == "jnlp" and kept[0]["entries"] == 3
    assert re.fullmatch(r"\d{8}T\d{6}Z-1\.list", kept[0]["file"])
    stored = (area(tmp_path / "out") / "lists" / kept[0]["file"]).read_bytes()
    assert stored == spain.list_body and kept[0]["sha256"] == hashlib.sha256(stored).hexdigest()


def test_a_cookie_the_list_host_sets_is_never_sent_back(spain, tmp_path):
    """The contract's two headers only: two JNLPs in one run, each answer sets a cookie, neither request carries
    one."""
    add(spain, H30)
    spain.list_body = listing(spain, H30)
    spain.list_action = "cookie"
    assert run(tmp_path / "out", "spain-lists", "--jnlp", str(jnlp(tmp_path / "in1")),
               str(jnlp(tmp_path / "in2"))) == 0
    asked = [h for p, h in spain.headers if p == "/CentroDescargas/generarFichero.do"]
    assert len(asked) == 2 and not [h for h in asked if "cookie" in h]


def test_a_cookie_not_sent_back_is_still_masked(spain):
    scrub = cf.Scrub()
    client = cf.Http(scrub, cf.SPAIN_HEADERS, {cf._host(cf.SPAIN_LIST_URL)}, redirects=False, cookies=False)
    spain.list_action = "cookie"
    for _ in range(2):
        status, _, _ = client.page(cf.SPAIN_LIST_URL + "?codLicencia=" + CODE)
        assert status == 200
    assert "list1" in scrub.secrets and scrub.text("JSESSIONID=list1") == "JSESSIONID=***"
    assert not [h for p, h in spain.headers if "cookie" in h]


def test_the_list_is_asked_at_the_tools_own_address(spain, tmp_path):
    """Whatever else the JNLP names (its href, a jar, a property), the one request goes to SPAIN_LIST_URL."""
    add(spain, H30[:1])
    spain.list_body = listing(spain, H30[:1])
    extra = ('<resources><jar href="%s/evil.jar"/><property name="url" value="%s/evil"/></resources>' % (
        spain.other, spain.other))
    assert run(tmp_path / "out", "spain-lists", "--jnlp", str(jnlp(tmp_path / "in", extra=extra))) == 0
    assert len(spain.log) == 1 and not [h for _, h in spain.times if h.endswith(spain.other.rsplit(":", 1)[1])]


@pytest.mark.parametrize("case", ["ok", "html", "page", "empty", "short", "500", "429", "redirect", "down", "echo",
                                  "badline", "elsewhere", "codebase", "notxml", "noid"])
def test_no_written_file_and_no_output_holds_the_download_id(spain, tmp_path, capsys, case):
    add(spain, H30)
    spain.list_body = listing(spain, H30)
    if case == "badline":
        spain.list_body += b"not a line of a list\r\n"
    elif case == "elsewhere":
        spain.list_body += ("http://elsewhere.example/ftp/%s|0.01|9\r\n" % H30[0]).encode()
    else:
        spain.list_action = case
    folder = tmp_path / "in"
    if case == "codebase":
        path = jnlp(folder, codebase="https://centrodedescargas.cnig.es.example/CentroDescargas")
    elif case == "notxml":
        folder.mkdir()
        path = folder / ("%s.jnlp" % CODE)
        path.write_text("<jnlp codebase='%s'><argument>es</argument><argument>%s" % (REAL_CODEBASE, CODE))
    elif case == "noid":
        path = jnlp(folder, code="a")
    else:
        path = jnlp(folder)
    out = tmp_path / "out"
    code = run(out, "spain-lists", "--jnlp", str(path))
    captured = capsys.readouterr()
    assert code == (0 if case == "ok" else cf.EXIT_ERROR)
    asked = [(m, p) for m, p, _ in spain.log]
    if case in ("codebase", "notxml", "noid"):
        assert asked == []
    else:
        assert asked == [("GET", "/CentroDescargas/generarFichero.do")]  # one GET, a redirect not followed
    texts = dict(texts_of(out), stdout=captured.out, stderr=captured.err)
    if case != "ok":
        assert not [p for p in texts if p.endswith(".list")] and not os.path.exists(area(out) / "lists.jsonl")
        assert "JNLP 1 of 1 refused, nothing kept" in captured.err
    for where, text in texts.items():
        assert CODE not in where and CODE not in text, where


@pytest.mark.parametrize("codebase", [REAL_CODEBASE, REAL_CODEBASE + "/", "https://example.org/CentroDescargas"])
def test_the_id_is_masked_the_moment_it_is_read(tmp_path, codebase):
    scrub = cf.Scrub()
    data = jnlp(tmp_path, codebase=codebase).read_bytes()
    if codebase.startswith(REAL_CODEBASE):
        assert cf.spain_jnlp(data, scrub) == CODE
    else:
        with pytest.raises(cf.BadList, match="codebase"):
            cf.spain_jnlp(data, scrub)
    assert scrub.text("id %s, path C:/x/%s.jnlp" % (CODE, CODE)) == "id ***, path C:/x/***.jnlp"


def test_one_jnlp_failing_leaves_the_next(spain, tmp_path):
    add(spain, H30)
    spain.list_body = listing(spain, H30)
    bad = jnlp(tmp_path / "bad", codebase="https://example.org/CentroDescargas")
    assert run(tmp_path / "out", "spain-lists", "--jnlp", str(bad), str(jnlp(tmp_path / "good"))) == cf.EXIT_ERROR
    assert len(rows(area(tmp_path / "out") / "lists.jsonl")) == 1 and len(spain.log) == 1


# the list: an import

def test_an_import_keeps_a_list_once_and_refuses_a_bad_one(spain, tmp_path, capsys):
    out = tmp_path / "out"
    add(spain, H30)
    data = listing(spain, H30)
    assert keep(tmp_path, out, data, "2026-11-20T10:00:00+01:00") == 0
    kept = rows(area(out) / "lists.jsonl")
    assert kept == [{"file": "20261120T090000Z-1.list", "taken": "2026-11-20T09:00:00Z", "entries": 3,
                     "sha256": hashlib.sha256(data).hexdigest(), "origin": "import"}]
    assert keep(tmp_path, out, data, "2026-11-21T10:00:00Z") == 0  # the same bytes: not kept again
    assert len(rows(area(out) / "lists.jsonl")) == 1
    for bad in (data + b"https://ftpcdd.cnig.es.example/x.tif|1.00|5\r\n", data + b"x|y\r\n", b"",
                b"<html>no</html>", data.replace(b"|1000", b"|10a0")):
        assert keep(tmp_path, out, bad, "2026-11-22T10:00:00Z") == cf.EXIT_ERROR
    assert len(rows(area(out) / "lists.jsonl")) == 1 and len(os.listdir(area(out) / "lists")) == 1
    capsys.readouterr()
    path = tmp_path / "plain.txt"
    path.write_bytes(data + b"\r\n" + listing(spain, H30, start=5))
    assert run(out, "spain-lists", "--import", str(path)) == cf.EXIT_ERROR  # no --taken
    assert "--taken" in capsys.readouterr().err
    assert spain.log == []  # an import asks nothing


# adopt

def adopt_setup(spain, tmp_path):
    """A flat folder of an earlier fetch, its list kept, an inventory of it."""
    out, source = tmp_path / "out", tmp_path / "src"
    source.mkdir()
    names = {"good": "MDT50CM-ETRS89-H30-0458-2-8-COB3-V1.tif", "good2": "MDT02-ETRS89-HU30-0914C-1-COB2.tif",
             "unverified": "MDT50CM-ETRS89-H30-0458-3-2-COB3-V1.tif",
             "damaged": "MDT50CM-ETRS89-H30-0458-2-7-COB3-V1.tif", "failed": "MDT50CM-ETRS89-H30-0458-2-6-COB3-V1.tif",
             "checksum": "MDT50CM-ETRS89-H30-0458-4-2-COB3-V1.tif",
             "sparse": "MDT50CM-ETRS89-H30-0458-2-5-COB3-V1.tif", "messages": "MDT50CM-ETRS89-H30-0458-2-1-COB3-V1.tif",
             "zeros": "MDT50CM-ETRS89-H30-0458-3-1-COB3-V1.tif", "skipped": "MDT50CM-ETRS89-H30-0458-4-3-COB3-V1.tif",
             "wgs": "MDT02-WGS84-0961-3-COB2.tif", "unreadline": "MDT50CM-ETRS89-H30-0458-4-1-COB3-V1.tif",
             "unread": "MDT50CM-ETRS89-H26-0458-2-4-COB3-V1.tif", "changed": "MDT50CM-ETRS89-H30-0458-2-3-COB3-V1.tif",
             "absent": "MDT50CM-ETRS89-H30-0458-2-2-COB3-V1.tif", "nolist": "MDT50CM-ETRS89-H30-0458-1-1-COB3-V1.tif"}
    listed = [n for k, n in names.items() if k != "nolist"] + ["MDT50CM-ETRS89-H30-0458-3-3-COB3-V1.tif"]
    add(spain, listed + [names["nolist"]])
    spain.files[names["zeros"]] = b"\x00" * 3000
    for key, name in names.items():
        if key != "absent":
            (source / name).write_bytes(spain.files[name])
    assert keep(tmp_path, out, listing(spain, listed), "2026-11-20T10:00:00Z") == 0
    plain = ("good", "good2", "wgs", "unread", "nolist")
    lines = [inventory_line(names[k], source / names[k]) for k in plain]
    lines += [inventory_line(names["unverified"], source / names["unverified"], checked=0),
              inventory_line(names["damaged"], source / names["damaged"], decode="failed"),
              inventory_line(names["failed"], source / names["failed"], failed=1),
              inventory_line(names["checksum"], source / names["checksum"], checksum=2),
              inventory_line(names["sparse"], source / names["sparse"], sparse=2),
              inventory_line(names["messages"], source / names["messages"], messages=["Warning 1: TIFFReadDirectory"]),
              inventory_line(names["zeros"], source / names["zeros"], magic="zeros", decode="skipped"),
              inventory_line(names["skipped"], source / names["skipped"], decode="skipped"),
              inventory_line(names["unreadline"], source / names["unreadline"]), unread_line(names["unreadline"]),
              dict(inventory_line(names["good"], source / names["good"]), name=names["absent"]),
              dict(inventory_line(names["changed"], source / names["changed"]), bytes=17),
              {"v": 2, "name": ".state/%s.list" % CODE, "bytes": 5, "magic": "other", "decode": "skipped"}]
    inventory = write_inventory(tmp_path / "inventory.jsonl", lines)
    lists = rows(area(out) / "lists.jsonl")[0]["file"]
    return out, source, names, inventory, lists


def stamps(folder):
    return {name: (os.stat(folder / name).st_size, os.stat(folder / name).st_mtime_ns, (folder / name).read_bytes())
            for name in os.listdir(folder)}


def test_adopt_reports_then_links_without_a_byte_copied(spain, tmp_path, capsys):
    out, source, names, inventory, lists = adopt_setup(spain, tmp_path)
    before = stamps(source)
    capsys.readouterr()
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists) == 0
    said = capsys.readouterr()
    assert "would take 3 files: mdt02-h30 1, mdt50-h30 2" in said.out
    assert "of them, no checksum: not verified: 1 (%s)" % names["unverified"] in said.out
    reasons = (("failed", "damaged"), ("failed", "failed"), ("failed", "checksum"), ("sparse", "sparse"),
               ("open messages", "messages"), ("zeros", "zeros"), ("not decoded", "skipped"),
               ("not wanted (no zone)", "wgs"), ("a name the rule cannot read", "unread"),
               ("changed since the inventory", "changed"), ("missing under --from", "absent"),
               ("not in a list", "nolist"))
    for reason, name in reasons:
        assert re.search(r"not taken, %s: \d+ \([^)]*%s" % (re.escape(reason), re.escape(names[name])), said.out), name
    assert "not taken, failed: 3 " in said.out
    assert "would mark damaged in the ledger (failed or zeros: the fetch will not accept those bytes again): 4" in \
        said.out
    assert "listed, no inventory line: mdt50-h30 2 (%s, MDT50CM-ETRS89-H30-0458-3-3-COB3-V1)" % \
        names["unreadline"][:-4] in said.out  # an "unread" line is no line
    assert "inventory lines of other files (no .tif): 1" in said.out and CODE not in said.out + said.err
    assert not os.path.exists(area(out) / "done.jsonl") and not os.path.exists(area(out) / "mdt50-h30")
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
               "--take-sparse", "--take-messages") == 0
    said = capsys.readouterr().out
    assert "would take 5 files: mdt02-h30 1, mdt50-h30 4" in said and "would mark damaged in the ledger" in said
    assert "not taken, sparse" not in said and "not taken, open messages" not in said
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
               "--link") == 0
    done = {r["id"]: r for r in rows(area(out) / "done.jsonl")}
    good = names["good"][:-4]
    marked = {names[k][:-4] for k in ("damaged", "failed", "checksum", "zeros")}  # sparse, messages: no row
    assert set(done) == {good, names["good2"][:-4], names["unverified"][:-4]} | marked
    row = done[good]
    link = area(out) / "mdt50-h30" / "045" / names["good"]
    assert row == {"id": good, "collection": "mdt50-h30", "path": "mdt50-h30/045/%s" % names["good"],
                   "sha256": hashlib.sha256(spain.files[names["good"]]).hexdigest(), "size": 3000,
                   "version": "1000:0.00", "etag": None, "last_modified": None,
                   "fetched": inventory_line(names["good"], source / names["good"])["mtime"], "check": "decoded",
                   "adopted": True, "list_fit": True, "blocks_sparse": 0, "verified": True}
    assert done[names["unverified"][:-4]]["verified"] is False
    for item_id in marked:  # a damaged row: no file moved, no link made, the bytes the fetch must not take again
        r = done[item_id]
        assert r["sha256"] is None and r["adopted"] is False and r["check"].startswith("damaged: ")
        assert r["was_sha256"] == hashlib.sha256(spain.files[item_id + ".tif"]).hexdigest()
        assert not (area(out) / r["path"]).exists()
    assert done[names["checksum"][:-4]]["check"] == "damaged: decode failed (2 blocks fail their checksum; " \
                                                    "block 3: bad data)"
    assert os.path.samefile(link, source / names["good"])
    assert os.path.samefile(area(out) / "mdt02-h30" / "091" / names["good2"], source / names["good2"])
    assert stamps(source) == before  # the source's bytes and times as they were
    ledger = (area(out) / "done.jsonl").read_bytes()
    capsys.readouterr()
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
               "--link") == 0
    assert (area(out) / "done.jsonl").read_bytes() == ledger  # a second run does nothing
    assert "not taken, held already: 3" in capsys.readouterr().out
    # sparse and open-messages files were only counted: a later run with the flag takes them
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
               "--link", "--take-sparse", "--take-messages") == 0
    said = capsys.readouterr().out
    assert "not taken, damaged in the ledger: 4" in said and "taken 2 files: mdt50-h30 2" in said
    done = cf.spain_ledger(str(area(out)))
    for key in ("sparse", "messages"):
        assert done[names[key][:-4]]["adopted"] is True and done[names[key][:-4]]["sha256"]
        assert os.path.samefile(area(out) / done[names[key][:-4]]["path"], source / names[key])
    assert stamps(source) == before and spain.log == []


def test_adopt_takes_sparse_files_and_messages_only_when_asked(spain, tmp_path):
    out, source, names, inventory, lists = adopt_setup(spain, tmp_path)
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
               "--link", "--take-sparse", "--take-messages") == 0
    done = cf.spain_ledger(str(area(out)))
    assert done[names["sparse"][:-4]]["sha256"] and done[names["sparse"][:-4]]["blocks_sparse"] == 2
    assert done[names["messages"][:-4]]["sha256"] and done[names["messages"][:-4]]["adopted"] is True
    assert done[names["zeros"][:-4]]["sha256"] is None  # zeros and failed files: never
    assert os.path.samefile(area(out) / done[names["sparse"][:-4]]["path"], source / names["sparse"])


def test_a_sparse_file_not_adopted_is_fetched_and_judged_as_served(spain, tmp_path):
    """Sparse bytes refused by adopt leave no row: the fetch asks for them, and the same sparse bytes from CNIG end
    "decoded" after spain-check, never "damaged as served"."""
    out, source = tmp_path / "out", tmp_path / "src"
    source.mkdir()
    add(spain, H30[:1])
    (source / H30[0]).write_bytes(spain.files[H30[0]])
    assert keep(tmp_path, out, listing(spain, H30[:1]), "2026-11-20T10:00:00Z") == 0
    inventory = write_inventory(tmp_path / "inv.jsonl", [inventory_line(H30[0], source / H30[0], sparse=1)])
    lists = rows(area(out) / "lists.jsonl")[0]["file"]
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
               "--link") == 0
    assert not os.path.exists(area(out) / "done.jsonl")  # only counted
    assert run(out, "spain-plan") == 0 and run(out, "spain-fetch", "--pause", "0") == 0
    assert len(spain.log) == 1
    path = area(out) / "mdt50-h30" / "045" / H30[0]
    assert path.read_bytes() == (source / H30[0]).read_bytes()  # the same sparse bytes, kept
    row = cf.spain_ledger(str(area(out)))[H30[0][:-4]]
    assert row["check"] == "fetched" and row["sha256"] == hashlib.sha256(spain.files[H30[0]]).hexdigest()
    check = write_inventory(tmp_path / "area.jsonl", [inventory_line("mdt50-h30/045/" + H30[0], path, sparse=1)])
    assert run(out, "spain-check", "--inventory", str(check)) == 0
    row = cf.spain_ledger(str(area(out)))[H30[0][:-4]]
    assert row["check"] == "decoded" and row["sha256"] and row["blocks_sparse"] == 1 and path.exists()


def test_adopt_after_a_kill_between_the_link_and_its_row_writes_the_row(spain, tmp_path):
    out, source, names, inventory, lists = adopt_setup(spain, tmp_path)
    target = area(out) / "mdt50-h30" / "045" / names["good"]
    target.parent.mkdir(parents=True)
    os.link(source / names["good"], target)  # the link made, then a kill before its row
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
               "--link") == 0
    row = cf.spain_ledger(str(area(out)))[names["good"][:-4]]
    assert row["adopted"] is True and row["sha256"] == hashlib.sha256(spain.files[names["good"]]).hexdigest()
    assert os.path.samefile(target, source / names["good"])


def test_an_inventory_of_the_first_build_is_refused_whole(spain, tmp_path, capsys):
    out, source, names, inventory, lists = adopt_setup(spain, tmp_path)
    old = [json.loads(line) for line in inventory.read_text(encoding="utf-8").splitlines()]
    del old[3]["v"]
    first = write_inventory(tmp_path / "first.jsonl", old)
    assert run(out, "spain-adopt", "--inventory", str(first), "--from", str(source), "--list", lists,
               "--link") == cf.EXIT_ERROR
    assert "no \"v\": 2" in capsys.readouterr().err and not os.path.exists(area(out) / "done.jsonl")
    assert run(out, "spain-check", "--inventory", str(first)) == cf.EXIT_ERROR
    assert not os.path.exists(area(out) / "done.jsonl")


def test_a_list_files_name_is_never_printed(spain, tmp_path, capsys):
    """The user's list files may be named after the download id: commands name them by their number."""
    out, source, names, inventory, lists = adopt_setup(spain, tmp_path)
    named = tmp_path / "ids" / ("%s.list" % CODE)
    named.parent.mkdir()
    named.write_bytes((area(out) / "lists" / lists).read_bytes())
    capsys.readouterr()
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", str(named)) == 0
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list",
               str(tmp_path / "ids" / ("missing-%s.list" % CODE))) == cf.EXIT_ERROR
    bad = tmp_path / "ids" / ("bad-%s.list" % CODE)
    bad.write_bytes(b"<html>no</html>")
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", str(bad)) == \
        cf.EXIT_ERROR
    assert run(out, "spain-lists", "--import", str(bad), "--taken", "2026-11-21T00:00:00Z") == cf.EXIT_ERROR
    other = tmp_path / "ids" / ("other-%s.list" % CODE)
    other.write_bytes(listing(spain, ["MDT50CM-ETRS89-H30-0458-4-4-COB3-V1.tif"]))
    assert run(out, "spain-lists", "--import", str(other), "--taken", "2026-11-21T00:00:00Z") == 0
    captured = capsys.readouterr()
    assert "--list 1 of 1: " in captured.err and "list 1 of 1 refused" in captured.err
    for where, text in dict(texts_of(out), stdout=captured.out, stderr=captured.err).items():
        assert CODE not in where and CODE not in text, where


def test_adopt_never_takes_a_file_back_once_found_damaged(spain, tmp_path, capsys):
    out, source = adopted(spain, tmp_path)
    path = area(out) / "mdt50-h30" / "045" / H30[0]
    later = write_inventory(tmp_path / "area.jsonl", [inventory_line("mdt50-h30/045/" + H30[0], path,
                                                                     decode="failed")])
    assert run(out, "spain-check", "--inventory", str(later)) == 0
    ledger = (area(out) / "done.jsonl").read_bytes()
    capsys.readouterr()
    lists = rows(area(out) / "lists.jsonl")[0]["file"]
    assert run(out, "spain-adopt", "--inventory", str(tmp_path / "inv.jsonl"), "--from", str(source), "--list",
               lists, "--link") == 0
    assert "not taken, damaged in the ledger: 1" in capsys.readouterr().out
    assert (area(out) / "done.jsonl").read_bytes() == ledger and not path.exists()


def test_adopt_never_copies_when_a_link_fails(spain, tmp_path, monkeypatch, capsys):
    out, source, names, inventory, lists = adopt_setup(spain, tmp_path)

    def refuse(src, dst):
        raise OSError(errno.EXDEV, "Invalid cross-device link")
    monkeypatch.setattr(cf.os, "link", refuse)
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
               "--link") == cf.EXIT_ERROR
    assert "nothing is copied" in capsys.readouterr().err
    assert not os.path.exists(area(out) / "done.jsonl")
    assert not [f for _, _, files in os.walk(area(out)) for f in files if f.endswith(".tif")]


LONG = "\\\\?\\"  # Windows' long-path prefix: another spelling of the same folder


def test_adopt_refuses_an_area_inside_the_source(spain, tmp_path, capsys):
    out, source, names, inventory, lists = adopt_setup(spain, tmp_path)
    given = str(area(out) / "lists" / lists)
    assert run(source / "out", "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list",
               given, "--link") == cf.EXIT_ERROR
    assert "one inside the other" in capsys.readouterr().err and not os.path.exists(source / "out")
    if os.name != "nt":
        return
    # the code review's two cases: the same folders spelt with \\?\ (and in another case)
    assert run(LONG + str(source / "out"), "spain-adopt", "--inventory", str(inventory), "--from", str(source),
               "--list", given, "--link") == cf.EXIT_ERROR
    assert "one inside the other" in capsys.readouterr().err and not os.path.exists(source / "out")
    inner = area(out) / "mdt50-h30" / "045"
    inner.mkdir(parents=True)
    for spelt in (LONG + str(inner), str(inner).upper(), str(source).upper()):
        target = out if spelt != str(source).upper() else source / "x"
        assert run(target, "spain-adopt", "--inventory", str(inventory), "--from", spelt, "--list", given,
                   "--link") == cf.EXIT_ERROR, spelt
        assert "one inside the other" in capsys.readouterr().err
    assert not os.path.exists(area(out) / "done.jsonl") and os.listdir(inner) == []


def test_every_move_stays_below_the_area(tmp_path):
    spot = tmp_path / "spot" / "spain"
    (spot / "mdt50-h30").mkdir(parents=True)
    outside = tmp_path / "outside.tif"
    outside.write_bytes(b"II*\x00keep")
    inside = spot / "mdt50-h30" / "a.tif"
    inside.write_bytes(b"II*\x00a")
    for path in (outside, spot, tmp_path, spot / ".." / "outside.tif"):
        with pytest.raises(cf.Unsafe):
            cf._guard(str(spot), str(path))
    with pytest.raises(cf.Unsafe):
        cf._move(str(spot), str(outside), str(spot / "b.tif"))
    with pytest.raises(cf.Unsafe):
        cf._move(str(spot), str(inside), str(tmp_path / "b.tif"))
    with pytest.raises(cf.Unsafe):  # never over a file
        cf._move(str(spot), str(inside), str(inside))
    cf._guard(str(spot), str(inside), str(spot / "old" / "new.tif"))
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(tmp_path), str(spot / "jump"))  # a folder of the area that leads outside it
        try:
            with pytest.raises(cf.Unsafe):
                cf._guard(str(spot), str(spot / "jump" / "outside.tif"))
            cf._guard(LONG + str(spot), str(inside))  # the same area spelt otherwise
        finally:
            os.rmdir(spot / "jump")
    assert outside.read_bytes() == b"II*\x00keep" and inside.exists()


# diff and plan

def ledger_row(item_id, version, sha="a" * 64, size=3000, collection="mdt50-h30"):
    folder = cf.spain_name(item_id + ".tif")["folder"]
    return {"id": item_id, "collection": collection, "path": "%s/%s/%s.tif" % (collection, folder, item_id),
            "sha256": sha, "size": size, "version": version, "etag": None, "last_modified": None,
            "fetched": "2026-11-20T10:00:00Z", "check": "fetched"}


def write_ledger(out, ledger, missing=()):
    """done.jsonl of `ledger`, and a file at the path of every id whose last row is whole (but `missing`): held."""
    (area(out) / "done.jsonl").write_text("".join(json.dumps(r) + "\n" for r in ledger), encoding="utf-8")
    for item_id, row in {r["id"]: r for r in ledger}.items():
        if row["sha256"] and item_id not in missing:
            path = area(out) / row["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(tiff(row["size"], item_id))


N = {k: "MDT50CM-ETRS89-H30-%s-COB3-V1" % s for k, s in {
    "same": "0500-1-1", "id": "0500-1-2", "size": "0500-1-3", "both": "0500-1-4", "super": "0500-1-5",
    "gone": "0500-1-6", "damaged": "0500-1-7", "new": "0500-1-8", "old_only": "0500-2-1", "missing": "0500-1-9",
    "served": "0500-2-2", "misfit": "0500-2-3"}.items()}
V2 = "MDT50CM-ETRS89-H30-0500-1-5-COB3-V2"
TWINS = ["MDT50CM-ETRS89-H30-0700-1-1-COB3-V1", "MDT50CM_ETRS89_H30_0700_1_1_COB3_V1"]
ONLY_V2 = "MDT50CM-ETRS89-H30-0800-1-1-COB3-V2"
MDS = "MDS50CM-ETRS89-H30-0458-2-8-COB3-V1"


def diff_setup(spain, tmp_path):
    """Three lists (the MDT basket twice, the MDS basket once) and a ledger with every category."""
    out = tmp_path / "out"
    lines = []
    for i, (key, name, cnig, size) in enumerate([("same", N["same"], 1, "0.00"), ("id", N["id"], 202, "0.00"),
                                                 ("size", N["size"], 3, "1.00"), ("both", N["both"], 204, "0.00"),
                                                 ("super", N["super"], 5, "0.00"), ("v2", V2, 6, "2.00"),
                                                 ("damaged", N["damaged"], 7, "3.00"), ("new", N["new"], 8, "4.00"),
                                                 ("t1", TWINS[0], 9, "0.00"), ("t2", TWINS[1], 10, "0.00"),
                                                 ("v2only", ONLY_V2, 11, "5.00"),
                                                 ("missing", N["missing"], 15, "6.00"),
                                                 ("served", N["served"], 16, "0.00"),
                                                 ("misfit", N["misfit"], 17, "1.00")]):
        lines.append("%s/ftp/MDT/Huso30/%s.tif|%s|%d" % (spain.base, name, size, cnig))
    lines.append("%s/ftp/MDT/Huso29/MDT50CM-ETRS89-H30-0900-1-1-COB3-V1.tif|0.00|12" % spain.base)  # zone conflict
    lines.append("%s/ftp/MDT/WGS84/MDT02-WGS84-0961-4-COB2.tif|0.00|13" % spain.base)  # mdt02's list is the older
    lines.append("%s/ftp/MDT/Huso26/MDT50CM-ETRS89-H26-0900-1-1-COB3-V1.tif|0.00|14" % spain.base)
    newest = ("\r\n".join(lines) + "\r\n").encode()
    older = ("%s/ftp/MDT/Huso30/%s.tif|0.00|99\r\n%s/ftp/MDT/HU30/MDT02-ETRS89-HU30-0914C-1-COB2.tif|0.00|98\r\n"
             "%s/ftp/MDT/WGS84/MDT02-WGS84-0961-3-COB2.tif|0.00|97\r\n" % (spain.base, N["old_only"], spain.base,
                                                                         spain.base)).encode()
    mds = ("%s/ftp/MDS/Huso30/%s.tif|0.00|50\r\n" % (spain.base, MDS)).encode()
    assert keep(tmp_path, out, older, "2026-11-01T00:00:00Z") == 0
    assert keep(tmp_path, out, mds, "2026-11-02T00:00:00Z") == 0
    assert keep(tmp_path, out, newest, "2026-12-01T00:00:00Z") == 0
    ledger = [ledger_row(N["same"], "1:0.00"), ledger_row(N["id"], "2:0.00"), ledger_row(N["size"], "3:0.00"),
              ledger_row(N["both"], "4:1.00"), ledger_row(N["super"], "5:0.00"),
              ledger_row(N["gone"], "6:0.00"), ledger_row(N["damaged"], "7:3.00"),
              dict(ledger_row(N["damaged"], "7:3.00"), sha256=None, check="damaged: test"),
              ledger_row(N["old_only"], "99:0.00"), ledger_row(MDS, "50:0.00", collection="mds50-h30"),
              ledger_row(N["missing"], "15:6.00"),
              dict(ledger_row(N["served"], "16:0.00"), sha256=None, was_sha256="c" * 64,
                   check="damaged as served: test"),
              ledger_row(N["misfit"], "17:1.00")]
    write_ledger(out, ledger, missing={N["missing"]})
    return out


def test_diff_counts_every_category_and_changes_nothing_else(spain, tmp_path, capsys):
    out = diff_setup(spain, tmp_path)
    before = texts_of(area(out))
    assert "1 names the rule cannot read, in no collection: MDT50CM-ETRS89-H26-0900-1-1-COB3-V1.tif" in \
        capsys.readouterr().err  # said when the list was kept
    assert run(out, "spain-diff", "--json", str(tmp_path / "all.json")) == 0
    printed = capsys.readouterr().out
    after = texts_of(area(out))
    assert set(after) - set(before) == {"diff.json"} and all(after[p] == before[p] for p in before)
    report = json.loads(after["diff.json"])
    assert report["lists"] == {"mdt50": "20261201T000000Z-3.list", "mds50": "20261102T000000Z-2.list",
                               "mdt02": "20261101T000000Z-1.list"}
    c = report["collections"]["mdt50-h30"]
    assert {k: c[k] for k in ("new", "changed", "superseded", "gone", "damaged", "served", "missing", "same",
                              "held_misfit")} == {
        "new": 6, "changed": 3, "superseded": 1, "gone": 2, "damaged": 1, "served": 1, "missing": 1, "same": 2,
        "held_misfit": 1}
    assert c["changed_by"] == {"id only": 1, "size only": 1, "both": 1}
    assert c["fits_new"] == {"id only": 1, "size only": 0, "both": 1}  # 3000 bytes fit 0.00 MiB, not 1.00
    assert c["mib_to_fetch"] == 2 + 4 + 5 + 1 + 3 + 6  # new (V2, new, only V2), changed (size), damaged, missing
    assert report["collections"]["mds50-h30"]["same"] == 1
    assert report["collections"]["mdt02-h30"]["new"] == 1  # from the older list, which speaks for mdt02
    assert report["sheets"]["mdt50"] == {"v1_only": 11, "v2_only": 1, "both": 1, "no_release": 0, "other": 0}
    assert report["case_clashes"] == []
    assert report["twins"] == [{"key": "mdt50-h30 0700-1-1 V1", "ids": sorted(TWINS)}]
    assert report["unreadable"] == ["MDT50CM-ETRS89-H26-0900-1-1-COB3-V1.tif"]
    assert report["zone_conflicts"] == ["MDT50CM-ETRS89-H30-0900-1-1-COB3-V1"]
    assert report["not_wanted"] == {"mdt02": 1}
    ids = json.load(open(tmp_path / "all.json", encoding="utf-8"))["ids"]["mdt50-h30"]
    assert ids["gone"] == sorted([N["gone"], N["old_only"]]) and ids["superseded"] == [N["super"]]
    assert ids["missing"] == [N["missing"]] and ids["served"] == [N["served"]] and ids["held_misfit"] == [N["misfit"]]
    assert sorted(ids["new"]) == sorted([V2, N["new"], ONLY_V2, "MDT50CM-ETRS89-H30-0900-1-1-COB3-V1"] + TWINS)
    assert "twins: 1" in printed and "names the rule cannot read: 1" in printed


def test_the_newest_list_of_a_basket_speaks_and_ties_go_to_the_later_row(spain, tmp_path):
    out = tmp_path / "out"
    one = ("%s/ftp/MDT/Huso30/%s.tif|0.00|1\r\n" % (spain.base, N["same"])).encode()
    two = ("%s/ftp/MDT/Huso30/%s.tif|0.00|2\r\n" % (spain.base, N["new"])).encode()
    assert keep(tmp_path, out, one, "2026-11-01T00:00:00Z", name="a") == 0
    assert keep(tmp_path, out, two, "2026-11-01T00:00:00Z", name="b") == 0  # the same time: the later row speaks
    current = cf.spain_current(str(area(out)))
    assert current["lists"] == {"mdt50": "20261101T000000Z-2.list"} and [e["id"] for e in current["entries"]] == \
        [N["new"]]
    assert keep(tmp_path, out, one, "2026-11-02T00:00:00Z", name="c") == 0  # the same bytes: kept once only
    assert len(rows(area(out) / "lists.jsonl")) == 2


def test_plan_writes_the_highest_release_and_refuses_unannounced_gone_files(spain, tmp_path, capsys):
    out = diff_setup(spain, tmp_path)
    assert run(out, "spain-plan") == cf.EXIT_ERROR
    assert "2 held files are no longer listed" in capsys.readouterr().err
    assert not os.path.exists(area(out) / "manifest.jsonl")
    assert run(out, "spain-plan", "--allow-gone", "1") == cf.EXIT_ERROR
    capsys.readouterr()
    assert run(out, "spain-plan", "--allow-gone", "2") == 0
    said = capsys.readouterr().out
    assert "1 twins (both kept); 1 names the rule cannot read; 1 addresses naming another zone" in said
    assert "recorded, file missing (not held): 1" in said
    manifest = {r["id"]: r for r in rows(area(out) / "manifest.jsonl")}
    assert N["super"] not in manifest and V2 in manifest and set(TWINS) <= set(manifest)
    assert manifest[N["gone"]]["gone"] == "20261201T000000Z-3.list" and manifest[N["gone"]]["version"] == "6:0.00"
    assert manifest[N["old_only"]]["gone"] == "20261201T000000Z-3.list"
    assert "MDT02-WGS84-0961-3-COB2" not in manifest
    row = manifest[N["new"]]
    assert row == {"collection": "mdt50-h30", "id": N["new"], "folder": "050", "version": "8:4.00", "size": None,
                   "url": "%s/ftp/MDT/Huso30/%s.tif" % (spain.base, N["new"]), "sheet": "0500-1-8", "release": 1,
                   "cnig_id": "8", "list_mib": 4.0, "list": "20261201T000000Z-3.list"}
    assert manifest["MDT02-ETRS89-HU30-0914C-1-COB2"]["collection"] == "mdt02-h30"
    assert manifest[MDS]["list"] == "20261102T000000Z-2.list"
    assert run(out, "spain-plan", "--allow-gone", "2") == 0  # the same: unchanged, no copy kept
    assert not [f for f in os.listdir(area(out)) if re.fullmatch(r"manifest\.\d{8}T\d{6}Z\.jsonl", f)]
    more = ("%s/ftp/MDS/Huso30/%s.tif|0.00|51\r\n" % (spain.base, MDS)).encode()
    assert keep(tmp_path, out, more, "2026-12-02T00:00:00Z") == 0
    assert run(out, "spain-plan", "--allow-gone", "2") == 0
    assert len([f for f in os.listdir(area(out)) if re.fullmatch(r"manifest\.\d{8}T\d{6}Z\.jsonl", f)]) == 1


def test_plan_refuses_ids_that_differ_only_by_case(spain, tmp_path, capsys):
    out = tmp_path / "out"
    data = ("%s/ftp/a/%s.tif|0.00|1\r\n%s/ftp/a/%s.tif|0.00|2\r\n" % (spain.base, N["new"], spain.base,
                                                                      N["new"].lower())).encode()
    assert keep(tmp_path, out, data, "2026-11-01T00:00:00Z") == 0
    assert run(out, "spain-plan") == cf.EXIT_ERROR and "only by case" in capsys.readouterr().err


def test_a_manifest_id_differing_from_a_held_id_only_by_case_refuses_the_plan(spain, tmp_path, capsys):
    out = tmp_path / "out"
    data = ("%s/ftp/a/%s.tif|0.00|1\r\n" % (spain.base, N["new"])).encode()
    assert keep(tmp_path, out, data, "2026-11-01T00:00:00Z") == 0
    held = N["new"].replace("MDT50CM-ETRS89", "mdt50cm-etrs89")
    write_ledger(out, [ledger_row(held, "1:0.00")])
    assert run(out, "spain-diff") == 0
    assert "ids differing only by case: 1\n  %s" % ", ".join(sorted([N["new"], held])) in capsys.readouterr().out
    assert json.loads((area(out) / "diff.json").read_text(encoding="utf-8"))["case_clashes"] == [
        sorted([N["new"], held])]
    assert run(out, "spain-plan", "--allow-gone", "9") == cf.EXIT_ERROR  # no flag overrides it
    assert "only by case" in capsys.readouterr().err and not os.path.exists(area(out) / "manifest.jsonl")


# fetch

def fetched_area(spain, tmp_path, names=H30, **kw):
    out = tmp_path / "out"
    add(spain, names, **kw)
    assert keep(tmp_path, out, listing(spain, names), "2026-11-20T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    return out


def test_fetch_gets_every_file_with_plain_gets_and_records_it(spain, tmp_path):
    out = fetched_area(spain, tmp_path)
    assert run(out, "spain-fetch", "--pause", "0", "--limit", "2") == 0
    assert run(out, "spain-fetch", "--pause", "0") == 0
    done = {r["id"]: r for r in rows(area(out) / "done.jsonl")}
    assert set(done) == {n[:-4] for n in H30}
    for name in H30:
        row, body = done[name[:-4]], spain.files[name]
        assert row["sha256"] == hashlib.sha256(body).hexdigest() and row["size"] == len(body)
        assert row["etag"] == '"%s"' % hashlib.sha256(body).hexdigest()[:16] and row["last_modified"] == MTIME
        assert row["check"] == "fetched" and row["version"].endswith(":0.00") and "adopted" not in row
        assert (area(out) / row["path"]).read_bytes() == body
        assert row["path"] == "mdt50-h30/045/%s" % name
    files = [h for p, h in spain.headers if p.startswith("/ftp/")]
    assert len(files) == 3 and {m for m, _, _ in spain.log} == {"GET"} and spain.most == 1
    assert all(h["user-agent"] == "Java/21.0.11" and h["accept"] == "*/*" and "range" not in h for h in files)
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked  # nothing left: no request
    assert json.load(open(area(out) / "status.json", encoding="utf-8"))["state"] == "finished"


def test_a_cookie_the_file_host_sets_is_never_sent_back(spain, tmp_path):
    """Every file's answer sets a cookie; the files are fetched and no request carries one."""
    out = fetched_area(spain, tmp_path)
    for name in H30:
        spain.actions[name] = ["cookie"]
    assert run(out, "spain-fetch", "--pause", "0") == 0
    assert {r["id"] for r in rows(area(out) / "done.jsonl")} == {n[:-4] for n in H30}
    files = [h for p, h in spain.headers if p.startswith("/ftp/")]
    assert len(files) == 3 and not [h for h in files if "cookie" in h]


@pytest.mark.parametrize("action", ["short", "zeros", "nolength", "elsewhere", "500"])
def test_a_file_that_does_not_check_leaves_no_done_row(spain, tmp_path, action):
    out = fetched_area(spain, tmp_path, H30[:1])
    spain.actions[H30[0]] = [action] * 5
    assert run(out, "spain-fetch", "--pause", "0", "--retries", "0") == 0
    assert not os.path.exists(area(out) / "done.jsonl")
    assert not [f for _, _, files in os.walk(area(out)) for f in files if f.endswith((".tif", ".part"))]
    assert rows(area(out) / "failed.jsonl")[-1]["id"] == H30[0][:-4]
    assert not [h for _, h in spain.times if h.endswith(spain.other.rsplit(":", 1)[1])]  # never the other host
    assert {m for m, _, _ in spain.log} == {"GET"}


def test_a_stopped_fetch_continues(spain, tmp_path):
    out = fetched_area(spain, tmp_path)
    spain.actions[H30[0]] = ["stop"]  # the second in the manifest's order (H30[1] sorts first)
    assert run(out, "spain-fetch", "--pause", "0") == 0
    assert {r["id"] for r in rows(area(out) / "done.jsonl")} == {H30[1][:-4]}
    assert not [f for _, _, files in os.walk(area(out)) for f in files if f.endswith(".part")]
    assert run(out, "spain-fetch", "--pause", "0") == 0
    assert {r["id"] for r in rows(area(out) / "done.jsonl")} == {n[:-4] for n in H30}


def waiting_copy(spain, tmp_path, size=3000, sizes=None):
    """H30[0] fetched under CNIG's id 1000; a new list names 2000 (`sizes`: its size texts); spain-fetch fetches the
    new version beside the held whole copy, into new/ (check first, S24). (out, the held bytes, the new path below
    the area of the waiting copy)."""
    out = fetched_area(spain, tmp_path, H30[:1])
    assert run(out, "spain-fetch", "--pause", "0") == 0
    held = spain.files[H30[0]]
    spain.files[H30[0]] = tiff(size, "new " + H30[0])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000, sizes=sizes), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    assert run(out, "spain-fetch", "--pause", "0") == 0
    waiting = "new/mdt50-h30/045/%s.%s.tif" % (H30[0][:-4], cf._version_tag(manifest_version(out, H30[0])))
    assert rows(area(out) / "incoming.jsonl")[-1]["path"] == waiting
    return out, held, waiting


def resolve_spain(out):
    """tools/mirror_tiles.py's view of the area's mdt50-h30: ([(file name, its path below the area, sha256)],
    missing, complete)."""
    import mirror_tiles as mt
    found = mt.Resolved()
    rasters = mt._resolve_fetched(mt.Fetched("spain", collection="mdt50-h30"), str(out), found, set())
    return ([(os.path.basename(p), os.path.relpath(p, area(out)).replace(os.sep, "/"), sha) for p, _, sha in rasters],
            found.missing, found.complete)


class Steps:
    """Every rename and every appended row of a command, in order (`moves`: (source, target) below the area;
    `rows`: (file name, row)); `kill(test)` raises Killed at the first step the test names (a kill between two
    steps)."""

    def __init__(self, monkeypatch, out):
        self.events, self.base, self.killer = [], str(area(out)), None
        real_move, real_append = cf._move, cf._append_jsonl

        def below(path):
            return os.path.relpath(path, self.base).replace(os.sep, "/")

        def move(area_, source, target):
            event = ("move", below(source), below(target))
            if self.killer and self.killer(event):
                self.killer = None
                raise Killed()
            real_move(area_, source, target)
            self.events.append(event)

        def append(path, row):
            event = ("row", os.path.basename(path), row)
            if self.killer and self.killer(event):
                self.killer = None
                raise Killed()
            real_append(path, row)
            self.events.append(event)
        monkeypatch.setattr(cf, "_move", move)
        monkeypatch.setattr(cf, "_append_jsonl", append)


def test_a_changed_version_moves_the_held_file_to_old_first(spain, tmp_path, monkeypatch):
    """Check first, then replace (S24): a new version of a held whole file is fetched into new/ beside it, the held
    file untouched and its row still the last, and mirror_tiles sees the area as before the fetch; spain-check with an
    inventory covering new/ then moves the held file to old/ first, the new copy to the path, writes its done row and
    then the incoming state, in that order; a second check with the same inventory (its line of the path is of the
    held bytes, of the same size and time as the new ones) changes nothing."""
    out = fetched_area(spain, tmp_path, H30[:1])
    assert run(out, "spain-fetch", "--pause", "0") == 0
    held = spain.files[H30[0]]
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    path = area(out) / rel
    spain.files[H30[0]] = tiff(3000, "new " + H30[0])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    before, ledger, seen = os.stat(path), (area(out) / "done.jsonl").read_bytes(), resolve_spain(out)
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked + 1
    waiting = "new/mdt50-h30/045/%s.2000-0-00.tif" % item_id
    after = os.stat(path)
    assert (after.st_ino, after.st_mtime_ns, after.st_size) == (before.st_ino, before.st_mtime_ns, before.st_size)
    assert path.read_bytes() == held and (area(out) / "done.jsonl").read_bytes() == ledger  # its row still the last
    assert (area(out) / waiting).read_bytes() == spain.files[H30[0]] and not (area(out) / "old").exists()
    sha = hashlib.sha256(spain.files[H30[0]]).hexdigest()
    row = rows(area(out) / "incoming.jsonl")[0]
    assert row == {"id": item_id, "collection": "mdt50-h30", "path": waiting, "target": rel, "sha256": sha,
                   "size": 3000, "version": "2000:0.00", "etag": '"%s"' % sha[:16], "last_modified": MTIME,
                   "fetched": row["fetched"], "state": "waiting"}
    assert resolve_spain(out) == seen  # the held copy's row, as before the fetch; nothing of new/
    assert seen == ([], ["%s (a newer version in the manifest)" % item_id], False)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked + 1  # a second fetch: nothing
    os.utime(area(out) / waiting, ns=(after.st_atime_ns, after.st_mtime_ns))  # the same size and time as the held
    lines = [inventory_line(rel, path), inventory_line(waiting, area(out) / waiting, sparse=1, checked=3)]
    inventory = write_inventory(tmp_path / "area.jsonl", lines)
    steps = Steps(monkeypatch, out)
    assert run(out, "spain-check", "--inventory", str(inventory)) == 0
    moves = [e[1:] for e in steps.events if e[0] == "move"]
    order = [e[:2] if e[0] == "move" else ("row", e[1], e[2].get("sha256")) for e in steps.events]
    assert order[-4:] == [("move", "mdt50-h30/045/" + H30[0]), ("move", waiting), ("row", "done.jsonl", sha),
                          ("row", "incoming.jsonl", sha)]
    assert moves == [(rel, "old/mdt50-h30/045/%s.1000-0-00.tif" % item_id), (waiting, rel)]
    assert (area(out) / "old" / "mdt50-h30" / "045" / ("%s.1000-0-00.tif" % item_id)).read_bytes() == held
    assert path.read_bytes() == spain.files[H30[0]] and not (area(out) / waiting).exists()
    last = cf.spain_ledger(str(area(out)))[item_id]
    assert last == {"id": item_id, "collection": "mdt50-h30", "path": rel, "sha256": sha, "size": 3000,
                    "version": "2000:0.00", "etag": row["etag"], "last_modified": MTIME, "fetched": row["fetched"],
                    "check": "decoded", "checked": last["checked"], "blocks_sparse": 1, "verified": False}
    assert rows(area(out) / "incoming.jsonl")[-1] == dict(row, state="taken",
                                                          checked=rows(area(out) / "incoming.jsonl")[-1]["checked"])
    assert resolve_spain(out) == ([(H30[0], rel, sha)], [], True)  # the new copy: the listed version's input
    state = files_of(out)
    assert run(out, "spain-check", "--inventory", str(inventory)) == 0  # the same inventory again: nothing changes
    assert files_of(out) == state
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked + 1


def files_of(out):
    """`tree` of the area without the lock run's own files (fetch.log, fetch.lock) and status.json."""
    found = tree(area(out))
    for name in ("fetch.log", "fetch.lock", "status.json"):
        found.pop(name, None)
    return found


def adopted(spain, tmp_path, decode="ok"):
    """One file adopted by a hard link from a source folder (its list kept, the manifest planned)."""
    out, source = tmp_path / "out", tmp_path / "src"
    source.mkdir()
    add(spain, H30[:1])
    (source / H30[0]).write_bytes(spain.files[H30[0]])
    assert keep(tmp_path, out, listing(spain, H30[:1]), "2026-11-20T10:00:00Z") == 0
    inventory = write_inventory(tmp_path / "inv.jsonl", [inventory_line(H30[0], source / H30[0])])
    lists = rows(area(out) / "lists.jsonl")[0]["file"]
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
               "--link") == 0
    assert run(out, "spain-plan") == 0
    return out, source


def test_a_damaged_adopted_file_is_replaced_and_its_source_keeps_its_bytes(spain, tmp_path):
    out, source = adopted(spain, tmp_path)
    before = stamps(source)
    path = area(out) / "mdt50-h30" / "045" / H30[0]
    assert run(out, "spain-fetch", "--pause", "0") == 0 and spain.log == []  # held whole: nothing asked
    later = write_inventory(tmp_path / "area.jsonl", [inventory_line("mdt50-h30/045/" + H30[0], path,
                                                                     decode="failed")])
    assert run(out, "spain-check", "--inventory", str(later)) == 0
    last = cf.spain_ledger(str(area(out)))[H30[0][:-4]]
    assert last["sha256"] is None and last["check"] == "damaged: decode failed (block 3: bad data)"
    assert last["was_sha256"] == hashlib.sha256((source / H30[0]).read_bytes()).hexdigest()
    moved = area(out) / "old" / "mdt50-h30" / "045" / ("%s.1000-0-00.damaged.tif" % H30[0][:-4])
    assert os.path.samefile(moved, source / H30[0]) and not os.path.exists(path)
    spain.files[H30[0]] = tiff(3000, "fixed " + H30[0])  # CNIG's good copy: good bytes after a damaged row
    assert run(out, "spain-fetch", "--pause", "0") == 0
    assert path.read_bytes() == spain.files[H30[0]] and not os.path.samefile(path, source / H30[0])
    assert stamps(source) == before and len(spain.log) == 1
    assert cf.spain_ledger(str(area(out)))[H30[0][:-4]]["check"] == "fetched"
    assert not (area(out) / "new").exists()  # no whole copy was held: fetched to its path, as before check first


def test_a_changed_version_of_an_adopted_file_leaves_its_source(spain, tmp_path):
    out, source = adopted(spain, tmp_path)
    before = stamps(source)
    spain.files[H30[0]] = tiff(3000, "v2 " + H30[0])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=3000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0 and run(out, "spain-fetch", "--pause", "0") == 0
    path, waiting = area(out) / "mdt50-h30" / "045" / H30[0], "new/mdt50-h30/045/%s.3000-0-00.tif" % H30[0][:-4]
    assert stamps(source) == before and os.path.samefile(path, source / H30[0])  # the held link stays while it waits
    inventory = write_inventory(tmp_path / "new.jsonl", [inventory_line(waiting, area(out) / waiting)])
    assert run(out, "spain-check", "--inventory", str(inventory)) == 0  # decoded whole: it takes the link's place
    assert stamps(source) == before and path.read_bytes() == spain.files[H30[0]]
    assert os.path.samefile(area(out) / "old" / "mdt50-h30" / "045" / ("%s.1000-0-00.tif" % H30[0][:-4]),
                            source / H30[0])


# check

def test_check_marks_decoded_and_damaged(spain, tmp_path):
    out = fetched_area(spain, tmp_path)
    assert run(out, "spain-fetch", "--pause", "0") == 0
    paths = {n: area(out) / "mdt50-h30" / "045" / n for n in H30}
    sha = {n: hashlib.sha256(spain.files[n]).hexdigest() for n in H30}
    lines = [inventory_line("mdt50-h30/045/" + H30[0], paths[H30[0]], sparse=1, checked=3),
             inventory_line("mdt50-h30/045/" + H30[1], paths[H30[1]], failed=2),
             inventory_line("mdt50-h30/045/" + H30[2], paths[H30[2]], decode="skipped"),
             inventory_line("mdt50-h30/045/elsewhere.tif", paths[H30[0]])]
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "inv.jsonl", lines))) == 0
    ledger = cf.spain_ledger(str(area(out)))
    first = ledger[H30[0][:-4]]  # "sparse" with the row's sha256: decoded, as the server gave it
    assert first["check"] == "decoded" and first["sha256"] == sha[H30[0]] and first["blocks_sparse"] == 1
    assert first["verified"] is False and first["checked"]
    second = ledger[H30[1][:-4]]  # a fetched file: its bytes as CNIG sent them, damaged as served at once (S25)
    assert second["sha256"] is None and second["was_sha256"] == sha[H30[1]]
    assert second["check"] == "damaged as served: decode failed (2 blocks do not decode; block 3: bad data)"
    assert ledger[H30[2][:-4]]["check"] == "fetched"  # "skipped": nothing changes
    assert not paths[H30[1]].exists()
    assert (area(out) / "old" / "mdt50-h30" / "045" / ("%s.1001-0-00.damaged.tif" % H30[1][:-4])).read_bytes() == \
        spain.files[H30[1]]
    count = len(rows(area(out) / "done.jsonl"))
    assert run(out, "spain-check", "--inventory", str(tmp_path / "inv.jsonl")) == 0
    assert len(rows(area(out) / "done.jsonl")) == count  # decoded already, damaged no longer held: nothing new
    stale = dict(inventory_line("mdt50-h30/045/" + H30[2], paths[H30[2]], sha="b" * 64, failed=1), bytes=17)
    other = [stale,  # another sha256 and the file changed since that scan: the line is not about these bytes
             inventory_line("mdt50-h30/045/" + H30[0], paths[H30[0]], failed=1), unread_line("mdt50-h30/045/" + H30[0])]
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "other.jsonl", other))) == 0
    assert len(rows(area(out) / "done.jsonl")) == count and paths[H30[2]].exists() and paths[H30[0]].exists()
    verified = [inventory_line("mdt50-h30/045/" + H30[0], paths[H30[0]])]
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "v.jsonl", verified))) == 0
    assert cf.spain_ledger(str(area(out)))[H30[0][:-4]]["verified"] is True
    paths[H30[2]].write_bytes(tiff(3000, "changed on disk"))  # bytes at the path that are not the row's
    current = [inventory_line("mdt50-h30/045/" + H30[2], paths[H30[2]])]
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "c.jsonl", current))) == 0
    third = cf.spain_ledger(str(area(out)))[H30[2][:-4]]
    assert third["sha256"] is None and third["check"] == "damaged: its sha256 is not its row's"
    assert third["was_sha256"] is None  # undescribed bytes, not shown damaged
    assert (area(out) / "old" / "mdt50-h30" / "045" / ("%s.unrecorded.tif" % H30[2][:-4])).read_bytes() == \
        tiff(3000, "changed on disk")  # never filed under the row's version
    spain.files[H30[1]] = tiff(3000, "good " + H30[1])
    assert run(out, "spain-fetch", "--pause", "0") == 0  # the unrecorded one fetched again, the served one not
    ledger = cf.spain_ledger(str(area(out)))
    assert ledger[H30[1][:-4]]["sha256"] is None
    assert ledger[H30[2][:-4]]["sha256"] == hashlib.sha256(spain.files[H30[2]]).hexdigest()
    assert run(out, "spain-fetch", "--pause", "0", "--retry-served") == 0  # on the user's word
    assert cf.spain_ledger(str(area(out)))[H30[1][:-4]]["sha256"] == hashlib.sha256(spain.files[H30[1]]).hexdigest()


def test_a_move_that_fails_in_check_is_that_files_error(spain, tmp_path, monkeypatch, capsys):
    out = fetched_area(spain, tmp_path)
    assert run(out, "spain-fetch", "--pause", "0") == 0
    paths = {n: area(out) / "mdt50-h30" / "045" / n for n in H30}
    real = cf._move

    def held_open(area_, source, target):
        if os.path.basename(source) == H30[0]:
            raise PermissionError(13, "The process cannot access the file because it is being used")
        return real(area_, source, target)
    monkeypatch.setattr(cf, "_move", held_open)
    lines = [inventory_line("mdt50-h30/045/" + n, paths[n], failed=1) for n in H30[:2]]
    capsys.readouterr()
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "inv.jsonl", lines))) == \
        cf.EXIT_ERROR
    err = capsys.readouterr().err
    assert "1 files could not be moved aside" in err and H30[0][:-4] + ": not moved (PermissionError" in err
    ledger = cf.spain_ledger(str(area(out)))
    assert ledger[H30[0][:-4]]["check"] == "fetched" and paths[H30[0]].exists()  # no damaged row for it
    assert ledger[H30[1][:-4]]["sha256"] is None and not paths[H30[1]].exists()  # the check went on


def test_a_kill_in_check_between_the_move_and_its_row_is_fetched_again(spain, tmp_path, capsys):
    out = fetched_area(spain, tmp_path, H30[:1])
    assert run(out, "spain-fetch", "--pause", "0") == 0
    rel = "mdt50-h30/045/" + H30[0]
    cf._aside(str(area(out)), rel, "1000:0.00", "damaged", lambda *a, **k: None)  # moved, then a kill
    capsys.readouterr()
    assert run(out, "spain-diff") == 0
    assert json.loads((area(out) / "diff.json").read_text(encoding="utf-8"))["collections"]["mdt50-h30"][
        "missing"] == 1
    assert run(out, "spain-plan") == 0 and "recorded, file missing (not held): 1" in capsys.readouterr().out
    assert run(out, "status") == 0 and "recorded, file missing: 1" in capsys.readouterr().out
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0
    assert "recorded, file missing (not held, fetched again): 1" in capsys.readouterr().out
    assert len(spain.log) == asked + 1 and (area(out) / rel).read_bytes() == spain.files[H30[0]]
    assert len([r for r in rows(area(out) / "done.jsonl") if r["id"] == H30[0][:-4]]) == 2


def test_a_file_at_a_path_with_no_row_is_never_recorded(spain, tmp_path):
    """The code review's case C: a copy cut short (TIFF magic, 700 of 3000 bytes) at a manifest path with no row."""
    out = tmp_path / "out"
    add(spain, H30[:1])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000, sizes={H30[0]: "0.01"}),
                "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    path = area(out) / "mdt50-h30" / "045" / H30[0]
    path.parent.mkdir(parents=True)
    path.write_bytes(spain.files[H30[0]][:700])
    assert run(out, "spain-fetch", "--pause", "0") == 0
    done = rows(area(out) / "done.jsonl")
    assert [r["size"] for r in done] == [3000] and done[0]["check"] == "fetched" and len(spain.log) == 1
    assert path.read_bytes() == spain.files[H30[0]]
    unrecorded = area(out) / "old" / "mdt50-h30" / "045" / ("%s.unrecorded.tif" % H30[0][:-4])
    assert unrecorded.read_bytes() == spain.files[H30[0]][:700] and not (area(out) / "new").exists()


def test_a_kill_between_the_rename_and_its_row_files_nothing_under_the_old_version(spain, tmp_path):
    """The code review's case E: the new bytes renamed in, then a kill before their row; the ledger's last row is
    the older version's."""
    out = fetched_area(spain, tmp_path, H30[:1])
    assert run(out, "spain-fetch", "--pause", "0") == 0
    old_body = spain.files[H30[0]]
    spain.files[H30[0]] = tiff(3000, "new " + H30[0])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    rel = "mdt50-h30/045/" + H30[0]
    cf._aside(str(area(out)), rel, "1000:0.00", "", lambda *a, **k: None)  # the fetch moved the old one aside ...
    (area(out) / rel).write_bytes(spain.files[H30[0]])  # ... renamed the new .part in, then a kill
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0
    old = area(out) / "old" / "mdt50-h30" / "045"
    assert (old / ("%s.1000-0-00.tif" % H30[0][:-4])).read_bytes() == old_body
    assert (old / ("%s.unrecorded.tif" % H30[0][:-4])).read_bytes() == spain.files[H30[0]]
    assert sorted(os.listdir(old)) == sorted(["%s.1000-0-00.tif" % H30[0][:-4], "%s.unrecorded.tif" % H30[0][:-4]])
    last = cf.spain_ledger(str(area(out)))[H30[0][:-4]]
    assert last["version"] == "2000:0.00" and last["check"] == "fetched" and len(spain.log) == asked + 1
    assert not (area(out) / "new").exists()  # bytes no whole row describes: never a held copy to wait beside


def test_damaged_bytes_served_again_are_asked_once_per_version(spain, tmp_path, capsys):
    out, source = tmp_path / "out", tmp_path / "src"
    source.mkdir()
    add(spain, H30[:1])
    (source / H30[0]).write_bytes(spain.files[H30[0]])
    assert keep(tmp_path, out, listing(spain, H30[:1]), "2026-11-20T10:00:00Z") == 0
    inventory = write_inventory(tmp_path / "inv.jsonl", [inventory_line(H30[0], source / H30[0], failed=1)])
    lists = rows(area(out) / "lists.jsonl")[0]["file"]
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
               "--link") == 0
    assert run(out, "spain-plan") == 0
    capsys.readouterr()
    assert run(out, "spain-fetch", "--pause", "0") == 0  # CNIG serves the same damaged bytes
    assert "damaged as served" in capsys.readouterr().err and len(spain.log) == 1
    last = cf.spain_ledger(str(area(out)))[H30[0][:-4]]
    assert last["sha256"] is None and last["was_sha256"] == hashlib.sha256(spain.files[H30[0]]).hexdigest()
    assert last["check"] == "damaged as served: decode failed (1 blocks do not decode; block 3: bad data)"
    assert last["version"] == "1000:0.00" and last["size"] == 3000
    assert not [f for _, _, files in os.walk(area(out)) for f in files if f.endswith((".tif", ".part"))]
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == 1  # not asked again
    capsys.readouterr()
    assert run(out, "spain-diff") == 0
    assert json.loads((area(out) / "diff.json").read_text(encoding="utf-8"))["collections"]["mdt50-h30"][
        "served"] == 1
    assert run(out, "status") == 0 and "damaged as served: 1" in capsys.readouterr().out
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == 2  # another version: asked again
    assert cf.spain_ledger(str(area(out)))[H30[0][:-4]]["version"] == "2000:0.00"
    spain.files[H30[0]] = tiff(3000, "good " + H30[0])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=3000), "2026-12-02T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0 and run(out, "spain-fetch", "--pause", "0") == 0
    last = cf.spain_ledger(str(area(out)))[H30[0][:-4]]
    assert last["check"] == "fetched" and last["sha256"] == hashlib.sha256(spain.files[H30[0]]).hexdigest()
    assert (area(out) / last["path"]).read_bytes() == spain.files[H30[0]]


def test_retry_served_undoes_a_false_failed_verdict(spain, tmp_path, capsys):
    out, source = tmp_path / "out", tmp_path / "src"
    source.mkdir()
    add(spain, H30[:1])
    (source / H30[0]).write_bytes(spain.files[H30[0]])
    assert keep(tmp_path, out, listing(spain, H30[:1]), "2026-11-20T10:00:00Z") == 0
    inventory = write_inventory(tmp_path / "inv.jsonl", [inventory_line(H30[0], source / H30[0], failed=1)])
    lists = rows(area(out) / "lists.jsonl")[0]["file"]
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
               "--link") == 0
    assert run(out, "spain-plan") == 0 and run(out, "spain-fetch", "--pause", "0") == 0
    assert cf.spain_ledger(str(area(out)))[H30[0][:-4]]["check"].startswith("damaged as served") and \
        len(spain.log) == 1
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == 1  # without the flag: nothing
    capsys.readouterr()
    assert run(out, "spain-fetch", "--pause", "0", "--retry-served") == 0 and len(spain.log) == 2
    assert "asked again: --retry-served" in capsys.readouterr().out
    last = cf.spain_ledger(str(area(out)))[H30[0][:-4]]
    assert last["check"] == "fetched" and last["retried"] is True
    assert last["sha256"] == hashlib.sha256(spain.files[H30[0]]).hexdigest()  # the same bytes, recorded
    path = area(out) / last["path"]
    assert path.read_bytes() == spain.files[H30[0]]
    assert run(out, "spain-fetch", "--pause", "0", "--retry-served") == 0 and len(spain.log) == 2  # held now
    check = write_inventory(tmp_path / "area.jsonl", [inventory_line(last["path"], path)])
    assert run(out, "spain-check", "--inventory", str(check)) == 0  # judged like any fetched file
    assert cf.spain_ledger(str(area(out)))[H30[0][:-4]]["check"] == "decoded"


ZERO_NAMES = ["MDT50CM-ETRS89-H30-0458-1-%d-COB3-V1.tif" % i for i in range(1, 7)]
AFTER_ZEROS = "MDT50CM-ETRS89-H30-0458-2-1-COB3-V1.tif"  # sorts after them: fetched once they are settled


def zero_adopted(spain, tmp_path, names, more=(), damage="zeros"):
    """`names` adopted from damaged copies (damage "zeros": rows "its first 16 bytes are zero"; "failed": rows
    "decode failed"), `more` listed and not held; the manifest planned."""
    out, source = tmp_path / "out", tmp_path / "src"
    source.mkdir()
    add(spain, list(names) + list(more))
    for name in names:
        (source / name).write_bytes(b"\x00" * 3000 if damage == "zeros" else spain.files[name])
    assert keep(tmp_path, out, listing(spain, list(names) + list(more)), "2026-11-20T10:00:00Z") == 0
    inventory = write_inventory(tmp_path / "inv.jsonl", [
        inventory_line(name, source / name, magic="zeros", decode="skipped") if damage == "zeros" else
        inventory_line(name, source / name, failed=1) for name in names])
    lists = rows(area(out) / "lists.jsonl")[0]["file"]
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
               "--link") == 0
    assert run(out, "spain-plan") == 0
    return out


def test_a_known_zero_start_served_again_is_recorded_not_failed(spain, tmp_path, capsys):
    """The user's 792 files whose first bytes are zero: CNIG serving that start again is recorded as damaged as
    served after 8 bytes, never a failed file, so six in a row do not stop the run and the file after them is
    fetched; such an id is not asked again, counts as served, and --retry-served asks it again."""
    out = zero_adopted(spain, tmp_path, ZERO_NAMES, more=[AFTER_ZEROS])
    for name in ZERO_NAMES:
        spain.actions[name] = ["zeros"]
    capsys.readouterr()
    assert run(out, "spain-fetch", "--pause", "0", "--retries", "0") == 0
    assert "served with its first 8 bytes zero" in capsys.readouterr().err
    ledger = cf.spain_ledger(str(area(out)))
    for name in ZERO_NAMES:
        last = ledger[name[:-4]]
        assert last["check"] == "damaged as served: its first 8 bytes are zero"
        assert last["sha256"] is None and last["was_sha256"] is None and last["size"] == 3000
        assert last["etag"] and last["last_modified"] == MTIME and last["version"] == manifest_version(out, name)
    assert ledger[AFTER_ZEROS[:-4]]["check"] == "fetched"
    assert not os.path.exists(area(out) / "failed.jsonl")
    assert not [f for _, _, files in os.walk(area(out)) for f in files if f.endswith(".part") or f in ZERO_NAMES]
    assert json.load(open(area(out) / "status.json", encoding="utf-8"))["state"] == "finished"
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked  # not asked again
    capsys.readouterr()
    assert run(out, "spain-diff") == 0
    assert json.loads((area(out) / "diff.json").read_text(encoding="utf-8"))["collections"]["mdt50-h30"][
        "served"] == 6
    assert run(out, "status") == 0 and "damaged as served: 6" in capsys.readouterr().out
    spain.actions[ZERO_NAMES[0]] = ["zeros"]  # still served so: recorded again; the others come whole now
    assert run(out, "spain-fetch", "--pause", "0", "--retry-served") == 0 and len(spain.log) == asked + 6
    ledger = cf.spain_ledger(str(area(out)))
    assert ledger[ZERO_NAMES[0][:-4]]["check"] == "damaged as served: its first 8 bytes are zero"
    for name in ZERO_NAMES[1:]:
        last = ledger[name[:-4]]
        assert last["check"] == "fetched" and last["retried"] is True
        assert (area(out) / last["path"]).read_bytes() == spain.files[name]


def manifest_version(out, name):
    return next(r["version"] for r in rows(area(out) / "manifest.jsonl") if r["id"] == name[:-4])


@pytest.mark.parametrize("held, action", [("zeros", "page"), (None, "zeros"), ("failed", "zeros"),
                                          ("zeros", "nolength")])
def test_other_starts_still_stop_the_run_at_five(spain, tmp_path, held, action):
    """Only a zero start with a Content-Length of an id whose earlier copy started so is recorded: an error page
    answered with 200 for those ids, zeros for ids never held (an outage serving zeros) or for ids damaged otherwise
    (decode failed), and zeros without a Content-Length are failed files: five in a row stop the run and nothing is
    recorded as served."""
    if held:
        out = zero_adopted(spain, tmp_path, ZERO_NAMES, more=[AFTER_ZEROS], damage=held)
    else:
        out = fetched_area(spain, tmp_path, ZERO_NAMES + [AFTER_ZEROS])
    for name in ZERO_NAMES:
        if action == "nolength":
            spain.files[name] = b"\x00" * 3000
        spain.actions[name] = [action]
    assert run(out, "spain-fetch", "--pause", "0", "--retries", "0") == cf.EXIT_FAILURES
    assert len(rows(area(out) / "failed.jsonl")) == 5
    ledger = cf.spain_ledger(str(area(out)))
    assert not any(str(r.get("check")).startswith("damaged as served") for r in ledger.values())
    assert AFTER_ZEROS[:-4] not in ledger  # the run stopped before it
    assert not [f for _, _, files in os.walk(area(out)) for f in files if f.endswith(".part")]


def test_recorded_zero_starts_do_not_break_the_failures_in_a_row(spain, tmp_path):
    """Known and unknown ids alternating, every one answered with zeros (an outage): a recorded zero start neither
    adds to nor ends the failures in a row, so the fifth unknown id stops the run, and the known ids met before it
    are recorded. (The code review's probe of 2026-12-05.)"""
    known = ["MDT50CM-ETRS89-H30-0458-%s-COB3-V1.tif" % s for s in ("1-1", "1-3", "1-5", "1-7", "2-1", "2-3")]
    unknown = ["MDT50CM-ETRS89-H30-0458-%s-COB3-V1.tif" % s for s in ("1-2", "1-4", "1-6", "1-8", "2-2", "2-4")]
    out = zero_adopted(spain, tmp_path, known, more=unknown)
    for name in known + unknown:
        spain.actions[name] = ["zeros"]
    assert run(out, "spain-fetch", "--pause", "0", "--retries", "0") == cf.EXIT_FAILURES
    assert [r["id"] for r in rows(area(out) / "failed.jsonl")] == [n[:-4] for n in unknown[:5]]
    ledger = cf.spain_ledger(str(area(out)))
    served = sorted(n for n in known if ledger[n[:-4]]["check"].startswith("damaged as served"))
    assert served == sorted(known[:5])


@pytest.mark.parametrize("ending", ["same damaged bytes", "zero start"])
def test_a_trouble_settled_by_a_later_attempt_does_not_make_the_exit_an_error(spain, tmp_path, monkeypatch, capsys,
                                                                              ending):
    """Attempt 1: a file at the path cannot be moved aside (that file's error). Attempt 2 settles the id as damaged
    as served (the same damaged bytes, or a known zero start): its trouble is cleared, the exit code is 0. (The code
    review's probe of 2026-12-05.)"""
    if ending == "zero start":
        name = ZERO_NAMES[0]
        out = zero_adopted(spain, tmp_path, [name])
        spain.actions[name] = ["zeros", "zeros"]
    else:
        name = H30[0]
        out = zero_adopted(spain, tmp_path, [name], damage="failed")
    path = area(out) / "mdt50-h30" / "045" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"stray")
    real, failures = cf._move, []

    def held_once(area_, src, target):
        if not failures:
            failures.append(target)
            raise PermissionError(13, "The process cannot access the file because it is being used")
        return real(area_, src, target)
    monkeypatch.setattr(cf, "_move", held_once)
    capsys.readouterr()
    assert run(out, "spain-fetch", "--pause", "0", "--retries", "1") == 0
    assert failures and "moves that failed" not in capsys.readouterr().err
    assert cf.spain_ledger(str(area(out)))[name[:-4]]["check"].startswith("damaged as served: ")


if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    _K32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _K32.CreateFileW.restype = wintypes.HANDLE
    _K32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                 wintypes.DWORD, wintypes.HANDLE]
    _K32.CloseHandle.argtypes = [wintypes.HANDLE]


@pytest.mark.skipif(os.name != "nt", reason="a Windows share mode")
def test_a_part_held_open_by_a_reader_is_that_files_error(spain, tmp_path, monkeypatch, capsys):
    """A reader holds the fetched .part open with read sharing only (no write, no delete), as a virus scanner may:
    the rename fails, and on the retry the stale .part cannot be removed either: both that file's error, the run
    goes on to the end (without the removal, download's open("wb") fails and the run ends "stopped: error"). (The
    code review's probe of 2026-12-05.)"""
    out = fetched_area(spain, tmp_path)
    real, handles = cf._move, []

    def holding(area_, src, target):
        if os.path.basename(target) == H30[0] and src.endswith(".part") and not handles:
            handle = _K32.CreateFileW(str(src), 0x80000000, 1, None, 3, 0, None)  # GENERIC_READ, FILE_SHARE_READ
            assert handle not in (None, wintypes.HANDLE(-1).value), ctypes.get_last_error()
            handles.append(handle)
        return real(area_, src, target)
    monkeypatch.setattr(cf, "_move", holding)
    try:
        capsys.readouterr()
        code = run(out, "spain-fetch", "--pause", "0", "--retries", "1")
        err = capsys.readouterr().err
    finally:
        for handle in handles:
            _K32.CloseHandle(handle)
    state = json.load(open(area(out) / "status.json", encoding="utf-8"))["state"]
    assert handles and code == cf.EXIT_ERROR and state.startswith("finished")
    assert err.count(H30[0][:-4] + ": PermissionError") >= 2
    assert len(cf.spain_ledger(str(area(out)))) == len(H30) - 1


def test_undescribed_bytes_are_never_damaged_as_served(spain, tmp_path):
    """The code review's case S: a fetch killed after place() renamed a good file in and before its row; spain-check
    of the area moves it to .unrecorded; CNIG's same good bytes then end "fetched", never "damaged as served"."""
    out = fetched_area(spain, tmp_path, H30[:1])
    assert run(out, "spain-fetch", "--pause", "0") == 0
    spain.files[H30[0]] = tiff(3000, "version 2 " + H30[0])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    rel = "mdt50-h30/045/" + H30[0]
    path = area(out) / rel
    cf._aside(str(area(out)), rel, "1000:0.00", "", lambda *a, **k: None)  # address() of the new fetch ...
    path.write_bytes(spain.files[H30[0]])  # ... place() renamed the good .part in, then a kill before its row
    check = write_inventory(tmp_path / "area.jsonl", [inventory_line(rel, path)])
    assert run(out, "spain-check", "--inventory", str(check)) == 0
    row = cf.spain_ledger(str(area(out)))[H30[0][:-4]]
    assert row["check"] == "damaged: its sha256 is not its row's" and row["was_sha256"] is None
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked + 1
    last = cf.spain_ledger(str(area(out)))[H30[0][:-4]]
    assert last["check"] == "fetched" and last["version"] == "2000:0.00"
    assert last["sha256"] == hashlib.sha256(spain.files[H30[0]]).hexdigest() and path.exists()
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked + 1  # held: nothing asked


def test_adopt_takes_a_good_copy_when_a_failed_copy_of_the_id_sorts_first(spain, tmp_path, capsys):
    out, source = tmp_path / "out", tmp_path / "src"
    add(spain, H30[:2])
    for sub, body in (("a", tiff(3000, "zeroed " + H30[0])), ("b", spain.files[H30[0]])):
        (source / sub).mkdir(parents=True)
        (source / sub / H30[0]).write_bytes(body)
    (source / "a" / H30[1]).write_bytes(spain.files[H30[1]])
    (source / "b" / H30[1]).write_bytes(spain.files[H30[1]])
    assert keep(tmp_path, out, listing(spain, H30[:2]), "2026-11-20T10:00:00Z") == 0
    inventory = write_inventory(tmp_path / "inv.jsonl", [
        inventory_line("a/" + H30[0], source / "a" / H30[0], failed=1),
        inventory_line("b/" + H30[0], source / "b" / H30[0]),
        inventory_line("a/" + H30[1], source / "a" / H30[1], failed=1),
        inventory_line("b/" + H30[1], source / "b" / H30[1], magic="zeros", decode="skipped")])
    lists = rows(area(out) / "lists.jsonl")[0]["file"]
    capsys.readouterr()
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
               "--link") == 0
    said = capsys.readouterr().out
    assert "ids with more than one copy in the inventory: 2" in said and "marked damaged in the ledger" in said
    done = rows(area(out) / "done.jsonl")
    first = [r for r in done if r["id"] == H30[0][:-4]]
    assert len(first) == 1 and first[0]["adopted"] is True  # no damaged row for an id that got adopted
    assert os.path.samefile(area(out) / first[0]["path"], source / "b" / H30[0])
    second = [r for r in done if r["id"] == H30[1][:-4]]  # both copies damaged: one row, from the first copy
    assert len(second) == 1 and second[0]["sha256"] is None and second[0]["check"].startswith("damaged: decode")


@pytest.mark.skipif(os.name != "nt", reason="junctions are Windows'")
def test_a_junction_inside_the_area_gets_nothing_made_or_recorded_behind_it(spain, tmp_path, capsys):
    import _winapi
    out, source = tmp_path / "out", tmp_path / "src"
    source.mkdir()
    add(spain, H30[:1])
    (source / H30[0]).write_bytes(spain.files[H30[0]])
    assert keep(tmp_path, out, listing(spain, H30[:1]), "2026-11-20T10:00:00Z") == 0
    lists = rows(area(out) / "lists.jsonl")[0]["file"]
    inventory = write_inventory(tmp_path / "inv.jsonl", [inventory_line(H30[0], source / H30[0])])
    before = stamps(source)
    links = []
    try:
        # G1: area/mdt50-h30/045 leads to the flat --from: the target "exists" as the user's own file
        (area(out) / "mdt50-h30").mkdir()
        _winapi.CreateJunction(str(source), str(area(out) / "mdt50-h30" / "045"))
        links.append(area(out) / "mdt50-h30" / "045")
        capsys.readouterr()
        assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
                   "--link") == cf.EXIT_ERROR
        said = capsys.readouterr()
        assert "not taken, its path in the area leads outside the area: 1" in said.out
        assert "1 files' paths in the area lead outside it" in said.err
        assert not os.path.exists(area(out) / "done.jsonl")
        os.rmdir(links.pop())
        # G2 and the fetch: area/mdt50-h30 leads elsewhere; the other collection's file is still fetched
        outside = tmp_path / "elsewhere"
        outside.mkdir()
        os.rmdir(area(out) / "mdt50-h30")
        _winapi.CreateJunction(str(outside), str(area(out) / "mdt50-h30"))
        links.append(area(out) / "mdt50-h30")
        other = "MDT02-ETRS89-HU30-0914C-1-COB2.tif"
        add(spain, [other])
        assert keep(tmp_path, out, listing(spain, H30[:1] + [other], start=3000), "2026-12-01T10:00:00Z") == 0
        assert run(out, "spain-plan") == 0
        capsys.readouterr()
        assert run(out, "spain-fetch", "--pause", "0", "--retries", "0") == cf.EXIT_ERROR
        assert "refused by the guard" in capsys.readouterr().err
        assert os.listdir(outside) == []  # no folder made behind the junction
        assert rows(area(out) / "failed.jsonl")[-1]["id"] == H30[0][:-4]
        assert cf.spain_ledger(str(area(out)))[other[:-4]]["check"] == "fetched"  # the run went on
        assert (area(out) / "mdt02-h30" / "091" / other).read_bytes() == spain.files[other]
        # a list's folder leading out: nothing opened there
        os.rename(area(out) / "lists", tmp_path / "lists-kept")
        _winapi.CreateJunction(str(outside), str(area(out) / "lists"))
        links.append(area(out) / "lists")
        answer = tmp_path / "again.txt"
        answer.write_bytes(listing(spain, [other], start=4000))
        assert run(out, "spain-lists", "--import", str(answer), "--taken", "2026-12-02T10:00:00Z") == cf.EXIT_ERROR
        assert os.listdir(outside) == []
    finally:
        for link in links:
            os.rmdir(link)
    assert stamps(source) == before
    spot = tmp_path / "spain"
    rel = "mdt50-h30/045/" + H30[0]
    made = []
    for n in range(3):
        (spot / "mdt50-h30" / "045").mkdir(parents=True, exist_ok=True)
        (spot / rel).write_bytes(b"II*\x00%d" % n)
        made.append(cf._aside(str(spot), rel, "1000:0.00", "", lambda *a, **k: None))
    stem = "old/mdt50-h30/045/" + H30[0][:-4]
    assert made == [stem + ".1000-0-00.tif", stem + ".1000-0-00.2.tif", stem + ".1000-0-00.3.tif"]
    assert [(spot / m).read_bytes() for m in made] == [b"II*\x000", b"II*\x001", b"II*\x002"]
    assert cf._version_tag("12:3,45 b") == "12-3-45-b" and cf._version_tag(None) == "unknown"


def test_fits_boundaries():
    assert cf._fits(131072, 0.12) and cf._fits(131072, 0.13)  # 0.125 MiB: either rounding of the half
    assert cf._fits(5242, 0.0) and not cf._fits(5243, 0.0)  # 0.004999 and 0.005001 MiB
    assert not cf._fits(None, 0.0) and not cf._fits(3000.0, 0.0)


def test_a_list_larger_than_the_cap_is_refused(spain, tmp_path, monkeypatch, capsys):
    add(spain, H30)
    spain.list_body = listing(spain, H30)
    monkeypatch.setattr(cf, "SPAIN_LIST_CAP", len(spain.list_body) - 1)
    out = tmp_path / "out"
    assert run(out, "spain-lists", "--jnlp", str(jnlp(tmp_path / "j"))) == cf.EXIT_ERROR
    path = tmp_path / "answer.txt"
    path.write_bytes(spain.list_body)
    assert run(out, "spain-lists", "--import", str(path), "--taken", "2026-11-20T10:00:00Z") == cf.EXIT_ERROR
    assert "larger than" in capsys.readouterr().err and not os.path.exists(area(out) / "lists.jsonl")
    monkeypatch.setattr(cf, "SPAIN_LIST_CAP", len(spain.list_body))
    assert run(out, "spain-lists", "--import", str(path), "--taken", "2026-11-20T10:00:00Z") == 0
    lists = rows(area(out) / "lists.jsonl")[0]["file"]
    monkeypatch.setattr(cf, "SPAIN_LIST_CAP", len(spain.list_body) - 1)
    inventory = write_inventory(tmp_path / "inv.jsonl", [])
    (tmp_path / "src").mkdir()
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(tmp_path / "src"), "--list",
               lists) == cf.EXIT_ERROR
    assert "--list 1 of 1: larger than" in capsys.readouterr().err


def test_spains_commands_stop_on_a_held_lock_unless_no_lock(spain, tmp_path, monkeypatch):
    out, source, names, inventory, lists = adopt_setup(spain, tmp_path)

    def held(f):  # another process holds fetch.lock
        raise OSError(errno.EAGAIN, os.strerror(errno.EAGAIN))
    monkeypatch.setattr(cf, "_lock_file", held)
    check = write_inventory(tmp_path / "check.jsonl", [])
    answer = tmp_path / "again.txt"
    answer.write_bytes(listing(spain, H30))
    commands = [("spain-lists", "--import", str(answer), "--taken", "2026-11-21T10:00:00Z"),
                ("spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists, "--link"),
                ("spain-plan", "--allow-gone", "9"), ("spain-check", "--inventory", str(check)),
                ("spain-restore", "--inventory", str(check), "--apply"),
                ("spain-fetch", "--pause", "0", "--limit", "0")]
    for command in commands:
        assert run(out, *command) == cf.EXIT_LOCKED, command[0]
    assert not os.path.exists(area(out) / "done.jsonl") and not os.path.exists(area(out) / "manifest.jsonl")
    assert len(rows(area(out) / "lists.jsonl")) == 1
    for command in commands:
        assert run(out, *command, "--no-lock") == 0, command[0]
    assert os.path.exists(area(out) / "manifest.jsonl") and os.path.exists(area(out) / "done.jsonl")
    assert len(rows(area(out) / "lists.jsonl")) == 2


# the reader: tools/mirror_tiles.py

def test_mirror_tiles_reads_the_area_unchanged(spain, tmp_path):
    import mirror_tiles as mt
    out = fetched_area(spain, tmp_path)
    assert run(out, "spain-fetch", "--pause", "0") == 0

    def resolve():
        found, missing = mt.Resolved(), None
        rasters = mt._resolve_fetched(mt.Fetched("spain", collection="mdt50-h30"), str(out), found, set())
        missing = found.missing
        return {os.path.basename(p) for p, _, _ in rasters}, missing, found.complete

    held, missing, complete = resolve()
    assert held == set(H30) and missing == [] and complete
    # a damaged file, found the real way: spain-check of a later inventory
    path = area(out) / "mdt50-h30" / "045" / H30[0]
    inventory = write_inventory(tmp_path / "inv.jsonl", [inventory_line("mdt50-h30/045/" + H30[0], path,
                                                                        decode="failed")])
    assert run(out, "spain-check", "--inventory", str(inventory)) == 0
    assert not path.exists()
    # why the damaged file must leave its path: mirror_tiles skips a row without a sha256, so the damaged bytes put
    # back would be taken under the earlier good row
    damaged = area(out) / "old" / "mdt50-h30" / "045" / ("%s.1000-0-00.damaged.tif" % H30[0][:-4])
    os.replace(damaged, path)
    held, missing, complete = resolve()
    assert H30[0] in held and complete
    os.replace(path, damaged)
    # a newer version in the manifest for another: CNIG's id changes for it alone
    assert keep(tmp_path, out, listing(spain, H30, ids={H30[1]: 7001}), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    held, missing, complete = resolve()
    assert not complete and held == {H30[2]} and len(missing) == 2
    assert "%s (recorded, but its file is gone)" % H30[0][:-4] in missing  # the damaged one: missing
    assert "%s (a newer version in the manifest)" % H30[1][:-4] in missing


# status

def test_status_shows_the_area_without_a_request(spain, tmp_path, capsys):
    out = fetched_area(spain, tmp_path)
    assert run(out, "spain-fetch", "--pause", "0", "--limit", "1") == 0
    asked = len(spain.log)
    capsys.readouterr()
    assert run(out, "status") == 0
    printed = capsys.readouterr().out
    assert len(spain.log) == asked and "spain (" in printed
    assert re.search(r"mdt50-h30\s+1 of\s+3 files held", printed)
    assert "lists kept: 1, the newest taken 2026-11-20T10:00:00Z" in printed and "held: 1 files" in printed


def test_a_failed_copy_does_not_bar_a_sparse_copy_of_the_id(spain, tmp_path):
    """An id with a failed copy and a sparse one: no damaged row, so a later --take-sparse run still takes it."""
    out, source = tmp_path / "out", tmp_path / "src"
    add(spain, H30[:1])
    for sub, body in (("a", tiff(3000, "zeroed " + H30[0])), ("b", spain.files[H30[0]])):
        (source / sub).mkdir(parents=True)
        (source / sub / H30[0]).write_bytes(body)
    assert keep(tmp_path, out, listing(spain, H30[:1]), "2026-11-20T10:00:00Z") == 0
    inventory = write_inventory(tmp_path / "inv.jsonl", [
        inventory_line("a/" + H30[0], source / "a" / H30[0], failed=1),
        inventory_line("b/" + H30[0], source / "b" / H30[0], sparse=1)])
    lists = rows(area(out) / "lists.jsonl")[0]["file"]
    adopt = ("spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists, "--link")
    assert run(out, *adopt) == 0
    assert not os.path.exists(area(out) / "done.jsonl")
    assert run(out, *adopt, "--take-sparse") == 0
    row = cf.spain_ledger(str(area(out)))[H30[0][:-4]]
    assert row["adopted"] is True and row["blocks_sparse"] == 1
    assert os.path.samefile(area(out) / row["path"], source / "b" / H30[0])


def test_a_rename_that_fails_in_a_fetch_is_that_files_error(spain, tmp_path, monkeypatch, capsys):
    out = fetched_area(spain, tmp_path)
    real = cf._move

    def held_open(area_, source, target):
        if os.path.basename(target) == H30[0]:
            raise PermissionError(13, "The process cannot access the file because it is being used")
        return real(area_, source, target)
    monkeypatch.setattr(cf, "_move", held_open)
    capsys.readouterr()
    assert run(out, "spain-fetch", "--pause", "0", "--retries", "0") != 0
    assert H30[0][:-4] + ": PermissionError" in capsys.readouterr().err
    ledger = cf.spain_ledger(str(area(out)))
    assert H30[0][:-4] not in ledger and len(ledger) == len(H30) - 1  # the run went on to the other files
    assert [r["id"] for r in rows(area(out) / "failed.jsonl")] == [H30[0][:-4]]
    monkeypatch.setattr(cf, "_move", real)
    assert run(out, "spain-fetch", "--pause", "0") == 0  # the .part removed, the file fetched again
    assert len(cf.spain_ledger(str(area(out)))) == len(H30)


def test_a_rename_that_fails_once_is_fetched_by_a_later_attempt_of_the_run(spain, tmp_path, monkeypatch):
    out = fetched_area(spain, tmp_path)
    real, failures = cf._move, []

    def held_once(area_, source, target):
        if os.path.basename(target) == H30[0] and not failures:
            failures.append(target)
            raise PermissionError(13, "The process cannot access the file because it is being used")
        return real(area_, source, target)
    monkeypatch.setattr(cf, "_move", held_once)
    assert run(out, "spain-fetch", "--pause", "0", "--retries", "1") == 0  # fetched by the retry: no error left
    assert failures and len(cf.spain_ledger(str(area(out)))) == len(H30)
    assert (area(out) / cf.spain_ledger(str(area(out)))[H30[0][:-4]]["path"]).read_bytes() == spain.files[H30[0]]


def test_a_part_that_cannot_be_removed_on_a_retry_is_that_files_error(spain, tmp_path, monkeypatch, capsys):
    out = fetched_area(spain, tmp_path)
    real_move, real_remove = cf._move, os.remove

    def held_open(area_, source, target):
        if os.path.basename(target) == H30[0]:
            raise PermissionError(13, "The process cannot access the file because it is being used")
        return real_move(area_, source, target)

    def remove(path, *args, **kwargs):
        if str(path).endswith(H30[0] + ".part"):
            raise PermissionError(13, "The process cannot access the file because it is being used")
        return real_remove(path, *args, **kwargs)
    monkeypatch.setattr(cf, "_move", held_open)
    monkeypatch.setattr(cf.os, "remove", remove)
    capsys.readouterr()
    assert run(out, "spain-fetch", "--pause", "0", "--retries", "1") == cf.EXIT_ERROR
    err = capsys.readouterr().err
    assert "stopped: error" not in err and err.count(H30[0][:-4] + ": PermissionError") >= 2
    ledger = cf.spain_ledger(str(area(out)))
    assert H30[0][:-4] not in ledger and len(ledger) == len(H30) - 1  # the run went on to the other files
    assert json.load(open(area(out) / "status.json", encoding="utf-8"))["state"].startswith("finished")


def test_adopt_orders_the_lists_by_when_they_were_answered(spain, tmp_path, capsys):
    """The lists given newest first are taken oldest first: a re-issued file keeps the old list's version, one whose
    size text caught up takes the new one, one fitting neither (its two lists differ) the oldest's, one fitting both
    lists under two CNIG ids the newest's (counted apart). Several lists must be kept lists."""
    out, source = tmp_path / "out", tmp_path / "src"
    source.mkdir()
    names = H30 + ["MDT50CM-ETRS89-H30-0459-1-2-COB3-V1.tif"]
    reissued, caught_up, misfit, new_id = names
    add(spain, names)
    for name in names:
        (source / name).write_bytes(spain.files[name])
    fit = {name: "%.2f" % (len(spain.files[name]) / 2 ** 20) for name in names}
    ids = {name: 500 + i for i, name in enumerate(names)}
    old = listing(spain, names, ids=ids, sizes={caught_up: "7.00", misfit: "9.00"})
    new = listing(spain, names, ids=dict(ids, **{new_id: 600}), sizes={reissued: "5.00", misfit: "9.50"})
    assert keep(tmp_path, out, old, "2026-11-05T10:00:00Z", name="old.txt") == 0
    assert keep(tmp_path, out, new, "2026-12-04T20:00:00Z", name="new.txt") == 0
    first, second = [r["file"] for r in rows(area(out) / "lists.jsonl")]
    inventory = write_inventory(tmp_path / "inv.jsonl", [inventory_line(n, source / n) for n in names])
    adopt = ("spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list")
    unkept = tmp_path / "copy.list"
    unkept.write_bytes((area(out) / "lists" / second).read_bytes())
    capsys.readouterr()
    assert run(out, *adopt, str(unkept), first, "--link") == cf.EXIT_ERROR
    assert "--list 1: not a list kept in the area" in capsys.readouterr().err
    assert not os.path.exists(area(out) / "done.jsonl")
    assert run(out, *adopt, second, first, "--link") == 0
    printed = capsys.readouterr().out
    assert "the lists, oldest first: --list 2, --list 1" in printed
    assert "fits the newest list 2, fits an older list 1, fits no list 1" in printed
    assert "lists that give different CNIG ids: 1" in printed and new_id in printed
    ledger = cf.spain_ledger(str(area(out)))
    assert ledger[reissued[:-4]]["version"] == "%d:%s" % (ids[reissued], fit[reissued])
    assert ledger[caught_up[:-4]]["version"] == "%d:%s" % (ids[caught_up], fit[caught_up])
    assert ledger[misfit[:-4]]["version"] == "%d:9.00" % ids[misfit]  # the oldest list's, not the newest's 9.50
    assert ledger[new_id[:-4]]["version"] == "600:%s" % fit[new_id]  # the newest fitting list's id


def test_adopt_writes_the_damaged_row_when_the_sparse_copy_is_gone(spain, tmp_path):
    """A sparse copy that is no longer under --from cannot be taken by --take-sparse: it no longer keeps the failed
    copy's damaged row from being written."""
    out, source = tmp_path / "out", tmp_path / "src"
    add(spain, H30[:1])
    for sub, body in (("a", tiff(3000, "zeroed " + H30[0])), ("b", spain.files[H30[0]])):
        (source / sub).mkdir(parents=True)
        (source / sub / H30[0]).write_bytes(body)
    assert keep(tmp_path, out, listing(spain, H30[:1]), "2026-11-20T10:00:00Z") == 0
    inventory = write_inventory(tmp_path / "inv.jsonl", [
        inventory_line("a/" + H30[0], source / "a" / H30[0], failed=1),
        inventory_line("b/" + H30[0], source / "b" / H30[0], sparse=1)])
    os.remove(source / "b" / H30[0])
    lists = rows(area(out) / "lists.jsonl")[0]["file"]
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
               "--link") == 0
    row = cf.spain_ledger(str(area(out)))[H30[0][:-4]]
    assert row["adopted"] is False and row["sha256"] is None and row["check"].startswith("damaged: ")
    assert row["was_sha256"] == hashlib.sha256((source / "a" / H30[0]).read_bytes()).hexdigest()


def test_adopt_records_a_file_under_the_newest_list_its_bytes_fit(spain, tmp_path, capsys):
    """Two lists, oldest first: a file whose size text changed after it was fetched keeps the old list's version and
    is fetched again; one whose new size text caught up with its bytes takes the new version and is not; one fitting
    neither keeps the oldest list's version (here the same in both lists)."""
    out, source = tmp_path / "out", tmp_path / "src"
    source.mkdir()
    reissued, caught_up, misfit = H30
    add(spain, H30)
    for name in H30:
        (source / name).write_bytes(spain.files[name])
    fit = {name: "%.2f" % (len(spain.files[name]) / 2 ** 20) for name in H30}
    ids = {name: 500 + i for i, name in enumerate(H30)}
    old = listing(spain, H30, ids=ids, sizes={caught_up: "7.00", misfit: "9.00"})
    new = listing(spain, H30, ids=ids, sizes={reissued: "5.00", misfit: "9.00"})
    assert keep(tmp_path, out, old, "2026-11-05T10:00:00Z", name="old.txt") == 0
    assert keep(tmp_path, out, new, "2026-12-04T20:00:00Z", name="new.txt") == 0
    first, second = [r["file"] for r in rows(area(out) / "lists.jsonl")]
    inventory = write_inventory(tmp_path / "inv.jsonl", [inventory_line(n, source / n) for n in H30])
    capsys.readouterr()
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", first, second,
               "--link") == 0
    assert "fits the newest list 1, fits an older list 1, fits no list 1" in capsys.readouterr().out
    ledger = cf.spain_ledger(str(area(out)))
    assert ledger[reissued[:-4]]["version"] == "%d:%s" % (ids[reissued], fit[reissued])
    assert ledger[caught_up[:-4]]["version"] == "%d:%s" % (ids[caught_up], fit[caught_up])
    assert ledger[misfit[:-4]]["version"] == "%d:9.00" % ids[misfit]
    assert [ledger[n[:-4]]["list_fit"] for n in H30] == [True, True, False]
    assert run(out, "spain-diff", "--json", str(tmp_path / "d.json")) == 0
    report = json.loads((area(out) / "diff.json").read_text(encoding="utf-8"))["collections"]["mdt50-h30"]
    assert report["changed"] == 1 and report["same"] == 2
    assert run(out, "spain-plan") == 0 and run(out, "spain-fetch", "--pause", "0") == 0
    assert [path.rsplit("/", 1)[-1] for _, path, _ in spain.log] == [reissued]  # only the re-issued file


# held copies and damaged served ones: spain-check's "damaged as served" (S25), spain-restore's kept row (S23)

HEADER = {"crs": "EPSG:25830", "width": 10, "height": 10, "res": [0.5, -0.5], "origin": [458000.0, 4479000.0],
          "dtype": "float32", "bands": 1, "nodata": -9999.0, "area_or_point": "Area", "compression": "DEFLATE",
          "predictor": 3, "tiled": True, "block": [256, 256], "overviews": [], "bigtiff": False, "datetime": None,
          "software": None}
HELD_HEADER = dict(HEADER, crs="EPSG:3042")  # the held copy's older CRS code (CNIG re-encoded them as 258xx)
FAILED = "decode failed (1 blocks do not decode; block 3: bad data)"
CHECKED = {"failed": H30[0], "zeros": H30[1], "header": H30[2], "memory": "MDT50CM-ETRS89-H30-0459-1-2-COB3-V1.tif",
           "decoded": "MDT50CM-ETRS89-H30-0458-3-3-COB3-V1.tif", "held open": "MDT50CM-ETRS89-H30-0458-4-5-COB3-V1.tif"}
ADOPTED = "MDT50CM-ETRS89-H30-0458-4-4-COB3-V1.tif"


class Killed(Exception):
    """A kill between two steps, made by a test."""


@pytest.fixture
def ticking(monkeypatch):
    """cf.now() a minute later at every call, from 2030: a row and a failure of one run never share a second, and an
    adopted file's time (its time on disk) is earlier than both."""
    start, calls = datetime.datetime(2030, 1, 1, tzinfo=datetime.timezone.utc), itertools.count()
    monkeypatch.setattr(cf, "now", lambda: (start + datetime.timedelta(minutes=next(calls))).strftime(
        "%Y-%m-%dT%H:%M:%SZ"))


def tree(folder):
    """Every folder and file below `folder`: None for a folder, (size, mtime_ns, bytes) for a file."""
    found = {}
    for root, dirs, files in os.walk(folder):
        for name in dirs:
            found[os.path.relpath(os.path.join(root, name), folder)] = None
        for name in files:
            path = os.path.join(root, name)
            with open(path, "rb") as f:
                found[os.path.relpath(path, folder)] = (os.stat(path).st_size, os.stat(path).st_mtime_ns, f.read())
    return found


def restore_args(inventories):
    return ["spain-restore"] + [part for inventory in inventories for part in ("--inventory", str(inventory))]


def moved_aside_as_the_round_did(out, name=H30[0], version="1000:0.00"):
    """What the round's tool (d80026e0) did before asking a new version of a held whole file: the held copy moved to
    old/ under its row's version (the tool of wave 2b leaves it and fetches into new/); the id is then "recorded,
    file missing" and fetched straight to its path."""
    cf._aside(str(area(out)), "mdt50-h30/045/" + name, version, "", lambda *a, **k: None)


def displaced(spain, tmp_path, served_header=HEADER, held_header=HELD_HEADER):
    """The round of 2026-12 (S23): H30[0] adopted (a hard link to the user's copy) under CNIG's id 1000; a new list
    names id 2000; spain-fetch (the round's tool) moves the held copy to old/ and fetches bytes that spain-check finds
    failed: damaged as served. (out, source, [the download's inventory, the area's])."""
    out, source = adopted(spain, tmp_path)
    spain.files[H30[0]] = tiff(3000, "served " + H30[0])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    moved_aside_as_the_round_did(out)
    assert run(out, "spain-fetch", "--pause", "0") == 0
    path = area(out) / "mdt50-h30" / "045" / H30[0]
    check = write_inventory(tmp_path / "area.jsonl", [
        inventory_line("mdt50-h30/045/" + H30[0], path, failed=1, header=served_header)])
    assert run(out, "spain-check", "--inventory", str(check)) == 0
    assert cf.spain_ledger(str(area(out)))[H30[0][:-4]]["check"] == "damaged as served: " + FAILED
    download = write_inventory(tmp_path / "download.jsonl", [
        inventory_line(H30[0], source / H30[0], header=held_header)])
    return out, source, [download, check]


REFUSALS = {"zeros": "not the expected file (its first 8 bytes are zero)",  # download()'s words for the two
            "page": "not the expected file (it starts b'<!DO')"}  # answers refused by their first bytes


def refused(spain, tmp_path, action="zeros"):
    """H30[0] fetched under CNIG's id 1000; a new list names 2000; spain-fetch (the round's tool) moves the held file
    to old/ and CNIG serves a body of zeros (or an error page answered with 200): a content refusal after the row,
    nothing at the path, the last row whole. (out, an inventory of old/)."""
    out = fetched_area(spain, tmp_path, H30[:1])
    assert run(out, "spain-fetch", "--pause", "0") == 0
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    moved_aside_as_the_round_did(out)
    spain.actions[H30[0]] = [action]
    assert run(out, "spain-fetch", "--pause", "0", "--retries", "0") == 0
    assert rows(area(out) / "failed.jsonl")[-1]["error"] == REFUSALS[action]
    held = area(out) / "old" / "mdt50-h30" / "045" / ("%s.1000-0-00.tif" % H30[0][:-4])
    return out, write_inventory(tmp_path / "old.jsonl", [
        inventory_line("old/mdt50-h30/045/" + held.name, held, header=HEADER)])


def test_check_marks_a_fetched_files_damage_as_served_at_once(spain, tmp_path, capsys):
    """S25: damage found in a file as CNIG sent it (a failed decode, zeros, a header that cannot be read) is "damaged
    as served", was_sha256 the row's sha256, the file moved aside first; an adopted file and one decoded before keep
    "damaged"; a decode given up for memory changes nothing. A second fetch asks none of the served ones,
    --retry-served each once."""
    out, source = tmp_path / "out", tmp_path / "src"
    source.mkdir()
    fetched = list(CHECKED.values())
    add(spain, fetched + [ADOPTED])
    (source / ADOPTED).write_bytes(spain.files[ADOPTED])
    assert keep(tmp_path, out, listing(spain, fetched + [ADOPTED]), "2026-11-20T10:00:00Z") == 0
    lists = rows(area(out) / "lists.jsonl")[0]["file"]
    adopt = write_inventory(tmp_path / "inv.jsonl", [inventory_line(ADOPTED, source / ADOPTED)])
    assert run(out, "spain-adopt", "--inventory", str(adopt), "--from", str(source), "--list", lists, "--link") == 0
    assert run(out, "spain-plan") == 0 and run(out, "spain-fetch", "--pause", "0") == 0
    names = dict(CHECKED, adopted=ADOPTED)
    paths = {key: area(out) / "mdt50-h30" / "045" / name for key, name in names.items()}
    rel = {key: "mdt50-h30/045/" + name for key, name in names.items()}
    sha = {key: hashlib.sha256(path.read_bytes()).hexdigest() for key, path in paths.items()}
    first = write_inventory(tmp_path / "first.jsonl", [inventory_line(rel["decoded"], paths["decoded"])])
    assert run(out, "spain-check", "--inventory", str(first)) == 0
    assert cf.spain_ledger(str(area(out)))[names["decoded"][:-4]]["check"] == "decoded"
    lines = [inventory_line(rel["failed"], paths["failed"], failed=1),
             inventory_line(rel["zeros"], paths["zeros"], magic="zeros", decode="skipped",
                            error="the first 16 bytes are zero: no TIFF header"),
             inventory_line(rel["header"], paths["header"], decode="skipped",
                            error="header: '%s' not recognized as being in a supported file format" % rel["header"]),
             inventory_line(rel["memory"], paths["memory"], decode="skipped",  # no header either: out of memory
                            error="decode given up (out of memory): not the file's, read again by the next scan"),
             inventory_line(rel["held open"], paths["held open"], decode="skipped",  # a "header:" error of another
                            error="header: %s: Permission denied" % rel["held open"]),  # kind: not the file's
             inventory_line(rel["decoded"], paths["decoded"], failed=1),
             inventory_line(rel["adopted"], paths["adopted"], failed=1)]
    capsys.readouterr()
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "check.jsonl", lines))) == 0
    assert "kept 0, damaged 2, damaged as served 3, not decoded 2" in capsys.readouterr().out
    ledger = cf.spain_ledger(str(area(out)))
    served = {"failed": FAILED, "zeros": "its first 16 bytes are zero", "header": "header unreadable"}
    for key, why in served.items():
        row = ledger[names[key][:-4]]
        assert row["check"] == "damaged as served: " + why and row["sha256"] is None, key
        assert row["was_sha256"] == sha[key] and not paths[key].exists()
        aside = list((area(out) / "old" / "mdt50-h30" / "045").glob(names[key][:-4] + ".*.damaged.tif"))
        assert [p.read_bytes() for p in aside] == [spain.files[names[key]]]  # moved aside first
    for key in ("memory", "held open"):  # no verdict: unchanged, held
        assert ledger[names[key][:-4]]["check"] == "fetched" and paths[key].exists(), key
    for key in ("decoded", "adopted"):  # bytes whose verdict changed, or not as CNIG sent them: damaged
        row = ledger[names[key][:-4]]
        assert row["check"] == "damaged: " + FAILED and row["was_sha256"] == sha[key] and not paths[key].exists()
    for key in ("decoded", "adopted"):
        spain.files[names[key]] = tiff(3000, "good " + names[key])
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0  # the served ones are not asked
    assert sorted(p.rsplit("/", 1)[-1] for _, p, _ in spain.log[asked:]) == sorted([names["decoded"], ADOPTED])
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0", "--retry-served") == 0  # on the user's word: each once
    assert sorted(p.rsplit("/", 1)[-1] for _, p, _ in spain.log[asked:]) == sorted(names[key] for key in served)
    ledger = cf.spain_ledger(str(area(out)))
    assert all(ledger[names[key][:-4]]["check"] == "fetched" and ledger[names[key][:-4]]["retried"] for key in served)


def test_restore_reports_then_puts_the_held_copy_back_as_kept(spain, tmp_path, capsys):
    """S23: the user's held copy (an adopted hard link) moved to old/ for a version CNIG served damaged goes back to
    its path by a rename and is recorded under the listed version; without --apply nothing in the area changes."""
    out, source, inventories = displaced(spain, tmp_path, served_header=dict(HEADER, nodata=None))
    item_id, path = H30[0][:-4], area(out) / "mdt50-h30" / "045" / H30[0]
    old = area(out) / "old" / "mdt50-h30" / "045" / ("%s.1000-0-00.tif" % item_id)
    assert os.path.samefile(old, source / H30[0]) and not path.exists()
    assert run(out, "spain-restore", "--inventory", str(tmp_path / "none.jsonl")) == cf.EXIT_ERROR
    before = tree(area(out))
    capsys.readouterr()
    assert run(out, *restore_args(inventories)) == 0
    said = capsys.readouterr().out
    assert "would restore 1 held copies as kept rows: older heights 1" in said
    assert "  older heights: 1 (%s)" % item_id in said
    assert tree(area(out)) == before  # a report: nothing made, moved or written, no log file either
    assert run(out, *restore_args(inventories), "--apply") == 0
    assert "restored 1 held copies as kept rows: older heights 1" in capsys.readouterr().out
    assert os.path.samefile(path, source / H30[0]) and not old.exists()  # renamed back: nothing copied
    row = cf.spain_ledger(str(area(out)))[item_id]
    assert row == {"id": item_id, "collection": "mdt50-h30", "path": "mdt50-h30/045/" + H30[0],
                   "sha256": hashlib.sha256((source / H30[0]).read_bytes()).hexdigest(), "size": 3000,
                   "version": "2000:0.00", "kept_version": "1000:0.00",
                   "served_sha256": hashlib.sha256(spain.files[H30[0]]).hexdigest(), "etag": None,
                   "last_modified": None, "fetched": row["fetched"],
                   "check": "kept: older heights; the served copy is damaged (%s)" % FAILED, "adopted": True}
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", row["fetched"])
    journal = rows(area(out) / "restore.jsonl")  # written before the rename
    assert journal == [{"id": item_id, "from": "old/mdt50-h30/045/%s.1000-0-00.tif" % item_id,
                        "to": "mdt50-h30/045/" + H30[0], "sha256": row["sha256"], "version": "2000:0.00",
                        "time": journal[0]["time"]}]
    ledger = (area(out) / "done.jsonl").read_bytes()
    assert run(out, *restore_args(inventories), "--apply") == 0  # a second run does nothing
    assert (area(out) / "done.jsonl").read_bytes() == ledger
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked  # held in the listed version
    assert run(out, "spain-fetch", "--pause", "0", "--retry-served") == 0 and len(spain.log) == asked
    capsys.readouterr()
    assert run(out, "spain-diff") == 0
    c = json.loads((area(out) / "diff.json").read_text(encoding="utf-8"))["collections"]["mdt50-h30"]
    assert (c["kept"], c["same"], c["changed"], c["served"], c["damaged"], c["mib_to_fetch"]) == (1, 0, 0, 0, 0, 0)
    assert run(out, "status") == 0 and "held: 1 files, 0.0 GB (1 adopted, 1 kept)" in capsys.readouterr().out


def test_mirror_tiles_reads_a_kept_row_as_the_listed_versions_input(spain, tmp_path):
    import mirror_tiles as mt
    out, source, inventories = displaced(spain, tmp_path)

    def resolve():
        found = mt.Resolved()
        rasters = mt._resolve_fetched(mt.Fetched("spain", collection="mdt50-h30"), str(out), found, set())
        return [(os.path.basename(p), sha) for p, _, sha in rasters], found.missing, found.complete

    assert resolve() == ([], ["%s (recorded, but its file is gone)" % H30[0][:-4]], False)  # damaged as served
    assert run(out, *restore_args(inventories), "--apply") == 0
    sha = hashlib.sha256((source / H30[0]).read_bytes()).hexdigest()
    assert resolve() == ([(H30[0], sha)], [], True)  # the held bytes, the input of version 2000
    assert manifest_version(out, H30[0]) == cf.spain_ledger(str(area(out)))[H30[0][:-4]]["version"] == "2000:0.00"


OLDER = "kept: older heights; the served copy is damaged (%s)" % FAILED


@pytest.mark.parametrize("served, text", [
    (HEADER, "kept: the served copy is damaged (%s)" % FAILED),  # the CRS code alone differs: never compared
    (dict(HEADER, nodata=None), OLDER), (dict(HEADER, width=11), OLDER), (dict(HEADER, height=9), OLDER),
    (dict(HEADER, res=[0.5, -0.25]), OLDER), (dict(HEADER, origin=[458000.5, 4479000.0]), OLDER),
    (dict(HEADER, dtype="float64"), OLDER),
    (None, "kept: the served copy failed (%s); headers not compared" % FAILED)])
def test_the_kept_check_compares_the_two_copies_headers(spain, tmp_path, served, text):
    out, source, inventories = displaced(spain, tmp_path, served_header=served)
    assert run(out, *restore_args(inventories), "--apply") == 0
    assert cf.spain_ledger(str(area(out)))[H30[0][:-4]]["check"] == text


RUNNING = "not the expected file (it starts b'\\x00\\x00\\x00\\x00')"  # the round's tool (d80026e0) for a zero start
NOT_ZERO = "its last failure is not a zero start"


@pytest.mark.parametrize("action, error, when, reason", [
    ("zeros", None, None, None),  # the fetch's own line (ZeroStart's words): a zero start after the row, kept
    ("zeros", RUNNING, None, None),  # the words the running tool wrote in the real failed.jsonl: kept
    ("page", None, None, NOT_ZERO),  # an error page answered with 200: an outage's symptom
    ("zeros", "not the expected file (it starts b'')", None, NOT_ZERO),  # headers, then the connection closed
    ("zeros", "not the expected file (it starts b'II*\\x01')", None, NOT_ZERO),  # any other start
    ("zeros", "HTTP 500", None, NOT_ZERO),  # an outage's answer
    ("zeros", "slower than 20 kB/s for 300 s", None, NOT_ZERO),  # a slow file
    ("zeros", "the body broke off: ConnectionResetError (3 times)", None, NOT_ZERO),
    ("zeros", None, "2029-12-31T23:00:00Z", "its zero start is not after its row"),  # an old line
    ("zeros", "no line", None, "no failure recorded (a kill or an outage)")])
def test_a_copy_moved_aside_is_kept_only_after_a_zero_start(spain, tmp_path, ticking, capsys, action, error, when,
                                                            reason):
    """Case 2: a held copy moved aside is kept only when CNIG's copy began with zeros (the running tool's words or
    ZeroStart's); every other failure may be an outage after which CNIG serves the file whole: reported, never kept."""
    assert RUNNING == "not the expected file (it starts %r)" % bytes(4)  # download()'s expression as of d80026e0
    out, inventory = refused(spain, tmp_path, action)
    failed = rows(area(out) / "failed.jsonl")
    if error == "no line":
        os.remove(area(out) / "failed.jsonl")
    else:
        failed[-1].update({k: v for k, v in (("error", error), ("time", when)) if v is not None})
        (area(out) / "failed.jsonl").write_text("".join(json.dumps(r) + "\n" for r in failed), encoding="utf-8")
    item_id, path = H30[0][:-4], area(out) / "mdt50-h30" / "045" / H30[0]
    old = area(out) / "old" / "mdt50-h30" / "045" / ("%s.1000-0-00.tif" % item_id)
    body, ledger = old.read_bytes(), (area(out) / "done.jsonl").read_bytes()
    capsys.readouterr()
    assert run(out, "spain-restore", "--inventory", str(inventory), "--apply", "--json", str(tmp_path / "r.json")) == 0
    said = capsys.readouterr().out
    report = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    if reason:  # reported by id, never kept: CNIG may serve it whole
        assert "restored 0 held copies as kept rows: none" in said
        why = "file missing under an older version, " + reason
        assert "not restored, %s: 1 (%s)" % (why, item_id) in said and report["not_restored"] == {why: [item_id]}
        assert (area(out) / "done.jsonl").read_bytes() == ledger and old.read_bytes() == body and not path.exists()
        assert report["zero_starts"] == [] and not os.path.exists(area(out) / "restore.jsonl")
        return
    words = error or REFUSALS[action]
    refusal = rows(area(out) / "failed.jsonl")[-1]
    assert "copies moved aside whose new version CNIG served with a zero start: 1\n  %s: %s (%s)" % (
        item_id, words, refusal["time"]) in said  # every case-2 candidate named with its line
    assert report["zero_starts"] == [{"id": item_id, "error": words, "time": refusal["time"]}]
    row = cf.spain_ledger(str(area(out)))[item_id]
    assert path.read_bytes() == body and not old.exists()
    assert row["check"] == "kept: the served copy failed (%s); headers not compared" % words
    assert (row["sha256"], row["version"], row["kept_version"], row["served_sha256"]) == (
        hashlib.sha256(body).hexdigest(), "2000:0.00", "1000:0.00", None)
    assert "adopted" not in row  # as the copy's row had it
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked


@pytest.mark.parametrize("served", ["no line", "no header"])
def test_a_served_copy_without_a_header_is_named_in_the_report(spain, tmp_path, capsys, served):
    """Without the area's inventory (or its header) the check cannot say "older heights": the report says so before
    --apply writes the rows for good."""
    out, source, (download, check) = displaced(spain, tmp_path, served_header=None if served == "no header" else
                                               dict(HEADER, nodata=None))
    item_id = H30[0][:-4]
    capsys.readouterr()
    assert run(out, *restore_args([download] if served == "no line" else [download, check])) == 0
    said = capsys.readouterr().out
    assert "would restore 1 held copies as kept rows: the served copy failed 1" in said
    note = "no inventory line of the served copy (an inventory of the area missing?)" if served == "no line" else \
        "the served copy's line has no header"
    assert "of them, headers not compared, %s: 1 (%s)" % (note, item_id) in said
    if served == "no line":
        assert run(out, *restore_args([download, check])) == 0
        assert "would restore 1 held copies as kept rows: older heights 1" in capsys.readouterr().out


def test_restore_finds_the_held_copy_under_a_taken_name(spain, tmp_path):
    """_aside adds .2, .3 when a name in old/ is taken: the held copy is looked for there too, by its sha256."""
    out, source, inventories = displaced(spain, tmp_path)
    item_id, path = H30[0][:-4], area(out) / "mdt50-h30" / "045" / H30[0]
    folder = area(out) / "old" / "mdt50-h30" / "045"
    os.rename(folder / ("%s.1000-0-00.tif" % item_id), folder / ("%s.1000-0-00.2.tif" % item_id))
    (folder / ("%s.1000-0-00.tif" % item_id)).write_bytes(tiff(3000, "another copy " + H30[0]))
    assert run(out, *restore_args(inventories), "--apply") == 0
    assert os.path.samefile(path, source / H30[0]) and cf._kept(cf.spain_ledger(str(area(out)))[item_id])
    assert (folder / ("%s.1000-0-00.tif" % item_id)).read_bytes() == tiff(3000, "another copy " + H30[0])


def test_the_held_copy_is_the_newest_whole_row_of_bytes_not_found_damaged():
    a, b = "a" * 64, "b" * 64
    rows_ = [{"sha256": a, "version": "1"}, {"sha256": b, "version": "2"},
             {"sha256": None, "was_sha256": b, "check": "damaged as served: x"}]
    assert cf._held_copy(rows_)["sha256"] == a  # the damaged fetched copy's own whole row never counts
    assert cf._held_copy(rows_[:2])["sha256"] == b  # the last row whole: itself
    assert cf._held_copy([{"sha256": a}, {"sha256": None, "was_sha256": a, "check": "damaged: x"}]) is None
    assert cf._held_copy([{"sha256": None, "was_sha256": None, "check": "damaged: x"}]) is None


def test_restore_leaves_an_id_whose_list_moved_on_to_the_fetch(spain, tmp_path, capsys):
    """A damaged row of a version the manifest no longer names is no candidate: the fetch asks the new version."""
    out, source, inventories = displaced(spain, tmp_path)
    spain.files[H30[0]] = tiff(3000, "v3 " + H30[0])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=3000), "2026-12-05T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    ledger = (area(out) / "done.jsonl").read_bytes()
    capsys.readouterr()
    assert run(out, *restore_args(inventories), "--apply") == 0
    assert "restored 0 held copies as kept rows: none" in capsys.readouterr().out
    assert (area(out) / "done.jsonl").read_bytes() == ledger
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked + 1
    assert cf.spain_ledger(str(area(out)))[H30[0][:-4]]["version"] == "3000:0.00"


def test_a_move_that_fails_in_restore_is_that_files_error(spain, tmp_path, monkeypatch, capsys):
    out, source, inventories = displaced(spain, tmp_path)
    old = area(out) / "old" / "mdt50-h30" / "045" / ("%s.1000-0-00.tif" % H30[0][:-4])
    ledger = (area(out) / "done.jsonl").read_bytes()

    def held_open(area_, src, target):
        raise PermissionError(13, "The process cannot access the file because it is being used")
    monkeypatch.setattr(cf, "_move", held_open)
    capsys.readouterr()
    assert run(out, *restore_args(inventories), "--apply") == cf.EXIT_ERROR
    assert "1 held copies could not be restored" in capsys.readouterr().err
    assert (area(out) / "done.jsonl").read_bytes() == ledger and os.path.samefile(old, source / H30[0])


@pytest.mark.parametrize("trouble", ["old copy of other bytes", "held line failed", "held line skipped",
                                     "held lines disagree", "no held line", "a file at the path"])
def test_a_held_copy_is_restored_only_whole_and_never_over_a_file(spain, tmp_path, capsys, trouble):
    out, source, (download, check) = displaced(spain, tmp_path)
    item_id, path = H30[0][:-4], area(out) / "mdt50-h30" / "045" / H30[0]
    old = area(out) / "old" / "mdt50-h30" / "045" / ("%s.1000-0-00.tif" % item_id)
    inventories = [download, check]
    if trouble == "old copy of other bytes":
        os.remove(old)  # the hard link only: the user's copy keeps its bytes
        old.write_bytes(tiff(3000, "other " + H30[0]))
        why = "its copy in old/ is not its row's bytes"
    elif trouble in ("held line failed", "held line skipped"):
        line = inventory_line(H30[0], source / H30[0], failed=1, header=HELD_HEADER) if trouble.endswith("failed") \
            else inventory_line(H30[0], source / H30[0], decode="skipped", header=HELD_HEADER,
                                error="decode given up (out of memory): not the file's, read again by the next scan")
        inventories[0] = write_inventory(tmp_path / "download2.jsonl", [line])
        why = "its held copy's inventory line does not decode"
    elif trouble == "held lines disagree":  # the same bytes failed in another scan: not shown whole
        inventories.append(write_inventory(tmp_path / "download2.jsonl", [
            inventory_line("copy/" + H30[0], source / H30[0], failed=1, header=HELD_HEADER)]))
        why = "its held copy's inventory line does not decode"
    elif trouble == "no held line":
        inventories = [check]
        why = "no inventory line for its held copy"
    else:
        path.write_bytes(tiff(3000, "stray " + H30[0]))
        why = "another file at its path (not overwritten)"
    before = tree(area(out))
    capsys.readouterr()
    assert run(out, *restore_args(inventories), "--apply") == 0
    said = capsys.readouterr().out
    assert "restored 0 held copies as kept rows: none" in said and "not restored, %s: 1 (%s)" % (why, item_id) in said
    after = tree(area(out))
    for state in (before, after):  # the lock run's own files
        state.pop("fetch.log", None)
        state.pop("fetch.lock", None)
    assert after == before


@pytest.mark.parametrize("killed_at, then", [("row", "rerun"), ("row", "other bytes at the path"),
                                             ("row", "planned again"), ("rename", "rerun")])
@pytest.mark.parametrize("kind", ["damaged as served", "zero start"])
def test_a_kill_in_a_restore_is_completed_by_a_rerun_through_its_journal(spain, tmp_path, monkeypatch, ticking,
                                                                         capsys, kind, killed_at, then):
    """restore.jsonl's line comes before the rename: after a kill between the rename and the row a rerun writes the
    row for the file whose sha256 is the line's, and only for it; after a kill before the rename it moves the copy
    again; a line whose id is no longer a candidate is reported."""
    if kind == "damaged as served":
        out, source, inventories = displaced(spain, tmp_path)
    else:
        out, inventory = refused(spain, tmp_path)
        inventories = [inventory]
    item_id, path = H30[0][:-4], area(out) / "mdt50-h30" / "045" / H30[0]
    old = area(out) / "old" / "mdt50-h30" / "045" / ("%s.1000-0-00.tif" % item_id)
    body, ledger = old.read_bytes(), (area(out) / "done.jsonl").read_bytes()
    real_append, real_move, kills = cf._append_jsonl, cf._move, []

    def killed_append(file, row):
        if killed_at == "row" and "kept_version" in row and not kills:
            kills.append(row)
            raise Killed()
        return real_append(file, row)

    def killed_move(area_, src, target):
        if killed_at == "rename" and not kills:
            kills.append(target)
            raise Killed()
        return real_move(area_, src, target)
    monkeypatch.setattr(cf, "_append_jsonl", killed_append)
    monkeypatch.setattr(cf, "_move", killed_move)
    assert run(out, *restore_args(inventories), "--apply") == cf.EXIT_ERROR
    assert kills and (area(out) / "done.jsonl").read_bytes() == ledger  # no row
    assert len(rows(area(out) / "restore.jsonl")) == 1  # the journal line came first
    assert (path.read_bytes() == body and not old.exists()) if killed_at == "row" else \
        (old.read_bytes() == body and not path.exists())
    if then == "other bytes at the path":
        os.remove(path)
        path.write_bytes(tiff(3000, "other " + H30[0]))
    elif then == "planned again":
        assert keep(tmp_path, out, listing(spain, H30[:1], start=3000), "2026-12-05T10:00:00Z") == 0
        assert run(out, "spain-plan") == 0
    capsys.readouterr()
    assert run(out, *restore_args(inventories), "--apply") == 0
    said = capsys.readouterr()
    last = cf.spain_ledger(str(area(out)))[item_id]
    if then == "other bytes at the path":  # no other file at a path is ever taken
        assert "not restored, another file at its path (not overwritten): 1" in said.out and not cf._kept(last)
        assert (area(out) / "done.jsonl").read_bytes() == ledger and path.read_bytes() == tiff(3000, "other " + H30[0])
        return
    if then == "planned again":  # the journal line stays open, its id no longer a candidate: said, nothing taken
        assert "a restore stopped before its row (restore.jsonl), the id no longer a candidate: 1 (%s)" % item_id in \
            said.err
        assert (area(out) / "done.jsonl").read_bytes() == ledger and path.read_bytes() == body
        return
    assert cf._kept(last) and last["sha256"] == hashlib.sha256(body).hexdigest() and path.read_bytes() == body
    if killed_at == "row":
        assert "at their path already (a restore stopped before its row): 1 (%s)" % item_id in said.out
        assert last == dict(kills[0], fetched=last["fetched"]) and len(rows(area(out) / "restore.jsonl")) == 1
    else:  # moved again, a second journal line before it
        assert "at their path already" not in said.out and not old.exists()
        assert len(rows(area(out) / "restore.jsonl")) == 2
    assert "a restore stopped" not in said.err


def test_check_leaves_a_kept_row_and_marks_its_damage_as_not_served(spain, tmp_path, capsys):
    """A kept row's bytes decoded when spain-restore kept them: a check that finds them whole leaves the kept text
    (spain-diff counts it); one that finds them failed gives "damaged" (the held copy is not as CNIG served it)."""
    out, source, inventories = displaced(spain, tmp_path)
    assert run(out, *restore_args(inventories), "--apply") == 0
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    path, row = area(out) / rel, cf.spain_ledger(str(area(out)))[H30[0][:-4]]
    whole = write_inventory(tmp_path / "whole.jsonl", [inventory_line(rel, path, header=HELD_HEADER)])
    capsys.readouterr()
    assert run(out, "spain-check", "--inventory", str(whole)) == 0
    assert "decoded 0, decoded before 0, kept 1, damaged 0" in capsys.readouterr().out
    assert cf.spain_ledger(str(area(out)))[item_id] == row
    bad = write_inventory(tmp_path / "bad.jsonl", [inventory_line(rel, path, failed=1)])
    assert run(out, "spain-check", "--inventory", str(bad)) == 0
    last = cf.spain_ledger(str(area(out)))[item_id]
    assert last["check"] == "damaged: " + FAILED and last["was_sha256"] == row["sha256"] and not path.exists()
    aside = area(out) / "old" / "mdt50-h30" / "045" / ("%s.1000-0-00.damaged.tif" % item_id)  # its own version
    assert os.path.samefile(aside, source / H30[0])


# wave 2a's code review (F1-F7): the corrections

def test_a_zero_start_from_before_the_newest_plan_is_not_kept(spain, tmp_path, ticking, capsys):
    """F2: failed.jsonl names no version, so a zero start written before manifest.jsonl was last written may be of
    another version: the held copy is not kept under the new one, and the fetch asks it."""
    out, inventory = refused(spain, tmp_path)
    item_id = H30[0][:-4]
    refusal = rows(area(out) / "failed.jsonl")[-1]
    assert keep(tmp_path, out, listing(spain, H30[:1], start=3000), "2026-12-05T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    later = cf._epoch(refusal["time"]) + 3600  # the plan after the refusal (the tests' clock runs ahead of the PC's)
    os.utime(area(out) / "manifest.jsonl", (later, later))
    ledger = (area(out) / "done.jsonl").read_bytes()
    capsys.readouterr()
    assert run(out, "spain-restore", "--inventory", str(inventory), "--apply") == 0
    assert "not restored, file missing under an older version, its zero start is older than the manifest (planned " \
           "again since): 1 (%s)" % item_id in capsys.readouterr().out
    assert (area(out) / "done.jsonl").read_bytes() == ledger
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked + 1
    assert cf.spain_ledger(str(area(out)))[item_id]["version"] == "3000:0.00"


def test_a_held_file_never_moved_aside_is_never_kept(spain, tmp_path, ticking, capsys):
    """F3: an adopted row's `fetched` is the file's time on disk, so a zero start of the id from before it was adopted
    is "after its row"; without a line of this restore's journal a file at an id's path is never taken: no kept row,
    nothing reported, and the fetch asks the listed version."""
    out, source = tmp_path / "out", tmp_path / "src"
    source.mkdir()
    add(spain, H30[:1])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=1000), "2026-11-20T10:00:00Z") == 0
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    spain.actions[H30[0]] = ["zeros"]  # refused while new: no row
    assert run(out, "spain-fetch", "--pause", "0", "--retries", "0") == 0
    assert rows(area(out) / "failed.jsonl")[-1]["error"] == REFUSALS["zeros"]
    (source / H30[0]).write_bytes(spain.files[H30[0]])
    os.utime(source / H30[0], (1735689600, 1735689600))  # 2025-01-01: when the user downloaded it
    first = rows(area(out) / "lists.jsonl")[0]["file"]  # the list of 1000
    inventory = write_inventory(tmp_path / "inv.jsonl", [inventory_line(H30[0], source / H30[0], header=HEADER)])
    assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", first,
               "--link") == 0
    path, ledger = area(out) / "mdt50-h30" / "045" / H30[0], (area(out) / "done.jsonl").read_bytes()
    capsys.readouterr()
    assert run(out, "spain-restore", "--inventory", str(inventory), "--apply") == 0
    said = capsys.readouterr().out
    assert "restored 0 held copies as kept rows: none" in said and "not restored" not in said
    assert (area(out) / "done.jsonl").read_bytes() == ledger and os.path.samefile(path, source / H30[0])
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked + 1


def test_a_damaged_row_not_shown_to_be_served_is_no_candidate(spain, tmp_path, capsys):
    """F4: CNIG served the listed version whole (decoded), a later check finds the same bytes failed: "damaged", not
    shown to be CNIG's; spain-restore keeps nothing and the fetch asks the version again."""
    out, source = adopted(spain, tmp_path)
    spain.files[H30[0]] = tiff(3000, "v2 whole " + H30[0])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0 and run(out, "spain-fetch", "--pause", "0") == 0
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    path, waiting = area(out) / rel, "new/mdt50-h30/045/%s.2000-0-00.tif" % item_id
    whole = write_inventory(tmp_path / "ok.jsonl", [inventory_line(waiting, area(out) / waiting, header=HEADER)])
    assert run(out, "spain-check", "--inventory", str(whole)) == 0  # decoded whole: it takes the held copy's place
    assert cf.spain_ledger(str(area(out)))[item_id]["check"] == "decoded"
    bad = write_inventory(tmp_path / "bad.jsonl", [inventory_line(rel, path, failed=1, header=HEADER)])
    assert run(out, "spain-check", "--inventory", str(bad)) == 0
    assert cf.spain_ledger(str(area(out)))[item_id]["check"] == "damaged: " + FAILED
    download = write_inventory(tmp_path / "download.jsonl", [inventory_line(H30[0], source / H30[0], header=HEADER)])
    ledger = (area(out) / "done.jsonl").read_bytes()
    capsys.readouterr()
    assert run(out, *restore_args([download, bad]), "--apply") == 0
    assert "restored 0 held copies as kept rows: none" in capsys.readouterr().out
    assert (area(out) / "done.jsonl").read_bytes() == ledger
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked + 1


TORN = b'{"id": "MDT50CM-ETRS89-H30-0458-2-7-COB3-V1", "sha'  # a line cut by a kill


@pytest.mark.parametrize("command", ["spain-restore", "spain-check", "spain-adopt"])
def test_a_torn_last_line_is_closed_before_a_row_is_appended(spain, tmp_path, command):
    """F5: a row appended after a line cut by a kill would be glued to it and read as no line."""
    item_id = H30[0][:-4]
    if command == "spain-restore":
        out, source, inventories = displaced(spain, tmp_path)
    elif command == "spain-check":
        out = fetched_area(spain, tmp_path, H30[:1])
        assert run(out, "spain-fetch", "--pause", "0") == 0
    else:
        out, source = tmp_path / "out", tmp_path / "src"
        source.mkdir()
        add(spain, H30[:1])
        (source / H30[0]).write_bytes(spain.files[H30[0]])
        assert keep(tmp_path, out, listing(spain, H30[:1]), "2026-11-20T10:00:00Z") == 0
    with open(area(out) / "done.jsonl", "ab") as f:
        f.write(TORN)
    if command == "spain-restore":
        assert run(out, *restore_args(inventories), "--apply") == 0
        assert cf._kept(cf.spain_ledger(str(area(out)))[item_id])
    elif command == "spain-check":
        rel = "mdt50-h30/045/" + H30[0]
        check = write_inventory(tmp_path / "area.jsonl", [inventory_line(rel, area(out) / rel, failed=1)])
        assert run(out, "spain-check", "--inventory", str(check)) == 0
        assert cf.spain_ledger(str(area(out)))[item_id]["check"] == "damaged as served: " + FAILED
    else:
        inventory = write_inventory(tmp_path / "inv.jsonl", [inventory_line(H30[0], source / H30[0])])
        lists = rows(area(out) / "lists.jsonl")[0]["file"]
        assert run(out, "spain-adopt", "--inventory", str(inventory), "--from", str(source), "--list", lists,
                   "--link") == 0
        assert cf.spain_ledger(str(area(out)))[item_id]["adopted"] is True
    assert TORN + b"\n" in (area(out) / "done.jsonl").read_bytes()  # closed, never mended


def test_res_and_origin_agree_within_a_millimetre():
    """F7: res and origin within 1 mm (one Canary re-encoding moved its origin 0.09 mm, its heights the same);
    width, height, dtype and nodata exactly."""
    for served in (dict(HEADER, res=[0.5 + 1e-12, -0.5]), dict(HEADER, origin=[458000.0 + 1e-9, 4479000.0]),
                   dict(HEADER, origin=[458000.00009, 4479000.0])):
        assert cf._kept_check("x", served, HEADER) == "kept: the served copy is damaged (x)", served
    for served in (dict(HEADER, origin=[458000.0015, 4479000.0]), dict(HEADER, res=[0.5, -0.502]),
                   dict(HEADER, width=11), dict(HEADER, nodata=-9998.0), dict(HEADER, nodata=None)):
        assert cf._kept_check("x", served, HEADER) == "kept: older heights; the served copy is damaged (x)", served


def test_no_held_copy_counts_only_ids_that_held_other_bytes(spain, tmp_path, capsys):
    """The report: "no held copy" for an id whose older whole rows' bytes were all found damaged; an id damaged as
    served that never held another version is counted apart (nothing to put back); --json FILE has every list."""
    out = tmp_path / "out"
    add(spain, H30[:2])
    moved, new = H30[1][:-4], H30[0][:-4]
    assert keep(tmp_path, out, listing(spain, [H30[1]], start=1000), "2026-11-20T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0 and run(out, "spain-fetch", "--pause", "0") == 0
    rel = {name: "mdt50-h30/045/" + name for name in H30[:2]}
    first = write_inventory(tmp_path / "first.jsonl", [inventory_line(rel[H30[1]], area(out) / rel[H30[1]], failed=1)])
    assert run(out, "spain-check", "--inventory", str(first)) == 0  # damaged as served under 1000
    assert keep(tmp_path, out, listing(spain, H30[1::-1], start=2000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0 and run(out, "spain-fetch", "--pause", "0") == 0  # the same damaged bytes
    second = write_inventory(tmp_path / "second.jsonl", [inventory_line(rel[H30[0]], area(out) / rel[H30[0]],
                                                                        failed=1)])
    assert run(out, "spain-check", "--inventory", str(second)) == 0  # the new id: damaged as served
    capsys.readouterr()
    assert run(out, *restore_args([first, second]), "--json", str(tmp_path / "r.json")) == 0
    said = capsys.readouterr().out
    why = "no held copy (its older whole rows' bytes were found damaged)"
    assert "not restored, %s: 1 (%s)" % (why, moved) in said
    assert "apart: damaged as served, never held under another version (nothing to put back): 1 (%s)" % new in said
    report = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert report["not_restored"] == {why: [moved]} and report["never_held"] == [new] and report["restored"] == {}
    assert report["apply"] is False


@pytest.mark.parametrize("cookies", [False, True])
def test_no_cookie_goes_into_an_https_request(spain, cookies):
    """CNIG's list host is https while the fake speaks http: the cookie handler's https half is called directly on a
    jar that learned a cookie; it adds none (the control, cookies=True, adds it)."""
    client = cf.Http(cf.Scrub(), cf.SPAIN_HEADERS, {cf._host(cf.SPAIN_LIST_URL)}, redirects=False, cookies=cookies)
    spain.list_action = "cookie"
    status, _, _ = client.page(cf.SPAIN_LIST_URL + "?codLicencia=" + CODE)
    assert status == 200 and len(client.jar) == 1
    handlers = [h for h in client.opener.handlers if isinstance(h, urllib.request.HTTPCookieProcessor)]
    request = urllib.request.Request("https://%s/CentroDescargas/generarFichero.do" % urllib.parse.urlsplit(
        spain.base).netloc)
    assert len(handlers) == 1 and handlers[0].https_request(request) is request
    assert request.has_header("Cookie") is cookies


# the re-review of the fix round (G1, G3)

def damaged_geotiffs(folder):
    """(a valid tiled DEFLATE GeoTIFF's bytes, {kind: a copy whose header or directory (IFD) is damaged one way})."""
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "good.tif"
    values = np.random.default_rng(3).normal(500.0, 50.0, (96, 128)).astype("float32")
    with rasterio.open(path, "w", driver="GTiff", width=128, height=96, count=1, dtype="float32", crs="EPSG:25830",
                       transform=from_origin(400000, 4500000, 0.5, 0.5), nodata=-32767.0, tiled=True,
                       blockxsize=64, blockysize=64, compress="deflate") as ds:
        ds.write(values, 1)
    body = path.read_bytes()
    ifd = struct.unpack("<I", body[4:8])[0]
    count = struct.unpack("<H", body[ifd:ifd + 2])[0]
    end = ifd + 2 + 12 * count + 4

    def entry(tag, value=None, kind=None):
        """The IFD with one tag's value (or every tag's type) replaced."""
        data = bytearray(body)
        for k in range(count):
            at = ifd + 2 + 12 * k
            t, typ, n, val = struct.unpack("<HHII", bytes(data[at:at + 12]))
            if tag is None or t == tag:
                data[at:at + 12] = struct.pack("<HHII", t, kind if kind is not None else typ, n,
                                               value if value is not None else val)
        return bytes(data)
    return body, {
        "IFD zeroed": body[:ifd] + bytes(end - ifd) + body[end:],
        "IFD beyond the end": body[:4] + struct.pack("<I", len(body) + 4096) + body[8:],
        "IFD cut": body[:ifd + 2 + 12 * (count // 2)],
        "0xff after the magic": b"II*\x00\x08\x00\x00\x00" + b"\xff" * 400,
        "IFD offset 0": body[:4] + bytes(4) + body[8:],
        "width 0": entry(256, value=0),
        "tag types": entry(None, kind=0xFF),
        "samples 0": entry(277, value=0),
        "bits 99": entry(258, value=99)}


@pytest.mark.parametrize("error, verdict", [
    ("header: a.tif: Cannot open TIFF file due to missing codec of code 0.", "header unreadable"),  # no TIFF has it
    ("header: a.tif: Cannot open TIFF file due to missing codec of code 60000.", None),  # a GDAL without the codec
    ("header: a.tif: Cannot open TIFF file due to missing codec of code 0", "header unreadable"),
    ("header: a.tif: Cannot open TIFF file due to missing codec of code 05.", None),
    ("header: a.tif: TIFFReadDirectory:a.tif: file used by other process", None),  # GDAL's sharing-violation words
    ("header: a.tif: TIFFReadDirectory:Failed to read directory at offset 8", "header unreadable"),
])
def test_the_header_rule_on_the_codec_and_sharing_texts(error, verdict):
    """The code review's H1 and H3: a compression tag of 0 is the file's own damage, another missing codec and a file
    held open are not."""
    line = {"v": 2, "name": "a.tif", "magic": "tiff", "header": None, "decode": "skipped", "error": error}
    assert cf._check_damage(line, served=True) == verdict
    assert cf._check_damage(line, served=False) is None


def test_a_header_unreadable_as_the_scan_writes_it_is_damaged_as_served(spain, tmp_path, capsys):
    """G1: GeoTIFFs whose header or directory is damaged, fetched as CNIG would serve them, scanned by
    tools/raster_inventory.py itself: each line spain-check gets says "header: ..." in GDAL's or libtiff's words, and
    each file is damaged as served. Errors of the environment (a file gone after its hashing, as the scan writes it;
    a missing codec, as the scan writes it; permission and memory, written by hand) change nothing."""
    pytest.importorskip("rasterio")
    import raster_inventory as ri
    good, damaged = damaged_geotiffs(tmp_path / "make")
    names = {kind: "MDT50CM-ETRS89-H30-0458-5-%d-COB3-V1.tif" % i for i, kind in enumerate(damaged, 1)}
    env = {kind: "MDT50CM-ETRS89-H30-0458-6-%d-COB3-V1.tif" % i for i, kind in enumerate(
        ("gone", "codec", "permission", "libtiff memory", "GDAL memory"), 1)}
    whole = "MDT50CM-ETRS89-H30-0458-7-1-COB3-V1.tif"
    out = fetched_area(spain, tmp_path, list(names.values()) + list(env.values()) + [whole])
    for kind, name in names.items():
        spain.files[name] = damaged[kind]
    for name in list(env.values()) + [whole]:
        spain.files[name] = good
    codec = bytearray(good)  # a compression code GDAL has no codec for
    ifd = struct.unpack("<I", codec[4:8])[0]
    for k in range(struct.unpack("<H", codec[ifd:ifd + 2])[0]):
        at = ifd + 2 + 12 * k
        if struct.unpack("<H", codec[at:at + 2])[0] == 259:
            codec[at + 8:at + 12] = struct.pack("<I", 60000)
    spain.files[env["codec"]] = bytes(codec)
    assert run(out, "spain-fetch", "--pause", "0") == 0
    rel = {name: "mdt50-h30/045/" + name for name in list(names.values()) + list(env.values()) + [whole]}
    sha = {name: hashlib.sha256(spain.files[name]).hexdigest() for name in rel}
    scanned = tmp_path / "scan.jsonl"
    ri.scan(str(area(out)), str(scanned), log=lambda text: None, include=["*.tif"])
    lines = ri.read_inventory(str(scanned))
    for name in names.values():
        line = lines[rel[name]]
        assert line["decode"] == "skipped" and line["header"] is None and line["error"].startswith("header: "), line
    assert lines[rel[env["codec"]]]["error"].startswith("header: ") and "missing codec" in lines[rel[env["codec"]]][
        "error"]
    gone = tmp_path / "gone"  # the same bytes elsewhere, gone between their hashing and their open (from disk)
    gone.mkdir()
    (gone / env["gone"]).write_bytes(good)
    real = ri._read_and_hash

    def then_gone(path, nbytes, in_memory, stop):
        found = real(path, nbytes, in_memory, stop)
        os.remove(path)
        return found
    ri._read_and_hash = then_gone
    try:
        gone_line = ri.inspect_file(ri.list_files(str(gone))[0], in_memory=False)
    finally:
        ri._read_and_hash = real
    assert gone_line["error"] == "header: %s: No such file or directory" % env["gone"], gone_line["error"]
    hand = {  # in libtiff's own form too: its "<Function>:" prefix must not make them the file's
        "permission": "header: %s: TIFFOpen: %s: Permission denied" % (rel[env["permission"]], rel[env["permission"]]),
        "libtiff memory": "header: %s: _TIFFCheckMalloc: Failed to allocate memory for to read TIFF directory (0 "
                          "elements of 12 bytes each)" % rel[env["libtiff memory"]],
        "GDAL memory": "header: %s: CPLE_OutOfMemoryError: Out of memory allocating 1073741824 bytes" % rel[
            env["GDAL memory"]]}
    check = [lines[rel[name]] for name in names.values()] + [lines[rel[whole]], lines[rel[env["codec"]]],
                                                             dict(gone_line, name=rel[env["gone"]])]
    check += [dict(lines[rel[env[kind]]], decode="skipped", header=None, blocks=None, values=None, error=text)
              for kind, text in hand.items()]
    capsys.readouterr()
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "check.jsonl", check))) == 0
    assert "decoded 1, decoded before 0, kept 0, damaged 0, damaged as served %d, not decoded %d" % (
        len(names), len(env)) in capsys.readouterr().out
    ledger = cf.spain_ledger(str(area(out)))
    for kind, name in names.items():
        row = ledger[name[:-4]]
        assert row["check"] == "damaged as served: header unreadable", (kind, lines[rel[name]]["error"])
        assert row["was_sha256"] == sha[name] and not (area(out) / rel[name]).exists()
    for kind, name in env.items():  # the environment's: no verdict, the file held as it was
        assert ledger[name[:-4]]["check"] == "fetched" and (area(out) / rel[name]).exists(), kind
    assert ledger[whole[:-4]]["check"] == "decoded"


def test_a_held_copy_at_the_path_without_a_journal_line_is_never_taken(spain, tmp_path, capsys):
    """G3: case 1 ("damaged as served") with the held copy's very bytes at the id's path, put there by anything but
    this restore (no journal line): never adopted, reported; the copy in old/ stays."""
    out, source, inventories = displaced(spain, tmp_path)
    item_id, path = H30[0][:-4], area(out) / "mdt50-h30" / "045" / H30[0]
    old = area(out) / "old" / "mdt50-h30" / "045" / ("%s.1000-0-00.tif" % item_id)
    path.write_bytes(old.read_bytes())  # the same bytes, a file of its own
    ledger = (area(out) / "done.jsonl").read_bytes()
    capsys.readouterr()
    assert run(out, *restore_args(inventories), "--apply") == 0
    said = capsys.readouterr().out
    assert "not restored, another file at its path (not overwritten): 1 (%s)" % item_id in said
    assert "restored 0 held copies as kept rows: none" in said
    assert (area(out) / "done.jsonl").read_bytes() == ledger and not os.path.exists(area(out) / "restore.jsonl")
    assert os.path.samefile(old, source / H30[0]) and path.read_bytes() == old.read_bytes()


# check first, then replace (S24, wave 2b): a new version of a held whole file waits in new/ for spain-check

def sha_of(body):
    return hashlib.sha256(body).hexdigest()


def files_below(folder):
    return sorted(os.path.relpath(os.path.join(root, name), folder).replace(os.sep, "/")
                  for root, _, files in os.walk(folder) for name in files)


DAMAGE = {"failed": {"failed": 1},
          "zeros": {"magic": "zeros", "decode": "skipped", "error": "the first 16 bytes are zero: no TIFF header"},
          "header": {"decode": "skipped", "error": "header: 'x.tif' not recognized as being in a supported file format"}}


@pytest.mark.parametrize("damage, served_header, text", [
    ("failed", dict(HEADER, nodata=None), "kept: older heights; the served copy is damaged (%s)" % FAILED),
    ("failed", HEADER, "kept: the served copy is damaged (%s)" % FAILED),  # the CRS code alone differs
    ("zeros", None, "kept: the served copy failed (its first 16 bytes are zero); headers not compared"),
    ("header", None, "kept: the served copy failed (header unreadable); headers not compared")])
def test_a_damaged_waiting_copy_never_displaces_the_held_copy(spain, tmp_path, capsys, damage, served_header, text):
    """S24: a copy that waited and is damaged (a failed decode, zeros, a header unreadable: bytes as CNIG served them)
    goes to old/ as .damaged; the held copy stays at its path, untouched, recorded under the listed version as kept
    (served_sha256 the copy's, "older heights" when the two copies' headers differ), the state "kept"; neither a
    second fetch nor --retry-served asks it, and mirror_tiles reads the held copy as the listed version's input."""
    out, held, waiting = waiting_copy(spain, tmp_path)
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    path, served = area(out) / rel, spain.files[H30[0]]
    before = os.stat(path)
    line = inventory_line(waiting, area(out) / waiting, header=served_header, **DAMAGE[damage])
    inventory = write_inventory(tmp_path / "area.jsonl", [inventory_line(rel, path, header=HELD_HEADER), line])
    capsys.readouterr()
    assert run(out, "spain-check", "--inventory", str(inventory)) == 0
    assert "copies waiting in new/: taken 0, kept 1, damaged 0, stale 0, unrecorded 0, missing 0; still waiting 0" in \
        capsys.readouterr().out
    after = os.stat(path)
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns) and path.read_bytes() == held
    aside = "old/mdt50-h30/045/%s.2000-0-00.damaged.tif" % item_id
    assert (area(out) / aside).read_bytes() == served and not (area(out) / waiting).exists()
    last = cf.spain_ledger(str(area(out)))[item_id]
    assert last == {"id": item_id, "collection": "mdt50-h30", "path": rel, "sha256": sha_of(held), "size": 3000,
                    "version": "2000:0.00", "kept_version": "1000:0.00", "served_sha256": sha_of(served),
                    "etag": None, "last_modified": None, "fetched": last["fetched"], "check": text}
    state = rows(area(out) / "incoming.jsonl")[-1]
    assert (state["state"], state["old"], state["sha256"]) == ("kept", aside, sha_of(served))
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked
    assert run(out, "spain-fetch", "--pause", "0", "--retry-served") == 0 and len(spain.log) == asked
    assert resolve_spain(out) == ([(H30[0], rel, sha_of(held))], [], True)
    capsys.readouterr()
    assert run(out, "spain-diff") == 0
    c = json.loads((area(out) / "diff.json").read_text(encoding="utf-8"))["collections"]["mdt50-h30"]
    assert (c["kept"], c["waiting"], c["changed"]) == (1, 0, 0)


@pytest.mark.parametrize("held_line, copy_line", [("failed", "failed"), ("failed", "ok")])
def test_a_waiting_copy_whose_held_copy_is_found_damaged_too(spain, tmp_path, held_line, copy_line):
    """The held copy's own line fails in the same check (its row "fetched": damaged as served, moved to old/ first):
    nothing whole is left to keep, so a damaged copy gets a "damaged as served" row of its version (the fetch does not
    ask it again) and a whole one takes the empty path."""
    out, held, waiting = waiting_copy(spain, tmp_path)
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    path, served = area(out) / rel, spain.files[H30[0]]
    lines = [inventory_line(rel, path, failed=1),
             inventory_line(waiting, area(out) / waiting, **({"failed": 1} if copy_line == "failed" else {}))]
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "a.jsonl", lines))) == 0
    old = area(out) / "old" / "mdt50-h30" / "045"
    assert (old / ("%s.1000-0-00.damaged.tif" % item_id)).read_bytes() == held
    last, state = cf.spain_ledger(str(area(out)))[item_id], rows(area(out) / "incoming.jsonl")[-1]
    if copy_line == "failed":
        assert (old / ("%s.2000-0-00.damaged.tif" % item_id)).read_bytes() == served and not path.exists()
        assert (last["sha256"], last["was_sha256"], last["version"], last["check"]) == (
            None, sha_of(served), "2000:0.00", "damaged as served: " + FAILED)
        assert state["state"] == "damaged" and not any(cf._kept(r) for r in rows(area(out) / "done.jsonl"))
        asked = len(spain.log)
        assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked
    else:
        assert path.read_bytes() == served and (last["check"], last["sha256"]) == ("decoded", sha_of(served))
        assert state["state"] == "taken"


KILLS = {  # (the step a kill stops before, as Steps sees it); what is done before it
    "held aside": lambda e, rel, new: e[0] == "move" and e[2] == rel,  # promote (1) done, (2) not
    "moved in": lambda e, rel, new: e[0] == "row" and e[1] == "done.jsonl" and e[2].get("sha256") == new,  # (2)
    "row written": lambda e, rel, new: e[0] == "row" and e[1] == "incoming.jsonl",  # (3) done, (4) not
    "damaged aside": lambda e, rel, new: e[0] == "row" and e[1] == "done.jsonl" and "kept_version" in e[2],  # keep (1)
    "kept row written": lambda e, rel, new: e[0] == "row" and e[1] == "incoming.jsonl"}  # keep (2) done, (3) not


@pytest.mark.parametrize("killed, then", [("held aside", "rerun"), ("held aside", "scan again"),
                                          ("held aside", "planned again"), ("moved in", "rerun"),
                                          ("moved in", "scan again"),
                                          ("moved in", "other bytes at the path"), ("row written", "rerun"),
                                          ("damaged aside", "rerun"), ("kept row written", "rerun")])
def test_a_kill_between_two_steps_is_completed_by_a_rerun(spain, tmp_path, monkeypatch, killed, then):
    """A kill between any two steps of a promote ((1) the held copy to old/, (2) the copy to the path, (3) its done
    row, (4) its state) or of a keep ((1) the copy to old/ as damaged, (2) the kept row, (3) its state): a rerun with
    the same inventory, or one scanned after the kill, completes the steps; nothing is lost, every row is written
    once, and a file at the path that is not the copy's bytes is never adopted."""
    out, held, waiting = waiting_copy(spain, tmp_path)
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    path, new = area(out) / rel, spain.files[H30[0]]
    keeping = killed.startswith(("damaged", "kept"))
    copy_line = inventory_line(waiting, area(out) / waiting, header=HEADER, **({"failed": 1} if keeping else {}))
    inventory = write_inventory(tmp_path / "area.jsonl", [inventory_line(rel, path, header=HELD_HEADER), copy_line])
    steps = Steps(monkeypatch, out)
    steps.killer = lambda e: KILLS[killed](e, rel, sha_of(new))
    assert run(out, "spain-check", "--inventory", str(inventory)) == cf.EXIT_ERROR and steps.killer is None
    other = tiff(3000, "other " + H30[0])
    if then == "other bytes at the path":
        path.unlink()
        path.write_bytes(other)
    elif then == "scan again":  # every file of the area as it is now, scanned whole
        inventory = write_inventory(tmp_path / "again.jsonl", [inventory_line(name, area(out) / name)
                                                               for name in files_below(area(out))
                                                               if name.endswith(".tif")])
    elif then == "planned again":  # a newer list before the rerun: the promote under way is completed all the same
        spain.files[H30[0]] = tiff(3000, "v3 " + H30[0])
        assert keep(tmp_path, out, listing(spain, H30[:1], start=3000), "2026-12-05T10:00:00Z") == 0
        assert run(out, "spain-plan") == 0
    assert run(out, "spain-check", "--inventory", str(inventory)) == 0
    done, states = rows(area(out) / "done.jsonl"), [r["state"] for r in rows(area(out) / "incoming.jsonl")]
    old = area(out) / "old" / "mdt50-h30" / "045"
    assert not [name for name in files_below(area(out)) if name.startswith("new/")]
    if then == "other bytes at the path":  # the copy is gone (replaced by hand): never taken, the fetch asks again
        assert states == ["waiting", "missing"] and path.read_bytes() == other
        assert not [r for r in done if r.get("sha256") in (sha_of(new), sha_of(other))]
        assert (old / ("%s.1000-0-00.tif" % item_id)).read_bytes() == held
        asked = len(spain.log)
        assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked + 1
        assert path.read_bytes() == new and (old / ("%s.unrecorded.tif" % item_id)).read_bytes() == other
        return
    if keeping:
        assert states == ["waiting", "kept"] and path.read_bytes() == held
        assert (old / ("%s.2000-0-00.damaged.tif" % item_id)).read_bytes() == new
        assert len([r for r in done if cf._kept(r)]) == 1 and cf._kept(done[-1])
        assert files_below(old) == ["%s.2000-0-00.damaged.tif" % item_id]
    else:
        assert states == ["waiting", "taken"] and path.read_bytes() == new
        assert (old / ("%s.1000-0-00.tif" % item_id)).read_bytes() == held
        assert files_below(old) == ["%s.1000-0-00.tif" % item_id]  # nothing filed as unrecorded
        assert len([r for r in done if r.get("sha256") == sha_of(new)]) == 1
        assert done[-1]["check"] == "decoded" and done[-1]["version"] == "2000:0.00"
    if then == "planned again":  # the listed version is fetched beside the copy now held: checked first too
        assert run(out, "spain-fetch", "--pause", "0") == 0 and path.read_bytes() == new
        assert (area(out) / "new" / "mdt50-h30" / "045" / ("%s.3000-0-00.tif" % item_id)).read_bytes() == \
            spain.files[H30[0]]


def geotiff(path, seed):
    """A small tiled DEFLATE GeoTIFF (rasterio), its bytes."""
    import numpy as np
    import rasterio
    from rasterio.transform import from_origin
    path.parent.mkdir(parents=True, exist_ok=True)
    values = np.random.default_rng(seed).normal(500.0, 50.0, (96, 128)).astype("float32")
    with rasterio.open(path, "w", driver="GTiff", width=128, height=96, count=1, dtype="float32", crs="EPSG:25830",
                       transform=from_origin(400000, 4500000, 0.5, 0.5), nodata=-32767.0, tiled=True,
                       blockxsize=64, blockysize=64, compress="deflate") as ds:
        ds.write(values, 1)
    return path.read_bytes()


def test_a_whole_copy_as_the_scan_writes_it_takes_the_held_files_place(spain, tmp_path):
    """The area with its new/ scanned by tools/raster_inventory.py itself: the waiting copy's line decodes, and
    spain-check puts it in the held file's place (verified: every block's checksum passed)."""
    pytest.importorskip("rasterio")
    import raster_inventory as ri
    held, new = geotiff(tmp_path / "make" / "held.tif", 1), geotiff(tmp_path / "make" / "new.tif", 2)
    out, item_id, rel = tmp_path / "out", H30[0][:-4], "mdt50-h30/045/" + H30[0]
    spain.files[H30[0]] = held
    assert keep(tmp_path, out, listing(spain, H30[:1]), "2026-11-20T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0 and run(out, "spain-fetch", "--pause", "0") == 0
    first = cf._version_tag(manifest_version(out, H30[0]))  # 1000 and the list's size text of the held copy
    spain.files[H30[0]] = new
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0 and run(out, "spain-fetch", "--pause", "0") == 0
    waiting = "new/mdt50-h30/045/%s.%s.tif" % (item_id, cf._version_tag(manifest_version(out, H30[0])))
    scanned = tmp_path / "scan.jsonl"
    ri.scan(str(area(out)), str(scanned), log=lambda text: None, include=["*.tif"])
    lines = ri.read_inventory(str(scanned))
    assert set(lines) == {rel, waiting} and lines[waiting]["decode"] == "ok" and lines[waiting]["sha256"] == sha_of(new)
    assert run(out, "spain-check", "--inventory", str(scanned)) == 0
    last = cf.spain_ledger(str(area(out)))[item_id]
    assert (area(out) / rel).read_bytes() == new and (last["check"], last["verified"]) == ("decoded", True)
    assert (area(out) / "old" / "mdt50-h30" / "045" / ("%s.%s.tif" % (item_id, first))).read_bytes() == held
    assert rows(area(out) / "incoming.jsonl")[-1]["state"] == "taken"


def test_a_part_left_in_new_by_a_kill_is_removed_and_nothing_else_there(spain, tmp_path, capsys):
    """The next fetch removes a .tif.part a kill left in new/; a file there without an incoming row (a kill between its
    rename and its row) and anything else stay as they are, and the new copy takes the next free name."""
    out = fetched_area(spain, tmp_path, H30[:1])
    assert run(out, "spain-fetch", "--pause", "0") == 0
    item_id = H30[0][:-4]
    spain.files[H30[0]] = tiff(3000, "new " + H30[0])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    folder = area(out) / "new" / "mdt50-h30" / "045"
    folder.mkdir(parents=True)
    stray, part = folder / ("%s.2000-0-00.tif" % item_id), folder / ("%s.2000-0-00.tif.part" % item_id)
    stray.write_bytes(tiff(3000, "stray " + H30[0]))
    part.write_bytes(b"II*\x00 cut by a kill")
    (folder / "notes.part").write_bytes(b"not the fetch's")
    kept = {name: (area(out) / name).read_bytes() for name in files_below(area(out)) if name.startswith("new/")
            and not name.endswith(".tif.part")}
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked + 1
    assert not part.exists() and all((area(out) / name).read_bytes() == body for name, body in kept.items())
    waiting = "new/mdt50-h30/045/%s.2000-0-00.2.tif" % item_id  # the name was taken
    assert (area(out) / waiting).read_bytes() == spain.files[H30[0]]
    assert rows(area(out) / "incoming.jsonl")[-1]["path"] == waiting
    assert files_below(area(out) / "new") == sorted(["mdt50-h30/045/%s.2000-0-00.tif" % item_id,
                                                     "mdt50-h30/045/%s.2000-0-00.2.tif" % item_id,
                                                     "mdt50-h30/045/notes.part"])
    lines = [inventory_line("new/mdt50-h30/045/" + stray.name, stray)]
    capsys.readouterr()
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "a.jsonl", lines))) == 0
    said = capsys.readouterr().out
    assert "files in new/ without an incoming row (never taken; a kill between their rename and their row?): 1" in said
    assert "still waiting, no inventory line (the inventory must cover new/): 1 (%s)" % item_id in said
    assert stray.exists() and rows(area(out) / "incoming.jsonl")[-1]["state"] == "waiting"


def test_a_copy_waiting_for_a_version_no_longer_listed_goes_to_old_unjudged(spain, tmp_path, capsys):
    """Point 3 (a newer list came before the check): the fetch asks nothing while the copy waits (F1); spain-check
    moves the copy of the version no longer listed to old/ as .stale without judging it (its failed line makes no kept
    row); then the fetch asks the listed version into new/ beside the held copy and the next check puts it in place.
    No copy is deleted."""
    out, held, waiting = waiting_copy(spain, tmp_path)
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    second, third = spain.files[H30[0]], tiff(3000, "v3 " + H30[0])
    spain.files[H30[0]] = third
    assert keep(tmp_path, out, listing(spain, H30[:1], start=3000), "2026-12-05T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    assert run(out, "spain-diff") == 0
    c = json.loads((area(out) / "diff.json").read_text(encoding="utf-8"))["collections"]["mdt50-h30"]
    assert (c["changed"], c["waiting"], c["mib_to_fetch"]) == (0, 1, 0)  # a copy of it waits: not fetched yet
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked  # waiting for spain-check
    lines = [inventory_line(rel, area(out) / rel), inventory_line(waiting, area(out) / waiting, failed=1)]
    capsys.readouterr()
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "a.jsonl", lines))) == 0
    assert "taken 0, kept 0, damaged 0, stale 1" in capsys.readouterr().out
    old = area(out) / "old" / "mdt50-h30" / "045"
    assert (old / ("%s.2000-0-00.stale.tif" % item_id)).read_bytes() == second and not (area(out) / waiting).exists()
    assert (area(out) / rel).read_bytes() == held
    state = rows(area(out) / "incoming.jsonl")[-1]
    assert (state["path"], state["state"], state["old"]) == (
        waiting, "stale", "old/mdt50-h30/045/%s.2000-0-00.stale.tif" % item_id)
    assert not any(cf._kept(r) or r.get("was_sha256") == sha_of(second) for r in rows(area(out) / "done.jsonl"))
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked + 1  # settled: now asked
    listed = "new/mdt50-h30/045/%s.3000-0-00.tif" % item_id
    assert (area(out) / listed).read_bytes() == third and (area(out) / rel).read_bytes() == held  # checked first
    lines = [inventory_line(rel, area(out) / rel), inventory_line(listed, area(out) / listed)]
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "b.jsonl", lines))) == 0
    assert (old / ("%s.1000-0-00.tif" % item_id)).read_bytes() == held and (area(out) / rel).read_bytes() == third
    assert rows(area(out) / "incoming.jsonl")[-1]["state"] == "taken"
    assert cf.spain_ledger(str(area(out)))[item_id]["version"] == "3000:0.00"


def test_a_waiting_id_is_counted_apart_until_its_check(spain, tmp_path, capsys):
    """spain-diff and status count an id whose copy waits as "waiting" (not changed, nothing to fetch); spain-check
    with an inventory that does not cover new/ leaves the copy waiting and names it."""
    out, held, waiting = waiting_copy(spain, tmp_path, sizes={H30[0]: "5000.00"})
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    capsys.readouterr()
    assert run(out, "spain-diff") == 0
    printed = capsys.readouterr().out
    c = json.loads((area(out) / "diff.json").read_text(encoding="utf-8"))["collections"]["mdt50-h30"]
    assert (c["waiting"], c["changed"], c["same"], c["mib_to_fetch"]) == (1, 0, 0, 0)
    assert "waiting: a copy waiting in new/ for spain-check (not fetched until spain-check has settled it)" in printed
    assert run(out, "status") == 0
    printed = capsys.readouterr().out
    assert re.search(r"mdt50-h30\s+0 of\s+1 files held,\s+0\.0 GB left by the list's sizes, 1 waiting for spain-check",
                     printed), printed
    assert "; waiting for spain-check (a copy in new/): 1" in printed
    state = files_of(out)
    lines = [inventory_line(rel, area(out) / rel)]  # the area without new/
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "a.jsonl", lines))) == 0
    said = capsys.readouterr().out
    assert "still waiting, no inventory line (the inventory must cover new/): 1 (%s)" % item_id in said
    after = files_of(out)
    assert [r["state"] for r in rows(area(out) / "incoming.jsonl")] == ["waiting"]
    assert {k: v for k, v in after.items() if k != "done.jsonl"} == {k: v for k, v in state.items() if k != "done.jsonl"}
    os.rename(area(out) / "manifest.jsonl", tmp_path / "manifest.jsonl")  # no manifest: no version to judge it by
    lines = [inventory_line(waiting, area(out) / waiting)]
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "b.jsonl", lines))) == 0
    assert "still waiting, no manifest.jsonl (spain-plan): 1 (%s)" % item_id in capsys.readouterr().out
    assert [r["state"] for r in rows(area(out) / "incoming.jsonl")] == ["waiting"] and (area(out) / waiting).exists()


def test_a_torn_last_line_of_incoming_is_closed_before_a_row_is_appended(spain, tmp_path):
    """F5 for incoming.jsonl: the fetch's waiting row and spain-check's state each start on a line of their own."""
    out = fetched_area(spain, tmp_path, H30[:1])
    assert run(out, "spain-fetch", "--pause", "0") == 0
    spain.files[H30[0]] = tiff(3000, "new " + H30[0])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    incoming = area(out) / "incoming.jsonl"
    torn = b'{"id": "%s", "path": "new/mdt50-h30/045/x' % H30[1][:-4].encode()
    incoming.write_bytes(torn)
    assert run(out, "spain-fetch", "--pause", "0") == 0
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked  # its waiting row is read
    waiting = cf._read_jsonl(str(incoming))[-1]["path"]
    with open(incoming, "ab") as f:
        f.write(torn)
    lines = [inventory_line(waiting, area(out) / waiting)]
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "a.jsonl", lines))) == 0
    assert cf._read_jsonl(str(incoming))[-1]["state"] == "taken"
    assert incoming.read_bytes().count(torn + b"\n") == 2  # closed, never mended


def test_a_waiting_copy_whose_bytes_changed_is_never_put_in_place(spain, tmp_path, capsys):
    """A line of other bytes than the copy's row: from before the file changed (its size not the file's), the copy
    still waits; of the file as it is now, the bytes in new/ are not the ones fetched: moved to old/ as .unrecorded,
    the state "unrecorded", the held copy stays, and the fetch asks the version again."""
    out, held, waiting = waiting_copy(spain, tmp_path)
    item_id, rel, copy = H30[0][:-4], "mdt50-h30/045/" + H30[0], area(out) / waiting
    older = dict(inventory_line(waiting, copy), sha256="b" * 64, bytes=17)
    capsys.readouterr()
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "a.jsonl", [older]))) == 0
    assert "still waiting, its line is of other bytes, from before the file changed: 1 (%s)" % item_id in \
        capsys.readouterr().out
    assert copy.exists() and [r["state"] for r in rows(area(out) / "incoming.jsonl")] == ["waiting"]
    other = tiff(3000, "other " + H30[0])
    copy.write_bytes(other)
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "b.jsonl", [
        inventory_line(waiting, copy)]))) == 0
    unrecorded = area(out) / "old" / "mdt50-h30" / "045" / ("%s.unrecorded.tif" % item_id)
    assert unrecorded.read_bytes() == other and not copy.exists() and (area(out) / rel).read_bytes() == held
    assert rows(area(out) / "incoming.jsonl")[-1]["state"] == "unrecorded"
    asked = len(spain.log)
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked + 1  # asked again, into new/
    assert copy.read_bytes() == spain.files[H30[0]] and rows(area(out) / "incoming.jsonl")[-1]["state"] == "waiting"


def test_restore_leaves_a_waiting_id_to_spain_check(spain, tmp_path, monkeypatch, ticking, capsys):
    """A copy waits after CNIG served a zero start for its version, and a check was killed after the held copy went to
    old/: the id now looks like restore's case 2 (whole under an older version, nothing at its path, a zero start after
    its row and the plan), but spain-restore leaves it (reported apart); the rerun of spain-check puts the copy in."""
    out = fetched_area(spain, tmp_path, H30[:1])
    assert run(out, "spain-fetch", "--pause", "0") == 0
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    held, new = spain.files[H30[0]], tiff(3000, "new " + H30[0])
    spain.files[H30[0]] = new
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    spain.actions[H30[0]] = ["zeros"]
    assert run(out, "spain-fetch", "--pause", "0", "--retries", "0") == 0
    assert rows(area(out) / "failed.jsonl")[-1]["error"] == REFUSALS["zeros"] and (area(out) / rel).read_bytes() == held
    assert run(out, "spain-fetch", "--pause", "0") == 0  # served whole now: it waits
    waiting = "new/mdt50-h30/045/%s.2000-0-00.tif" % item_id
    inventory = write_inventory(tmp_path / "area.jsonl", [inventory_line(rel, area(out) / rel, header=HEADER),
                                                          inventory_line(waiting, area(out) / waiting)])
    steps = Steps(monkeypatch, out)
    steps.killer = lambda e: KILLS["held aside"](e, rel, sha_of(new))
    assert run(out, "spain-check", "--inventory", str(inventory)) == cf.EXIT_ERROR and steps.killer is None
    old = area(out) / "old" / "mdt50-h30" / "045" / ("%s.1000-0-00.tif" % item_id)
    assert old.read_bytes() == held and not (area(out) / rel).exists()
    ledger = (area(out) / "done.jsonl").read_bytes()
    capsys.readouterr()
    assert run(out, "spain-restore", "--inventory", str(inventory), "--apply", "--json", str(tmp_path / "r.json")) == 0
    said = capsys.readouterr().out
    report = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))
    assert report["waiting"] == [item_id] and report["restored"] == {} and report["zero_starts"] == []
    assert "apart: a copy waits in new/ for spain-check, which settles the id first: 1 (%s)" % item_id in said
    assert (area(out) / "done.jsonl").read_bytes() == ledger and old.read_bytes() == held
    assert not (area(out) / rel).exists() and not os.path.exists(area(out) / "restore.jsonl")
    assert run(out, "spain-check", "--inventory", str(inventory)) == 0
    assert (area(out) / rel).read_bytes() == new and cf.spain_ledger(str(area(out)))[item_id]["check"] == "decoded"


# wave 2b's reviews (F1-F5): the corrections

def scan_area(out, path, failed=()):
    """An inventory of every .tif of the area as it is now (raster_inventory's names); `failed`: names whose decode
    fails."""
    return write_inventory(path, [inventory_line(name, area(out) / name, **({"failed": 1} if name in failed else {}))
                                  for name in files_below(area(out)) if name.endswith(".tif")])


def held_open_once(monkeypatch, out, rel):
    """The next rename whose source is <area>/<rel> fails once, as for a file another program holds open."""
    real, once = cf._move, []

    def move(area_, source, target):
        if not once and os.path.relpath(source, str(area(out))).replace(os.sep, "/") == rel:
            once.append(source)
            raise PermissionError(13, "The process cannot access the file because it is being used")
        return real(area_, source, target)
    monkeypatch.setattr(cf, "_move", move)
    return once


@pytest.mark.parametrize("stop", ["kill after (1)", "copy held open at (2)", "kill after (2)"])
def test_a_stopped_promote_is_never_overtaken_by_a_newer_version(spain, tmp_path, monkeypatch, capsys, stop):
    """F1: a promote stopped between its steps (a kill, or the copy held open at its rename: exit 1), then a newer list,
    spain-plan and spain-fetch before spain-check runs again: the fetch asks nothing for the id (waiting for
    spain-check) and nothing unchecked reaches its path or the cutter; the next check completes the promote, and only
    then is the newer version fetched, beside the checked copy, and kept against it when it comes damaged."""
    out, held, waiting = waiting_copy(spain, tmp_path)
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    path, new = area(out) / rel, spain.files[H30[0]]
    inventory = write_inventory(tmp_path / "area.jsonl", [inventory_line(rel, path, header=HELD_HEADER),
                                                          inventory_line(waiting, area(out) / waiting, header=HEADER)])
    if stop == "copy held open at (2)":
        assert held_open_once(monkeypatch, out, waiting) == []
    else:
        steps = Steps(monkeypatch, out)
        steps.killer = lambda e: KILLS["held aside" if stop == "kill after (1)" else "moved in"](e, rel, sha_of(new))
    assert run(out, "spain-check", "--inventory", str(inventory)) == cf.EXIT_ERROR
    assert path.exists() is (stop == "kill after (2)") and (area(out) / "old").exists()
    third = tiff(3000, "v3 " + H30[0])
    spain.files[H30[0]] = third
    assert keep(tmp_path, out, listing(spain, H30[:1], start=3000), "2026-12-05T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    before, asked = files_of(out), len(spain.log)
    capsys.readouterr()
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked  # nothing asked for it
    assert "waiting for spain-check (a copy in new/; not asked until spain-check settles it): 1 (%s)" % item_id in \
        capsys.readouterr().out
    assert {k: v for k, v in files_of(out).items() if k != "fetch.log"} == {
        k: v for k, v in before.items() if k != "fetch.log"}  # nothing written in the area but the log
    assert resolve_spain(out)[0] == []  # no unchecked bytes are the cutter's input
    assert run(out, "spain-check", "--inventory", str(scan_area(out, tmp_path / "scan.jsonl"))) == 0
    last = cf.spain_ledger(str(area(out)))[item_id]
    assert path.read_bytes() == new and (last["check"], last["version"]) == ("decoded", "2000:0.00")
    assert [r["state"] for r in rows(area(out) / "incoming.jsonl")] == ["waiting", "taken"]
    assert run(out, "spain-fetch", "--pause", "0") == 0 and len(spain.log) == asked + 1  # settled: asked now
    listed = "new/mdt50-h30/045/%s.3000-0-00.tif" % item_id
    assert (area(out) / listed).read_bytes() == third and path.read_bytes() == new  # beside it, checked first
    assert run(out, "spain-check", "--inventory", str(scan_area(out, tmp_path / "s2.jsonl", failed={listed}))) == 0
    last = cf.spain_ledger(str(area(out)))[item_id]
    assert cf._kept(last) and last["sha256"] == sha_of(new) and last["kept_version"] == "2000:0.00"
    assert path.read_bytes() == new and resolve_spain(out)[0] == [(H30[0], rel, sha_of(new))]


@pytest.mark.parametrize("case", ["held file held open", "no line of the held copy", "kill after the copy went to old"])
def test_the_held_copy_is_kept_only_on_its_own_verdict(spain, tmp_path, monkeypatch, capsys, case):
    """F2: a damaged copy keeps the held copy only when a line of the held copy's bytes in the same inventory decodes.
    The held file held open (its own line failed, not moved): the copy waits; an inventory without the held copy's
    line: the copy waits, nothing moves; a keep stopped after the copy went to old/, then a scan in which the held copy
    fails: the held pass judges it, and the copy is damaged as served. No kept row is ever written for failed bytes."""
    out, held, waiting = waiting_copy(spain, tmp_path)
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    path, new = area(out) / rel, spain.files[H30[0]]
    copy_line = inventory_line(waiting, area(out) / waiting, failed=1, header=HEADER)
    capsys.readouterr()
    if case == "held file held open":
        first = write_inventory(tmp_path / "a.jsonl", [inventory_line(rel, path, failed=1), copy_line])
        moved = held_open_once(monkeypatch, out, rel)
        assert run(out, "spain-check", "--inventory", str(first)) == cf.EXIT_ERROR and moved
        why = "damaged; its held file could not be settled in this check (its error above)"
    elif case == "no line of the held copy":
        first = write_inventory(tmp_path / "a.jsonl", [copy_line])
        assert run(out, "spain-check", "--inventory", str(first)) == 0
        why = "damaged; no line of its held copy decodes in this inventory (scan the whole area)"
    else:
        first = write_inventory(tmp_path / "a.jsonl", [inventory_line(rel, path, header=HELD_HEADER), copy_line])
        steps = Steps(monkeypatch, out)
        steps.killer = lambda e: KILLS["damaged aside"](e, rel, sha_of(new))
        assert run(out, "spain-check", "--inventory", str(first)) == cf.EXIT_ERROR and steps.killer is None
        why = None
    said = capsys.readouterr().out
    assert not any(cf._kept(r) for r in rows(area(out) / "done.jsonl")) and path.read_bytes() == held
    assert [r["state"] for r in rows(area(out) / "incoming.jsonl")] == ["waiting"]
    if why:
        assert "still waiting, %s: 1 (%s)" % (why, item_id) in said and (area(out) / waiting).read_bytes() == new
    damaged = "old/mdt50-h30/045/%s.2000-0-00.damaged.tif" % item_id
    scan = scan_area(out, tmp_path / "scan.jsonl", failed={rel, waiting, damaged})  # the held copy fails now
    assert run(out, "spain-check", "--inventory", str(scan)) == 0
    last, state = cf.spain_ledger(str(area(out)))[item_id], rows(area(out) / "incoming.jsonl")[-1]
    assert (last["sha256"], last["was_sha256"], last["version"]) == (None, sha_of(new), "2000:0.00")
    assert last["check"] == "damaged as served: " + FAILED and state["state"] == "damaged"
    old = area(out) / "old" / "mdt50-h30" / "045"
    assert (old / ("%s.1000-0-00.damaged.tif" % item_id)).read_bytes() == held  # judged by the held pass
    assert (area(out) / damaged).read_bytes() == new and not path.exists()
    assert not any(cf._kept(r) for r in rows(area(out) / "done.jsonl")) and resolve_spain(out)[2] is False


def test_a_copy_changed_after_its_scan_is_never_put_in_place(spain, tmp_path, capsys):
    """F3: the promote hashes the copy in new/ again: bytes changed there after the scan (the same size) are not put in
    place under the scanned sha256; the copy waits, reported, and nothing moves."""
    out, held, waiting = waiting_copy(spain, tmp_path)
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    inventory = write_inventory(tmp_path / "a.jsonl", [inventory_line(waiting, area(out) / waiting)])
    other = tiff(3000, "other " + H30[0])
    (area(out) / waiting).write_bytes(other)
    ledger = (area(out) / "done.jsonl").read_bytes()
    capsys.readouterr()
    assert run(out, "spain-check", "--inventory", str(inventory)) == 0
    assert "still waiting, its bytes in new/ are not its row's and its line's (changed since the scan): not put in " \
           "place: 1 (%s)" % item_id in capsys.readouterr().out
    assert (area(out) / rel).read_bytes() == held and (area(out) / waiting).read_bytes() == other
    assert (area(out) / "done.jsonl").read_bytes() == ledger and not (area(out) / "old").exists()
    assert [r["state"] for r in rows(area(out) / "incoming.jsonl")] == ["waiting"]


@pytest.mark.parametrize("next_copy", ["damaged", "whole"])
def test_a_kept_rows_bytes_keep_their_own_version(spain, tmp_path, next_copy):
    """F4: a kept row (2000, its bytes 1000's) held; the next listed version comes: served damaged too, the new kept
    row's kept_version is still 1000 (passed on); whole, the promote files the kept bytes in old/ under 1000, never
    2000."""
    out, held, waiting = waiting_copy(spain, tmp_path)
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    path = area(out) / rel
    first = write_inventory(tmp_path / "a.jsonl", [inventory_line(rel, path),
                                                   inventory_line(waiting, area(out) / waiting, failed=1)])
    assert run(out, "spain-check", "--inventory", str(first)) == 0
    kept = cf.spain_ledger(str(area(out)))[item_id]
    assert (kept["version"], kept["kept_version"]) == ("2000:0.00", "1000:0.00")
    spain.files[H30[0]] = tiff(3000, "v3 " + H30[0])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=3000), "2026-12-05T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0 and run(out, "spain-fetch", "--pause", "0") == 0
    listed = "new/mdt50-h30/045/%s.3000-0-00.tif" % item_id
    second = write_inventory(tmp_path / "b.jsonl", [
        inventory_line(rel, path), inventory_line(listed, area(out) / listed, **({"failed": 1} if next_copy ==
                                                                                 "damaged" else {}))])
    assert run(out, "spain-check", "--inventory", str(second)) == 0
    last, old = cf.spain_ledger(str(area(out)))[item_id], area(out) / "old" / "mdt50-h30" / "045"
    if next_copy == "damaged":
        assert cf._kept(last) and (last["version"], last["kept_version"]) == ("3000:0.00", "1000:0.00")
        assert last["sha256"] == sha_of(held) and path.read_bytes() == held
    else:
        assert (old / ("%s.1000-0-00.tif" % item_id)).read_bytes() == held
        assert not (old / ("%s.2000-0-00.tif" % item_id)).exists() and last["version"] == "3000:0.00"


def test_restore_finds_a_kept_rows_bytes_under_their_own_version(spain, tmp_path):
    """F4 in spain-restore: a kept row's bytes filed in old/ under their kept_version (here by a promote) are found
    there, and the kept row they get passes that kept_version on. The served copy's damage is written by hand, as a
    check of a fetched copy writes it."""
    out, held, waiting = waiting_copy(spain, tmp_path)
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    path = area(out) / rel
    first = write_inventory(tmp_path / "a.jsonl", [inventory_line(rel, path),
                                                   inventory_line(waiting, area(out) / waiting, failed=1)])
    assert run(out, "spain-check", "--inventory", str(first)) == 0 and cf._kept(cf.spain_ledger(str(area(out)))[item_id])
    third = tiff(3000, "v3 " + H30[0])
    spain.files[H30[0]] = third
    assert keep(tmp_path, out, listing(spain, H30[:1], start=3000), "2026-12-05T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0 and run(out, "spain-fetch", "--pause", "0") == 0
    listed = "new/mdt50-h30/045/%s.3000-0-00.tif" % item_id
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "b.jsonl", [
        inventory_line(listed, area(out) / listed)]))) == 0  # whole: the kept bytes go to old/ under 1000
    kept_bytes = "old/mdt50-h30/045/%s.1000-0-00.tif" % item_id
    assert (area(out) / kept_bytes).read_bytes() == held and path.read_bytes() == third
    cf._aside(str(area(out)), rel, "3000:0.00", "damaged", lambda *a, **k: None)  # found damaged as served
    row = dict(cf.spain_ledger(str(area(out)))[item_id], sha256=None, was_sha256=sha_of(third),
               check="damaged as served: " + FAILED)
    with open(area(out) / "done.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    inventory = write_inventory(tmp_path / "c.jsonl", [inventory_line(kept_bytes, area(out) / kept_bytes)])
    assert run(out, *restore_args([inventory]), "--apply") == 0
    last = cf.spain_ledger(str(area(out)))[item_id]
    assert cf._kept(last) and (last["sha256"], last["version"], last["kept_version"]) == (
        sha_of(held), "3000:0.00", "1000:0.00")
    assert path.read_bytes() == held and not (area(out) / kept_bytes).exists()


@pytest.mark.parametrize("move", ["stale", "unrecorded"])
def test_a_kill_between_a_move_to_old_and_its_state_is_completed(spain, tmp_path, monkeypatch, capsys, move):
    """F5: a kill between a stale or unrecorded copy's move to old/ and its state: the rerun finds the copy in old/ by
    its sha256 (the copy's, or its line's other bytes) and records that state with its old path, never "missing"."""
    out, held, waiting = waiting_copy(spain, tmp_path)
    item_id, rel = H30[0][:-4], "mdt50-h30/045/" + H30[0]
    copy = area(out) / waiting
    if move == "stale":
        spain.files[H30[0]] = tiff(3000, "v3 " + H30[0])
        assert keep(tmp_path, out, listing(spain, H30[:1], start=3000), "2026-12-05T10:00:00Z") == 0
        assert run(out, "spain-plan") == 0
        aside = "old/mdt50-h30/045/%s.2000-0-00.stale.tif" % item_id
    else:
        copy.write_bytes(tiff(3000, "other " + H30[0]))  # other bytes than the copy's row, unchanged since the scan
        aside = "old/mdt50-h30/045/%s.unrecorded.tif" % item_id
    inventory = write_inventory(tmp_path / "a.jsonl", [inventory_line(rel, area(out) / rel),
                                                       inventory_line(waiting, copy)])
    body = copy.read_bytes()
    steps = Steps(monkeypatch, out)
    steps.killer = lambda e: e[0] == "row" and e[1] == "incoming.jsonl" and e[2].get("state") == move
    assert run(out, "spain-check", "--inventory", str(inventory)) == cf.EXIT_ERROR and steps.killer is None
    assert (area(out) / aside).read_bytes() == body and not copy.exists()
    capsys.readouterr()
    assert run(out, "spain-check", "--inventory", str(inventory)) == 0
    printed = capsys.readouterr()
    state = rows(area(out) / "incoming.jsonl")[-1]
    assert (state["state"], state["old"]) == (move, aside) and "neither in new/" not in printed.err
    assert (area(out) / aside).read_bytes() == body and (area(out) / rel).read_bytes() == held


# the third code review's last points (R1, R3) and the real area's filing

R_ITEM, R_REL = H30[0][:-4], "mdt50-h30/045/" + H30[0]


def test_a_held_copy_whose_line_did_not_decode_is_named_so(spain, tmp_path, capsys):
    """R1: the held copy's line is a decode given up (memory), the copy's failed: no keep, the copy waits, and the
    reason names the held line's verdict instead of "no line"."""
    out, held, waiting = waiting_copy(spain, tmp_path)
    a = area(out)
    lines = [inventory_line(R_REL, a / R_REL, decode="skipped", error="decode given up (out of memory)"),
             inventory_line(waiting, a / waiting, failed=1)]
    capsys.readouterr()
    assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "a.jsonl", lines))) == 0
    said = capsys.readouterr().out
    assert "damaged; its held copy's line does not decode (skipped): scan it again: 1" in said
    assert "no line of its held copy" not in said
    assert [r["state"] for r in rows(a / "incoming.jsonl")] == ["waiting"] and (a / waiting).exists()


@pytest.mark.parametrize("before", ["adopted row", "adopted row, then decoded by a check"])
def test_restore_finds_what_the_running_tool_filed(spain, tmp_path, capsys, before):
    """The real area's history: the running tool (as of d80026e0) moved an adopted hard link to old/ under its last
    whole row's version (`_aside`), CNIG served the new version damaged; spain-restore finds the copy by that name,
    renames it back (the same file as the user's source), kept_version the adopted row's version."""
    out, source = adopted(spain, tmp_path)
    a = area(out)
    if before.endswith("check"):
        line = inventory_line(R_REL, a / R_REL)
        assert run(out, "spain-check", "--inventory", str(write_inventory(tmp_path / "ok.jsonl", [line]))) == 0
    row = cf.spain_ledger(str(a))[R_ITEM]
    held = (source / H30[0]).read_bytes()
    spain.files[H30[0]] = tiff(3000, "served " + H30[0])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=2000), "2026-12-01T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    cf._aside(str(a), R_REL, row["version"], "", lambda *x, **k: None)  # what d80026e0 did before asking
    assert run(out, "spain-fetch", "--pause", "0") == 0
    check = write_inventory(tmp_path / "area.jsonl", [inventory_line(R_REL, a / R_REL, failed=1, header=HEADER)])
    assert run(out, "spain-check", "--inventory", str(check)) == 0
    download = write_inventory(tmp_path / "download.jsonl", [inventory_line(H30[0], source / H30[0],
                                                                            header=HELD_HEADER)])
    assert run(out, *restore_args([download, check]), "--apply") == 0
    last = cf.spain_ledger(str(a))[R_ITEM]
    assert cf._kept(last) and last["kept_version"] == row["version"] and last["version"] == "2000:0.00"
    assert (a / R_REL).read_bytes() == held and os.path.samefile(a / R_REL, source / H30[0])


def test_restore_finds_a_kept_rows_bytes_filed_under_its_listed_version(spain, tmp_path, capsys):
    """R3: a tool that knows no kept rows (an older copy beside a running area) files a kept row's bytes under the
    row's listed `version`; spain-restore looks there too after `kept_version` (every candidate hashed)."""
    out, held, waiting = waiting_copy(spain, tmp_path)
    a = area(out)
    inv = write_inventory(tmp_path / "a.jsonl", [inventory_line(R_REL, a / R_REL, header=HELD_HEADER),
                                                 inventory_line(waiting, a / waiting, failed=1)])
    assert run(out, "spain-check", "--inventory", str(inv)) == 0
    kept = cf.spain_ledger(str(a))[R_ITEM]
    assert cf._kept(kept) and kept["version"] == "2000:0.00"
    spain.files[H30[0]] = tiff(3000, "v3 " + H30[0])
    assert keep(tmp_path, out, listing(spain, H30[:1], start=3000), "2026-12-05T10:00:00Z") == 0
    assert run(out, "spain-plan") == 0
    cf._aside(str(a), R_REL, kept["version"], "", lambda *x, **k: None)  # the older tool: the row's version
    assert run(out, "spain-fetch", "--pause", "0") == 0
    check = write_inventory(tmp_path / "c.jsonl", [inventory_line(R_REL, a / R_REL, failed=1)])
    assert run(out, "spain-check", "--inventory", str(check)) == 0
    capsys.readouterr()
    assert run(out, *restore_args([inv, check]), "--apply") == 0
    said = capsys.readouterr().out
    assert "restored 1 held cop" in said
    last = cf.spain_ledger(str(a))[R_ITEM]
    assert cf._kept(last) and last["version"] == "3000:0.00" and (a / R_REL).read_bytes() == held
