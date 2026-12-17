"""The public mode of the web app (web.py --public, settings.PublicSettings): settings, guards
and headers; signing in with GitHub, Google and Microsoft (accounts.py) against fake providers (an
httpx2.MockTransport given to Authlib's clients), sessions, and who may do what."""

import base64
import hashlib
import json
import os
import sys
import time
import warnings
from urllib.parse import parse_qs, urlsplit

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))
import accounts as ac  # noqa: E402
from held_port import HeldPort  # noqa: E402
import messages  # noqa: E402
import web  # noqa: E402
from settings import AccountSettings, PublicSettings, ViewSettings  # noqa: E402

pytest.importorskip("httpx2")
import httpx2  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from browser_hosts import edge_offline  # noqa: E402
from test_web import held  # noqa: E402,F401  (a test server's port held for the test: fixture)

TOKEN = "test-token"
URL = "https://lines.example.org"
LOCAL = "http://127.0.0.1:8765"  # the local app's own host (it refuses TestClient's "testserver")
SETTINGS = {"FINDALINE_PUBLIC_URL": URL, "FINDALINE_TRUSTED_PROXY": "172.30.0.2",
            "FINDALINE_CONTACT": "admin@example.org"}
ADMIN = ("github", "1")  # FINDALINE_ADMINS=github:1
ACCOUNTS = {"FINDALINE_SESSION_SECRET": "s3cret-" * 6, "FINDALINE_GITHUB_CLIENT_ID": "gh-client",
            "FINDALINE_GITHUB_CLIENT_SECRET": "gh-secret", "FINDALINE_GOOGLE_CLIENT_ID": "google-client",
            "FINDALINE_GOOGLE_CLIENT_SECRET": "google-secret", "FINDALINE_MICROSOFT_CLIENT_ID": "ms-client",
            "FINDALINE_MICROSOFT_CLIENT_SECRET": "ms-secret", "FINDALINE_ADMINS": "github:1"}


class FakeProviders:
    """GitHub, Google and Microsoft as Authlib's clients see them (an httpx2.MockTransport): codes are
    given out by `authorize` (what the user's browser would get from the provider) and taken once, with
    the PKCE verifier of their challenge; the OpenID providers answer with an ID token signed by their
    own key."""

    # The OpenID providers: (host of their sign-in page, issuer, client id, metadata, token and keys URLs)
    OIDC = {
        "google": ("accounts.google.com", "https://accounts.google.com", "google-client",
                   "https://accounts.google.com/.well-known/openid-configuration",
                   "https://oauth2.googleapis.com/token", "https://www.googleapis.com/oauth2/v3/certs"),
        "microsoft": ("login.microsoftonline.com",
                      "https://login.microsoftonline.com/9188040d-6c67-4c5b-b112-36a304b66dad/v2.0", "ms-client",
                      "https://login.microsoftonline.com/consumers/v2.0/.well-known/openid-configuration",
                      "https://login.microsoftonline.com/consumers/oauth2/v2.0/token",
                      "https://login.microsoftonline.com/consumers/discovery/v2.0/keys"),
    }

    def __init__(self, url: str = URL):
        from joserfc.jwk import RSAKey
        self.url = url  # the site's address (FINDALINE_PUBLIC_URL)
        self.key = RSAKey.generate_key(2048, parameters={"kid": "k1"})
        self.codes, self.tokens, self.calls = {}, {}, []
        self.transport = httpx2.MockTransport(self.handle)
        self.id_token_changes = {}  # claims to change in the next ID token (tests of its checks)

    def authorize(self, location: str, user: dict) -> str:
        """The callback address the provider sends the browser to, after `user` agreed."""
        url = urlsplit(location)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        assert query["code_challenge_method"] == "S256" and len(query["code_challenge"]) == 43
        provider = next((p for p, o in self.OIDC.items() if o[0] == url.hostname), "github")
        assert query["redirect_uri"] == f"{self.url}/auth/{provider}"
        if provider in self.OIDC:
            assert query["scope"] == "openid profile" and query["nonce"]
        else:
            assert "scope" not in query  # GitHub: public data only
        code = os.urandom(8).hex()
        self.codes[code] = {"challenge": query["code_challenge"], "user": user, "nonce": query.get("nonce"),
                            "provider": provider}
        return f"/auth/{provider}?code={code}&state={query['state']}"

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        from joserfc import jwt
        url = str(request.url)
        self.calls.append(url)
        for host, issuer, _, metadata, token_url, keys in self.OIDC.values():
            if url == metadata:
                return httpx2.Response(200, json={
                    "issuer": issuer, "authorization_endpoint": f"https://{host}/authorize",
                    "token_endpoint": token_url, "jwks_uri": keys, "id_token_signing_alg_values_supported": ["RS256"]})
            if url == keys:
                return httpx2.Response(200, json={"keys": [self.key.as_dict(private=False)]})
        if url in ["https://github.com/login/oauth/access_token"] + [o[4] for o in self.OIDC.values()]:
            form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
            grant = self.codes.pop(form.get("code"), None)  # a code is taken once
            if grant is None:
                return httpx2.Response(400, json={"error": "invalid_grant"})
            verifier = form.get("code_verifier", "")
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
            if challenge != grant["challenge"]:
                return httpx2.Response(400, json={"error": "invalid_grant", "error_description": "PKCE"})
            access = os.urandom(8).hex()
            self.tokens[access] = grant["user"]
            answer = {"access_token": access, "token_type": "bearer"}
            if grant["provider"] in self.OIDC:
                _, issuer, client_id, *_ = self.OIDC[grant["provider"]]
                now = int(time.time())
                claims = {"iss": issuer, "aud": client_id, "sub": grant["user"]["sub"],
                          "name": grant["user"].get("name"), "nonce": grant["nonce"], "iat": now, "exp": now + 600}
                claims.update(self.id_token_changes)
                answer["id_token"] = jwt.encode({"alg": "RS256", "kid": "k1"}, claims, self.key)
            return httpx2.Response(200, json=answer)
        if url == "https://api.github.com/user":
            user = self.tokens.get(request.headers.get("authorization", "").removeprefix("Bearer "))
            return httpx2.Response(200, json=user) if user else httpx2.Response(401, json={})
        return httpx2.Response(404, json={})


@pytest.fixture
def settings(monkeypatch):
    for key, value in SETTINGS.items():
        monkeypatch.setenv(key, value)
    return PublicSettings.load()


@pytest.fixture
def account_settings(monkeypatch):
    for key, value in ACCOUNTS.items():
        monkeypatch.setenv(key, value)
    return AccountSettings.load()


@pytest.fixture
def providers():
    return FakeProviders()


def _public_app(data_dir, settings, account_settings, providers, **kwargs):
    return web.create_app(str(data_dir), token=TOKEN, public=settings, accounts=account_settings,
                          oauth_transport=providers.transport, **kwargs)  # start_scheduler is ignored


@pytest.fixture
def public(tmp_path, settings, account_settings, providers):
    with TestClient(_public_app(tmp_path, settings, account_settings, providers), base_url=URL) as c:
        yield c


def sign_in(client, providers, user: dict, provider: str = "github", next_path: str = "/"):
    """Sign a TestClient in through the fake provider; the last answer (the redirect to `next`)."""
    start = client.get(f"/login/{provider}", params={"next": next_path}, follow_redirects=False)
    assert start.status_code == 302, start.text
    return client.get(providers.authorize(start.headers["location"], user), follow_redirects=False)


def csrf_of(client) -> str:
    """The CSRF token of a signed-in client's session, from its page."""
    import re
    page = client.get("/").text
    return re.search(r'name="findaline-token" content="([^"]+)"', page).group(1)


def test_settings(monkeypatch, tmp_path):
    """--public refuses to start without its settings or with wrong ones; Docker secrets are read
    when their folder exists, and its absence gives no warning."""
    for key in SETTINGS:
        monkeypatch.delenv(key, raising=False)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(SystemExit) as stop:
            PublicSettings.load(str(tmp_path / "nothing"))
    assert all(key in str(stop.value) for key in SETTINGS), stop.value
    for name, value in SETTINGS.items():
        (tmp_path / name.lower()).write_text(value)
    loaded = PublicSettings.load(str(tmp_path))
    assert (loaded.public_url, loaded.host, loaded.contact) == (URL, "lines.example.org", "admin@example.org")
    for key, value in SETTINGS.items():
        monkeypatch.setenv(key, value)
    good = PublicSettings.load()
    assert PublicSettings(public_url="http://localhost:8799/").origin == "http://localhost:8799"  # tests only
    for wrong in ({"public_url": "http://lines.example.org"}, {"public_url": "https://lines.example.org/app"},
                  {"public_url": "lines.example.org"}, {"trusted_proxy": "*"}, {"trusted_proxy": " "},
                  {"contact": "a\nb"}):
        with pytest.raises(ValueError):
            PublicSettings(**{**good.model_dump(), **wrong})


def test_opentopography_key_from_a_secret(monkeypatch, tmp_path):
    """The OpenTopography key comes from the environment or a Docker secret file (the worker's
    in compose); the environment wins, an empty value is no key."""
    import settings
    from params import SearchParams
    monkeypatch.delenv("OPENTOPOGRAPHY_API_KEY", raising=False)
    monkeypatch.setattr(settings, "SECRETS_DIR", str(tmp_path / "nothing"))
    assert settings.opentopography_key() is None
    assert SearchParams(lat=50, lon=19).opentopo_key is None
    (tmp_path / "opentopography_api_key").write_text("secret-key\n")
    monkeypatch.setattr(settings, "SECRETS_DIR", str(tmp_path))
    assert settings.opentopography_key() == "secret-key"
    assert SearchParams(lat=50, lon=19).opentopo_key == "secret-key"
    assert "secret-key" not in repr(settings.ServiceKeys.load())
    monkeypatch.setenv("OPENTOPOGRAPHY_API_KEY", "env-key")
    assert settings.opentopography_key() == "env-key"
    monkeypatch.setenv("OPENTOPOGRAPHY_API_KEY", "")
    monkeypatch.setattr(settings, "SECRETS_DIR", str(tmp_path / "nothing"))
    assert settings.opentopography_key() is None


def test_command_line(monkeypatch):
    """A non-loopback --host needs --public; --public needs its settings."""
    for key in SETTINGS:
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(SystemExit) as stop:
        web.main(["--host", "0.0.0.0", "--no-browser"])
    assert stop.value.code == 2
    with pytest.raises(SystemExit) as stop:
        web.main(["--public", "--host", "0.0.0.0"])
    assert "FINDALINE_PUBLIC_URL" in str(stop.value)
    assert web.is_loopback("127.0.0.1") and web.is_loopback("::1") and not web.is_loopback("0.0.0.0")


def test_public_guards(public, providers):
    """Without signing in only the sign-in page and its assets answer; only the public host; changes
    only from the site's Origin and with the session's token; the security headers on every answer;
    no worker in the web process."""
    page = public.get("/")
    assert page.status_code == 200 and all(f"Sign in with {name}" in page.text for name in ("GitHub", "Google", "Microsoft"))
    assert TOKEN not in page.text and "<script" not in page.text
    assert public.get("/app/app.js").status_code == 200
    assert "FINDALINE_RUNS = [];" in public.get("/runs/runs.js").text  # the demo runs: none
    for path in ("/api/schema", "/api/jobs", "/api/events", "/api/runs", "/api/profile?run=x&line=1,2,3,4",
                 "/api/patch?run=x&line=1,2,3,4"):
        assert public.get(path).status_code == 401, path
    visitor = public.get("/view3d", follow_redirects=False)  # the 3D view: visitor mode (a demo run's, 2026-11-30)
    assert visitor.status_code == 200 and '{&quot;visitor&quot;: true}' in visitor.text
    assert public.get("/docs").status_code == public.get("/nothing").status_code == 404
    headers = {"x-findaline-token": TOKEN, "origin": URL}
    assert public.post("/api/jobs", json={"params": {"lat": 50, "lon": 19}}, headers=headers).status_code == 401
    assert public.delete("/api/jobs/x", headers=headers).status_code == 401
    assert public.get("/", headers={"host": "127.0.0.1:8765"}).status_code == 400
    assert public.get("/", headers={"host": "evil.example"}).status_code == 400
    assert public.post("/", headers={"x-findaline-token": TOKEN}).status_code == 403  # no Origin
    assert public.post("/", headers={**headers, "origin": "https://evil.example"}).status_code == 403
    assert public.post("/", headers=headers).status_code == 401  # no session: the app's token is nothing
    sign_in(public, providers, {"id": 1, "login": "admin"})
    own = {"x-findaline-token": csrf_of(public), "origin": URL}
    assert public.post("/", headers=own).status_code == 405  # through the guard
    assert public.post("/", headers={**own, "x-findaline-token": TOKEN}).status_code == 403
    for response in (page, public.get("/api/jobs")):
        for name, value in web.SECURITY_HEADERS.items():
            assert response.headers[name] == value, name
        assert "server" not in response.headers or "uvicorn" not in response.headers["server"]
    assert "base-uri 'none'" in page.headers["content-security-policy"]
    assert not public.app.state.jobs.worker_alive()  # the worker runs as `findaline.py worker --public`


def test_account_settings(monkeypatch, tmp_path):
    """--public needs the session secret and a provider; a provider without its id and secret is not
    offered; Docker secrets are read whatever the case of their file names; administrators are
    <provider>:<id>."""
    for key in ACCOUNTS:
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(SystemExit) as stop:
        AccountSettings.load(str(tmp_path / "nothing"))
    assert "FINDALINE_SESSION_SECRET" in str(stop.value)
    monkeypatch.setenv("FINDALINE_SESSION_SECRET", "x" * 40)
    with pytest.raises(SystemExit) as stop:
        AccountSettings.load(str(tmp_path / "nothing"))
    assert "provider" in str(stop.value)
    monkeypatch.setenv("FINDALINE_GOOGLE_CLIENT_ID", "google-client")  # no secret: not offered
    with pytest.raises(SystemExit):
        AccountSettings.load(str(tmp_path / "nothing"))
    monkeypatch.delenv("FINDALINE_SESSION_SECRET")
    (tmp_path / "FINDALINE_SESSION_SECRET").write_text("y" * 40 + "\n")
    (tmp_path / "findaline_github_client_secret").write_text("gh-secret\n")
    monkeypatch.setenv("FINDALINE_GITHUB_CLIENT_ID", "gh-client")
    loaded = AccountSettings.load(str(tmp_path))
    assert loaded.session_secret.get_secret_value() == "y" * 40 and loaded.providers == ["github"]
    assert loaded.client("github") == ("gh-client", "gh-secret") and loaded.signup == "approval"
    assert "y" * 40 not in repr(loaded)
    # compose.yaml mounts every secret file: an empty one (or an empty client id) is a provider not offered
    (tmp_path / "findaline_google_client_secret").write_text("")
    monkeypatch.setenv("FINDALINE_GOOGLE_CLIENT_ID", "google-client")
    assert AccountSettings.load(str(tmp_path)).providers == ["github"]
    (tmp_path / "findaline_google_client_secret").write_text("google-secret\n")
    monkeypatch.setenv("FINDALINE_GOOGLE_CLIENT_ID", " ")
    assert AccountSettings.load(str(tmp_path)).providers == ["github"]
    (tmp_path / "findaline_github_client_secret").write_text("\n")
    with pytest.raises(SystemExit):  # no provider left
        AccountSettings.load(str(tmp_path))
    (tmp_path / "FINDALINE_SESSION_SECRET").write_text("")
    with pytest.raises(SystemExit):  # an empty session secret is refused
        AccountSettings.load(str(tmp_path))
    for wrong in ({"session_secret": "short"}, {"admins": "12345"}, {"admins": "gitlab:1"}, {"signup": "maybe"}):
        with pytest.raises(ValueError):
            AccountSettings(**{"session_secret": "z" * 40, **wrong})
    assert AccountSettings(session_secret="z" * 40, admins=" github:1, google:abc, microsoft:m-1").admin_ids == \
        [("github", "1"), ("google", "abc"), ("microsoft", "m-1")]
    import settings
    assert tuple(ac.CLIENTS) == settings.PROVIDERS  # every provider has its client, in the order of the buttons


def test_sign_in_with_github(public, providers, tmp_path):
    """A new GitHub account waits for approval (its page says so, the API answers 403); an approved
    one gets the app with its session's token; the identity is the numeric id, kept with its name;
    every sign-in makes a new session; administrators are approved at once."""
    answer = sign_in(public, providers, {"id": 42, "login": "alice", "email": "a@example.org"}, next_path="/?x=1")
    assert answer.status_code == 303 and answer.headers["location"] == "/?x=1"
    cookie = answer.headers["set-cookie"]
    assert cookie.startswith(ac.SESSION_COOKIE + "=") and all(f in cookie.lower() for f in (
        "secure", "httponly", "samesite=lax", "path=/", "max-age=2592000")) and "domain" not in cookie.lower()
    # The mark of the beta notice: for the page's script (not HttpOnly), 10 minutes, only from a sign-in
    welcome = [c for c in answer.headers.get_list("set-cookie") if c.startswith(web.WELCOME_COOKIE + "=1")]
    assert len(welcome) == 1 and "httponly" not in welcome[0].lower() and all(
        f in welcome[0].lower() for f in ("secure", "samesite=lax", "path=/", "max-age=600")), welcome
    assert web.WELCOME_COOKIE not in public.get("/").headers.get("set-cookie", "")
    page = public.get("/")
    assert "waiting for an administrator" in page.text and "alice" in page.text and "findaline-token" not in page.text
    assert public.get("/api/jobs").status_code == 403
    import sqlite3
    db = sqlite3.connect(tmp_path / "accounts.sqlite")
    rows = db.execute("SELECT provider, subject, name, status FROM users").fetchall()
    assert rows == [("github", "1", None, "approved"),  # the first administrator, made at the start
                    ("github", "42", "alice", "pending")]
    assert "a@example.org" not in json.dumps(db.execute("SELECT * FROM users").fetchall())
    stored = db.execute("SELECT hash FROM sessions").fetchall()
    token = public.cookies.get(ac.SESSION_COOKIE)
    assert stored == [(hashlib.sha256(token.encode()).hexdigest(),)]  # only the hash
    db.execute("UPDATE users SET status = 'approved'")
    db.commit()
    page = public.get("/")
    assert 'name="findaline-token"' in page.text and "&quot;name&quot;: &quot;alice&quot;" in page.text
    assert csrf_of(public) != TOKEN and public.get("/api/jobs").status_code == 200
    sign_in(public, providers, {"id": 42, "login": "alice2"})
    assert public.cookies.get(ac.SESSION_COOKIE) != token  # a new session; the old one ended
    assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
    assert db.execute("SELECT name FROM users WHERE subject = '42'").fetchone()[0] == "alice2"
    with TestClient(public.app, base_url=URL) as admin:
        sign_in(admin, providers, {"id": 1, "login": "root"})
        assert admin.get("/api/jobs").status_code == 200 and "(administrator)" not in admin.get("/").text
        assert "&quot;admin&quot;: true" in admin.get("/").text
    db.close()


@pytest.mark.parametrize("provider", ["google", "microsoft"])
def test_sign_in_with_openid(public, providers, tmp_path, provider):
    """Google and Microsoft: OpenID Connect; Authlib checks the ID token (nonce, audience, issuer, expiry,
    signature). Microsoft's issuer is the fixed one of its personal accounts (the consumers tenant): a
    token of a work tenant is refused."""
    answer = sign_in(public, providers, {"sub": "g-123", "name": "Gina"}, provider=provider)
    assert answer.status_code == 303, answer.text
    assert "Gina" in public.get("/").text
    work_tenant = "https://login.microsoftonline.com/72f988bf-86f1-41af-91ab-2d7cd011db47/v2.0"
    for change in ({"nonce": "other"}, {"aud": "someone-else"}, {"iss": "https://evil.example"},
                   {"iss": work_tenant}, {"exp": int(time.time()) - 3600}):
        providers.id_token_changes = change
        with TestClient(public.app, base_url=URL) as other:
            answer = sign_in(other, providers, {"sub": "g-456", "name": "Mallory"}, provider=provider)
            assert answer.status_code == 400 and ac.SESSION_COOKIE not in other.cookies, change
    import sqlite3
    db = sqlite3.connect(tmp_path / "accounts.sqlite")
    assert db.execute("SELECT provider, subject FROM users").fetchall() == [("github", "1"), (provider, "g-123")]
    db.close()


def test_login_csrf_and_replayed_state(public, providers):
    """A callback is accepted only by the browser that started the sign-in (its signed cookie holds
    the state): another browser's state, a replayed state, a state without a cookie or a foreign
    cookie all fail; so does a code without its PKCE verifier."""
    start = public.get("/login/github", follow_redirects=False)
    callback = providers.authorize(start.headers["location"], {"id": 7, "login": "victim"})
    with TestClient(public.app, base_url=URL) as attacker:  # login CSRF: the victim's callback elsewhere
        attacker.get("/login/github", follow_redirects=False)  # a cookie of its own sign-in
        assert attacker.get(callback, follow_redirects=False).status_code == 400
    with TestClient(public.app, base_url=URL) as nobody:
        assert nobody.get(callback, follow_redirects=False).status_code == 400
    oauth_cookie = public.cookies.get(ac.OAUTH_COOKIE)
    assert public.get(callback, follow_redirects=False).status_code == 303
    assert public.get(callback, follow_redirects=False).status_code == 400  # replayed
    public.cookies.set(ac.OAUTH_COOKIE, oauth_cookie, domain="lines.example.org")  # the old cookie again
    assert public.get(callback, follow_redirects=False).status_code == 400  # the code is taken once
    public.cookies.set(ac.OAUTH_COOKIE, oauth_cookie[:-3] + "AAA", domain="lines.example.org")  # forged
    assert public.get(callback, follow_redirects=False).status_code == 400
    start = public.get("/login/github", follow_redirects=False)
    callback = providers.authorize(start.headers["location"], {"id": 7, "login": "victim"})
    code = parse_qs(urlsplit(callback).query)["code"][0]
    providers.codes[code]["challenge"] = "x" * 43  # the verifier no longer fits
    assert public.get(callback, follow_redirects=False).status_code == 400
    assert public.get("/login/gitlab", follow_redirects=False).status_code == 404


def test_next_is_a_local_path(public, providers):
    """`next` of a sign-in is a path of this site only (no open redirect)."""
    for wrong in ("//evil.example/x", "https://evil.example", "/\\evil.example", "javascript:alert(1)",
                  "evil.example", "/\tx", ""):
        with TestClient(public.app, base_url=URL) as client:
            answer = sign_in(client, providers, {"id": 9, "login": "u"}, next_path=wrong)
            assert answer.headers["location"] == "/", wrong
    answer = sign_in(public, providers, {"id": 9, "login": "u"}, next_path="/runs/x/map.html?a=1")
    assert answer.headers["location"] == "/runs/x/map.html?a=1"
    location = public.get("/login/github?next=//evil.example", follow_redirects=False).headers["location"]
    assert parse_qs(urlsplit(location).query)["redirect_uri"] == [f"{URL}/auth/github"]  # not from Host


def test_sessions_end(public, providers, tmp_path):
    """A session ends when it expires, after a week without requests, when it is revoked, when its
    user is blocked, and when signing out (a POST with its token, from the header or the form)."""
    import sqlite3
    db = sqlite3.connect(tmp_path / "accounts.sqlite")
    sign_in(public, providers, {"id": 1, "login": "admin"})
    assert public.get("/api/jobs").status_code == 200
    db.execute("UPDATE sessions SET created = created - ?", (31 * 86400,))
    db.commit()
    assert public.get("/api/jobs").status_code == 401 and "Sign in with" in public.get("/").text
    sign_in(public, providers, {"id": 1, "login": "admin"})
    db.execute("UPDATE sessions SET seen = seen - ?", (8 * 86400,))
    db.commit()
    assert public.get("/api/jobs").status_code == 401
    sign_in(public, providers, {"id": 1, "login": "admin"})
    db.execute("UPDATE sessions SET seen = seen - ?", (6 * 86400,))  # idle less than a week: still on
    db.commit()
    assert public.get("/api/jobs").status_code == 200
    users = ac.Accounts(str(tmp_path), public.app.state.account_settings)
    users.revoke(users.ensure_user("github", "1"))
    assert public.get("/api/jobs").status_code == 401

    with TestClient(public.app, base_url=URL) as bob:
        sign_in(bob, providers, {"id": 5, "login": "bob"})
        bob_id = users.ensure_user("github", "5")
        users.set_status(bob_id, "approved")
        assert bob.get("/api/jobs").status_code == 200
        users.set_status(bob_id, "blocked")  # ends its sessions
        assert bob.get("/api/jobs").status_code == 401
        sign_in(bob, providers, {"id": 5, "login": "bob"})
        assert bob.get("/api/jobs").status_code == 403 and "is blocked" in bob.get("/").text
        assert users.user(bob_id).status == "blocked"

    sign_in(public, providers, {"id": 1, "login": "admin"})
    csrf = csrf_of(public)
    assert public.post("/logout", headers={"origin": URL}).status_code == 403          # no token
    assert public.post("/logout", data={"csrf": "wrong"}, headers={"origin": URL}).status_code == 403
    assert public.post("/logout", data={"csrf": csrf}).status_code == 403              # no Origin
    answer = public.post("/logout", data={"csrf": csrf}, headers={"origin": URL}, follow_redirects=False)
    assert answer.status_code == 303 and public.get("/api/jobs").status_code == 401
    assert db.execute("SELECT COUNT(*) FROM sessions s JOIN users u ON u.id = s.user_id "
                      "WHERE u.subject = '1'").fetchone()[0] == 0
    sign_in(public, providers, {"id": 1, "login": "admin"})
    answer = public.post("/logout", headers={"origin": URL, "x-findaline-token": csrf_of(public)},
                         follow_redirects=False)
    assert answer.status_code == 303 and public.get("/api/jobs").status_code == 401
    db.close()


def test_signup_modes_and_login_rate(tmp_path, settings, account_settings, providers):
    """FINDALINE_SIGNUP=open approves new accounts, and the accounts still waiting when the web process starts,
    and its sign-in page does not say a new account waits; closed refuses them (administrators still sign in);
    sign-in requests are limited per IP address."""
    import sqlite3
    (tmp_path / "open").mkdir()
    (tmp_path / "closed").mkdir()
    with TestClient(_public_app(tmp_path / "open", settings, account_settings, providers), base_url=URL) as client:
        assert "waits for an administrator" in client.get("/").text
        sign_in(client, providers, {"id": 4, "login": "dave"})
        assert client.get("/api/jobs").status_code == 403
        sign_in(client, providers, {"id": 5, "login": "eve"})
    db = sqlite3.connect(tmp_path / "open" / "accounts.sqlite")
    with db:
        db.execute("UPDATE users SET status = 'blocked' WHERE subject = '5'")
    db.close()
    open_ = account_settings.model_copy(update={"signup": "open"})
    with TestClient(_public_app(tmp_path / "open", settings, open_, providers), base_url=URL) as client:
        page = client.get("/").text
        assert "waits for an administrator" not in page and "no e-mail address" in page
        failed = client.get("/auth/github?code=x&state=y")  # a sign-in that fails (no state in the cookie)
        assert failed.status_code == 400 and "waits for an administrator" not in failed.text
        sign_in(client, providers, {"id": 3, "login": "carol"})
        assert client.get("/api/jobs").status_code == 200
        sign_in(client, providers, {"id": 4, "login": "dave"})
        assert client.get("/api/jobs").status_code == 200
    db = sqlite3.connect(tmp_path / "open" / "accounts.sqlite")
    assert dict(db.execute("SELECT subject, status FROM users").fetchall()) == {
        "1": "approved", "3": "approved", "4": "approved", "5": "blocked"}
    import audit
    dave = db.execute("SELECT id FROM users WHERE subject = '4'").fetchone()[0]
    db.close()
    rows = [(e["user_id"], e["target"], e["detail"]) for e in audit.Audit(str(tmp_path / "open")).entries()
            if e["action"] == "user_status"]
    assert rows == [(None, str(dave), {"status": "approved", "was": "pending", "signup": "open"})]
    closed = account_settings.model_copy(update={"signup": "closed"})
    with TestClient(_public_app(tmp_path / "closed", settings, closed, providers), base_url=URL) as client:
        answer = sign_in(client, providers, {"id": 3, "login": "carol"})
        assert answer.status_code == 403 and "not accepted" in answer.text
        assert sign_in(client, providers, {"id": 1, "login": "admin"}).status_code == 303
        db = sqlite3.connect(tmp_path / "closed" / "accounts.sqlite")
        assert db.execute("SELECT subject FROM users").fetchall() == [("1",)]
        db.close()
        codes = [client.get("/login/github", follow_redirects=False).status_code for _ in range(25)]
        assert codes.count(429) >= 3 and codes[0] == 302


# The people of the authorization matrix: (provider id, status); "admin" is FINDALINE_ADMINS
PEOPLE = {"a": ("11", "approved"), "b": ("12", "approved"), "pending": ("13", "pending"),
          "blocked": ("14", "blocked"), "admin": ("1", "approved"), "unlimited": ("15", "approved")}
DENIED = {"anonymous": 401, "pending": 403, "blocked": 403}  # whatever the route, before its own checks


def session_of(data_dir, account_settings, who: str):
    """(user id, session cookie, CSRF token) of one of PEOPLE, signed in without the providers."""
    users = ac.Accounts(str(data_dir), account_settings)
    subject, status = PEOPLE[who]
    user = users.sign_in("github", subject, who)
    if user.status != status and not user.admin:
        users.set_status(user.id, status)
    if who == "unlimited":
        users.set_unlimited(user.id, True)
    cookie, csrf = users.new_session(user.id)
    return user.id, cookie, csrf


@pytest.fixture
def people(public, tmp_path, account_settings):
    """A TestClient per person of the matrix (and "anonymous"), each with its own cookies and token."""
    clients, ids = {}, {}
    for who in list(PEOPLE) + ["anonymous"]:
        client = TestClient(public.app, base_url=URL)
        client.headers["origin"] = URL
        if who != "anonymous":
            ids[who], cookie, csrf = session_of(tmp_path, account_settings, who)
            client.cookies.set(ac.SESSION_COOKIE, cookie, domain="lines.example.org")
            client.headers["x-findaline-token"] = csrf
        clients[who] = client
    clients["ids"] = ids
    yield clients
    for who, client in clients.items():
        if who != "ids":
            client.close()


def test_every_route_has_its_access_rule(public):
    """Every route outside the explicit public list depends on current_user, require_admin or
    run_access (a FastAPI dependency, not a check inside the endpoint), or on a share link's: run_or_link (the
    computed routes a link's visitor may call: exactly these, each a decision of its own) and link_run (the
    link's 3D page); the run files have theirs."""
    from fastapi.routing import APIRoute
    from starlette.routing import Mount

    def names(dependant) -> set:
        found = set()
        for dependency in dependant.dependencies:
            found.add(getattr(dependency.call, "__name__", ""))
            found |= names(dependency)
        return found
    rules = {"current_user", "require_admin", "run_access"}
    links = {"run_or_link": {"/api/profile", "/api/patch", "/api/reach"}, "link_run": {"/s/{share}/view3d"}}
    seen, by_link = [], {name: set() for name in links}
    for route in public.app.routes:
        seen.append(route.path)
        if route.path in web.PUBLIC_ROUTES:
            assert not isinstance(route, APIRoute) or not names(route.dependant) & set(links), route.path
            continue
        if isinstance(route, APIRoute):
            found = names(route.dependant)
            for name in links:
                if name in found:
                    by_link[name].add(route.path)
            assert found & (rules | set(links)), f"{route.path} has no access rule"
        elif isinstance(route, Mount):
            assert isinstance(route.app, web.RunFiles), f"{route.path}: a mount without access control"
        else:
            raise AssertionError(f"{route.path}: an unknown kind of route")
    assert by_link == links  # a new route a link's visitor may call is added here on purpose
    assert "/api/jobs" in seen and "/api/events" in seen and "/app" in seen


def test_authorization_of_jobs(public, people, tmp_path):
    """Who may do what with jobs: anonymous 401, pending and blocked 403 everywhere; a user sees and
    changes only their own jobs (other jobs are 404); an administrator sees and cancels every job,
    but edits and queues again only their own; OSM extracts for administrators only."""
    from jobs import Jobs
    jobs = Jobs(str(tmp_path))
    request = {"params": {"lat": 50.1, "lon": 19.7, "radius": 100}, "geometry": None}
    a, b = people["a"], people["b"]
    job_a = a.post("/api/jobs", json=request).json()["id"]
    job_b = b.post("/api/jobs", json=request).json()["id"]
    old = jobs.add(request, "from before the accounts")  # user_id NULL
    assert jobs.get(job_a)["user_id"] == people["ids"]["a"] and jobs.get(old)["user_id"] is None
    for job in (job_a, job_b, old):
        jobs.set(job, "failed", error="x")
    routes = [("get", "/api/schema"), ("get", "/api/jobs"), ("get", "/api/runs"), ("post", "/api/jobs"),
              ("post", "/api/estimate"), ("get", f"/api/jobs/{job_a}"), ("get", f"/api/jobs/{job_a}/events"),
              ("post", f"/api/jobs/{job_a}/again"), ("delete", f"/api/jobs/{job_a}"), ("get", "/api/events"),
              ("get", "/api/osm?lat=50&lon=19"), ("post", "/api/osm"),
              ("get", "/api/profile?run=x&line=1,2,3,4"), ("get", "/api/patch?run=x&line=1,2,3,4"),
              ("post", "/api/runs/x/demo")]
    for who, code in DENIED.items():
        for method, path in routes:
            kwargs = {"json": request} if method == "post" else {}
            answer = getattr(people[who], method)(path, **kwargs)
            assert answer.status_code == code, (who, method, path, answer.status_code)

    ids = lambda client: {j["id"] for j in client.get("/api/jobs").json()["jobs"]}  # noqa: E731
    assert ids(a) == {job_a} and ids(b) == {job_b} and ids(people["admin"]) == {job_a, job_b, old}
    for path in (f"/api/jobs/{job_b}", f"/api/jobs/{job_b}/events", f"/api/jobs/nothing"):
        assert a.get(path).status_code == 404, path
    assert a.post(f"/api/jobs/{job_b}/again").status_code == 404
    assert a.delete(f"/api/jobs/{job_b}").status_code == 404
    assert a.get(f"/api/jobs/{job_a}").json()["request"] == request
    copy = a.post(f"/api/jobs/{job_a}/again").json()["id"]
    assert jobs.get(copy)["user_id"] == people["ids"]["a"]
    assert a.delete(f"/api/jobs/{copy}").status_code == 200
    admin = people["admin"]
    assert admin.get(f"/api/jobs/{job_b}").status_code == 404           # edit: own jobs only
    assert admin.post(f"/api/jobs/{job_b}/again").status_code == 404
    assert admin.get(f"/api/jobs/{job_b}/events").status_code == 200    # but sees every job
    assert admin.get(f"/api/jobs/{old}").status_code == 200             # and those from before the accounts
    again = b.post(f"/api/jobs/{job_b}/again").json()["id"]
    assert admin.delete(f"/api/jobs/{again}").status_code == 200        # and cancels every job
    assert jobs.get(again)["status"] == "cancelled"
    events = a.get(f"/api/jobs/{job_a}/events").json()["events"]
    assert events and all(e["job"] == job_a for e in events)
    assert a.get("/api/jobs").json()["seq"] < admin.get("/api/jobs").json()["seq"]
    assert a.post("/api/estimate", json=request).status_code == 503     # signed in: to the (missing) worker

    (tmp_path / "cache" / "osm").mkdir(parents=True, exist_ok=True)
    (tmp_path / "cache" / "osm" / "geofabrik-index.json").write_text(json.dumps({"features": []}))
    assert a.post("/api/osm", json={"action": "download", "region": "malta"}).status_code == 403
    assert admin.post("/api/osm", json={"action": "download", "region": "malta"}).status_code == 400  # unknown
    assert a.get("/api/profile?run=x&line=1,2,3,4", headers={"x-findaline-profile": "1"}).status_code == 404
    assert a.get("/api/patch?run=x&line=1,2,3,4", headers={"x-findaline-patch": "1"}).status_code == 404


def _public_server(data_dir, settings, account_settings, providers):
    """The public app on a real server (uvicorn in a thread); yields its port, held from its pick to the server's
    stop (tools/held_port.py)."""
    import contextlib

    @contextlib.contextmanager
    def serve():
        with HeldPort() as held:
            app = _public_app(data_dir, settings, account_settings, providers)
            with held.serve(app):
                yield held.port
    return serve()


def test_event_stream_per_user(tmp_path, settings, account_settings, providers, monkeypatch):
    """The event stream sends a user the events of their own jobs only (an administrator's: all), to
    signed-in, approved users only, and at most SSE_PER_USER streams per user."""
    import http.client

    from jobs import Jobs
    monkeypatch.setattr(web, "PING", 1)
    jobs = Jobs(str(tmp_path))
    sessions = {who: session_of(tmp_path, account_settings, who) for who in ("a", "b", "pending", "admin")}
    mine = jobs.add({"params": {}}, "a's", sessions["a"][0])
    other = jobs.add({"params": {}}, "b's", sessions["b"][0])

    def open_stream(port, who):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        headers = {"Host": "lines.example.org"}
        if who:
            headers["Cookie"] = f"{ac.SESSION_COOKIE}={sessions[who][1]}"
        connection.request("GET", "/api/events", headers=headers)
        return connection, connection.getresponse()

    def jobs_seen(response):
        # Up to the worker's line, which a stream writes after the events it catches up with; up to the
        # first keep-alive was too short on a busy machine (the ping, written on its own timer, came first)
        lines = []
        while not any(line.startswith("data:") and json.loads(line[5:]).get("kind") == "worker" for line in lines):
            raw = response.fp.readline()  # the connection's timeout (20 s) bounds each read
            assert raw, f"the stream ended: {lines}"
            lines.append(raw.decode("utf-8").rstrip("\r\n"))
        return {json.loads(line[5:]).get("job") for line in lines if line.startswith("data:")} - {None}

    with _public_server(tmp_path, settings, account_settings, providers) as port:
        for who, code in ((None, 401), ("pending", 403)):
            connection, response = open_stream(port, who)
            assert response.status == code
            connection.close()
        opened = [open_stream(port, "a") for _ in range(web.SSE_PER_USER)]
        assert jobs_seen(opened[0][1]) == {mine}
        connection, response = open_stream(port, "a")
        assert response.status == 429  # one stream too many
        connection.close()
        b_connection, b_response = open_stream(port, "b")  # another user's own count
        assert b_response.status == 200 and jobs_seen(b_response) == {other}
        admin, admin_response = open_stream(port, "admin")
        assert jobs_seen(admin_response) == {mine, other}
        for connection, _ in opened:
            connection.close()
        deadline = time.time() + 15
        while time.time() < deadline:  # the closed streams are noticed at their next ping
            connection, response = open_stream(port, "a")
            if response.status == 200:
                break
            connection.close()
            time.sleep(0.5)
        assert response.status == 200
        for c in (connection, b_connection, admin):
            c.close()


@pytest.fixture(scope="module")
def clip_run(tmp_path_factory):
    """The folder of a run of the Żabi Koń clip (computed once, offline), to copy into data folders."""
    import clip_runs  # the search once per session, this module's own copy
    data = clip_runs.data_copy(tmp_path_factory, "clip", [
        "--elevation-file", os.path.join(DATA, "zabi_kon_nmt.tif"),
        "--northing", "254608", "--easting", "553966", "--radius", "150", "--water", "off", "--fill-gaps", "off",
        "--no-plot", "--yes", "--ortho", "never", "--nmpt", "off"])
    runs = data / "runs"
    return next(runs / d for d in os.listdir(runs) if (runs / d / "run.json").is_file())


def copy_run(clip_run, data_dir, run_id: str, name: str):
    """The clip's run as another run of a data folder (its id and name changed; its id in its store's head too)."""
    import hashlib
    import shutil
    import pyarrow as pa
    import linestore
    folder = data_dir / "runs" / run_id
    shutil.copytree(clip_run, folder)
    meta = json.loads((folder / "run.json").read_text("utf-8"))
    meta.update(id=run_id, name=name)
    if meta.get("store"):
        path = folder / linestore.LINES_FILE
        with pa.OSFile(str(path), "rb") as f:
            table = pa.ipc.open_file(f).read_all()
        head = table.schema.metadata[linestore.META_KEY].decode("utf-8").replace(clip_run.name, run_id)
        linestore._write_file(str(path), table.replace_schema_metadata({linestore.META_KEY: head.encode("utf-8")}))
        meta["store"].update(bytes=sum((folder / n).stat().st_size for n in linestore.FILES),
                             sha256=hashlib.sha256(path.read_bytes()).hexdigest()[:16])
    (folder / "run.json").write_text(json.dumps(meta), "utf-8")
    return folder


RUN_A, RUN_B, RUN_OLD = "2026-10-01_100000_A_00000000000000aa", "2026-10-01_100000_B_00000000000000bb", \
    "2026-09-01_100000_Old"
# What a tiled search keeps of step 1 in its run folder (search.SHORE_FILE, ORIGINS_FILE, USED_FILE; the names
# here, since this module never imports search): work state, never served
STATE_FILES = ("shore.json", "terrain_sources.json", "data_used.json")


@pytest.fixture
def run_people(tmp_path, clip_run, settings, account_settings, providers):
    """A public app over a data folder with a run of A, one of B and one from before the public mode
    (no row: given to the first administrator when the app starts), with a client per person. The runs hold every
    file of web.RUN_FILES (a run's files since store wave 4)."""
    from jobs import Jobs
    for run_id, name in ((RUN_A, "A's run"), (RUN_B, "B's run"), (RUN_OLD, "Old run")):
        copy_run(clip_run, tmp_path, run_id, name)
    (tmp_path / "runs" / RUN_A / "progress.json").write_text("{}")
    for name in STATE_FILES:  # a tiled search's state of step 1 in its run folder (search.py): never served
        (tmp_path / "runs" / RUN_A / name).write_text("[]")
    (tmp_path / "runs" / RUN_A / "tiles").mkdir()
    (tmp_path / "runs" / RUN_A / "tiles" / "0.pkl.gz").write_bytes(b"x")
    (tmp_path / "jobs.sqlite").unlink(missing_ok=True)
    jobs = Jobs(str(tmp_path))
    clients, ids = {}, {}
    for who in list(PEOPLE) + ["anonymous"]:
        if who != "anonymous":
            ids[who], cookie, csrf = session_of(tmp_path, account_settings, who)
    jobs.add_run(RUN_A, ids["a"], 100)
    jobs.add_run(RUN_B, ids["b"], 100)
    app = _public_app(tmp_path, settings, account_settings, providers)  # adopts RUN_OLD
    for who in list(PEOPLE) + ["anonymous"]:
        client = TestClient(app, base_url=URL)
        client.headers["origin"] = URL
        if who != "anonymous":
            _, cookie, csrf = session_of(tmp_path, account_settings, who)
            client.cookies.set(ac.SESSION_COOKIE, cookie, domain="lines.example.org")
            client.headers["x-findaline-token"] = csrf
        clients[who] = client
    clients["ids"], clients["jobs"] = ids, jobs
    yield clients
    for who, client in clients.items():
        if isinstance(client, TestClient):
            client.close()


def test_run_files_behind_access_control(run_people, tmp_path):
    """A run's files (those of RUN_FILES only) for its owner and administrators; 404 for everyone else
    and for every other file; the viewer for anyone; runs.js lists one's own runs; runs from before
    the public mode belong to the first administrator; ETag and Range still work."""
    a, b, admin = run_people["a"], run_people["b"], run_people["admin"]
    jobs, ids = run_people["jobs"], run_people["ids"]
    assert jobs.run(RUN_OLD)["user_id"] == ids["admin"] and jobs.run(RUN_OLD)["visibility"] == "private"
    for name in web.RUN_FILES:
        assert a.get(f"/runs/{RUN_A}/{name}").status_code == 200, name
        assert admin.get(f"/runs/{RUN_A}/{name}").status_code == 200, name
        for who in ("b", "pending", "blocked", "anonymous"):
            assert run_people[who].get(f"/runs/{RUN_A}/{name}").status_code == 404, (who, name)
    for name in ("run.json", "progress.json", "tiles/0.pkl.gz", "", "nothing.js", *STATE_FILES):
        assert a.get(f"/runs/{RUN_A}/{name}").status_code == 404, name
    assert b.get(f"/runs/{RUN_B}/map.html").status_code == 200 and a.get(f"/runs/{RUN_OLD}/map.html").status_code == 404
    assert admin.get(f"/runs/{RUN_OLD}/map.html").status_code == 200
    assert run_people["anonymous"].get("/runs/_viewer/viewer.js").status_code == 200
    assert a.get("/runs/_viewer/../jobs.sqlite").status_code == 404

    whole = a.get(f"/runs/{RUN_A}/lines.arrow")
    part = a.get(f"/runs/{RUN_A}/lines.arrow", headers={"range": "bytes=0-9"})
    assert part.status_code == 206 and part.content == whole.content[:10]
    assert a.get(f"/runs/{RUN_A}/lines.arrow", headers={"if-none-match": whole.headers["etag"]}).status_code == 304
    # the files of runs of before store wave 4 are no run's files since its item 5, even where one is left
    (tmp_path / "runs" / RUN_A / "data.js").write_text("window.FINDALINE_RUN = {};", "utf-8")
    for name in ("data.js", "lines.js", "lines.csv", "lines.geojson"):
        assert name not in web.RUN_FILES and a.get(f"/runs/{RUN_A}/{name}").status_code == 404, name

    listed = a.get("/runs/runs.js")
    assert listed.status_code == 200 and listed.headers["content-type"].startswith("text/javascript")
    runs = json.loads(listed.text.split("window.FINDALINE_RUNS = ")[1].split(";\n")[0])
    assert [r["id"] for r in runs] == [RUN_A]
    assert "window.FINDALINE_APP = {\"profiles\": true, \"favourites\": true, \"view3d\": true};" in listed.text
    assert {r["id"] for r in json.loads(admin.get("/runs/runs.js").text.split(" = ")[1].split(";\n")[0])} == {RUN_OLD}
    assert [r["id"] for r in a.get("/api/runs").json()["runs"]] == [RUN_A]
    assert "FINDALINE_RUNS = [];" in run_people["anonymous"].get("/runs/runs.js").text  # no demo runs yet
    redirect = a.get("/runs/index.html", follow_redirects=False)
    assert redirect.status_code == 303 and redirect.headers["location"] == "/"
    assert a.get(f"/api/profile?run={RUN_B}&line=1,2,3,4", headers={"x-findaline-profile": "1"}).status_code == 404
    assert a.get(f"/api/profile?run={RUN_A}&line=1,2,3,4", headers={"x-findaline-profile": "1"}).status_code == 400  # far


def test_run_file_path_tricks(run_people, tmp_path):
    """Encoded dots and slashes, absolute paths, NUL bytes and symbolic links out of a run folder get
    nothing; the folder's own files outside the list neither."""
    import http.client
    (tmp_path / "secret.txt").write_text("secret")
    a = run_people["a"]
    tricks = [f"/runs/%2e%2e/jobs.sqlite", f"/runs/{RUN_A}%2frun.json", f"/runs/{RUN_A}/..%2f..%2fjobs.sqlite",
              f"/runs/{RUN_A}/%2e%2e/{RUN_B}/map.html", f"/runs/{RUN_A}/%2e%2e%2f{RUN_B}%2fmap.html",
              f"/runs/{RUN_B}%2f..%2f{RUN_A}/map.html", "/runs/_viewer/%2e%2e%2fjobs.sqlite",
              f"/runs/{RUN_A}/map.html%00", f"/runs/{RUN_A}/run.json%00map.html", "/runs/%2fetc%2fpasswd/map.html",
              "/runs/C:%5cWindows/win.ini", f"/runs/{RUN_A}/map.html/", f"/runs/{RUN_A}/map.html%2f"]
    for path in tricks:
        assert a.get(path).status_code == 404, path
    try:
        os.symlink(tmp_path / "secret.txt", tmp_path / "runs" / RUN_A / "ATTRIBUTION.txt.tmp")
        os.replace(tmp_path / "runs" / RUN_A / "ATTRIBUTION.txt.tmp", tmp_path / "runs" / RUN_A / "ATTRIBUTION.txt")
    except OSError:  # Windows without the privilege of symbolic links
        pytest.skip("no symbolic links here")
    answer = a.get(f"/runs/{RUN_A}/ATTRIBUTION.txt")  # a name the site serves
    assert answer.status_code == 404 and "secret" not in answer.text


def test_share_links(run_people, tmp_path):
    """The owner makes, renews and revokes the share link of a run; the link opens the run's files
    (RUN_FILES only) for anyone, and nothing of other runs; only its sha256 is stored; a blocked
    owner's links stop working; orthophoto tiles stay reachable from a shared map."""
    import hashlib as hl
    from urllib.parse import urljoin
    a, b, anonymous = run_people["a"], run_people["b"], run_people["anonymous"]
    jobs = run_people["jobs"]
    assert a.get("/api/runs").json()["public"] is True
    assert b.post(f"/api/runs/{RUN_A}/share").status_code == 404           # not B's run
    assert run_people["admin"].post(f"/api/runs/{RUN_A}/share").status_code == 404  # the owner only
    assert anonymous.post(f"/api/runs/{RUN_A}/share").status_code == 401
    assert a.post(f"/api/runs/{RUN_A}/share", headers={"origin": "https://evil.example"}).status_code == 403
    url = a.post(f"/api/runs/{RUN_A}/share").json()["url"]
    assert url.startswith(f"{URL}/s/") and url.endswith("/map.html")
    token = url.split("/")[-2]
    assert len(token) >= 43 and jobs.run(RUN_A)["share_hash"] == hl.sha256(token.encode()).hexdigest()
    assert [r["shared"] for r in a.get("/api/runs").json()["runs"]] == [True]
    for name in web.RUN_FILES:
        assert anonymous.get(f"/s/{token}/{name}").status_code == 200, name
    page = anonymous.get(f"/s/{token}/map.html").text
    assert '<script src="../runs.js">' in page and "../_viewer/viewer.js" in page
    for path in (f"/s/{token}/run.json", f"/s/{token}/progress.json", f"/s/{token}/tiles/0.pkl.gz",
                 *(f"/s/{token}/{name}" for name in STATE_FILES),
                 f"/s/{token}/%2e%2e/{RUN_B}/map.html", f"/s/{token}%2f..%2f{RUN_B}/map.html",
                 f"/s/{RUN_A}/map.html", f"/s/{RUN_B}/lines.js", f"/s/{token[:-1]}/map.html", "/s/x/map.html",
                 f"/s/{token}/../../jobs.sqlite", "/s/%2e%2e/jobs.sqlite"):
        assert anonymous.get(path).status_code == 404, path
    shared_js = anonymous.get("/s/runs.js")
    assert shared_js.status_code == 200 and "FINDALINE_RUNS" not in shared_js.text
    assert 'window.FINDALINE_APP = {"profiles": true, "favourites": false};' in shared_js.text  # D3: Measure too
    assert anonymous.get("/s/_viewer/viewer.js").status_code == 200
    redirect = anonymous.get("/s/index.html", follow_redirects=False)
    assert redirect.status_code == 303 and redirect.headers["location"] == "/"
    # The map's orthophoto tiles (../../cache/... from the map) are /cache/..., open to anyone
    assert urljoin(f"{URL}/s/{token}/map.html", "../../cache/poland/wm256/18/1/2.jpg") == \
        f"{URL}/cache/poland/wm256/18/1/2.jpg"
    tile = tmp_path / "cache" / "poland" / "wm256" / "18" / "1" / "2.jpg"
    tile.parent.mkdir(parents=True)
    tile.write_bytes(b"\xff\xd8jpeg")
    assert anonymous.get("/cache/poland/wm256/18/1/2.jpg").status_code == 200
    assert anonymous.get("/cache/poland/index.sqlite").status_code == 404

    renewed = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/")[-2]
    assert anonymous.get(f"/s/{token}/map.html").status_code == 404 and renewed != token
    assert anonymous.get(f"/s/{renewed}/map.html").status_code == 200
    assert b.delete(f"/api/runs/{RUN_A}/share").status_code == 404
    assert a.delete(f"/api/runs/{RUN_A}/share").status_code == 200
    assert anonymous.get(f"/s/{renewed}/map.html").status_code == 404 and jobs.run(RUN_A)["share_hash"] is None
    for odd in ("-" + "x" * 42, "_" + "y" * 42):  # token_urlsafe may start with either
        jobs.set_share(RUN_A, ac.digest(odd))
        assert anonymous.get(f"/s/{odd}/map.html").status_code == 200, odd
    assert anonymous.get("/s/.hidden/map.html").status_code == 404
    again = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/")[-2]
    users = ac.Accounts(str(tmp_path), a.app.state.account_settings)
    users.set_status(run_people["ids"]["a"], "blocked")
    assert anonymous.get(f"/s/{again}/map.html").status_code == 404


def _computed(client, kind: str, run: str, lat: float, lon: float, share=None):
    """A computed request of a map or 3D page (profile, patch, canopy, reach) of a short line at lat, lon, with a
    share link's header when `share` is given."""
    line = f"{lat},{lon},{lat + 0.0003},{lon}"
    headers = {web.SHARE_HEADER: share} if share is not None else {}
    if kind == "profile":
        return client.get(f"/api/profile?run={run}&line={line}", headers={"x-findaline-profile": "1", **headers})
    if kind in ("patch", "canopy"):
        part = "&part=canopy" if kind == "canopy" else ""
        return client.get(f"/api/patch?run={run}&line={line}{part}", headers={"x-findaline-patch": "1", **headers})
    return client.get(f"/api/reach?run={run}&line={line}&anchor={lat},{lon}&as=1",
                      headers={"x-findaline-reach": "1", **headers})


def test_share_link_visitors_compute(run_people, tmp_path, monkeypatch):
    """A share link's visitors (the user's D1-D3 of 2026-11-26) ask /api/profile, /api/patch (canopy too) and
    /api/reach with the link's token in X-Findaline-Share: a present header decides, whoever is signed in (no one,
    the owner, another user, a waiting or blocked account, an administrator); a token that is not the link of the
    query's run, a renewed-away, revoked or too long one, an empty header and a blocked owner's link answer 404
    as another user's run. Without the header nothing changes (401, 403, 404). A link's visitor is no
    administrator (nasadem stays refused with the existing codes) and gets nothing else: no export, favourites,
    report or list of runs."""
    a, b, admin, anonymous = run_people["a"], run_people["b"], run_people["admin"], run_people["anonymous"]
    ids = run_people["ids"]
    meta = json.loads((tmp_path / "runs" / RUN_A / "run.json").read_text("utf-8"))
    lat, lon = meta["area"]["lat"], meta["area"]["lon"]
    token = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/s/")[1].split("/")[0]
    kinds = ("profile", "patch", "canopy", "reach")
    for kind in kinds:  # without the header: as before
        assert _computed(anonymous, kind, RUN_A, lat, lon).status_code == 401, kind
        assert _computed(run_people["pending"], kind, RUN_A, lat, lon).status_code == 403, kind
        assert _computed(b, kind, RUN_A, lat, lon).status_code == 404, kind
    for path in ("/api/profile?line=1,2,3,4", "/api/patch?line=1,2,3,4", "/api/reach?line=1,2,3,4&anchor=1,2&as=1"):
        assert anonymous.get(path).status_code == 401, path  # the session before the run, as before
        assert run_people["pending"].get(path).status_code == 403, path
    no_worker_link = {"message": "Profiles and 3D views cannot be computed right now. Try again in a few minutes.",
                      "code": "no_worker_link", "params": {}}  # the user's T2: a link has no queue of searches
    for who in ("anonymous", "a", "b", "pending", "blocked", "admin"):  # on to the (missing) worker: 503
        for kind in kinds if who == "anonymous" else ("profile", "patch", "reach"):  # within the link's 10 patches
            answer = _computed(run_people[who], kind, RUN_A, lat, lon, token)
            assert answer.status_code == 503 and answer.json()["detail"] == no_worker_link, (who, kind, answer.text)
    answers = a.app.state.quick_answers
    assert answers[("no_worker", "link")] == 19 and answers[("no_worker", "user")] == 0  # O2: who waited
    for kind in kinds:
        mine = _computed(a, kind, RUN_A, lat, lon)  # the owner's own request: a user's, with the users' text
        assert mine.status_code == 503 and mine.json()["detail"]["code"] == "no_worker", kind
    assert answers[("no_worker", "user")] == 4
    b_token = b.post(f"/api/runs/{RUN_B}/share").json()["url"].split("/s/")[1].split("/")[0]
    for kind in kinds:
        for who in ("anonymous", "a", "b"):
            assert _computed(run_people[who], kind, RUN_B, lat, lon, token).status_code == 404, (who, kind)
            assert _computed(run_people[who], kind, RUN_A, lat, lon, b_token).status_code == 404, (who, kind)
            for odd in ("", "x", token[:-1], token + "x" * 100):
                assert _computed(run_people[who], kind, RUN_A, lat, lon, odd).status_code == 404, (who, kind, odd)
        assert _computed(anonymous, kind, "nothing", lat, lon, token).status_code == 404
    assert _computed(anonymous, "profile", RUN_A, lat, lon, token).headers["cache-control"] == "no-store"
    # The link's visitor gets nothing else: the routes of users keep their rules with the header too
    shared = {web.SHARE_HEADER: token}
    for method, path in (("post", f"/api/runs/{RUN_A}/export"), ("get", f"/api/runs/{RUN_A}/favourites"),
                         ("get", "/api/runs"), ("post", "/api/reports"), ("get", "/api/favourites"),
                         ("get", "/api/schema"), ("post", "/api/estimate")):
        kwargs = {"json": {"format": "csv"}} if method == "post" else {}
        assert getattr(anonymous, method)(path, headers=shared, **kwargs).status_code == 401, path
    # A run from nasadem: refused for a link's visitor with the existing codes, an administrator's request too
    run_json = tmp_path / "runs" / RUN_A / "run.json"
    run_json.write_text(json.dumps({**meta, "source": {**meta["source"], "id": "nasadem"}}), "utf-8")
    code = lambda answer: (answer.status_code, answer.json()["detail"]["code"])  # noqa: E731
    for who in ("anonymous", "admin"):
        assert code(_computed(run_people[who], "profile", RUN_A, lat, lon, token)) == (400, "profile_admin_only")
        assert code(_computed(run_people[who], "patch", RUN_A, lat, lon, token)) == (400, "patch_admin_only")
        assert code(_computed(run_people[who], "reach", RUN_A, lat, lon, token)) == (400, "patch_admin_only")
    assert _computed(admin, "profile", RUN_A, lat, lon).status_code == 503  # without the header: an administrator
    run_json.write_text(json.dumps(meta), "utf-8")
    # Renewed, revoked, a blocked owner: 404
    renewed = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/s/")[1].split("/")[0]
    assert _computed(anonymous, "profile", RUN_A, lat, lon, token).status_code == 404
    assert _computed(anonymous, "profile", RUN_A, lat, lon, renewed).status_code == 503
    assert a.delete(f"/api/runs/{RUN_A}/share").status_code == 200
    for kind in kinds:
        assert _computed(anonymous, kind, RUN_A, lat, lon, renewed).status_code == 404, kind
    again = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/s/")[1].split("/")[0]
    assert _computed(anonymous, "patch", RUN_A, lat, lon, again).status_code == 503
    ac.Accounts(str(tmp_path), a.app.state.account_settings).set_status(ids["a"], "blocked")
    for kind in kinds:
        assert _computed(anonymous, kind, RUN_A, lat, lon, again).status_code == 404, kind
    # The token is in no audit row and in no metric
    import audit
    import metrics
    from prometheus_client import generate_latest
    rows = json.dumps(audit.Audit(str(tmp_path)).entries())
    exposition = generate_latest(metrics.registry(str(tmp_path), a.app.state.limits, str(tmp_path),
                                                  a.app.state.quick_answers, a.app.state.route_counts)).decode()
    for secret in (token, renewed, again, b_token):
        assert secret not in rows and secret not in exposition
    local = tmp_path / "local"  # the local app has no share links: the header gets 404, never an error
    local.mkdir()
    with TestClient(web.create_app(str(local), token=TOKEN, start_scheduler=False), base_url=LOCAL) as client:
        for kind in kinds:
            assert _computed(client, kind, "x", lat, lon, token).status_code == 404, kind
        assert client.get(f"/s/{token}/view3d").status_code == 404


def test_share_link_tasks_in_the_lane(run_people, tmp_path, monkeypatch):
    """A share link's request past the worker's check (a lease; the lane stood in for by answering quick_take): its
    task has user_id NULL, not unlimited, and a request without the token; the users' one-waiting rule does not
    apply to it (a signed-in user whose own task waits still asks through the link), while the same user without the
    header gets quick_waiting; its waits are counted as caller "link" in findaline_quick_answers for ok, busy and
    gone, a user's as "user"."""
    import metrics
    from prometheus_client import generate_latest
    from prometheus_client.parser import text_string_to_metric_families
    a = run_people["a"]
    jobs, ids = a.app.state.jobs, run_people["ids"]
    meta = json.loads((tmp_path / "runs" / RUN_A / "run.json").read_text("utf-8"))
    lat, lon = meta["area"]["lat"], meta["area"]["lon"]
    token = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/s/")[1].split("/")[0]
    jobs.register("stand-in-worker")
    own = jobs.quick_add("estimate", {}, ids["a"], one_waiting=True)  # a's own task waits (nobody answers it)
    rows, answering = [], {"on": True}

    def take(task_id):  # the lane: the task's row as it waits, then an answer (or none: it keeps waiting)
        if task_id == own:
            return None
        row = jobs._db().execute("SELECT * FROM quick WHERE id = ?", (task_id,)).fetchone()
        if row is not None and not [r for r in rows if r["id"] == task_id]:
            rows.append(dict(row))
        if not answering["on"]:
            return None
        jobs._db().execute("DELETE FROM quick WHERE id = ?", (task_id,)).connection.commit()
        return {"code": 200, "body": {"stand_in": True}}
    monkeypatch.setattr(jobs, "quick_take", take)
    for who in ("anonymous", "a"):
        answer = _computed(run_people[who], "profile", RUN_A, lat, lon, token)
        assert answer.status_code == 200 and answer.json() == {"stand_in": True}, (who, answer.text)
    assert [(r["kind"], r["user_id"], r["unlimited"]) for r in rows] == [("profile", None, 0)] * 2
    assert all(token not in r["request"] and json.loads(r["request"])["run"] == RUN_A for r in rows)
    refused = _computed(a, "profile", RUN_A, lat, lon)  # a without the header: a user, whose task waits
    assert refused.status_code == 429 and refused.json()["detail"]["code"] == "quick_waiting"
    jobs._db().execute("DELETE FROM quick WHERE id = ?", (own,)).connection.commit()
    answer = _computed(a, "profile", RUN_A, lat, lon)
    assert answer.status_code == 200 and rows[-1]["user_id"] == ids["a"]
    # busy: no answer within the wait (its limit made short); gone: the client went away
    answering["on"] = False
    monkeypatch.setattr(web, "QUICK_WAIT_MAX", 0.3)
    busy = _computed(run_people["anonymous"], "patch", RUN_A, lat, lon, token)
    assert busy.status_code == 504 and busy.json()["detail"]["code"] == "busy"

    async def gone_at_once(receive):
        return None
    monkeypatch.setattr(web, "_disconnect", gone_at_once)
    assert _computed(run_people["anonymous"], "reach", RUN_A, lat, lon, token).status_code == 503
    assert token not in json.dumps(rows)
    exposition = generate_latest(metrics.registry(str(tmp_path), a.app.state.limits, str(tmp_path),
                                                  a.app.state.quick_answers, a.app.state.route_counts)).decode()
    counted = {(s.labels["result"], s.labels["caller"]): s.value
               for family in text_string_to_metric_families(exposition) for s in family.samples
               if s.name == "findaline_quick_answers_total"}
    assert {k: v for k, v in counted.items() if v} == {("ok", "link"): 2, ("busy", "link"): 1, ("gone", "link"): 1,
                                                        ("ok", "user"): 1}
    assert token not in exposition
    jobs.unregister("stand-in-worker")


def test_share_link_rates(tmp_path, clip_run, settings, account_settings, providers, monkeypatch):
    """The link's rates (Limits.link_<kind>_rate, the user's D4): one budget for every visitor of a link, whoever is
    signed in, and none of theirs; two links do not share one; over it 429 with rate_link_<kind>, its text and
    Retry-After: the whole seconds until the spent rate lets one more through (a minute's rate in mid-window, an
    hour's), one second early still refused; a user's own 429 the same; a rate of 0 its window's length; refusals of a
    link are audited with no user and the run as the target, never the token."""
    import audit
    from jobs import Jobs
    from settings import Limits
    clock = _hold_rate_clock(monkeypatch)
    hour = clock.now // 3600 * 3600
    clock.now = hour + 10 * 60 + 21  # 21 s into a minute, 621 s into an hour: no rate's wait is its window
    for run_id, name in ((RUN_A, "A's run"), (RUN_B, "B's run")):
        copy_run(clip_run, tmp_path, run_id, name)
    people_ids = {who: session_of(tmp_path, account_settings, who)[0] for who in ("a", "b")}
    jobs = Jobs(str(tmp_path))
    jobs.add_run(RUN_A, people_ids["a"], 100)
    jobs.add_run(RUN_B, people_ids["b"], 100)
    token, b_token = "link-a-" + "x" * 40, "link-b-" + "y" * 40
    jobs.set_share(RUN_A, ac.digest(token))
    jobs.set_share(RUN_B, ac.digest(b_token))
    limits = Limits.load(public=True).model_copy(update={
        "link_profile_rate": "3/minute", "link_patch_rate": "2/minute", "link_reach_rate": "100/minute;2/hour",
        "profile_rate": "2/minute"})
    app = _public_app(tmp_path, settings, account_settings, providers, limits=limits)
    people = _clients(app, tmp_path, account_settings, ("a", "b"))
    a, b = people["a"], people["b"]
    anonymous = TestClient(app, base_url=URL)
    meta = json.loads((tmp_path / "runs" / RUN_A / "run.json").read_text("utf-8"))
    lat, lon = meta["area"]["lat"], meta["area"]["lon"]
    status = lambda client, kind, share=token, run=RUN_A: _computed(client, kind, run, lat, lon, share).status_code  # noqa: E731
    # Profiles: the owner twice, a visitor once, then another signed-in user: the link's three are used
    assert [status(a, "profile"), status(a, "profile"), status(anonymous, "profile")] == [503] * 3
    refused = _computed(b, "profile", RUN_A, lat, lon, token)
    detail = refused.json()["detail"]
    assert refused.status_code == 429 and detail["code"] == "rate_link_profile"
    assert detail["message"] == "Too many profiles on this link in a short time. Try again in 1 min."
    assert detail["params"] == {"wait": "1 min"}  # the user's T1: whole minutes, rounded up
    assert refused.headers["retry-after"] == "40"  # the minute's 39 s left, and the second after the turn
    assert status(anonymous, "profile", b_token, RUN_B) == 503  # another link: its own budget
    # The users' own budgets are untouched by their requests through the link; their 429 counts the same way
    assert [status(a, "profile", None), status(a, "profile", None)] == [503, 503]
    mine = _computed(a, "profile", RUN_A, lat, lon)
    assert mine.status_code == 429 and mine.json()["detail"]["code"] == "rate_profile"
    assert mine.headers["retry-after"] == "40"
    assert status(b, "profile", None, RUN_B) == 503
    # Patches (the canopy is a patch) and reaches: their own budgets; the reaches' is spent by the hour
    assert [status(anonymous, "patch"), status(b, "canopy")] == [503, 503]
    over = _computed(a, "patch", RUN_A, lat, lon, token)
    assert (over.status_code, over.json()["detail"]["code"]) == (429, "rate_link_patch")
    assert over.json()["detail"]["message"] == "Too many 3D views on this link in a short time. Try again in 1 min."
    assert [status(anonymous, "reach"), status(anonymous, "reach")] == [503, 503]
    over = _computed(b, "reach", RUN_A, lat, lon, token)
    assert (over.status_code, over.json()["detail"]["code"]) == (429, "rate_link_reach")
    assert over.json()["detail"]["message"] == ("Too many reach calculations on this link in a short time. "
                                                "Try again in 50 min.")
    reach_at, reach_wait = clock.now, int(over.headers["retry-after"])
    assert reach_wait == 3600 - 621 + 1  # to the hour's turn, not the minute's: 49 min 40 s, said as 50 min
    # Retry-After is honest and tight: a second early still refused, at it one more passes
    clock.now += 40 - 1
    assert status(anonymous, "profile") == 429 and status(a, "profile", None) == 429
    clock.now += 1
    assert status(anonymous, "profile") == 503 and status(a, "profile", None) == 503
    clock.now = reach_at + reach_wait - 1
    assert status(anonymous, "reach") == 429
    clock.now += 1
    assert status(anonymous, "reach") == 503
    # Refusals: one row per link and kind, no user, the run as the target, never the token
    rows = [e for e in audit.Audit(str(tmp_path)).entries() if e["action"] == "refused"]
    links = [(e["user_id"], e["target"], e["detail"]["reason"]) for e in rows if e["user_id"] is None]
    assert sorted(links) == [(None, RUN_A, "link_patch rate"), (None, RUN_A, "link_profile rate"),
                             (None, RUN_A, "link_reach rate")]
    assert [(e["user_id"], e["detail"]["reason"]) for e in rows if e["user_id"] is not None] == [
        (people_ids["a"], "profile rate")]
    assert token not in json.dumps(rows)
    for client in (a, b, anonymous):
        client.close()
    # A rate of 0 (computing closed): Retry-After is its window, never a second, users' and links' alike
    closed = limits.model_copy(update={"link_profile_rate": "0/hour", "profile_rate": "0/minute"})
    app = _public_app(tmp_path, settings, account_settings, providers, limits=closed)
    people = _clients(app, tmp_path, account_settings, ("a",))
    with TestClient(app, base_url=URL) as anonymous, people["a"] as a:
        for _ in range(2):
            link = _computed(anonymous, "profile", RUN_A, lat, lon, token)
            assert (link.status_code, link.headers["retry-after"]) == (429, "3600")
            assert link.json()["detail"]["message"].endswith("Try again in 60 min.")
            user = _computed(a, "profile", RUN_A, lat, lon)
            assert (user.status_code, user.headers["retry-after"]) == (429, "60")


def test_share_link_3d_page(run_people, tmp_path):
    """/s/<token>/view3d: the 3D view's page for a share link's visitors, whoever is signed in, with the user meta
    {"link": true} (no session, no CSRF token), the keys and the ring as /view3d; the 3D page's CSP and
    Permissions-Policy, no-store, Referrer-Policy strict-origin; 404 for a dead, revoked, renewed-away or blocked
    owner's link; /view3d itself a visitor's 3D page (demo runs, 2026-11-30). The route's template, never the token,
    is counted."""
    a, anonymous = run_people["a"], run_people["anonymous"]
    token = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/s/")[1].split("/")[0]
    for who in ("anonymous", "a", "b", "pending"):
        page = run_people[who].get(f"/s/{token}/view3d")
        assert page.status_code == 200, who
        assert page.headers["content-security-policy"] == web.PAGE_CSP["/view3d"]
        assert page.headers["permissions-policy"] == web.PAGE_PERMISSIONS["/view3d"]
        assert page.headers["cache-control"] == "no-store" and page.headers["referrer-policy"] == "strict-origin"
        assert '<meta name="findaline-user" content="{&quot;link&quot;: true}">' in page.text
        assert '<meta name="findaline-3d-ring" content="off">' in page.text
        assert token not in page.text and "findaline-token" not in page.text and '<script src="/app/view3d.js">' in page.text
    for path in ("/s/x/view3d", f"/s/{token[:-1]}/view3d", f"/s/{RUN_A}/view3d", "/s/_viewer/view3d",
                 f"/s/{token + 'x' * 100}/view3d"):
        answer = anonymous.get(path)
        assert answer.status_code == 404, path
        assert answer.headers["cache-control"] == "no-store", path
    assert anonymous.get(f"/s/{token}/map.html").headers["cache-control"] == "private, no-cache"
    visitor = anonymous.get("/view3d", follow_redirects=False)
    assert visitor.status_code == 200 and '{&quot;visitor&quot;: true}' in visitor.text
    renewed = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/s/")[1].split("/")[0]
    assert anonymous.get(f"/s/{token}/view3d").status_code == 404
    assert anonymous.get(f"/s/{renewed}/view3d").status_code == 200
    a.delete(f"/api/runs/{RUN_A}/share")
    assert anonymous.get(f"/s/{renewed}/view3d").status_code == 404
    again = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/s/")[1].split("/")[0]
    ac.Accounts(str(tmp_path), a.app.state.account_settings).set_status(run_people["ids"]["a"], "blocked")
    assert anonymous.get(f"/s/{again}/view3d").status_code == 404
    requests, _ = a.app.state.route_counts.snapshot()
    routes = {route for route, _, _ in requests}
    assert "/s/{share}/view3d" in routes and not [r for r in routes if token in r or renewed in r or again in r]


def test_demo_runs_and_the_anonymous_page(run_people, tmp_path):
    """An administrator marks a run as a demo (nobody else may); its files (RUN_FILES only) are then
    open to everyone, also without an account; visitors get the demo runs in runs.js (profiles and the 3D view as a
    share link's visitors since 2026-11-30, no favourites) and on a read-only page with the sign-in links; signed-in
    users see their own runs and the demos, and share only their own."""
    a, admin, anonymous, pending = run_people["a"], run_people["admin"], run_people["anonymous"], run_people["pending"]
    jobs = run_people["jobs"]
    assert a.post(f"/api/runs/{RUN_B}/demo", json={"demo": True}).status_code == 403
    assert anonymous.post(f"/api/runs/{RUN_B}/demo", json={"demo": True}).status_code == 401
    assert admin.post(f"/api/runs/{RUN_B}/demo", json={"demo": "yes"}).status_code == 400
    assert admin.post("/api/runs/nothing/demo", json={"demo": True}).status_code == 404
    assert anonymous.get(f"/runs/{RUN_B}/map.html").status_code == 404
    assert admin.post(f"/api/runs/{RUN_B}/demo", json={"demo": True}).status_code == 200
    assert jobs.run(RUN_B)["visibility"] == "demo" and jobs.demo_runs() == {RUN_B}
    for who in ("anonymous", "pending", "blocked", "a"):
        for name in web.RUN_FILES:
            assert run_people[who].get(f"/runs/{RUN_B}/{name}").status_code == 200, (who, name)
        assert run_people[who].get(f"/runs/{RUN_B}/run.json").status_code == 404, who
        assert run_people[who].get(f"/runs/{RUN_B}/progress.json").status_code == 404, who
    assert anonymous.get(f"/runs/{RUN_A}/map.html").status_code == 404

    def listed(client):
        text = client.get("/runs/runs.js").text
        runs = json.loads(text.split("window.FINDALINE_RUNS = ")[1].split(";\n")[0])
        return {r["id"] for r in runs}, json.loads(text.split("window.FINDALINE_APP = ")[1].split(";\n")[0])
    assert listed(anonymous) == ({RUN_B}, {"profiles": True, "favourites": False, "view3d": True})
    assert listed(pending) == ({RUN_B}, {"profiles": True, "favourites": False, "view3d": True})
    assert listed(a) == ({RUN_A, RUN_B}, {"profiles": True, "favourites": True, "view3d": True})
    runs = {r["id"]: r for r in a.get("/api/runs").json()["runs"]}
    assert (runs[RUN_A]["own"], runs[RUN_A]["demo"], runs[RUN_B]["own"], runs[RUN_B]["demo"]) == (True, False, False, True)
    assert a.post(f"/api/runs/{RUN_B}/share").status_code == 404  # a demo of someone else: no share link
    profile = {"x-findaline-profile": "1"}
    assert a.get(f"/api/profile?run={RUN_B}&line=1,2,3,4", headers=profile).status_code == 400  # past access
    assert anonymous.get(f"/api/profile?run={RUN_B}&line=1,2,3,4", headers=profile).status_code == 400  # a visitor
    assert anonymous.get(f"/api/profile?run={RUN_A}&line=1,2,3,4", headers=profile).status_code == 401

    page = anonymous.get("/").text
    assert f"/runs/{RUN_B}/map.html" in page and "B&#x27;s run" in page and "/login/github" in page
    assert "<form" not in page and "<script" not in page and RUN_A not in page
    page = pending.get("/").text
    assert "waiting for an administrator" in page and f"/runs/{RUN_B}/map.html" in page
    assert admin.post(f"/api/runs/{RUN_B}/demo", json={"demo": False}).status_code == 200
    assert anonymous.get(f"/runs/{RUN_B}/map.html").status_code == 404 and RUN_B not in anonymous.get("/").text


def test_demo_run_visitors_compute(run_people, tmp_path, monkeypatch):
    """A demo run's visitors (not signed in, pending, blocked: the user's words of 2026-11-30, "the same rules as for
    shared link") ask /api/profile, /api/patch (canopy too) and /api/reach without a header, as a share link's visitor
    of the run (LinkVisitor): the link's text without a worker, tasks without a user (counted as caller "link"); an
    approved user on the demo run stays a user. On a private run, an unknown or odd id and without `run` the refusals
    are those of before (pinned before the change: 401 not signed in, 403 pending or blocked, 404 another user's run;
    never a hint that a run exists); a run no longer a demo refuses again."""
    import metrics
    from prometheus_client import generate_latest
    from prometheus_client.parser import text_string_to_metric_families
    clock = _hold_rate_clock(monkeypatch)  # the link's 10 patches a minute: the two parts in two minutes
    a, anonymous = run_people["a"], run_people["anonymous"]
    jobs, ids = a.app.state.jobs, run_people["ids"]
    meta = json.loads((tmp_path / "runs" / RUN_A / "run.json").read_text("utf-8"))
    lat, lon = meta["area"]["lat"], meta["area"]["lon"]
    kinds, visitors = ("profile", "patch", "canopy", "reach"), ("anonymous", "pending", "blocked")
    jobs.set_visibility(RUN_B, "demo")
    refusals = {"anonymous": 401, "pending": 403, "blocked": 403}
    for who in visitors + ("b",):  # a private run, a run of no one, an odd id: as before
        for kind in kinds:
            for run in (RUN_A, "nothing", "..%2Fx"):
                expected = refusals.get(who, 404)
                assert _computed(run_people[who], kind, run, lat, lon).status_code == expected, (who, kind, run)
    for path in ("/api/profile?line=1,2,3,4", "/api/patch?line=1,2,3,4", "/api/reach?line=1,2,3,4&anchor=1,2&as=1"):
        for who in visitors:  # the session before the run, as before
            assert run_people[who].get(path).status_code == refusals[who], (who, path)
    no_worker_link = {"message": "Profiles and 3D views cannot be computed right now. Try again in a few minutes.",
                      "code": "no_worker_link", "params": {}}  # the link's text (the user's D1: no new texts)
    for who in visitors:
        for kind in kinds:
            answer = _computed(run_people[who], kind, RUN_B, lat, lon)
            assert answer.status_code == 503 and answer.json()["detail"] == no_worker_link, (who, kind, answer.text)
    mine = _computed(a, "profile", RUN_B, lat, lon)  # an approved user on the demo run: a user, the users' text
    assert mine.status_code == 503 and mine.json()["detail"]["code"] == "no_worker"
    answers = a.app.state.quick_answers
    assert answers[("no_worker", "link")] == 12 and answers[("no_worker", "user")] == 1
    # Past the worker's check (the lane stood in for, as in test_share_link_tasks_in_the_lane): 200, no user
    clock.now += 120
    jobs.register("stand-in-worker")
    rows = []
    framed = base64.urlsafe_b64encode(b"stand-in").decode().rstrip("=")  # a body web.patch_body accepts
    body = {"stand_in": True, "meta": {"sha256": hashlib.sha256(b"stand-in").hexdigest()}, "heights": framed,
            "mask": framed}

    def take(task_id):
        row = jobs._db().execute("SELECT * FROM quick WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            return None
        rows.append(dict(row))
        jobs._db().execute("DELETE FROM quick WHERE id = ?", (task_id,)).connection.commit()
        return {"code": 200, "body": body}
    monkeypatch.setattr(jobs, "quick_take", take)
    for who in visitors:
        for kind in kinds:
            answer = _computed(run_people[who], kind, RUN_B, lat, lon)
            assert answer.status_code == 200, (who, kind, answer.text)
    assert answer.headers["cache-control"] == "no-store"
    assert [(r["user_id"], r["unlimited"]) for r in rows] == [(None, 0)] * 12
    assert {json.loads(r["request"])["run"] for r in rows} == {RUN_B}
    assert {r["kind"] for r in rows} == {"profile", "patch", "reach"}  # the canopy is a patch with its part
    assert sum(1 for r in rows if json.loads(r["request"]).get("part") == "canopy") == 3
    assert _computed(a, "patch", RUN_B, lat, lon).status_code == 200 and rows[-1]["user_id"] == ids["a"]
    exposition = generate_latest(metrics.registry(str(tmp_path), a.app.state.limits, str(tmp_path),
                                                  a.app.state.quick_answers, a.app.state.route_counts)).decode()
    counted = {(s.labels["result"], s.labels["caller"]): s.value
               for family in text_string_to_metric_families(exposition) for s in family.samples
               if s.name == "findaline_quick_answers_total"}
    assert counted[("ok", "link")] == 12 and counted[("ok", "user")] == 1
    # The visitor gets nothing else of the run: the routes of users keep their rules
    for method, path in (("post", f"/api/runs/{RUN_B}/export"), ("get", f"/api/runs/{RUN_B}/favourites")):
        kwargs = {"json": {"format": "csv"}} if method == "post" else {}
        assert getattr(anonymous, method)(path, **kwargs).status_code == 401, path
    # No longer a demo: as a private run
    jobs.set_visibility(RUN_B, "private")
    for who in visitors:
        for kind in kinds:
            assert _computed(run_people[who], kind, RUN_B, lat, lon).status_code == refusals[who], (who, kind)
    jobs.unregister("stand-in-worker")
    # Locally nothing changes: the one local user (no demo runs, no visitors)
    local = tmp_path / "local"
    local.mkdir()
    with TestClient(web.create_app(str(local), token=TOKEN, start_scheduler=False), base_url=LOCAL) as client:
        assert _computed(client, "profile", "x", lat, lon).status_code == 404


def test_demo_run_rates(tmp_path, clip_run, settings, account_settings, providers, monkeypatch):
    """One budget per run (the user's D2 of 2026-11-30): a demo run's visitors and its share link's visitors draw on
    the link's rates keyed `link:<run>`; over them 429 with rate_link_<kind>, its text and Retry-After, from either
    side; an approved user on the demo run is not counted there (their own rates); a visitor's refusal is audited as a
    link's (no user, the run as the target)."""
    import audit
    from jobs import Jobs
    from settings import Limits
    clock = _hold_rate_clock(monkeypatch)
    clock.now = clock.now // 3600 * 3600 + 10 * 60 + 21  # 21 s into a minute
    copy_run(clip_run, tmp_path, RUN_A, "A's run")
    people_ids = {who: session_of(tmp_path, account_settings, who)[0] for who in ("a", "b", "pending")}
    jobs = Jobs(str(tmp_path))
    jobs.add_run(RUN_A, people_ids["a"], 100)
    jobs.set_visibility(RUN_A, "demo")
    token = "link-a-" + "x" * 40
    jobs.set_share(RUN_A, ac.digest(token))
    limits = Limits.load(public=True).model_copy(update={
        "link_profile_rate": "3/minute", "link_patch_rate": "2/minute", "link_reach_rate": "2/minute",
        "profile_rate": "2/minute"})
    app = _public_app(tmp_path, settings, account_settings, providers, limits=limits)
    people = _clients(app, tmp_path, account_settings, ("a", "b", "pending"))
    a, b, pending = people["a"], people["b"], people["pending"]
    anonymous = TestClient(app, base_url=URL)
    meta = json.loads((tmp_path / "runs" / RUN_A / "run.json").read_text("utf-8"))
    lat, lon = meta["area"]["lat"], meta["area"]["lon"]
    status = lambda client, kind, share=None: _computed(client, kind, RUN_A, lat, lon, share).status_code  # noqa: E731
    # Profiles: a visitor twice, the link once: the run's three are used; then refused on both sides
    assert [status(anonymous, "profile"), status(pending, "profile"), status(anonymous, "profile", token)] == [503] * 3
    for client, share in ((anonymous, None), (pending, None), (anonymous, token)):
        refused = _computed(client, "profile", RUN_A, lat, lon, share)
        detail = refused.json()["detail"]
        assert refused.status_code == 429 and detail["code"] == "rate_link_profile", (share, refused.text)
        assert detail["message"] == "Too many profiles on this link in a short time. Try again in 1 min."
        assert refused.headers["retry-after"] == "40"
    # Approved users on the demo run: their own rates, not the run's
    assert [status(a, "profile"), status(b, "profile"), status(b, "profile")] == [503] * 3
    assert _computed(b, "profile", RUN_A, lat, lon).json()["detail"]["code"] == "rate_profile"
    # Patches (the canopy is a patch) and reaches: the link first, then the visitors run out
    assert [status(anonymous, "patch", token), status(anonymous, "canopy")] == [503, 503]
    over = _computed(pending, "patch", RUN_A, lat, lon)
    assert (over.status_code, over.json()["detail"]["code"]) == (429, "rate_link_patch")
    assert [status(anonymous, "reach"), status(anonymous, "reach", token)] == [503, 503]
    over = _computed(anonymous, "reach", RUN_A, lat, lon)
    assert (over.status_code, over.json()["detail"]["code"]) == (429, "rate_link_reach")
    assert over.headers["retry-after"] == "40"
    clock.now += 40
    assert status(anonymous, "profile") == 503 and status(anonymous, "reach") == 503
    # Refusals: one row per run and kind, no user, the run as the target, never the token
    rows = [e for e in audit.Audit(str(tmp_path)).entries() if e["action"] == "refused"]
    assert sorted((e["user_id"], e["target"], e["detail"]["reason"]) for e in rows if e["user_id"] is None) == [
        (None, RUN_A, "link_patch rate"), (None, RUN_A, "link_profile rate"), (None, RUN_A, "link_reach rate")]
    assert [(e["user_id"], e["detail"]["reason"]) for e in rows if e["user_id"] is not None] == [
        (people_ids["b"], "profile rate")]
    assert token not in json.dumps(rows)
    for client in (a, b, pending, anonymous):
        client.close()


def _clients(app, data_dir, account_settings, who=("a", "b", "unlimited", "admin")) -> dict:
    """A TestClient per person, signed in (with the CSRF token and the site's Origin)."""
    clients = {}
    for name in who:
        client = TestClient(app, base_url=URL)
        client.headers["origin"] = URL
        user_id, cookie, csrf = session_of(data_dir, account_settings, name)
        client.cookies.set(ac.SESSION_COOKIE, cookie, domain="lines.example.org")
        client.headers["x-findaline-token"] = csrf
        client.user_id = user_id
        clients[name] = client
    return clients


def test_quota_race(tmp_path):
    """Jobs.admission runs in the insert's write transaction: twelve requests at once of a user with
    at most two jobs waiting or running queue exactly two."""
    import threading

    from jobs import Jobs, QuotaExceeded
    from settings import Limits
    jobs = Jobs(str(tmp_path))
    limits = Limits(jobs_active_max=2)
    start, added, refused = threading.Barrier(12), [], []

    def one():
        start.wait()
        try:
            added.append(jobs.add({"params": {}}, "race", 7, check=jobs.admission(7, limits, True)))
        except QuotaExceeded as e:
            refused.append(e.status)
    threads = [threading.Thread(target=one) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(added) == 2 and refused == [429] * 10
    assert len([j for j in jobs.all(7) if j["status"] == "queued"]) == 2
    jobs.add({"params": {}}, "another user", 8, check=jobs.admission(8, limits, True))  # their own count
    jobs.add({"params": {}}, "no limits", 7, check=jobs.admission(7, limits, False))


def _hold_rate_clock(monkeypatch):
    """The per-user rates' time (web.within_rate: limits' SlidingWindowCounterRateLimiter on MemoryStorage, its windows
    clock minutes and hours) held one second into the current minute: the counter counts the previous window's
    requests as floor(weight), so a refusal a test expects lets one more through when a window begins between its
    requests (test_time_zone's fifth time zone, test_problem_reports' fourth report). The clock: its `now` moved
    moves them on."""
    import limits.storage.memory
    import limits.strategies

    class Clock:
        now = time.time() // 60 * 60 + 1

        def time(self):
            return self.now
    clock = Clock()
    monkeypatch.setattr(limits.storage.memory, "time", clock)
    monkeypatch.setattr(limits.strategies, "time", clock)
    return clock


def test_tiers_and_quotas(tmp_path, settings, account_settings, providers, monkeypatch):
    """A user has the request limits, the quotas and the rates of the site, and no nasadem; a user
    without limits has none of them (the resource fields too, malta2012 among the sources) but no admin rights
    and no other users' data; an administrator has everything; the server's safeguards (queue, free
    disk) refuse everyone. Refusals come before the worker is asked (it does not run here: 503)."""
    import jobs as jb
    from settings import Limits
    point = {"lat": 50.1, "lon": 19.7, "radius": 100}
    request = {"params": point, "geometry": None}
    _hold_rate_clock(monkeypatch)
    limits = Limits.load(public=True).model_copy(update={"jobs_day_max": 4, "estimate_rate": "2/minute"})
    app = _public_app(tmp_path, settings, account_settings, providers, limits=limits)
    people = _clients(app, tmp_path, account_settings)
    a, unlimited, admin = people["a"], people["unlimited"], people["admin"]
    jobs = app.state.jobs

    def fields_of(client):
        return {f["name"]: f for f in client.get("/api/schema").json()["fields"]}

    def sources(client):
        fields = fields_of(client)
        return "threads" in fields, {"nasadem", "malta2012"} & set(fields.get("source", {}).get("choices", []))
    assert sources(a) == (False, set()) and sources(unlimited) == (True, {"malta2012"})
    assert sources(admin) == (True, {"nasadem", "malta2012"})
    # The downloads are the site's: a user's form has none of their fields, and a request with one is refused
    downloads = {"update", "source", "water", "shore_buffer", "fill_gaps", "coastline", "ortho", "ortho_detail"}
    assert not downloads & set(fields_of(a)) and downloads <= set(fields_of(unlimited)), fields_of(a).keys()
    for name, value in {"source": "geoportal", "water": "off", "ortho": "never", "fill_gaps": "off"}.items():
        refused = people["b"].post("/api/jobs", json={"params": {**point, name: value}})  # not a's rate
        detail = refused.json()["detail"]
        assert refused.status_code == 400 and detail["code"] == "not_allowed", (name, refused.text)
        assert detail["params"] == {"field": name} and "cannot be changed on this site" in detail["message"]
    assert a.post("/api/jobs", json={"params": {**point, "threads": 2}}).status_code == 400
    assert a.post("/api/jobs", json={"params": {**point, "max_length": 5000}}).status_code == 400
    assert unlimited.post("/api/jobs", json={"params": {**point, "source": "nasadem"}}).status_code == 400
    assert unlimited.post("/api/jobs", json={"params": {**point, "source": "malta2012"}}).status_code == 200
    big = unlimited.post("/api/jobs", json={"params": {**point, "threads": 2, "max_length": 5000,
                                                       "update": "stale", "coastline": "world"}})
    assert big.status_code == 200, big.text
    assert jobs.get(big.json()["id"])["unlimited"] == 1
    assert admin.post("/api/jobs", json={"params": {**point, "source": "nasadem"}}).status_code == 200
    # No admin rights or other users' data for a user without limits
    assert unlimited.post("/api/osm", json={"action": "download", "region": "malta"}).status_code == 403
    assert unlimited.post("/api/runs/x/demo", json={"demo": True}).status_code == 403
    first = a.post("/api/jobs", json=request).json()["id"]
    assert jobs.get(first)["unlimited"] == 0
    assert unlimited.get(f"/api/jobs/{first}/events").status_code == 404
    assert unlimited.delete(f"/api/jobs/{first}").status_code == 404

    # Two jobs at once, four a day (each another search: an equal one is refused while the first waits)
    def search(radius: int) -> dict:
        return {"params": {**point, "radius": radius}, "geometry": None}
    assert a.post("/api/jobs", json=search(101)).status_code == 200
    third = a.post("/api/jobs", json=search(102))
    assert third.status_code == 429 and "at most 2" in third.text
    for radius in (101, 102):
        assert unlimited.post("/api/jobs", json=search(radius)).status_code == 200  # three at once
    for job in jobs.all(a.user_id):
        a.delete(f"/api/jobs/{job['id']}")
    assert a.post("/api/jobs", json=search(103)).status_code == 200
    again = a.post(f"/api/jobs/{first}/again")  # run again counts as well
    assert again.status_code == 200
    for job in jobs.all(a.user_id):
        a.delete(f"/api/jobs/{job['id']}")
    day = a.post("/api/jobs", json=request)
    assert day.status_code == 429 and day.json()["detail"]["params"] == {"max": 4}
    assert unlimited.delete(f"/api/jobs/{big.json()['id']}").status_code == 200
    assert unlimited.post(f"/api/jobs/{big.json()['id']}/again").status_code == 200

    # The size of the runs and the Mpx (km² at 1 m) of the last 24 hours (B: a fresh user)
    b = people["b"]
    jobs.add_run("big-run", b.user_id, int(6e9))
    refused = b.post("/api/jobs", json=request)
    assert refused.status_code == 429 and refused.json()["detail"]["code"] == "quota_runs_gb"
    jobs.delete_run("big-run", str(tmp_path / "runs"))
    assert limits.km2_day_max is None  # the public site counts pixels, not km²
    jobs.use(b.user_id, "mpx", limits.mpx_day_max, limits.mpx_day_max)
    refused = b.post("/api/jobs", json=request)
    assert refused.status_code == 429 and refused.json()["detail"]["code"] == "quota_mpx"
    assert "km² at 1 m" in refused.json()["detail"]["message"]
    with pytest.raises(jb.QuotaExceeded):
        jobs.use(b.user_id, "mpx", 1, limits.mpx_day_max)
    jobs.add_run("big-run-2", unlimited.user_id, int(6e9))
    jobs.use(unlimited.user_id, "mpx", 1000, None)
    assert unlimited.post("/api/jobs", json=request).status_code == 200

    # Rates of estimates: refused before the (missing) worker
    assert [b.post("/api/estimate", json=request).status_code for _ in range(3)] == [503, 503, 429]
    assert {unlimited.post("/api/estimate", json=request).status_code for _ in range(3)} == {503}
    # a's estimate (b's rate is spent, and the rate is checked before the request)
    assert a.post("/api/estimate", json={"params": {**point, "threads": 2}}).status_code == 400

    # The server's safeguards: everyone
    small = limits.model_copy(update={"queue_max": 1})
    app2 = _public_app(tmp_path, settings, account_settings, providers, limits=small)
    for client in _clients(app2, tmp_path, account_settings, ("admin", "unlimited")).values():
        full = client.post("/api/jobs", json=request)
        assert full.status_code == 503 and "queue is full" in full.text
    for job in jobs.waiting_or_running():
        jobs.request_cancel(job["id"])

    class Disk:
        free = 5e9
    monkeypatch.setattr(jb.shutil, "disk_usage", lambda path: Disk())
    for client in (admin, unlimited, b):
        short = client.post("/api/jobs", json=request)
        assert short.status_code == 503 and "disk" in short.text
    for client in people.values():
        client.close()


def test_nominatim_and_area_quotas_in_the_worker(tmp_path, monkeypatch):
    """The worker counts a user's uncached Nominatim requests (osm.BEFORE_REQUEST) and refuses the one
    over the quota before it is sent; cached answers are free; the km² and Mpx (km² / resolution²) of a
    search are counted when its area is known; a user without limits (None) counts nothing."""
    import osm
    from jobs import Jobs, QuotaExceeded, charge_area, nominatim_quota, plan_km2, plan_mpx
    from settings import Limits
    jobs = Jobs(str(tmp_path))
    sent = []

    class Answer:
        def raise_for_status(self):
            pass

        def json(self):
            return []
    monkeypatch.setattr(osm, "_nominatim_turn", lambda cache_dir: None)
    monkeypatch.setattr(osm.requests, "get", lambda url, **kwargs: sent.append(kwargs["params"]["q"]) or Answer())
    monkeypatch.setattr(osm, "BEFORE_REQUEST", None)
    cache_dir = str(tmp_path / "nominatim")  # not the data folder's cache (its layout marker)
    nominatim_quota(jobs, 7, Limits(nominatim_day_max=2))
    osm.search("one", cache_dir)
    osm.search("two", cache_dir)
    osm.search("one", cache_dir)  # cached: not counted
    with pytest.raises(QuotaExceeded) as refused:
        osm.search("three", cache_dir)
    assert sent == ["one", "two"] and "Nominatim" in str(refused.value)
    nominatim_quota(jobs, 8, Limits(nominatim_day_max=2))  # another user
    osm.search("three", cache_dir)
    nominatim_quota(jobs, 7, None)  # without limits
    assert osm.BEFORE_REQUEST is None
    osm.search("four", cache_dir)
    assert sent == ["one", "two", "three", "four"]
    monkeypatch.setattr(osm, "BEFORE_REQUEST", None)

    plan = _plan(tmp_path, None, northing=254608, easting=553966, radius=150)  # 0.07 km²
    charge_area(jobs, 7, plan, Limits(km2_day_max=0.1))
    with pytest.raises(QuotaExceeded):
        charge_area(jobs, 7, plan, Limits(km2_day_max=0.1))
    charge_area(jobs, 7, plan, None)
    charge_area(jobs, None, plan, Limits(km2_day_max=0.1))  # the local app: nobody to count
    # The pixels: km² / resolution², the same area at 5 m counts 25 times less than at 1 m
    coarse = _plan(tmp_path, None, northing=254608, easting=553966, radius=150, resolution=5)
    assert plan.resolution == 1 and plan_mpx(plan) == pytest.approx(25 * plan_mpx(coarse))
    assert plan_mpx(plan) == pytest.approx(plan_km2(plan))
    for _ in range(25):  # 25 coarse searches fit where one at 1 m does
        charge_area(jobs, 8, coarse, Limits(mpx_day_max=0.071))
    with pytest.raises(QuotaExceeded) as refused:
        charge_area(jobs, 8, plan, Limits(mpx_day_max=0.071))
    assert refused.value.code == "quota_use_mpx"


def test_worker_notes_the_area_and_country(tmp_path, monkeypatch):
    """The worker stores a search's km² and the country of its centre for every user (jobs.note_area);
    the country's lookup does not count against the user's Nominatim quota, and a failed lookup only
    leaves the country out."""
    import math

    import osm
    import sources as src
    from jobs import Jobs, nominatim_quota, note_area
    from settings import Limits
    jobs = Jobs(str(tmp_path))
    job = jobs.add({"params": {}}, "a job", 7)
    plan = _plan(tmp_path, None, northing=254608, easting=553966, radius=150)
    quota_during = []
    monkeypatch.setattr(src.choose, "country_code", lambda lat, lon, cache_dir: quota_during.append(osm.BEFORE_REQUEST) or "pl")
    nominatim_quota(jobs, 7, Limits(nominatim_day_max=1))
    counting = osm.BEFORE_REQUEST
    note_area(jobs, job, plan, str(tmp_path / "cache"))
    assert quota_during == [None] and osm.BEFORE_REQUEST is counting  # not counted, and set back
    stored = jobs.get(job)
    assert stored["area_km2"] == pytest.approx(math.pi * 0.15 ** 2) and stored["country"] == "pl"

    def broken(lat, lon, cache_dir):
        raise RuntimeError("no service")
    monkeypatch.setattr(src.choose, "country_code", broken)
    note_area(jobs, job, plan, str(tmp_path / "cache"))
    assert jobs.get(job)["country"] is None and jobs.get(job)["area_km2"] > 0
    monkeypatch.setattr(osm, "BEFORE_REQUEST", None)


def test_patches_of_the_public_site(run_people, tmp_path, monkeypatch):
    """/api/patch on the public site: another user's run 404, the header, the line, the bounds of the
    profiles with the patch's codes (also for administrators), the rate of a limited user (10 a minute
    by default); /view3d with its CSP and no-store (an approved user's meta theirs, a visitor's {"visitor": true}),
    the app's keep theirs."""
    _hold_rate_clock(monkeypatch)
    a, b, admin, pending = run_people["a"], run_people["b"], run_people["admin"], run_people["pending"]
    meta = json.loads((tmp_path / "runs" / RUN_A / "run.json").read_text("utf-8"))
    lat, lon, ml = meta["area"]["lat"], meta["area"]["lon"], meta["params"]["max_length"]
    headers = {"x-findaline-patch": "1"}
    patch = lambda client, *p, run=RUN_A: client.get(f"/api/patch?run={run}&line={','.join(map(str, p))}",  # noqa: E731
                                                     headers=headers)
    assert patch(a, lat, lon, lat + 0.0003, lon, run=RUN_B).status_code == 404
    assert b.get(f"/api/patch?run={RUN_A}&line={lat},{lon},{lat + 0.0003},{lon}", headers=headers).status_code == 404
    assert a.get(f"/api/patch?run={RUN_A}&line={lat},{lon},{lat + 0.0003},{lon}").status_code == 403
    assert patch(pending, lat, lon, lat + 0.0003, lon).status_code == 403
    code = lambda answer: (answer.status_code, answer.json()["detail"]["code"])  # noqa: E731
    assert code(patch(a, lat, lon, lat)) == (400, "patch_line")
    assert code(patch(a, lat, lon, lat + 0.5, lon)) == (400, "patch_outside")
    assert code(patch(admin, lat, lon, lat + 0.5, lon)) == (400, "patch_outside")  # everyone on the public site
    d = (150 + ml * 0.9) / 111320  # both corners inside the margin, longer than the run's --max-length
    assert code(patch(a, lat - d, lon - d, lat + d, lon + d)) == (400, "patch_line")
    assert a.get(f"/api/patch?run={RUN_A}&line={lat},{lon},{lat + 0.0003},{lon}&step=3",
                 headers=headers).status_code == 400
    statuses = [patch(a, lat, lon, lat + 0.0003, lon).status_code for _ in range(11)]
    assert statuses == [503] * 10 + [429]  # on to the (missing) worker, then the rate
    assert code(patch(a, lat, lon, lat + 0.0003, lon)) == (429, "rate_patch")
    assert patch(b, lat, lon, lat + 0.0003, lon, run=RUN_B).status_code == 503  # each user their own

    # /api/reach: the patch's checks and codes, the anchor's, and its own rate (12 a minute by default)
    reach_header = {"x-findaline-reach": "1"}
    reach = lambda client, *p, anchor=f"{lat},{lon}", which=1, run=RUN_A: client.get(  # noqa: E731
        f"/api/reach?run={run}&line={','.join(map(str, p))}&anchor={anchor}&as={which}", headers=reach_header)
    near = (lat, lon, lat + 0.0003, lon)
    assert reach(a, *near, run=RUN_B).status_code == 404
    assert reach(b, *near).status_code == 404
    assert a.get(f"/api/reach?run={RUN_A}&line={lat},{lon},{lat + 0.0003},{lon}&anchor={lat},{lon}&as=1",
                 headers=headers).status_code == 403  # the patch's header is not the reach's
    assert reach(pending, *near).status_code == 403
    assert code(reach(a, lat, lon, lat)) == (400, "patch_line")
    assert code(reach(a, lat, lon, lat + 0.5, lon)) == (400, "patch_outside")
    assert code(reach(a, *near, anchor=f"{lat + 0.5},{lon}")) == (400, "patch_outside")
    assert code(reach(admin, *near, anchor=f"{lat + 0.5},{lon}")) == (400, "patch_outside")
    assert code(reach(a, *near, anchor="x,y")) == (400, "reach_anchor")
    assert reach(a, *near, which=3).status_code == 400
    statuses = [reach(a, *near).status_code for _ in range(13)]
    assert statuses == [503] * 12 + [429]  # on to the (missing) worker, then the rate
    assert code(reach(a, *near)) == (429, "rate_reach")
    assert code(patch(a, *near)) == (429, "rate_patch")  # each kind its own
    assert reach(b, *near, run=RUN_B).status_code == 503  # each user their own

    page = a.get("/view3d")
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    assert page.headers["content-security-policy"] == web.PAGE_CSP["/view3d"]
    assert '<meta name="findaline-3d-ring" content="off">' in page.text and '"local"' not in page.text
    assert a.headers["x-findaline-token"] not in page.text and "findaline-token" not in page.text
    users = ac.Accounts(str(tmp_path), a.app.state.account_settings)
    meta = web.html.escape(json.dumps(users.user(run_people["ids"]["a"]).public()))
    assert f'<meta name="findaline-user" content="{meta}">' in page.text and "visitor" not in page.text
    for client in (pending, run_people["blocked"], run_people["anonymous"]):
        answer = client.get("/view3d", follow_redirects=False)
        assert answer.status_code == 200 and '<meta name="findaline-user" content="{&quot;visitor&quot;: true}">' in answer.text
        assert answer.headers["cache-control"] == "no-store"
        assert answer.headers["content-security-policy"] == web.PAGE_CSP["/view3d"]
        assert answer.headers["permissions-policy"] == web.PAGE_PERMISSIONS["/view3d"]
        assert "findaline-token" not in answer.text
    for path in ("/", "/api/jobs"):
        assert a.get(path).headers["content-security-policy"] == web.SECURITY_HEADERS["Content-Security-Policy"]


def test_profiles_and_deleting_runs(run_people, tmp_path):
    """Profiles of the public site: points in the run's box with a margin of its --max-length, at most
    --max-length apart, and the rate of a user; the owner deletes a run (folder and row), nobody else."""
    a, b, admin = run_people["a"], run_people["b"], run_people["admin"]
    jobs = run_people["jobs"]
    meta = json.loads((tmp_path / "runs" / RUN_A / "run.json").read_text("utf-8"))
    lat, lon, ml = meta["area"]["lat"], meta["area"]["lon"], meta["params"]["max_length"]
    headers = {"x-findaline-profile": "1"}
    profile = lambda client, *p: client.get(f"/api/profile?run={RUN_A}&line={','.join(map(str, p))}",  # noqa: E731
                                            headers=headers)
    assert profile(a, lat, lon, lat + 0.0003, lon).status_code == 503  # fine: on to the (missing) worker
    far = profile(a, lat, lon, lat + 0.5, lon)
    assert far.status_code == 400 and "area" in far.text
    d = (150 + ml * 0.9) / 111320  # both corners inside the margin, too far apart
    long = profile(a, lat - d, lon - d, lat + d, lon + d)
    assert long.status_code == 400 and "apart" in long.text
    assert profile(admin, lat, lon, lat + 0.5, lon).status_code == 400  # everyone on the public site

    assert b.delete(f"/api/runs/{RUN_A}").status_code == 404
    assert admin.delete(f"/api/runs/{RUN_A}").status_code == 404  # the owner only
    assert a.delete(f"/api/runs/{RUN_A}").status_code == 200
    assert not (tmp_path / "runs" / RUN_A).exists() and jobs.run(RUN_A) is None
    assert a.get(f"/runs/{RUN_A}/map.html").status_code == 404 and a.get("/api/runs").json()["runs"] == []
    with TestClient(web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False), base_url=LOCAL) as local:
        assert local.delete(f"/api/runs/{RUN_B}", headers={"x-findaline-token": TOKEN}).status_code == 404
    assert (tmp_path / "runs" / RUN_B).exists()


def test_removing_searches(run_people, tmp_path):
    """A cancelled search is removed by its owner only (POST /api/jobs/<id>/remove: another user, an
    administrator, a visitor not signed in, one with only a share link, a pending or blocked account cannot); it
    leaves the owner's list, an administrator's keeps it marked; the audit log records job_remove; the row
    stays, so it counts toward the daily quota and the usage as before. Deleting a run marks the job that saved
    it removed with the time (the privacy page's words), and it leaves the owner's list (its card was a "done"
    with no run before)."""
    import audit
    from jobs import QuotaExceeded
    from settings import Limits
    a, b, admin, anonymous = run_people["a"], run_people["b"], run_people["admin"], run_people["anonymous"]
    ids, jobs = run_people["ids"], run_people["jobs"]
    request = {"params": {"lat": 50.1, "lon": 19.7, "radius": 100}, "geometry": None}
    cancelled, failed, saved = (jobs.add(request, name, ids["a"]) for name in ("Cancelled", "Failed", "Saved"))
    assert a.delete(f"/api/jobs/{cancelled}").status_code == 200
    jobs.set(failed, "failed", error="x")
    jobs.set_area(saved, 2.5, "pl")
    jobs.set(saved, "done", run_id=RUN_A)
    limits = Limits(jobs_day_max=3)
    used = jobs.usage(ids["a"], limits)["usage"]["jobs_day"]
    assert used == {"used": 3, "limit": 3}

    link = a.post(f"/api/runs/{RUN_A}/share").json()["url"]
    path = urlsplit(link).path
    assert anonymous.get(path).status_code == 200  # the share link opens the map, and no job
    for who, code in [("anonymous", 401), ("pending", 403), ("blocked", 403), ("b", 404), ("admin", 404)]:
        assert run_people[who].post(f"/api/jobs/{cancelled}/remove").status_code == code, who
    refused = a.post(f"/api/jobs/{failed}/remove")
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "job_not_cancelled"
    assert a.post(f"/api/jobs/{saved}/remove").status_code == 409

    ids_of = lambda client: {j["id"]: j for j in client.get("/api/jobs").json()["jobs"]}  # noqa: E731
    assert cancelled in ids_of(a) and not ids_of(a)[cancelled]["removed_at"]
    assert a.post(f"/api/jobs/{cancelled}/remove").json() == {"ok": True}
    assert a.post(f"/api/jobs/{cancelled}/remove").json() == {"ok": True}  # a second removal: harmless
    assert set(ids_of(a)) == {failed, saved}
    assert ids_of(admin)[cancelled]["removed_at"] and not ids_of(admin)[failed]["removed_at"]
    log = [e for e in audit.Audit(str(tmp_path)).entries() if e["action"] == "job_remove"]
    assert [(e["user_id"], e["target"], e["detail"]) for e in log] == [(ids["a"], cancelled, None)]

    # it still counts: the day's searches, and the quota refuses the next one as before
    assert jobs.usage(ids["a"], limits)["usage"]["jobs_day"] == used
    assert a.get("/api/usage").json()["usage"]["jobs_day"]["used"] == 3
    with pytest.raises(QuotaExceeded):
        jobs.precheck(jobs.admission(ids["a"], limits, limited=True))

    assert a.delete(f"/api/runs/{RUN_A}").status_code == 200
    assert set(ids_of(a)) == {failed}
    assert ids_of(admin)[saved]["run_gone"] and ids_of(admin)[saved]["removed_at"]  # marked with the time
    assert jobs.get(saved)["status"] == "done" and jobs.get(saved)["removed_at"]
    assert jobs.usage(ids["a"], limits)["usage"]["jobs_day"] == used
    # and toward the area searched (the privacy page's words): the user's totals and everyone's
    area = a.get("/api/usage").json()["area"]
    assert (area["total_km2"], area["searches"], [km2 for _, km2 in area["recent"]]) == (2.5, 1, [2.5]), area
    assert jobs.area_of_everyone() == (2.5, 1)


def test_listed_jobs_say_whose(public, people, tmp_path):
    """/api/jobs gives each job `own` by own_job's rule (edit, run again, remove): a user's list all own; an
    administrator's list (every job) own only for their own and those from before the accounts, so the page offers
    Remove… on those only."""
    from jobs import Jobs
    jobs = Jobs(str(tmp_path))
    request = {"params": {"lat": 50.1, "lon": 19.7, "radius": 100}, "geometry": None}
    ids = people["ids"]
    mine, theirs, old = jobs.add(request, "Admin's", ids["admin"]), jobs.add(request, "A's", ids["a"]), \
        jobs.add(request, "from before the accounts")
    own = lambda who: {j["id"]: j["own"] for j in people[who].get("/api/jobs").json()["jobs"]}  # noqa: E731
    assert own("admin") == {mine: True, theirs: False, old: True}
    assert own("a") == {theirs: True}


def test_two_removals_at_once(public, people, tmp_path, monkeypatch):
    """Two removals of one cancelled job at the same moment (both read it not removed yet): one writes the mark and
    the audit row, the other answers ok and records nothing."""
    import audit
    from jobs import Jobs
    jobs = Jobs(str(tmp_path))
    job = jobs.add({"params": {"lat": 50.1, "lon": 19.7, "radius": 100}, "geometry": None}, "A's", people["ids"]["a"])
    assert jobs.request_cancel(job)
    read = Jobs.get
    monkeypatch.setattr(Jobs, "get", lambda self, job_id: {**read(self, job_id), "removed_at": None})  # read before
    for _ in range(2):
        assert people["a"].post(f"/api/jobs/{job}/remove").json() == {"ok": True}
    assert read(jobs, job)["removed_at"]
    assert [e["target"] for e in audit.Audit(str(tmp_path)).entries() if e["action"] == "job_remove"] == [job]


FAVOURITE = {"len": 120.5, "clr": 1.2, "clrN": None, "e1": 330.0, "e2": 328.5, "over": False, "water": 0.0,
             "filled": 0.0, "hmax": 15.0, "hmean": 9.5, "highPct": 0.0, "angle1": 12.0, "angle2": None,
             "prom1": 3.0, "prom2": None, "drop1": 30.0, "drop2": None}
LINE, OTHER_LINE = "50.1570825,19.7572871,50.1561275,19.7547235", "50.157,19.757,1e-7,19.754"
THIRD_LINE = "50.157,19.757,50.156,19.755"


def mark(client, run: str, line, on=True, data=FAVOURITE):
    return client.post(f"/api/runs/{run}/favourites",
                       json={"line": line, "favourite": on, **({"data": data} if on else {})})


def test_favourites(run_people, tmp_path, monkeypatch):
    """Favourite lines: a user marks and unmarks lines of the runs they may open (a demo run too, each
    their own), the map gets them with the session's token, the app lists them with their values
    while the run stays open to the user; odd lines and values are refused, a user has at most
    FAVOURITES_MAX; the audit log records them; deleting a run deletes its favourites."""
    import audit
    import jobs as jb
    a, b, admin, anonymous = run_people["a"], run_people["b"], run_people["admin"], run_people["anonymous"]
    ids, jobs = run_people["ids"], run_people["jobs"]
    lines = lambda client, run=RUN_A: client.get(f"/api/runs/{run}/favourites").json()["lines"]  # noqa: E731
    assert a.get(f"/api/runs/{RUN_A}/favourites").json() == {"lines": [], "in": {}, "folders": [],
                                                              "token": a.headers["x-findaline-token"]}
    assert mark(a, RUN_A, LINE).status_code == 200 and mark(a, RUN_A, LINE).status_code == 200  # once
    assert mark(a, RUN_A, OTHER_LINE).status_code == 200
    assert lines(a) == [OTHER_LINE, LINE]  # newest first
    assert mark(a, RUN_A, OTHER_LINE, on=False).status_code == 200 and lines(a) == [LINE]
    assert b.get(f"/api/runs/{RUN_A}/favourites").status_code == 404 and mark(b, RUN_A, LINE).status_code == 404
    assert anonymous.get(f"/api/runs/{RUN_A}/favourites").status_code == 401
    assert mark(anonymous, RUN_A, LINE).status_code == 401
    assert mark(run_people["pending"], RUN_A, LINE).status_code == 403
    for line in ("1,2,3", "1,2,3,x", "91,0,0,0", "1,2,3,4;", "1,2,3,nan", "1_0,2,3,4", "1," * 60 + "1", 5, None):
        assert mark(a, RUN_A, line).status_code == 400, line
    for data in ({**FAVOURITE, "len": "inf"}, {**FAVOURITE, "extra": 1}, {**FAVOURITE, "over": "no"}, None, []):
        assert mark(a, RUN_A, OTHER_LINE, data=data).status_code == 400, data
    assert a.post(f"/api/runs/{RUN_A}/favourites", json={"line": LINE, "favourite": "yes"}).status_code == 400
    assert a.post(f"/api/runs/{RUN_A}/favourites", json={"line": LINE, "favourite": True},
                  headers={"x-findaline-token": "wrong"}).status_code == 403

    assert admin.post(f"/api/runs/{RUN_A}/demo", json={"demo": True}).status_code == 200
    assert mark(b, RUN_A, OTHER_LINE).status_code == 200
    assert lines(b) == [OTHER_LINE] and lines(a) == [LINE]
    listed = b.get("/api/favourites").json()["favourites"]
    assert [(f["run_id"], f["line"], f["run_name"], f["data"]) for f in listed] == [(RUN_A, OTHER_LINE, "A's run",
                                                                                      FAVOURITE)]
    assert listed[0]["run_created"] and listed[0]["created"]
    # a line of a run with an end zone and A-frames carries its A-frame heights (kept only when given: null
    # ones are left out, so the values of a favourite of another run stay those of before)
    lifted = {**FAVOURITE, "lift_needed": 0.75, "lift_no_zone": 3.5}
    for data in ({**lifted, "lift_needed": "inf"}, {**lifted, "lift_no_zone": "nan"}, {**lifted, "lift_needed": "x"}):
        assert mark(b, RUN_A, LINE, data=data).status_code == 400, data
    assert mark(b, RUN_A, LINE, data=lifted).status_code == 200
    assert mark(b, RUN_A, THIRD_LINE, data={**FAVOURITE, "lift_needed": None, "lift_no_zone": None}).status_code == 200
    listed = {f["line"]: f["data"] for f in b.get("/api/favourites").json()["favourites"]}
    assert listed == {OTHER_LINE: FAVOURITE, LINE: lifted, THIRD_LINE: FAVOURITE}
    assert mark(b, RUN_A, LINE, on=False).status_code == 200 and mark(b, RUN_A, THIRD_LINE, on=False).status_code == 200
    assert admin.post(f"/api/runs/{RUN_A}/demo", json={"demo": False}).status_code == 200
    assert b.get("/api/favourites").json() == {"favourites": [], "folders": []}  # no longer a run b may open
    assert [f["line"] for f in a.get("/api/favourites").json()["favourites"]] == [LINE]

    monkeypatch.setattr(jb, "FAVOURITES_MAX", 1)
    refused = mark(a, RUN_A, OTHER_LINE)
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "favourites_max"
    assert mark(a, RUN_A, LINE).status_code == 200  # marked already: no new row
    log = audit.Audit(str(tmp_path)).entries()
    assert {"line": LINE, "favourite": True} in [e["detail"] for e in log if e["action"] == "favourite"
                                                 and e["user_id"] == ids["a"] and e["target"] == RUN_A]
    assert any(e["action"] == "refused" and "favourite" in e["detail"]["reason"] for e in log)

    assert a.delete(f"/api/runs/{RUN_A}").status_code == 200
    assert jobs.favourites(ids["a"]) == [] and jobs.favourites(ids["b"]) == []


def test_favourite_folders(run_people, tmp_path, monkeypatch):
    """Folders of favourites (as a browser's bookmarks): nested, a user's own (another's answers 404),
    renamed and moved (never into themselves, at most FOLDER_DEPTH_MAX deep), deleted with the folders
    and favourites in them; a favourite is marked into a folder and moved, marking it again keeps its
    folder; names are checked, a user has at most FOLDERS_MAX; the audit log records them."""
    import audit
    import jobs as jb
    a, b, ids = run_people["a"], run_people["b"], run_people["ids"]
    add = lambda client, name, parent=None: client.post("/api/favourites/folders",  # noqa: E731
                                                        json={"name": name, "parent": parent})
    folders = lambda client: {f["name"]: f for f in client.get("/api/favourites").json()["folders"]}  # noqa: E731
    trips = add(a, "  Trips ").json()["id"]
    tatras = add(a, "Tatras", trips).json()["id"]
    later = add(a, "Later").json()["id"]
    assert {n: f["parent_id"] for n, f in folders(a).items()} == {"Trips": None, "Tatras": trips, "Later": None}
    assert folders(b) == {} and add(b, "Mine", trips).status_code == 404
    for name in ("", "   ", "x" * (jb.FOLDER_NAME_MAX + 1), "a\nb", 5, None):
        assert add(a, name).status_code == 400, name
    assert a.post("/api/favourites/folders", json={"name": "X", "parent": True}).status_code == 400
    assert a.post("/api/favourites/folders", json={"name": "X", "parent": "1"}).status_code == 400

    # Marked into a folder, again keeps it, moved; another user's folder is not found
    body = {"line": LINE, "favourite": True, "data": FAVOURITE, "folder": tatras}
    assert a.post(f"/api/runs/{RUN_A}/favourites", json=body).status_code == 200
    assert a.post(f"/api/runs/{RUN_A}/favourites", json={**body, "folder": later}).status_code == 200
    run_favourites = a.get(f"/api/runs/{RUN_A}/favourites").json()
    assert run_favourites["in"] == {LINE: tatras} and len(run_favourites["folders"]) == 3
    assert a.post(f"/api/runs/{RUN_A}/favourites", json={**body, "line": OTHER_LINE, "folder": 999}).status_code == 404
    move = lambda client, line, folder: client.post(f"/api/runs/{RUN_A}/favourites/folder",  # noqa: E731
                                                    json={"line": line, "folder": folder})
    assert move(a, LINE, later).status_code == 200 and jb.Jobs(str(tmp_path)).favourites(ids["a"])[0]["folder_id"] == later
    assert move(a, LINE, None).status_code == 200 and move(a, LINE, tatras).status_code == 200
    assert move(a, OTHER_LINE, None).status_code == 404 and move(a, LINE, 999).status_code == 404
    assert move(b, LINE, None).status_code == 404  # not b's run
    assert move(a, "1,2,3", None).status_code == 400

    # Renamed and moved; never into itself or deeper than the limit
    change = lambda client, folder, body: client.post(f"/api/favourites/folders/{folder}", json=body)  # noqa: E731
    assert change(a, tatras, {"name": "High Tatras"}).status_code == 200
    assert change(a, trips, {"parent": tatras}).status_code == 400 and change(a, trips, {"parent": trips}).status_code == 400
    assert change(a, tatras, {"parent": later}).status_code == 200 and folders(a)["High Tatras"]["parent_id"] == later
    assert change(a, tatras, {"parent": None}).status_code == 200 and folders(a)["High Tatras"]["parent_id"] is None
    assert change(a, tatras, {}).status_code == 400 and change(b, tatras, {"name": "B"}).status_code == 404
    deep = later
    for k in range(jb.FOLDER_DEPTH_MAX - 1):
        deep = add(a, f"level {k + 2}", deep).json()["id"]
    assert add(a, "too deep", deep).status_code == 400
    assert change(a, tatras, {"parent": deep}).status_code == 400  # depth 8 + 1

    # Deleted with what is in it
    assert change(a, tatras, {"parent": later}).status_code == 200
    assert b.delete(f"/api/favourites/folders/{later}").status_code == 404
    gone = a.delete(f"/api/favourites/folders/{later}")
    assert gone.json() == {"folders": jb.FOLDER_DEPTH_MAX + 1, "favourites": 1}, gone.text
    assert set(folders(a)) == {"Trips"} and a.get("/api/favourites").json()["favourites"] == []
    assert a.delete(f"/api/favourites/folders/{later}").status_code == 404

    monkeypatch.setattr(jb, "FOLDERS_MAX", 1)
    refused = add(a, "One more")
    assert refused.status_code == 409 and refused.json()["detail"] == {
        "message": "Folders: at most 1. Delete some first.", "code": "folders_max", "params": {"max": 1}}
    log = [e for e in audit.Audit(str(tmp_path)).entries(ids["a"]) if e["action"] == "favourite_folder"]
    assert [e["detail"]["do"] for e in log].count("add") == 3 + jb.FOLDER_DEPTH_MAX - 1
    assert {"do": "delete", "folders": jb.FOLDER_DEPTH_MAX + 1, "favourites": 1} in [e["detail"] for e in log]
    assert not any("name" in e["detail"] for e in log)  # the names stay out of the log


def test_rigs(run_people, tmp_path):
    """Saved rigs (the Basic form's): a user's own (another's answers 404, without a session 401, a
    pending account 403), listed by id with the most one may keep, made, renamed, changed and deleted;
    names and values are checked (the bounds with SearchParams' codes), a name once per user in any
    case; the 11th rig is refused (409 "rigs_max") with a "refused" row; the audit log records "rig" with
    what was done and no name or value; no answer of an error holds a name."""
    import audit
    import jobs as jb
    a, b, ids = run_people["a"], run_people["b"], run_people["ids"]
    assert a.get("/api/rigs").json() == {"rigs": [], "max": jb.RIGS_MAX}
    made = a.post("/api/rigs", json={"name": "  Gozo   heavy ", "values": RIG})
    assert made.status_code == 200, made.text
    first = made.json()["id"]
    light = {**RIG, "end_zone": 0, "anchor_lift": 2}
    second = a.post("/api/rigs", json={"name": "Light", "values": light}).json()["id"]
    assert a.get("/api/rigs").json() == {"rigs": [{"id": first, "name": "Gozo heavy", "values": RIG},
                                                  {"id": second, "name": "Light", "values": light}],
                                         "max": jb.RIGS_MAX}
    assert b.get("/api/rigs").json()["rigs"] == []
    assert b.post("/api/rigs", json={"name": "Light", "values": RIG}).status_code == 200  # b's own name

    taken = a.post("/api/rigs", json={"name": "LIGHT", "values": RIG})
    assert taken.status_code == 400 and taken.json()["detail"] == {
        "message": "You already have a rig of that name.", "code": "rig_name_taken", "params": {}}
    for name in ("", "  ", "x" * (jb.RIG_NAME_MAX + 1), "a\nb", 5, None):
        wrong = a.post("/api/rigs", json={"name": name, "values": RIG})
        assert wrong.status_code == 400 and wrong.json()["detail"]["code"] == "rig_name", name
    for values, code in (({**RIG, "end_zone": 21}, "end_zone_range"), ({**RIG, "anchor_lift": 3.5}, "anchor_lift_range"),
                         ({**RIG, "pretension": 0}, "positive"), ({**RIG, "athlete_mass": -1}, "not_negative")):
        wrong = a.post("/api/rigs", json={"name": "Odd", "values": values})
        assert wrong.status_code == 400 and wrong.json()["detail"]["code"] == code, values
    for values in (None, {**RIG, "stretch": "5"}, {**RIG, "model": "sag"}, {k: v for k, v in RIG.items()
                                                                            if k != "fall_zone"}):
        assert a.post("/api/rigs", json={"name": "Odd", "values": values}).status_code == 400, values
    assert a.post("/api/rigs", json=["Odd", RIG]).status_code == 422  # (FastAPI's: the body is no object)
    # Within SearchParams' bounds but beyond the site's limits of a limited user (5 m, 2 m): refused as the search
    # refuses it, so no saved rig blocks every Basic search; a user without limits keeps SearchParams' bounds
    for values, words in (({**RIG, "end_zone": 10}, "No-fall zone at the ends: at most 5 m on this site."),
                          ({**RIG, "anchor_lift": 2.5}, "A-frame height: at most 2 m on this site.")):
        beyond = a.post("/api/rigs", json={"name": "Big", "values": values})
        assert beyond.status_code == 400 and beyond.json()["detail"]["code"] == "at_most", beyond.text
        assert beyond.json()["detail"]["message"] == words
        assert a.post(f"/api/rigs/{first}", json={"values": values}).json()["detail"]["code"] == "at_most"
    big = run_people["unlimited"].post("/api/rigs", json={"name": "Big", "values": {**RIG, "end_zone": 10,
                                                                                     "anchor_lift": 3}})
    assert big.status_code == 200, big.text

    change = lambda client, rig, body: client.post(f"/api/rigs/{rig}", json=body)  # noqa: E731
    assert change(a, second, {"name": "light"}).status_code == 200  # its own name in another case
    assert change(a, second, {"values": RIG}).status_code == 200
    assert change(a, first, {"name": "Rig 3", "values": light}).status_code == 200
    assert a.get("/api/rigs").json()["rigs"] == [{"id": first, "name": "Rig 3", "values": light},
                                                 {"id": second, "name": "light", "values": RIG}]
    assert change(a, first, {"name": "LIGHT"}).json()["detail"]["code"] == "rig_name_taken"
    assert change(a, first, {}).status_code == 400 and change(a, first, {"values": {**RIG, "end_zone": -1}}).status_code == 400
    assert change(a, first, {"name": "x\x00"}).status_code == 400
    missing = {"message": "This rig no longer exists.", "code": "rig_missing", "params": {}}
    for client, rig in ((b, first), (a, 999), (a, 2 ** 70)):
        answer = change(client, rig, {"name": "Mine"})
        assert answer.status_code == 404 and answer.json()["detail"] == missing, rig
        gone = client.delete(f"/api/rigs/{rig}")
        assert gone.status_code == 404 and gone.json()["detail"] == missing, rig
    assert change(a, "x", {"name": "Mine"}).status_code == 422
    assert run_people["anonymous"].get("/api/rigs").status_code == 401
    assert run_people["anonymous"].post("/api/rigs", json={"name": "X", "values": RIG}).status_code == 401
    assert run_people["pending"].get("/api/rigs").status_code == 403
    assert a.post("/api/rigs", json={"name": "X", "values": RIG}, headers={"x-findaline-token": "wrong"}).status_code == 403

    assert a.delete(f"/api/rigs/{second}").status_code == 200 and a.delete(f"/api/rigs/{second}").status_code == 404
    for k in range(jb.RIGS_MAX - 1):
        assert a.post("/api/rigs", json={"name": f"Rig {k + 4}", "values": RIG}).status_code == 200
    full = a.post("/api/rigs", json={"name": "One more", "values": RIG})
    assert full.status_code == 409 and full.json()["detail"] == {
        "message": f"You can keep {jb.RIGS_MAX} rigs. Delete one first.", "code": "rigs_max",
        "params": {"max": jb.RIGS_MAX}}
    assert len(a.get("/api/rigs").json()["rigs"]) == jb.RIGS_MAX

    log = audit.Audit(str(tmp_path)).entries(ids["a"])
    rigs = [e for e in log if e["action"] == "rig"]
    assert [e["detail"] for e in rigs] == [{"do": "add"}] * 2 + [{"do": "change"}] * 3 + [{"do": "delete"}] \
        + [{"do": "add"}] * (jb.RIGS_MAX - 1)
    assert rigs[0]["target"] == str(first)
    assert [e["detail"]["status"] for e in log if e["action"] == "refused"] == [409]
    everything = json.dumps(audit.Audit(str(tmp_path)).entries())
    for secret in ("Gozo", "Light", "light", "One more", "Rig 3", "end_zone", "70.0", "2.5"):
        assert secret not in everything, secret


def test_local_rigs(tmp_path, settings, account_settings, providers):
    """The local app: its one user's rigs (user_id NULL) through the same routes, with its token; when
    the data folder goes public they go to the first administrator."""
    with TestClient(web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False), base_url=LOCAL) as local:
        assert local.post("/api/rigs", json={"name": "My rig", "values": RIG}).status_code == 403  # without the token
        local.headers["x-findaline-token"] = TOKEN
        rig = local.post("/api/rigs", json={"name": "My rig", "values": RIG}).json()["id"]
        assert local.get("/api/rigs").json() == {"rigs": [{"id": rig, "name": "My rig", "values": RIG}], "max": 10}
        assert local.post(f"/api/rigs/{rig}", json={"name": "Mine"}).status_code == 200
        # The local app has no limits: SearchParams' bounds (0-20 m, 0-3 m)
        assert local.post(f"/api/rigs/{rig}", json={"values": {**RIG, "end_zone": 10, "anchor_lift": 3}}).status_code == 200
        wide = local.post(f"/api/rigs/{rig}", json={"values": {**RIG, "end_zone": 21}})
        assert wide.status_code == 400 and wide.json()["detail"]["code"] == "end_zone_range"
        assert local.post(f"/api/rigs/{rig}", json={"values": RIG}).status_code == 200
    _public_app(tmp_path, settings, account_settings, providers)  # adopts the runs, favourites and rigs
    admin = ac.Accounts(str(tmp_path), account_settings).first_admin()
    from jobs import Jobs
    assert [r["name"] for r in Jobs(str(tmp_path)).rigs(admin)] == ["Mine"] and Jobs(str(tmp_path)).rigs(None) == []


def test_problem_reports(run_people, tmp_path, monkeypatch):
    """Problem reports: signed-in users send them (category, text, the page's context; the server adds the
    User-Agent and leaves out a run the user may not open), within the report rate; administrators list
    them with names, mark them done and delete them; the audit log has no text."""
    import audit
    import jobs as jb
    _hold_rate_clock(monkeypatch)
    a, b, admin = run_people["a"], run_people["b"], run_people["admin"]
    ids = run_people["ids"]
    body = {"category": "water", "text": "  The lake is 3 m too high.\nSee the second line.  ",
            "context": {"page": "#run=x&line=1", "ui": "c", "run": RUN_A, "line": LINE, "viewport": "1280x800"}}
    sent = a.post("/api/reports", json=body, headers={"user-agent": "TestBrowser/1.0"})
    assert sent.status_code == 200, sent.text
    assert run_people["anonymous"].post("/api/reports", json=body).status_code == 401
    assert run_people["pending"].post("/api/reports", json=body).status_code == 403
    for wrong in ({**body, "category": "bugs"}, {**body, "text": " "}, {**body, "text": "x" * (jb.REPORT_TEXT_MAX + 1)},
                  {**body, "text": "a\x00b"}, {**body, "text": 5}, {"text": "no category"}):
        assert admin.post("/api/reports", json=wrong).status_code == 400, wrong  # (no rate for administrators)
    odd = b.post("/api/reports", json={**body, "context": {"run": RUN_A, "line": LINE, "ui": "d", "viewport": "big",
                                                             "page": "p\x01"}})  # not b's run, odd values ("d": a removed interface)
    assert odd.status_code == 200
    listed = admin.get("/api/admin/reports").json()["reports"]
    assert [r["user_id"] for r in listed] == [ids["b"], ids["a"]]
    first = listed[1]
    assert first["text"] == "The lake is 3 m too high.\nSee the second line." and first["status"] == "open"
    assert first["context"] == {"page": "#run=x&line=1", "ui": "c", "run": RUN_A, "line": LINE, "viewport": "1280x800",
                                "user_agent": "TestBrowser/1.0"}
    assert first["user_name"] == "a" and first["run_name"] == "A's run"
    assert set(listed[0]["context"]) == {"user_agent"} and listed[0]["run_name"] is None
    assert a.get("/api/admin/reports").status_code == 403
    assert a.post(f"/api/admin/reports/{first['id']}", json={"status": "done"}).status_code == 403
    assert admin.post(f"/api/admin/reports/{first['id']}", json={"status": "done"}).status_code == 200
    assert admin.post(f"/api/admin/reports/{first['id']}", json={"status": "gone"}).status_code == 400
    assert admin.post("/api/admin/reports/999", json={"status": "done"}).status_code == 404
    assert admin.get("/api/admin/reports").json()["reports"][1]["status"] == "done"
    assert admin.delete(f"/api/admin/reports/{listed[0]['id']}").status_code == 200
    assert admin.delete(f"/api/admin/reports/{listed[0]['id']}").status_code == 404
    assert len(admin.get("/api/admin/reports").json()["reports"]) == 1
    statuses = [a.post("/api/reports", json=body).status_code for _ in range(3)]
    assert statuses == [200, 200, 429]  # 3 a minute: one sent already
    log = [e for e in audit.Audit(str(tmp_path)).entries() if e["action"] == "report"]
    assert {e["detail"]["do"] for e in log} == {"add", "status", "delete"}
    assert not any("text" in e["detail"] or "lake" in json.dumps(e["detail"]) for e in log)
    privacy = run_people["anonymous"].get("/privacy").text
    assert "Problem reports" in privacy and web.WELCOME_COOKIE in privacy


def test_local_favourites(tmp_path, clip_run, settings, account_settings, providers):
    """The local app: its one user's favourites (user_id NULL), its token for the map; when the data
    folder goes public, they go to the first administrator with the runs."""
    copy_run(clip_run, tmp_path, RUN_A, "A's run")
    with TestClient(web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False), base_url=LOCAL) as local:
        assert local.get(f"/api/runs/{RUN_A}/favourites").json() == {"lines": [], "in": {}, "folders": [],
                                                                     "token": TOKEN}
        assert mark(local, RUN_A, LINE).status_code == 403  # without the token
        local.headers["x-findaline-token"] = TOKEN
        assert mark(local, RUN_A, LINE).status_code == 200
        listed = local.get("/api/favourites").json()["favourites"]
        assert [(f["run_id"], f["line"]) for f in listed] == [(RUN_A, LINE)]
    _public_app(tmp_path, settings, account_settings, providers)  # adopts the runs and the favourites
    admin = ac.Accounts(str(tmp_path), account_settings).first_admin()
    from jobs import Jobs
    assert [f["line"] for f in Jobs(str(tmp_path)).favourites(admin)] == [LINE]
    assert Jobs(str(tmp_path)).favourites(None) == []


def test_admin_tab(run_people, tmp_path):
    """The admin tab's requests are an administrator's only (a user without limits too gets 403): the
    server's state, the users (approve, block and unblock, without limits, end sessions; not other
    administrators), every run with its owner, the OSM extracts; nothing of it locally."""
    admin, a, b, pending, anonymous = (run_people[w] for w in ("admin", "a", "b", "pending", "anonymous"))
    ids = run_people["ids"]
    routes = [("get", "/api/admin/status"), ("get", "/api/admin/users"), ("get", "/api/admin/runs"),
              ("post", f"/api/admin/users/{ids['b']}"), ("post", f"/api/admin/users/{ids['b']}/revoke"),
              ("get", "/api/osm?lat=50&lon=19"), ("post", "/api/osm")]
    for who, code in (("a", 403), ("unlimited", 403), ("pending", 403), ("anonymous", 401)):
        for method, path in routes:
            kwargs = {"json": {"status": "approved"}} if method == "post" else {}
            assert getattr(run_people[who], method)(path, **kwargs).status_code == code, (who, path)
    status = admin.get("/api/admin/status").json()
    assert status["free_gb"] > 0 and status["queue"] == 0 and status["queue_max"] == 50 and status["workers"] == []
    listed = {u["name"]: u for u in admin.get("/api/admin/users").json()["users"]}
    assert listed["pending"]["status"] == "pending" and listed["admin"]["admin"] and listed["unlimited"]["unlimited"]
    assert listed["a"]["sessions"] >= 1 and "subject" in listed["a"]

    assert admin.post(f"/api/admin/users/{ids['pending']}", json={"status": "approved"}).status_code == 200
    assert pending.get("/api/jobs").status_code == 200
    assert admin.post(f"/api/admin/users/{ids['a']}", json={"status": "blocked"}).status_code == 200
    assert a.get("/api/jobs").status_code == 401  # blocking ended the sessions
    assert admin.post(f"/api/admin/users/{ids['a']}", json={"status": "approved"}).status_code == 200
    users = ac.Accounts(str(tmp_path), admin.app.state.account_settings)
    assert users.user(ids["a"]).status == "approved"
    assert admin.post(f"/api/admin/users/{ids['b']}", json={"unlimited": True}).status_code == 200
    assert users.user(ids["b"]).unlimited and not users.user(ids["b"]).admin
    assert "threads" in {f["name"] for f in b.get("/api/schema").json()["fields"]}  # at the next request
    assert admin.post(f"/api/admin/users/{ids['b']}", json={"unlimited": False}).status_code == 200
    assert admin.post(f"/api/admin/users/{ids['b']}", json={"status": "admin"}).status_code == 400
    assert admin.post(f"/api/admin/users/{ids['admin']}", json={"status": "blocked"}).status_code == 400
    assert admin.post("/api/admin/users/9999", json={"status": "blocked"}).status_code == 404
    assert admin.post(f"/api/admin/users/{ids['b']}/revoke").status_code == 200
    assert b.get("/api/jobs").status_code == 401

    runs = {r["run_id"]: r for r in admin.get("/api/admin/runs").json()["runs"]}
    assert set(runs) == {RUN_A, RUN_B, RUN_OLD} and runs[RUN_A]["user_id"] == ids["a"]
    assert runs[RUN_A]["name"] == "A's run" and runs[RUN_A]["visibility"] == "private"
    assert admin.post(f"/api/runs/{RUN_A}/demo", json={"demo": True}).status_code == 200
    assert {r["run_id"]: r for r in admin.get("/api/admin/runs").json()["runs"]}[RUN_A]["visibility"] == "demo"
    assert anonymous.get(f"/runs/{RUN_A}/map.html").status_code == 200
    with TestClient(web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False), base_url=LOCAL) as local:
        assert local.get("/api/admin/users").status_code == 404 and local.get("/api/admin/status").status_code == 404


def test_audit_log(run_people, tmp_path, providers):
    """The audit log (audit.sqlite) records sign-ups and sign-ins, searches and cancels, share links,
    deletions, the demo flag, administrators' actions and refusals by a limit (the web server's and
    the worker's), with user ids and no IP addresses; the worker's housekeeping deletes the events
    older than 90 days; the local app keeps none."""
    import sqlite3

    import audit
    from jobs import Jobs, QuotaExceeded, Scheduler
    a, admin = run_people["a"], run_people["admin"]
    ids = run_people["ids"]
    request = {"params": {"lat": 50.1, "lon": 19.7, "radius": 100}, "geometry": None}
    visitor = TestClient(a.app, base_url=URL)
    assert sign_in(visitor, providers, {"id": 77, "login": "newcomer"}).status_code == 303
    assert sign_in(visitor, providers, {"id": 77, "login": "newcomer"}).status_code == 303
    job = a.post("/api/jobs", json=request).json()["id"]
    a.post("/api/jobs", json={**request, "params": {**request["params"], "radius": 101}})  # another search
    assert a.post("/api/jobs", json=request).status_code == 429  # at most two at once
    assert admin.delete(f"/api/jobs/{job}").status_code == 200
    a.post(f"/api/runs/{RUN_A}/share")
    a.post(f"/api/runs/{RUN_A}/share")
    a.delete(f"/api/runs/{RUN_A}/share")
    admin.post(f"/api/runs/{RUN_B}/demo", json={"demo": True})
    admin.post(f"/api/admin/users/{ids['pending']}", json={"status": "approved"})
    admin.post(f"/api/admin/users/{ids['b']}", json={"unlimited": True})
    admin.post(f"/api/admin/users/{ids['b']}/revoke")
    assert a.delete(f"/api/runs/{RUN_A}").status_code == 200
    jobs = Jobs(str(tmp_path), public=True)  # the worker's: a refusal of its quotas
    with pytest.raises(QuotaExceeded):
        jobs.use(ids["a"], "nominatim", 1, 0.5)
    a.post("/logout")

    log = audit.Audit(str(tmp_path)).entries()
    actions = [(e["action"], e["user_id"]) for e in log]
    for expected in [("sign_up", None), ("sign_in", None), ("job_add", ids["a"]), ("refused", ids["a"]),
                     ("job_cancel", ids["admin"]), ("share_create", ids["a"]), ("share_renew", ids["a"]),
                     ("share_revoke", ids["a"]), ("run_demo", ids["admin"]), ("user_status", ids["admin"]),
                     ("user_unlimited", ids["admin"]), ("user_revoke", ids["admin"]), ("run_delete", ids["a"]),
                     ("sign_out", ids["a"])]:
        assert any(action == expected[0] and (expected[1] is None or user == expected[1])
                   for action, user in actions), expected
    by_action = {e["action"]: e for e in log}
    assert by_action["sign_up"]["detail"] == {"provider": "github", "status": "pending"}
    assert by_action["job_cancel"]["detail"] == {"owner": ids["a"]} and by_action["job_cancel"]["target"] == job
    assert by_action["user_status"]["target"] == str(ids["pending"])
    refusals = [e["detail"]["reason"] for e in log if e["action"] == "refused"]
    assert any("at most 2" in r for r in refusals) and any("Nominatim" in r for r in refusals)
    text = json.dumps(log)
    assert "testclient" not in text and "127.0.0.1" not in text  # no addresses
    assert "ip" not in {c[1] for c in sqlite3.connect(tmp_path / "audit.sqlite").execute("PRAGMA table_info(audit)")}

    db = sqlite3.connect(tmp_path / "audit.sqlite")
    db.execute("INSERT INTO audit (at, action) VALUES ('2020-01-01T00:00:00+00:00', 'sign_in')")
    db.commit()
    db.close()
    count = len(audit.Audit(str(tmp_path)).entries())
    Scheduler(jobs).housekeeping()
    assert len(audit.Audit(str(tmp_path)).entries()) == count - 1
    local_dir = tmp_path / "local"
    local_dir.mkdir()
    with TestClient(web.create_app(str(local_dir), token=TOKEN, start_scheduler=False), base_url=LOCAL) as local:
        local.post("/api/jobs", json=request, headers={"x-findaline-token": TOKEN})
    assert not (local_dir / "audit.sqlite").exists()


def test_privacy_and_about_pages(run_people):
    """The privacy and about pages: for anyone, server-rendered (no script, no inline style), linked
    from the anonymous page and the app; privacy states what is stored, for how long, that
    administrators open private runs and that orthophoto tiles are open, with the contact; about
    names every source's credits and OpenStreetMap. They and the sign-in page show the app's logo
    (dist/logo.svg, the name as text for screen readers) and link its favicon."""
    import sources as src
    anonymous, a = run_people["anonymous"], run_people["a"]
    privacy = anonymous.get("/privacy")
    about = anonymous.get("/about")
    for page in (privacy, about):
        assert page.status_code == 200 and "<script" not in page.text and "style=" not in page.text
        assert "<style" not in page.text and "admin@example.org" in page.text
    text = privacy.text
    for fact in ("display name", "SHA-256", "30 days", "7 days", "90 days", "Audit log", "open every run",
                 "orthophoto tiles", "stores none", "No third-party analytics", "statistics of the site&#x27;s "
                 "operation without personal data", "its area in km², its outline and the country it lies in",
                 "Server logs", "Messages of the application and errors of the web server, without IP addresses",
                 "Deleted after 30 days; Docker&#x27;s own copy is overwritten once it reaches 50 MB",
                 "or the number of searches per area of about 25 km",
                 "Your totals of searched area are counted from these", "the country of your browser&#x27;s time "
                 "zone (only the country, e.g. PL)", "shown in your account menu"):
        assert fact in text, fact
    # the saved rigs (the user's approved wording, docs/line-volume/spec-search.md 1.4)
    assert "<dt>Rigs</dt><dd>" + web.html.escape(
        "The rigs you save for your searches: the name you give each and its values (no-fall zone, A-frame height, "
        "leash fall space, pretension, webbing stretch and weight, athlete mass); at most 10. Why: to fill your "
        "searches with them. Kept until you delete them.") + "</dd>" in text
    assert "rigs saved, changed and deleted (not their names or values)" in text
    # the project's data server (the user's approved wording, docs/mirror-hosting/spec.md section 7), always shown
    assert "<dt>Elevation data from the project&#x27;s data server</dt><dd>" + web.html.escape(
        "The elevation data of some regions come from a data server run by the project. This site's server asks it "
        "for them; your browser and your address never reach it.") + "</dd>" in text
    # a removed search (the user's approved wording, 2026-11-17)
    assert web.html.escape(
        "the search itself is kept: in your list until you remove it (a cancelled search) or delete its run, then "
        "marked removed with the time. A removed search still counts toward your searches of the day, the area "
        "searched and the site's statistics, and administrators can still see it.") in text
    assert "searches started, cancelled and removed" in text
    assert "stays in your queue" not in text and "searches started and cancelled" not in text
    # renaming a run (the user's approved wording, 2026-11-23)
    assert "parameters, the place&#x27;s name from OpenStreetMap or the name you give) and their size." in text
    assert "share links made, renewed and revoked, runs renamed (not their names) and deleted, exports" in text
    assert "deleted runs" not in text
    for source in src.SOURCES.values():
        for credit in source.credits:
            assert web.html.escape(credit.data) in about.text, credit.data
    # the 3D view (approved wording); Mapterhorn only while the ring is on (test_view3d_ring)
    assert web.html.escape(PRIVACY_3D) in text and "Mapterhorn" not in text and "Mapterhorn" not in about.text
    assert web.html.escape(SOFTWARE_3D) in about.text
    # a year of the run reads as such (no run here): LGLN's credit and orthophoto
    assert "© GeoBasis-DE/LGLN &lt;year of the run&gt;, Daten geändert" in about.text
    assert "LGLN (&lt;year of the run&gt;), CC BY 4.0" in about.text and src.YEAR not in about.text
    assert "OpenStreetMap contributors" in about.text and "ODbL" in about.text
    page = anonymous.get("/").text
    assert "href=\"/privacy\"" in page and "href=\"/about\"" in page
    for html in (privacy.text, about.text, page):
        assert web.LOGO_SVG.startswith("<svg") and web.LOGO_SVG in html and '>Find-a-Line</span>' in html
        assert '<link rel="icon" href="/app/favicon.svg" type="image/svg+xml">' in html
    favicon = anonymous.get("/app/favicon.svg")
    assert favicon.status_code == 200 and favicon.headers["content-type"].startswith("image/svg+xml")
    bundle = a.get("/app/app.js").text
    assert "/privacy" in bundle and "/about" in bundle
    # the licences of the bundled libraries: linked from about, open to anyone, named by every bundle
    assert f"href='/app/{web.THIRD_PARTY_LICENCES}'" in about.text
    licences = anonymous.get(f"/app/{web.THIRD_PARTY_LICENCES}")
    assert licences.status_code == 200 and licences.headers["content-type"].startswith("text/plain")
    assert " - preact@" in licences.text and " - leaflet@" in licences.text and " - typescript@" not in licences.text
    assert bundle.startswith(f"/*! Licences of the bundled libraries: {web.THIRD_PARTY_LICENCES} */")


def _edge(url: str, profile) -> str:
    """The DOM of a page after headless Edge ran its scripts (its own profile folder)."""
    import subprocess
    return subprocess.run(
        [EDGE, "--headless", "--disable-gpu", f"--user-data-dir={profile}", "--no-first-run",
         *edge_offline(), "--virtual-time-budget=60000", "--dump-dom", url],
        capture_output=True, text=True, encoding="utf-8", timeout=180).stdout


EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

APP_CHECK = """
(function () {
  const out = document.createElement("pre");
  out.id = "result";
  document.body.appendChild(out);
  const wait = (ok, then, tries = 100) => ok() ? then() : tries ? setTimeout(() => wait(ok, then, tries - 1), 100)
                                                    : (out.textContent = "timeout " + location.href + " " + document.body.className + " " + [...document.querySelectorAll("[class]")].slice(0, 12).map((e) => e.className).join(","));
  const panels = () => [...document.querySelectorAll(".c-admin .u-panel")];
  wait(() => document.querySelector(".c-home"), () => setTimeout(() => {  // after the shell's hash listener
    location.hash = "#account";
    wait(() => document.querySelector(".c-account"), () => {
      const result = {user: document.querySelector(".c-account-who").textContent,
        signout: !!document.querySelector(".c-signout"),
        links: [...document.querySelectorAll(".c-account-links .c-menu-item")].map((a) => a.textContent.trim())};
      const done = () => { out.textContent = JSON.stringify(result); };
      if (!result.links.includes("Admin")) return done();
      location.hash = "#admin";
      wait(() => panels().length && document.querySelector(".c-admin-row"), () => {
        result.sections = panels().map((p) => p.querySelector(".u-h").textContent);
        result.users = panels().find((p) => p.querySelector(".u-h").textContent.startsWith("Users"))
          .querySelectorAll(".c-admin-row").length;
        done();
      });
    });
  }, 300));
})();
"""

SHARE_CHECK = """
(function () {
  const out = document.createElement("pre");
  out.id = "result";
  document.body.appendChild(out);
  const named = (label) => [...document.querySelectorAll(".r-actions button")]
    .some((b) => b.textContent.trim() === label || b.getAttribute("aria-label") === label);
  setTimeout(() => {
    out.textContent = JSON.stringify({map: !!window.FINDALINE_MAP, runs: window.FINDALINE_RUNS === undefined,
      app: window.FINDALINE_APP, measure: named("Measure"), compare: named("Compare"), download: named("Download"),
      back: [...document.querySelectorAll(".c-back")].map((b) => b.getAttribute("aria-label") || b.textContent.trim()),
      lines: window.FINDALINE_RESULT ? window.FINDALINE_RESULT.model.shown.lines : 0});
  }, 3000);
})();
"""


@pytest.mark.skipif(not os.path.exists(EDGE), reason="needs Microsoft Edge")
def test_signed_in_app_and_shared_map_in_edge(tmp_path, clip_run, account_settings, monkeypatch, held):
    """Headless Edge signs in through a fake GitHub (its authorize page is a route of the test app,
    tokens and the user come from FakeProviders), gets the app with its user and no CSP violation;
    a share link opens the map without the list of runs, comparing, a way back or violations, with measuring (the
    user's D3 of 2026-11-26: profiles computed with the link's header, Measure too); a demo run's map for a visitor
    with measuring too (2026-11-30)."""
    import re

    from fastapi import Request
    from starlette.staticfiles import StaticFiles

    from jobs import Jobs
    from test_web import APP_STUBS, CSP_STUB, _violations
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import today_page
    port = held.port
    site = f"http://localhost:{port}"
    providers = FakeProviders(site)
    monkeypatch.setitem(ac.CLIENTS["github"].register, "authorize_url", f"{site}/test-provider/authorize")
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    (stubs / "app_stubs.js").write_text(APP_STUBS, encoding="utf-8")
    (stubs / "app_check.js").write_text(APP_CHECK, encoding="utf-8")
    (stubs / "csp_stub.js").write_text(today_page.SCRIPT + CSP_STUB, encoding="utf-8")  # today's page pinned
    (stubs / "share_check.js").write_text(SHARE_CHECK, encoding="utf-8")
    for name in ("SIGNIN_HTML", "PAGE_HTML"):  # the anonymous, privacy and about pages: count violations
        monkeypatch.setattr(web, name, getattr(web, name).replace(
            "</head>", '<script src="/test/csp_stub.js"></script></head>'))
    monkeypatch.setattr(web, "APP_HTML", web.APP_HTML.replace(
        '<script src="/app/app.js"></script>',
        '<script src="/test/app_stubs.js"></script><script src="/app/app.js"></script>'
        '<script src="/test/app_check.js"></script>'))

    data = tmp_path / "data"
    data.mkdir()
    (data / "cache" / "osm").mkdir(parents=True)  # the admin tab's OSM panel: no Geofabrik regions
    (data / "cache" / "osm" / "geofabrik-index.json").write_text(json.dumps({"features": []}))
    copy_run(clip_run, data, RUN_A, "A's run")
    map_html = data / "runs" / RUN_A / "map.html"
    map_html.write_text(map_html.read_text("utf-8").replace("<head>", '<head><script src="/test/csp_stub.js"></script>')
                        .replace("</body>", '<script src="/test/share_check.js"></script></body>'), "utf-8")
    user_id, _, _ = session_of(data, account_settings, "a")
    Jobs(str(data)).add_run(RUN_A, user_id, 1)
    token = "edge-share-token-" + "x" * 30
    Jobs(str(data)).set_share(RUN_A, ac.digest(token))

    settings = PublicSettings(public_url=site, trusted_proxy="127.0.0.1", contact="admin@example.org")
    app = web.create_app(str(data), public=settings, accounts=account_settings, oauth_transport=providers.transport)

    signing_in = [{"id": 11, "login": "a"}]  # who agrees at the fake provider

    @app.get("/test-provider/authorize")
    def authorize(request: Request):  # the provider's page: the user agrees at once
        from fastapi.responses import RedirectResponse
        return RedirectResponse(providers.authorize(str(request.url), signing_in[0]), 302)
    app.mount("/test", StaticFiles(directory=str(stubs)))
    held.start(app)
    try:
        dom = _edge(f"{site}/login/github?next=/", tmp_path / "edge")  # C, the default
        result = json.loads(re.search(r'<pre id="result">(.*?)</pre>', dom, re.S).group(1).replace("&quot;", '"'))
        assert result["user"] and result["user"].startswith("a") and result["signout"], result
        assert "Admin" not in result["links"] and "OpenStreetMap extracts" not in result["links"], result
        assert _violations(dom) == []
        signing_in[0] = {"id": 1, "login": "admin"}  # FINDALINE_ADMINS: the admin page
        dom = _edge(f"{site}/login/github?next=/", tmp_path / "edge-admin")
        result = json.loads(re.search(r'<pre id="result">(.*?)</pre>', dom, re.S).group(1).replace("&quot;", '"'))
        assert {"Admin", "OpenStreetMap extracts"} <= set(result["links"]), result
        assert {"Server", "All searches", "Runs", "OpenStreetMap extracts"} <= set(result["sections"]), result
        assert any(s.startswith("Users") for s in result["sections"]), result
        assert result["users"] >= 2 and _violations(dom) == []
        dom = _edge(f"{site}/s/{token}/map.html", tmp_path / "edge-anonymous")
        result = json.loads(re.search(r'<pre id="result">(.*?)</pre>', dom, re.S).group(1).replace("&quot;", '"'))
        assert result["map"] and result["runs"] and result["app"] == {"profiles": True, "favourites": False}, result
        # No Download: the run has a store, and a share link's page cannot ask for an export (store U9)
        assert result["measure"] and not result["compare"] and not result["download"], result
        assert result["back"] == [] and result["lines"] > 0, result
        assert _violations(dom) == []
        Jobs(str(data)).set_visibility(RUN_A, "demo")  # a demo: the anonymous page and the map
        dom = _edge(f"{site}/", tmp_path / "edge-visitor")
        assert f"/runs/{RUN_A}/map.html" in dom and _violations(dom) == []
        dom = _edge(f"{site}/privacy", tmp_path / "edge-visitor")
        assert "What this site stores" in dom and _violations(dom) == []
        dom = _edge(f"{site}/runs/{RUN_A}/map.html", tmp_path / "edge-visitor")
        result = json.loads(re.search(r'<pre id="result">(.*?)</pre>', dom, re.S).group(1).replace("&quot;", '"'))
        assert result["map"] and result["app"] == {"profiles": True, "favourites": False, "view3d": True}, result
        # a demo run's visitor measures as a share link's visitor does (2026-11-30)
        assert result["measure"] and not result["compare"] and result["back"] == ["Find-a-Line"], result
        assert not result["download"], result  # a visitor who is not signed in: no export either
        assert result["lines"] > 0 and _violations(dom) == []
    finally:
        held.close()


def test_jobs_database_gets_owners(tmp_path):
    """A jobs.sqlite of version 4 gets the owners' column (its jobs: NULL, the local app's, which an
    administrator sees on the public site); a tiled search resumes only for the same owner, and
    without one (locally) its key is that of before."""
    import sqlite3

    import cache
    import jobs as jb
    import search
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    cache.migrate(db, jb.MIGRATIONS[:4])
    db.execute("INSERT INTO jobs (id, created, status, request, title) VALUES ('old', '2026-10-01T10:00:00', "
               "'done', '{}', 'Old job')")
    db.commit()
    db.close()
    jobs = jb.Jobs(str(tmp_path))
    assert jobs.get("old")["user_id"] is None and [j["id"] for j in jobs.all()] == ["old"]
    assert jobs.all(7) == []
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(jb.MIGRATIONS) >= 5
    db.close()

    from settings import Limits
    plan = _plan(tmp_path, Limits(), northing=254608, easting=553966, radius=150)
    import hashlib as hl
    # the formula of before the elevation band, the end zone, the square rule and the access mark (their fields
    # unset, 0 or off are left out, so tiled runs resume)
    p = plan.params.model_dump(exclude={"name", "update", "no_html", "ortho", "ortho_detail", "threads",
                                        "opentopo_key", "tile_size", "group_distance", "group_by",
                                        "min_elevation", "max_elevation", "end_zone", "anchor_lift",
                                        "same_line_square", "access"})
    p["fall_zone"] = 3  # the default until 2026-11-14, which the hash of a formula search keeps
    before = hl.sha1(json.dumps({"params": p, "source": plan.source.id, "resolution": plan.resolution},
                                sort_keys=True).encode()).hexdigest()[:16]
    assert search._search_hash(plan) == before
    params = plan.params
    for name, value in (("min_elevation", 800.0), ("max_elevation", 800.0), ("end_zone", 5.0), ("anchor_lift", 2.0),
                        ("same_line_square", 5.0), ("access", True)):
        plan.params = params.model_copy(update={name: value})
        assert search._search_hash(plan) != before
    plan.params = params
    plan.owner = 7
    assert search._search_hash(plan) != before


def test_databases_get_the_tiers_and_usage(tmp_path, account_settings):
    """accounts.sqlite of version 1 gets users.unlimited (its users: with limits), jobs.sqlite of
    version 6 the jobs' and quick tasks' tier and the table usage (its jobs: with limits)."""
    import sqlite3

    import cache
    import jobs as jb
    db = sqlite3.connect(tmp_path / "accounts.sqlite")
    cache.migrate(db, ac.MIGRATIONS[:1])
    db.execute("INSERT INTO users (provider, subject, name, status) VALUES ('github', '11', 'a', 'approved')")
    db.commit()
    db.close()
    users = ac.Accounts(str(tmp_path), account_settings)
    user = users.users()[0]
    assert user.name == "a" and not user.unlimited and user.limited
    users.set_unlimited(user.id, True)
    assert not users.user(user.id).limited and not users.user(user.id).admin
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    cache.migrate(db, jb.MIGRATIONS[:6])
    db.execute("INSERT INTO jobs (id, created, status, request, title, user_id) VALUES ('old', "
               "'2026-10-01T10:00:00', 'queued', '{}', 'Old job', 11)")
    db.commit()
    db.close()
    jobs = jb.Jobs(str(tmp_path))
    assert jobs.get("old")["unlimited"] == 0
    jobs.use(11, "km2", 3, None)
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(jb.MIGRATIONS) >= 7
    assert db.execute("SELECT amount FROM usage").fetchall() == [(3.0,)]
    db.close()


def test_jobs_database_gets_favourites(tmp_path):
    """jobs.sqlite of version 7 gets the table of favourite lines, its jobs and runs stay; a line is a
    favourite of a user once, of the local user (NULL) too."""
    import sqlite3

    import cache
    import jobs as jb
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    cache.migrate(db, jb.MIGRATIONS[:7])
    db.execute("INSERT INTO runs (run_id, user_id) VALUES ('old', 11)")
    db.commit()
    db.close()
    jobs = jb.Jobs(str(tmp_path))
    assert jobs.run("old")["user_id"] == 11
    for user in (11, 11, None, None):
        jobs.set_favourite(user, "old", "1,2,3,4", {"len": 1})
    assert [f["data"] for f in jobs.favourites(11)] == [{"len": 1}] and len(jobs.favourites(None)) == 1
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(jb.MIGRATIONS) >= 8
    db.close()


def test_jobs_database_gets_folders(tmp_path):
    """jobs.sqlite of version 8 gets the folders of favourites; its favourites stay, at the top level; the
    local user's folders go to the first administrator with its favourites (adopt_runs)."""
    import sqlite3

    import cache
    import jobs as jb
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    cache.migrate(db, jb.MIGRATIONS[:8])
    db.execute("INSERT INTO favourites (user_id, run_id, line, data, created) VALUES (NULL, 'old', '1,2,3,4', '{}', '')")
    db.commit()
    db.close()
    jobs = jb.Jobs(str(tmp_path))
    assert [(f["line"], f["folder_id"]) for f in jobs.favourites(None)] == [("1,2,3,4", None)]
    folder = jobs.add_folder(None, "Local")
    jobs.move_favourite(None, "old", "1,2,3,4", folder)
    jobs.adopt_runs(str(tmp_path / "runs"), 7)
    assert [f["name"] for f in jobs.folders(7)] == ["Local"] and jobs.favourites(7)[0]["folder_id"] == folder
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(jb.MIGRATIONS) >= 9
    db.close()


RIG = {"pretension": 2.5, "stretch": 5.0, "webbing_weight": 70.0, "athlete_mass": 80.0, "fall_zone": 6.0,
       "end_zone": 5.0, "anchor_lift": 0.0}  # the Basic form's starting rig


def test_jobs_database_gets_removed_column(tmp_path):
    """jobs.sqlite of version 18 gets migration 19: the column removed_at, NULL for every job (nothing else is
    written). A finished job whose run is gone (no run.json in runs/) is told at listing: the owner's list leaves
    it out, everyone's marks it run_gone; its run folder away and back brings it back; a job whose run is there,
    a cancelled, a failed one (its run_id as it may be) and one without a run are listed as they are."""
    import shutil
    import sqlite3

    import cache
    import jobs as jb
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    cache.migrate(db, jb.MIGRATIONS[:18])
    rows = [("kept", "done", "here"), ("gone", "done", "deleted"), ("cancelled", "cancelled", None),
            ("failed", "failed", "deleted"), ("norun", "done", None)]
    for job_id, status, run_id in rows:
        db.execute("INSERT INTO jobs (id, created, status, request, title, run_id, user_id) "
                   "VALUES (?, '', ?, '{}', ?, ?, 3)", (job_id, status, job_id, run_id))
    db.commit()
    db.close()
    (tmp_path / "runs" / "here").mkdir(parents=True)
    (tmp_path / "runs" / "here" / "run.json").write_text("{}")
    (tmp_path / "runs" / "deleted").mkdir()  # a folder without run.json is no run
    jobs = jb.Jobs(str(tmp_path))
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(jb.MIGRATIONS) >= 19
    assert db.execute("SELECT COUNT(*) FROM jobs WHERE removed_at IS NOT NULL").fetchone()[0] == 0
    db.close()
    marks = lambda: {j["id"]: (bool(j["removed_at"]), j["run_gone"]) for j in jobs.all()}  # noqa: E731
    assert marks() == {"kept": (False, False), "gone": (False, True), "cancelled": (False, False),
                       "failed": (False, False), "norun": (False, False)}
    assert {j["id"] for j in jobs.all(3)} == {"kept", "cancelled", "failed", "norun"}

    # the run's folder away (moved, half copied) and back: its job leaves the owner's list and comes back
    shutil.move(tmp_path / "runs" / "here", tmp_path / "aside")
    assert {j["id"] for j in jobs.all(3)} == {"cancelled", "failed", "norun"} and marks()["kept"] == (False, True)
    shutil.move(tmp_path / "aside", tmp_path / "runs" / "here")
    assert {j["id"] for j in jobs.all(3)} == {"kept", "cancelled", "failed", "norun"} and marks()["kept"] == (False,
                                                                                                         False)


def test_jobs_database_gets_rigs(tmp_path):
    """jobs.sqlite of version 17 gets the table of saved rigs (migration 18, an empty table); its jobs,
    runs, favourites and folders stay. A rig's name is once per user compared casefolded (the local
    user's, NULL, too), at most RIGS_MAX per user."""
    import sqlite3

    import cache
    import jobs as jb
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    cache.migrate(db, jb.MIGRATIONS[:17])
    db.execute("INSERT INTO jobs (id, created, status, request, title, user_id) "
               "VALUES ('old', '', 'done', '{\"params\": {}}', 'Old', 3)")
    db.execute("INSERT INTO runs (run_id, user_id) VALUES ('run', 3)")
    db.execute("INSERT INTO favourite_folders (id, user_id, name) VALUES (5, 3, 'Trips')")
    db.execute("INSERT INTO favourites (user_id, run_id, line, data, created, folder_id) "
               "VALUES (3, 'run', '1,2,3,4', '{}', '', 5)")
    db.commit()
    db.close()
    jobs = jb.Jobs(str(tmp_path))
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(jb.MIGRATIONS) >= 18
    assert db.execute("SELECT COUNT(*) FROM rigs").fetchone()[0] == 0
    db.close()
    assert [(j["id"], j["title"], j["user_id"]) for j in jobs.all()] == [("old", "Old", 3)]
    assert json.loads(jobs.get("old")["request"]) == {"params": {}}
    assert jobs.run("run")["user_id"] == 3 and jobs.favourites(3)[0]["folder_id"] == 5
    assert [f["name"] for f in jobs.folders(3)] == ["Trips"]

    for user in (3, None):
        first = jobs.add_rig(user, "My rig", RIG)
        with pytest.raises(jb.UserError) as taken:
            jobs.add_rig(user, "MY RIG", RIG)
        assert taken.value.code == "rig_name_taken"
        second = jobs.add_rig(user, "Rig 2", {**RIG, "end_zone": 0.0})
        assert jobs.rigs(user) == [{"id": first, "name": "My rig", "values": RIG},
                                   {"id": second, "name": "Rig 2", "values": {**RIG, "end_zone": 0.0}}]
        jobs.change_rig(user, second, name="rig 2")  # its own name in another case
        with pytest.raises(jb.UserError):
            jobs.change_rig(user, second, name="my RIG")
        jobs.change_rig(user, second, values=RIG)
        assert jobs.rigs(user)[1] == {"id": second, "name": "rig 2", "values": RIG}
        jobs.delete_rig(user, second)
        assert [r["id"] for r in jobs.rigs(user)] == [first]
    assert jobs.add_rig(4, "My rig", RIG)  # another user's name
    for wrong in ((4, first), (None, 999)):
        with pytest.raises(KeyError):
            jobs.change_rig(*wrong, name="x")
        with pytest.raises(KeyError):
            jobs.delete_rig(*wrong)
    for k in range(jb.RIGS_MAX - 1):
        jobs.add_rig(3, f"Rig {k + 2}", RIG)
    with pytest.raises(jb.QuotaExceeded) as full:
        jobs.add_rig(3, "One more", RIG)
    assert (full.value.status, full.value.code, full.value.params) == (409, "rigs_max", {"max": jb.RIGS_MAX})
    assert len(jobs.rigs(3)) == jb.RIGS_MAX


def test_rig_names():
    """A rig's name: whitespace collapsed and stripped, 1 to RIG_NAME_MAX characters, no control
    characters; the error never holds the name."""
    import jobs as jb
    assert jb.rig_name("  My    rig ") == "My rig" and jb.rig_name("x" * jb.RIG_NAME_MAX) == "x" * jb.RIG_NAME_MAX
    assert jb.rig_name("Łódź rig") == "Łódź rig"
    for wrong in ("", "   ", "x" * (jb.RIG_NAME_MAX + 1), "a\nb", "a\tb", "a\x00b", "a\x85b", 5, None, ["a"]):
        with pytest.raises(jb.UserError) as error:
            jb.rig_name(wrong)
        assert error.value.code == "rig_name" and error.value.params == {"max": jb.RIG_NAME_MAX}
        assert "a\nb" not in str(error.value)


def test_rig_names_composed_and_decomposed(tmp_path):
    """A name spelt with composed letters (NFC) and one spelt with decomposed ones (a letter and a combining
    mark: NFD) are one name: stored composed, taken once per user in either spelling and in any case."""
    import unicodedata

    import jobs as jb
    composed, decomposed = "Łódź rig", unicodedata.normalize("NFD", "Łódź rig")
    assert composed != decomposed and len(decomposed) > len(composed)
    assert jb.rig_name(decomposed) == composed and jb.rig_key(jb.rig_name(decomposed)) == jb.rig_key(composed)
    jobs = jb.Jobs(str(tmp_path))
    first = jobs.add_rig(None, jb.rig_name(decomposed), RIG)
    assert [r["name"] for r in jobs.rigs(None)] == [composed]
    for taken in (composed, unicodedata.normalize("NFD", "ŁÓDŹ RIG"), "łódź  RIG"):
        with pytest.raises(jb.UserError) as error:
            jobs.add_rig(None, jb.rig_name(taken), RIG)
        assert error.value.code == "rig_name_taken", taken
    other = jobs.add_rig(None, "Other", RIG)
    with pytest.raises(jb.UserError):
        jobs.change_rig(None, other, jb.rig_name(unicodedata.normalize("NFD", "łódź rig")))
    jobs.change_rig(None, first, jb.rig_name(unicodedata.normalize("NFD", "ŁÓDŹ rig")))  # its own name, recased
    assert [r["name"] for r in jobs.rigs(None)] == ["ŁÓDŹ rig", "Other"]


def test_a_deleted_rigs_id_is_never_given_again(tmp_path):
    """A deleted rig's id (the highest one) is not given to the next rig of anyone (AUTOINCREMENT): a browser that
    keeps it as the rig in use (findaline.rig) falls back to the first rig instead of finding another one."""
    import jobs as jb
    jobs = jb.Jobs(str(tmp_path))
    first = jobs.add_rig(None, "A", RIG)
    second = jobs.add_rig(None, "B", RIG)
    jobs.delete_rig(None, second)
    third = jobs.add_rig(None, "C", RIG)
    other = jobs.add_rig(4, "D", RIG)
    assert first < second < third < other, (first, second, third, other)
    assert [r["id"] for r in jobs.rigs(None)] == [first, third]


def test_adopt_runs_gives_rigs(tmp_path):
    """When the local app's data folder goes public, the first administrator gets the local user's rigs
    while it holds fewer than RIGS_MAX and none of the name (casefolded); the others stay the local
    user's."""
    import jobs as jb
    jobs = jb.Jobs(str(tmp_path))
    for k in range(jb.RIGS_MAX - 2):
        jobs.add_rig(7, f"Admin {k}", RIG)
    jobs.add_rig(7, "My rig", RIG)
    local = [jobs.add_rig(None, name, RIG) for name in ("MY RIG", "Light", "Heavy", "Spare")]
    jobs.adopt_runs(str(tmp_path / "runs"), 7)
    assert [r["name"] for r in jobs.rigs(7)][-1:] == ["Light"] and len(jobs.rigs(7)) == jb.RIGS_MAX
    assert [r["id"] for r in jobs.rigs(None)] == [local[0], local[2], local[3]]
    jobs.adopt_runs(str(tmp_path / "runs"), None)  # without an administrator nothing moves
    assert len(jobs.rigs(None)) == 3


def test_jobs_database_gets_reports(tmp_path):
    """jobs.sqlite of version 9 gets the table of problem reports; its favourites stay."""
    import sqlite3

    import cache
    import jobs as jb
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    cache.migrate(db, jb.MIGRATIONS[:9])
    db.execute("INSERT INTO favourites (user_id, run_id, line, data, created) VALUES (3, 'old', '1,2,3,4', '{}', '')")
    db.commit()
    db.close()
    jobs = jb.Jobs(str(tmp_path))
    assert len(jobs.favourites(3)) == 1
    report = jobs.add_report(3, "results", "none found", {"page": "#home"})
    assert [(r["id"], r["status"], r["context"]) for r in jobs.reports()] == [(report, "open", {"page": "#home"})]
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(jb.MIGRATIONS) >= 10
    db.close()


def test_jobs_database_gets_error_codes(tmp_path):
    """jobs.sqlite of version 10 gets the code of a job's error (error_info): NULL for the jobs of
    before, which keep their text; a coded error is stored as its web text with its code and
    parameters (the public site's without server paths), a text without a code, none for a job done."""
    import sqlite3

    import cache
    import jobs as jb
    import search
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    cache.migrate(db, jb.MIGRATIONS[:10])
    db.execute("INSERT INTO jobs (id, created, status, title, error) VALUES ('old', '', 'failed', 'Old', 'it broke')")
    db.commit()
    db.close()
    jobs = jb.Jobs(str(tmp_path), public=True)
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(jb.MIGRATIONS) >= 12
    db.close()
    assert [(j["id"], j["error"], j["error_info"]) for j in jobs.all()] == [("old", "it broke", None)]
    job = jobs.add({"params": {}, "geometry": None}, "New")
    error = search.SearchError("Not enough steep terrain. Try a lower --slope-threshold", "no_steep_terrain")
    assert jobs.set(job, "failed", error=error)
    stored = jobs.get(job)
    assert stored["error"] == messages.text("error.no_steep_terrain") and "--" not in stored["error"]
    assert next(j for j in jobs.all() if j["id"] == job)["error_info"] == {"code": "no_steep_terrain", "params": {}}
    status = jobs.job_events(job)["events"][-1]["data"]
    assert status["error_info"] == {"code": "no_steep_terrain", "params": {}}, status
    folder = str(tmp_path / "cache" / "x.tif")
    jobs.set(job, "failed", error=search.SearchError(f"Download failed: {folder}", "download_failed", reason=folder))
    info = next(j for j in jobs.all() if j["id"] == job)["error_info"]
    assert info["code"] == "download_failed" and str(tmp_path) not in json.dumps(info), info
    jobs.set(job, "failed", error=ValueError("a text"))
    assert (jobs.get(job)["error"], jobs.get(job)["error_info"]) == ("a text", None)
    jobs.set(job, "done", error=None)
    assert (jobs.get(job)["error"], jobs.get(job)["error_info"]) == (None, None)


def test_jobs_database_gets_areas(tmp_path):
    """jobs.sqlite of version 12 gets the area, country and phase times of migration 13: the jobs of
    before get the km² their request gives without any service (a circle, a drawn area, also within a
    box), none for coast, cliffs, osm: areas, a drawn area within an osm: area, OSM extracts and
    requests that no longer validate; no country, no times. A claim stores its phase's start."""
    import math
    import sqlite3

    import cache
    import jobs as jb
    from area import size_km2
    from shapely.geometry import shape
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    cache.migrate(db, jb.MIGRATIONS[:12])
    point = {"lat": 50.1, "lon": 19.7}
    requests = {
        "circle": {"params": {**point, "radius": 500}, "geometry": None},
        "default radius": {"params": point, "geometry": None},
        "drawn": {"params": {}, "geometry": SQUARE},
        "drawn in a box": {"params": {"within": "50.1546,19.7522,50.1580,19.7556"}, "geometry": SQUARE},
        "drawn in osm": {"params": {"within": "osm:Gozo"}, "geometry": SQUARE},
        "coast": {"params": {"area": "coast", "within": "osm:Gozo"}, "geometry": None},
        "osm name": {"params": {"area": "osm:Gozo"}, "geometry": None},
        "extract": {"osm": {"action": "download", "region": "malta"}},
        "invalid": {"params": {**point, "radius": -5}, "geometry": None},
        "not a request": [],
    }
    for name, request in requests.items():
        db.execute("INSERT INTO jobs (id, created, status, request, title) VALUES (?, '2026-10-01T10:00:00+00:00', "
                   "'done', ?, ?)", (name, json.dumps(request), name))
    db.execute("INSERT INTO jobs (id, created, status, request, title) VALUES ('broken', '', 'done', 'not json', 'x')")
    db.commit()
    db.close()
    jobs = jb.Jobs(str(tmp_path))
    areas = {name: jobs.get(name)["area_km2"] for name in [*requests, "broken"]}
    square = size_km2(shape(SQUARE))
    assert areas["circle"] == pytest.approx(math.pi * 0.25) and areas["default radius"] == pytest.approx(math.pi)
    assert areas["drawn"] == pytest.approx(square, rel=1e-9)
    assert 0 < areas["drawn in a box"] < square * 0.6  # the box takes half of the square
    for name in ("drawn in osm", "coast", "osm name", "extract", "invalid", "not a request", "broken"):
        assert areas[name] is None, name
    old = jobs.get("circle")
    assert (old["country"], old["downloading_at"], old["computing_at"]) == (None, None, None)
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(jb.MIGRATIONS) >= 13
    db.close()
    assert jobs.area(None)["searches"] == 4 and jobs.area_of_everyone()[1] == 4  # "done" with an area

    job = jobs.add({"params": point}, "new")
    claimed = jobs.claim("queued", "downloading", "w")
    assert claimed["id"] == job and claimed["downloading_at"] and claimed["computing_at"] is None
    jobs.set(job, "ready")
    claimed = jobs.claim("ready", "computing", "w")
    assert claimed["downloading_at"] <= claimed["computing_at"] and claimed["computing_at"].endswith("+00:00")


def test_jobs_database_gets_outlines(tmp_path):
    """jobs.sqlite of version 13 gets migration 14: an empty table service_requests and the outline of
    the jobs of before where their request gives it without any service (a circle, also in PL-1992,
    and a drawn area, also within a box), none for coast, cliffs, osm: areas, OSM extracts and
    requests that no longer validate; the jobs and their km² stay."""
    import math
    import sqlite3

    import cache
    import jobs as jb
    from area import size_km2
    from shapely.geometry import shape
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    cache.migrate(db, jb.MIGRATIONS[:13])
    point = {"lat": 50.1, "lon": 19.7}
    requests = {
        "circle": {"params": {**point, "radius": 500}, "geometry": None},
        "pl1992": {"params": {"northing": 254608, "easting": 553966, "radius": 1000}, "geometry": None},
        "drawn": {"params": {}, "geometry": SQUARE},
        "drawn in a box": {"params": {"within": "50.1546,19.7522,50.1580,19.7556"}, "geometry": SQUARE},
        "drawn in osm": {"params": {"within": "osm:Gozo"}, "geometry": SQUARE},
        "coast": {"params": {"area": "coast", "within": "osm:Gozo"}, "geometry": None},
        "extract": {"osm": {"action": "download", "region": "malta"}},
        "invalid": {"params": {**point, "radius": -5}, "geometry": None},
    }
    for name, request in requests.items():
        db.execute("INSERT INTO jobs (id, created, status, request, title, area_km2) VALUES (?, "
                   "'2026-10-01T10:00:00+00:00', 'done', ?, ?, 1.5)", (name, json.dumps(request), name))
    db.commit()
    db.close()
    jobs = jb.Jobs(str(tmp_path))
    outlines = {name: jobs.get(name)["area_outline"] for name in requests}
    for name in ("drawn in osm", "coast", "extract", "invalid"):
        assert outlines[name] is None, name
    circle = shape(json.loads(outlines["circle"]))
    assert circle.centroid.distance(shape({"type": "Point", "coordinates": [19.7, 50.1]})) < 1e-4
    assert 0.85 * math.pi * 0.25 < size_km2(circle) < math.pi * 0.25  # an octagon: simplified to about 50 m
    pl = shape(json.loads(outlines["pl1992"])).centroid
    assert 50.1 < pl.y < 50.2 and 19.7 < pl.x < 19.8  # Żabi Koń
    assert size_km2(shape(json.loads(outlines["drawn"]))) == pytest.approx(size_km2(shape(SQUARE)), rel=0.05)
    assert size_km2(shape(json.loads(outlines["drawn in a box"]))) < size_km2(shape(SQUARE)) * 0.6
    assert jobs.get("circle")["area_km2"] == 1.5  # migration 13's values stay
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(jb.MIGRATIONS) >= 14
    assert db.execute("SELECT COUNT(*) FROM service_requests").fetchone()[0] == 0
    db.close()
    jobs.add_service_requests([("a.example", "ok", 2, 10, 0.5)])
    jobs.add_service_requests([("a.example", "ok", 1, 5, 0.25), ("a.example", "other", 1, 0, 1.0)])
    db = sqlite3.connect(tmp_path / "jobs.sqlite")
    assert sorted(db.execute("SELECT * FROM service_requests")) == [("a.example", "ok", 3, 15, 0.75),
                                                                    ("a.example", "other", 1, 0, 1.0)]
    db.close()


def test_accounts_database_gets_countries(tmp_path, account_settings):
    """accounts.sqlite of version 3 gets users.country (migration 4): unknown for its users."""
    import sqlite3

    import cache
    db = sqlite3.connect(tmp_path / "accounts.sqlite")
    cache.migrate(db, ac.MIGRATIONS[:3])
    db.execute("INSERT INTO users (provider, subject, name, status) VALUES ('github', '11', 'a', 'approved')")
    db.commit()
    db.close()
    users = ac.Accounts(str(tmp_path), account_settings)
    user = users.users()[0]
    assert users.country(user.id) is None
    assert users.set_country(user.id, "pl") and not users.set_country(user.id, "pl")
    assert users.country(user.id) == "pl" and users.country(999) is None
    db = sqlite3.connect(tmp_path / "accounts.sqlite")
    assert db.execute("PRAGMA user_version").fetchone()[0] == len(ac.MIGRATIONS) >= 4
    db.close()


def test_country_of_time_zone():
    """IANA zones to countries with tzdata's zone.tab, old names through its links; none for zones of no
    country and unknown names."""
    assert ac.country_of_zone("Europe/Warsaw") == "pl" and ac.country_of_zone("America/New_York") == "us"
    assert ac.country_of_zone("Asia/Calcutta") == "in" and ac.country_of_zone("Europe/Kiev") == "ua"
    for zone in ("UTC", "Etc/GMT+1", "Mars/Olympus", "", "europe/warsaw"):
        assert ac.country_of_zone(zone) is None, zone


def test_time_zone(tmp_path, settings, account_settings, providers, monkeypatch):
    """POST /api/me/time-zone: the country of the browser's zone is stored with the account and
    recorded in the audit log only when it changed; an unknown zone stores nothing; a wrong body is
    400; only approved users (the route's access rule), within the rate of a limited user; locally
    nothing is stored. /api/usage gives the account's country."""
    import audit
    from settings import Limits
    _hold_rate_clock(monkeypatch)
    limits = Limits.load(public=True).model_copy(update={"time_zone_rate": "4/minute"})
    app = _public_app(tmp_path, settings, account_settings, providers, limits=limits)
    people = _clients(app, tmp_path, account_settings, ("a", "admin"))
    a, admin = people["a"], people["admin"]
    users = app.state.accounts

    def changes():
        return [e["detail"] for e in audit.Audit(str(tmp_path)).entries() if e["action"] == "country"]
    assert a.get("/api/usage").json()["country"] is None
    answers = [a.post("/api/me/time-zone", json={"time_zone": zone}) for zone in
               ("Europe/Warsaw", "Europe/Warsaw", "Mars/Olympus", "America/New_York")]
    assert [r.status_code for r in answers] == [200] * 4
    assert [r.json()["country"] for r in answers] == ["pl", "pl", None, "us"]
    assert users.country(a.user_id) == "us" and a.get("/api/usage").json()["country"] == "us"
    assert changes() == [{"country": "pl"}, {"country": "us"}]
    entry = next(e for e in audit.Audit(str(tmp_path)).entries() if e["action"] == "country")
    assert (entry["user_id"], entry["target"]) == (a.user_id, str(a.user_id))
    limited = a.post("/api/me/time-zone", json={"time_zone": "Europe/Warsaw"})  # the fifth in a minute
    assert limited.status_code == 429 and limited.json()["detail"]["code"] == "rate_time_zone"
    assert users.country(a.user_id) == "us"
    for _ in range(5):  # an administrator has no rate
        assert admin.post("/api/me/time-zone", json={"time_zone": "Europe/Zurich"}).json() == {"country": "ch"}
    for body in ({}, {"time_zone": 5}, {"time_zone": "x" * 101}, {"time_zone": ""}):
        assert admin.post("/api/me/time-zone", json=body).status_code == 400, body
    for who, status in (("anonymous", 401), ("pending", 403)):
        client = TestClient(app, base_url=URL)
        client.headers["origin"] = URL
        if who == "pending":
            _, cookie, csrf = session_of(tmp_path, account_settings, who)
            client.cookies.set(ac.SESSION_COOKIE, cookie, domain="lines.example.org")
            client.headers["x-findaline-token"] = csrf
        assert client.post("/api/me/time-zone", json={"time_zone": "Europe/Warsaw"}).status_code == status, who
        client.close()
    without_token = TestClient(app, base_url=URL, cookies=a.cookies, headers={"origin": URL})
    assert without_token.post("/api/me/time-zone", json={"time_zone": "Europe/Warsaw"}).status_code == 403
    without_token.close()
    for client in people.values():
        client.close()
    local = tmp_path / "local"
    local.mkdir()
    with TestClient(web.create_app(str(local), token=TOKEN, start_scheduler=False), base_url=LOCAL) as client:
        answer = client.post("/api/me/time-zone", json={"time_zone": "Europe/Warsaw"}, headers={"x-findaline-token": TOKEN})
        assert answer.status_code == 200 and answer.json() == {"country": None}
        assert client.get("/api/usage").json()["country"] is None
    assert not (local / "accounts.sqlite").exists() and not (local / "audit.sqlite").exists()


def test_searched_area_for_users_and_everyone(tmp_path, settings, account_settings, providers, monkeypatch):
    """/api/usage `area`: a user's finished searches with an area (their total, number and the pairs of
    the last 30 days, oldest first), for every user, the local app's too; the sign-in page shows the
    total of everyone (none before the first), counted again after EVERYONE_SECONDS."""
    import cache
    app = _public_app(tmp_path, settings, account_settings, providers)
    people = _clients(app, tmp_path, account_settings, ("a", "b", "admin"))
    jobs = app.state.jobs
    monkeypatch.setattr(web, "EVERYONE_SECONDS", 0)

    def finished(user_id, km2, days_ago=0.0, status="done", country="pl"):
        job = jobs.add({"params": {}}, "x", user_id)
        jobs.set_area(job, km2, country)
        jobs.set(job, status)
        if days_ago:
            with jobs._write() as db:
                db.execute("UPDATE jobs SET finished = ? WHERE id = ?", (cache.now_iso(ago=days_ago * 86400), job))
        return jobs.get(job)["finished"]
    anonymous = TestClient(app, base_url=URL)
    assert "km² searched" not in anonymous.get("/").text  # nothing yet
    a = people["a"].user_id
    old = finished(a, 1000.25, days_ago=40)
    month = finished(a, 2.5, days_ago=3)
    today = finished(a, 1.25)
    finished(a, 99, status="failed")
    finished(a, 99, status="cancelled")
    finished(people["b"].user_id, 47_000, country=None)
    jobs.add({"params": {}}, "waiting", a)
    area = people["a"].get("/api/usage").json()["area"]
    assert area == {"total_km2": 1004.0, "searches": 3, "recent": [[month, 2.5], [today, 1.25]]}, (area, old)
    assert people["admin"].get("/api/usage").json()["area"] == {"total_km2": 0, "searches": 0, "recent": []}
    page = anonymous.get("/").text
    assert "48,004 km² searched in 4 searches" in page, page
    monkeypatch.setattr(web, "EVERYONE_SECONDS", 3600)
    finished(a, 1)
    assert "48,004 km² searched in 4 searches" in anonymous.get("/").text  # kept for a while
    monkeypatch.setattr(web, "EVERYONE_SECONDS", 0)
    assert "48,005 km² searched in 5 searches" in anonymous.get("/").text
    assert "<script" not in anonymous.get("/").text
    assert web.area_total((0.4, 1)) == "<p class='u-small'>0 km² searched in 1 search</p>"
    for client in [*people.values(), anonymous]:
        client.close()
    local = tmp_path / "local"
    local.mkdir()
    with TestClient(web.create_app(str(local), token=TOKEN, start_scheduler=False), base_url=LOCAL) as client:
        local_jobs = client.app.state.jobs
        job = local_jobs.add({"params": {}}, "local")
        local_jobs.set_area(job, 3.0, "pl")
        local_jobs.set(job, "done")
        assert client.get("/api/usage").json()["area"]["total_km2"] == 3.0


def test_local_headers(tmp_path):
    """The local app sends the same security headers and still takes requests without an Origin."""
    with TestClient(web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False), base_url=LOCAL) as client:
        response = client.get("/api/schema")
        assert response.status_code == 200
        assert response.headers["referrer-policy"] == "strict-origin"
        assert response.headers["cross-origin-opener-policy"] == "same-origin"
        assert client.get("/", headers={"host": "localhost:8765"}).status_code == 200


def test_public_time_limits_and_one_waiting_estimate(tmp_path, settings, account_settings, providers):
    """The public site has time limits by default (FINDALINE_LIMIT_* still override them); a user has
    one estimate or profile waiting at most (others' tasks do not count)."""
    from jobs import QuotaExceeded
    from settings import Limits
    limits = Limits.load(public=True)
    assert (limits.download_seconds, limits.compute_seconds, limits.osm_seconds, limits.quick_seconds) == \
        (3600, 7200, 7200, 120)
    app = _public_app(tmp_path, settings, account_settings, providers)
    people = _clients(app, tmp_path, account_settings, ("a", "b"))
    jobs = app.state.jobs
    jobs.register("busy-worker")
    jobs.quick_add("estimate", {}, people["a"].user_id, one_waiting=True)
    with pytest.raises(QuotaExceeded):
        jobs.quick_add("estimate", {}, people["a"].user_id, one_waiting=True)
    answer = people["a"].post("/api/estimate", json={"params": POINT})
    assert answer.status_code == 429 and answer.json()["detail"]["code"] == "quick_waiting"
    assert answer.headers["retry-after"] == str(web.QUICK_WAITING_RETRY)  # seconds, not a rate's window
    jobs.quick_add("estimate", {}, None, one_waiting=True)  # the local app: no such rule
    jobs.quick_add("estimate", {}, people["b"].user_id, one_waiting=True)
    for client in people.values():
        client.close()


def test_place_lookup(tmp_path, settings, account_settings, providers, monkeypatch):
    """/api/place: signed-in users only, a name of 1 to PLACE_CHARS_MAX characters, the place rate of a
    limited user; answered by the worker's quick lane (503 without one)."""
    from settings import Limits
    _hold_rate_clock(monkeypatch)
    limits = Limits.load(public=True).model_copy(update={"place_rate": "2/minute"})
    app = _public_app(tmp_path, settings, account_settings, providers, limits=limits)
    with TestClient(app, base_url=URL) as visitor:
        headers = {"x-findaline-token": TOKEN, "origin": URL}
        assert visitor.post("/api/place", json={"q": "Kraków"}, headers=headers).status_code == 401
    people = _clients(app, tmp_path, account_settings, ("a", "unlimited"))
    a = people["a"]
    for body in ({}, {"q": " "}, {"q": 5}, {"q": "x" * (web.PLACE_CHARS_MAX + 1)}):
        assert a.post("/api/place", json=body).status_code == 400, body
    assert [a.post("/api/place", json={"q": "Kraków"}).status_code for _ in range(3)] == [503, 503, 429]
    assert {people["unlimited"].post("/api/place", json={"q": "Kraków"}).status_code for _ in range(3)} == {503}
    for client in people.values():
        client.close()


def test_new_jobs_rate_and_quota_before_validation(tmp_path, settings, account_settings, providers,
                                                    monkeypatch):
    """/api/jobs refuses a user over a quota before it validates the request (a large drawn geometry
    costs time; review B, poc_geometry_cost), and limits the rate of a user's requests."""
    import jobs as jb
    from settings import Limits
    _hold_rate_clock(monkeypatch)
    limits = Limits.load(public=True).model_copy(update={"jobs_active_max": 1, "job_rate": "3/minute"})
    app = _public_app(tmp_path, settings, account_settings, providers, limits=limits)
    people = _clients(app, tmp_path, account_settings, ("a", "b", "unlimited"))
    a, b = people["a"], people["b"]
    assert a.post("/api/jobs", json={"params": POINT}).status_code == 200
    validated = []
    monkeypatch.setattr(web, "search_params", lambda request: validated.append(request) or jb.search_params(request))
    answer = a.post("/api/jobs", json={"params": {}, "geometry": FAR_APART})
    assert answer.status_code == 429 and answer.json()["detail"]["code"] == "quota_active" and validated == []
    assert [a.post("/api/jobs", json={"params": POINT}).status_code for _ in range(2)] == [429, 429]
    answer = a.post("/api/jobs", json={"params": POINT})
    assert answer.status_code == 429 and answer.json()["detail"]["code"] == "rate_job"
    assert b.post("/api/jobs", json={"params": POINT}).status_code == 200  # their own rate
    assert {people["unlimited"].post("/api/jobs", json={"params": {**POINT, "radius": 100 + i}}).status_code
            for i in range(4)} == {200}  # four searches, not one sent four times
    for client in people.values():
        client.close()


def test_refusals_in_the_audit_log_once_per_window(tmp_path, settings, account_settings, providers,
                                                    monkeypatch):
    """A refusal by a rate is one audit row per user and kind in REFUSAL_WINDOW seconds; the next row
    after the window says how many were not recorded (review A, 5)."""
    import audit
    from settings import Limits
    _hold_rate_clock(monkeypatch)
    limits = Limits.load(public=True).model_copy(update={"estimate_rate": "1/hour"})
    app = _public_app(tmp_path, settings, account_settings, providers, limits=limits)
    people = _clients(app, tmp_path, account_settings, ("a", "b"))
    a, b = people["a"], people["b"]
    assert a.post("/api/estimate", json={"params": POINT}).status_code == 503  # the one allowed (no worker)
    assert {a.post("/api/estimate", json={"params": POINT}).status_code for _ in range(200)} == {429}
    assert [b.post("/api/estimate", json={"params": POINT}).status_code for _ in range(3)] == [503, 429, 429]
    rows = lambda who: [e for e in audit.Audit(str(tmp_path)).entries(who.user_id)  # noqa: E731
                        if e["action"] == "refused"]
    assert len(rows(a)) == 1 and len(rows(b)) == 1 and rows(a)[0]["detail"] == {"reason": "estimate rate",
                                                                                 "status": 429}
    monkeypatch.setattr(web, "REFUSAL_WINDOW", 0)  # the window ended: the next refusal is recorded
    assert a.post("/api/estimate", json={"params": POINT}).status_code == 429
    assert rows(a)[-1]["detail"] == {"reason": "estimate rate", "status": 429, "repeated": 199}
    for client in people.values():
        client.close()


def test_rate_limiters_forget(tmp_path, settings, account_settings, providers, monkeypatch):
    """The sign-in limiter keys a client by its address, an IPv6 one by its /64, and forgets the keys
    after their window (the moving window of limits' MemoryStorage kept every key; review A, 6)."""
    import limits.storage.memory
    import limits.strategies

    class Clock:
        """The time of limits' MemoryStorage, in the test's hands: the 300 sign-ins of a real clock
        took over the keys' 2 s on a busy machine (keys of the first expired before the last was
        counted: 106 of 300) and the six of one /64 could spread over more than a window."""
        now = time.time()

        def time(self):
            return self.now
    clock = Clock()
    monkeypatch.setattr(limits.storage.memory, "time", clock)
    monkeypatch.setattr(limits.strategies, "time", clock)
    monkeypatch.setattr(ac, "LOGIN_RATE", "4/second")
    app = _public_app(tmp_path, settings, account_settings, providers)

    async def from_address(scope, receive, send):  # what uvicorn's proxy headers set
        if scope["type"] == "http":
            for name, value in scope["headers"]:
                if name == b"x-test-ip":
                    scope = {**scope, "client": (value.decode(), 1234)}
        await app(scope, receive, send)
    client = TestClient(from_address, base_url=URL)
    login = lambda ip: client.get("/login/github", headers={"x-test-ip": ip},  # noqa: E731
                                  follow_redirects=False).status_code
    assert [login(f"2001:db8:1:2::{i}") for i in range(6)].count(429) >= 1  # one /64: one counter
    assert login("2001:db8:1:3::1") == 302 and login("192.0.2.1") == 302
    for i in range(300):
        login(f"2001:db8:{i:x}::1")
    limiter = app.state.limiters["login"]
    assert len(limiter.storage.storage) > 300
    # The storage expires keys in a timer thread it starts on a count (10 ms later) unless one is
    # pending: the last one has run before the clock moves, the next one is joined
    limiter.storage.timer.join(10)
    clock.now += 2.5  # two windows: the sliding counter's keys expire
    login("192.0.2.2")  # runs the expiry
    limiter.storage.timer.join(10)
    assert len(limiter.storage.storage) <= 2 and not limiter.storage.events
    assert web.client_key("2001:db8:1:2:aaaa::1") == "2001:db8:1:2::/64"
    assert web.client_key("::ffff:192.0.2.7") == "192.0.2.7" and web.client_key("?") == "?"
    client.close()


def _stream(port, cookie, last: bytes = b""):
    """A raw request of /api/events (headers as bytes); the socket."""
    import socket
    sock = socket.create_connection(("127.0.0.1", port), timeout=10)
    sock.sendall(b"GET /api/events HTTP/1.1\r\nHost: lines.example.org\r\n"
                 + f"Cookie: {ac.SESSION_COOKIE}={cookie}\r\n".encode()
                 + (b"Last-Event-ID: " + last + b"\r\n" if last else b"") + b"\r\n")
    return sock


def test_event_streams_at_once_and_after_sign_out(tmp_path, settings, account_settings, providers, monkeypatch):
    """Twenty streams of one user opened at once: SSE_PER_USER are accepted (review A, 2); a stream
    ends when its session ends (blocked, signed out; review A, 3); a Last-Event-ID that is no number
    (a Unicode digit) is 0, not an error (review A, 4b)."""
    import threading

    from jobs import Jobs
    monkeypatch.setattr(web, "PING", 1)
    monkeypatch.setattr(web, "SESSION_CHECK", 1)
    user_id, cookie, _ = session_of(tmp_path, account_settings, "a")
    with _public_server(tmp_path, settings, account_settings, providers) as port:
        barrier, codes, socks = threading.Barrier(20), [], []

        def one():
            barrier.wait()
            sock = _stream(port, cookie)
            socks.append(sock)
            codes.append(sock.recv(64).split(b"\r\n")[0])
        threads = [threading.Thread(target=one) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        assert sum(code.startswith(b"HTTP/1.1 200") for code in codes) == web.SSE_PER_USER, codes
        for sock in socks:
            sock.close()
        odd = _stream(port, session_of(tmp_path, account_settings, "b")[1], bytes([0xB2]))
        assert odd.recv(64).startswith(b"HTTP/1.1 200")
        odd.close()

        jobs = Jobs(str(tmp_path))
        jobs.add({"params": {}}, "a's job", user_id)
        deadline = time.time() + 15
        while time.time() < deadline:  # the closed streams are released at their next ping
            sock = _stream(port, cookie)
            if sock.recv(64).startswith(b"HTTP/1.1 200"):
                break
            sock.close()
            time.sleep(0.5)
        users = ac.Accounts(str(tmp_path), account_settings)
        users.set_status(user_id, "blocked")
        ended, deadline = False, time.time() + 15
        while time.time() < deadline and not ended:
            ended = sock.recv(4096).endswith(b"0\r\n\r\n")  # the end of the chunked answer
        sock.close()
        assert ended


def test_event_hub_hands_out_per_user(tmp_path, monkeypatch):
    """The one poller of a web process (web.EventHub) reads the events of all jobs and hands each
    stream only its user's (an administrator's: all) in order; a stream that subscribes later gets
    from the hub only what came after its position (it catches up to it by itself); the poller
    stops when the last stream leaves, and starts again with the next one."""
    import asyncio

    from jobs import Jobs
    monkeypatch.setattr(web, "TICK", 0.05)
    jobs = Jobs(str(tmp_path))
    mine, other, local = jobs.add({}, "a's", 1), jobs.add({}, "b's", 2), jobs.add({}, "local", None)

    async def drain(queue, until_seq, seconds=5):
        got, deadline = [], time.monotonic() + seconds
        while (not got or got[-1]["seq"] < until_seq) and time.monotonic() < deadline:
            try:
                events, _ = await asyncio.wait_for(queue.get(), 0.2)
            except TimeoutError:
                continue
            got += events
        return got

    async def scenario():
        hub = web.EventHub(jobs)
        a, start_a, alive = await hub.subscribe(1)
        b, start_b, _ = await hub.subscribe(2)
        admin, _, _ = await hub.subscribe(None)
        assert hub.task is not None and alive is False and start_a == start_b == jobs.last_seq()
        for i in range(30):
            jobs.event((mine, other, local)[i % 3], "info", {"i": i})
        last = jobs.last_seq()
        got_a, got_b, got_admin = await drain(a, last - 2), await drain(b, last - 1), await drain(admin, last)
        assert {e["job"] for e in got_a} == {mine} and len(got_a) == 10
        assert {e["job"] for e in got_b} == {other} and len(got_b) == 10
        assert len(got_admin) == 30 and [e["seq"] for e in got_admin] == sorted(e["seq"] for e in got_admin)
        assert [e["data"]["i"] for e in got_a] == list(range(0, 30, 3))

        late, until, _ = await hub.subscribe(1)  # the hub stands at the last event
        assert until == last
        jobs.event(mine, "info", {"i": "after"})
        got_late = await drain(late, jobs.last_seq())
        assert [e["data"]["i"] for e in got_late] == ["after"]
        assert [e["data"]["i"] for e in jobs.events(start_a, user_id=1, until=until)] == list(range(0, 30, 3))

        jobs.register("w")  # the liveness reaches every stream once it changes
        alive_seen = await asyncio.wait_for(b.get(), 5)
        assert alive_seen == ([], True)
        for queue in (a, b, admin, late):
            hub.unsubscribe(queue)
        task = asyncio.all_tasks() - {asyncio.current_task()}
        assert hub.task is None
        await asyncio.sleep(0.2)
        assert all(t.done() for t in task)
        polls = hub.polls
        await asyncio.sleep(0.3)
        assert hub.polls == polls  # no reads without streams
        again, _, alive = await hub.subscribe(2)
        assert hub.task is not None and alive is True
        hub.stop()
        await asyncio.sleep(0.1)
        assert hub.task is None
    asyncio.run(scenario())


def test_event_stream_resumes_after_last_event_id(tmp_path, settings, account_settings, providers, monkeypatch):
    """A stream that reconnects with Last-Event-ID gets the user's events after it, then the new ones
    from the shared poller, each once and in order, and none of another user's."""
    import socket

    from jobs import Jobs
    monkeypatch.setattr(web, "PING", 1)
    jobs = Jobs(str(tmp_path))
    a_id, a_cookie, _ = session_of(tmp_path, account_settings, "a")
    b_id = session_of(tmp_path, account_settings, "b")[0]
    mine, other = jobs.add({"params": {}}, "a's", a_id), jobs.add({"params": {}}, "b's", b_id)
    for i in range(5):
        jobs.event(mine, "info", {"i": i})
        jobs.event(other, "info", {"i": i})
    seen = [e["seq"] for e in jobs.events(0, user_id=a_id)]
    with _public_server(tmp_path, settings, account_settings, providers) as port:
        sock = _stream(port, a_cookie, str(seen[2]).encode())  # the "queued" event, i = 0 and 1 seen
        sock.settimeout(1)
        for i in range(5, 8):
            jobs.event(mine, "info", {"i": i})
            jobs.event(other, "info", {"i": i})
        # Until the six and the worker's line: written after the events the stream catches up with (all
        # six when it subscribed after the last), it came in a later read than they did on a busy machine
        data, deadline = b"", time.time() + 15
        while time.time() < deadline and (data.count(b"\"info\"") < 6 or b"\"worker\"" not in data):
            try:
                data += sock.recv(65536)
            except socket.timeout:
                pass
        sock.close()
    events = [json.loads(line[5:]) for line in data.decode().splitlines() if line.startswith("data:")]
    infos = [e for e in events if e.get("kind") == "info"]
    assert {e["job"] for e in infos} == {mine}
    assert [e["data"]["i"] for e in infos] == [2, 3, 4, 5, 6, 7]
    assert sum(e.get("kind") == "worker" for e in events) == 1


def test_blocking_cancels_the_jobs(tmp_path, settings, account_settings, providers):
    """Blocking a user cancels their waiting and running jobs and deletes their waiting estimates and
    profiles, with an audit entry; other users' work stays (review A, 7)."""
    import audit
    app = _public_app(tmp_path, settings, account_settings, providers)
    people = _clients(app, tmp_path, account_settings, ("a", "b", "admin"))
    a, b, admin = people["a"], people["b"], people["admin"]
    jobs = app.state.jobs
    first, second = (a.post("/api/jobs", json={"params": {**POINT, "radius": radius}}).json()["id"]
                     for radius in (100, 101))  # two searches
    other = b.post("/api/jobs", json={"params": POINT}).json()["id"]
    jobs.quick_add("estimate", {}, a.user_id)
    kept = jobs.quick_add("estimate", {}, b.user_id)
    assert admin.post(f"/api/admin/users/{a.user_id}", json={"status": "blocked"}).status_code == 200
    assert {jobs.get(j)["status"] for j in (first, second)} == {"cancelled"} and jobs.get(other)["status"] == "queued"
    assert jobs.claim("queued", "downloading", "w1")["id"] == other
    assert [r[0] for r in jobs._db().execute("SELECT id FROM quick")] == [kept]
    entry = [e for e in audit.Audit(str(tmp_path)).entries() if e["action"] == "user_status"][-1]
    assert entry["detail"]["cancelled"] == [first, second] or set(entry["detail"]["cancelled"]) == {first, second}
    assert entry["detail"]["quick_deleted"] == 1
    for client in people.values():
        client.close()


def test_odd_input_is_no_server_error(tmp_path, settings, account_settings, providers, run_people):
    """A non-ASCII token (header or the logout form) is a wrong token, not a 500 (review A, 4); the
    local app takes only its own hosts (review A, 8); /runs//<run>/... and /s//<token>/... are 404,
    not the run with a path the logs do not mask."""
    a = run_people["a"]
    client = TestClient(a.app, base_url=URL, raise_server_exceptions=False)
    client.headers["origin"] = URL
    client.cookies.set(ac.SESSION_COOKIE, session_of(tmp_path, account_settings, "pending")[1],
                       domain="lines.example.org")
    answer = client.post("/api/jobs", json={"params": POINT}, headers={"x-findaline-token": b"\xe9"})
    assert answer.status_code == 403
    form = client.post("/logout", content="csrf=%C3%A9", headers={"content-type": "application/x-www-form-urlencoded"})
    assert form.status_code == 403
    client.close()
    (tmp_path / "local").mkdir()
    with TestClient(web.create_app(str(tmp_path / "local"), token=TOKEN, start_scheduler=False),
                    base_url="http://testserver") as local:
        assert local.get("/").status_code == 400
    assert a.get(f"/runs/{RUN_A}/lines.arrow").status_code == 200
    assert a.get(f"/runs//{RUN_A}/lines.arrow").status_code == 404
    token = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/s/")[1].split("/")[0]
    anonymous = run_people["anonymous"]
    assert anonymous.get(f"/s/{token}/lines.arrow").status_code == 200
    assert anonymous.get(f"/s//{token}/lines.arrow").status_code == 404


def test_run_store_carries_its_size(run_people):
    """A run's store, also by its share link, carries its size before compression (web.SIZE_HEADER: nginx gzips it on
    the fly and drops Content-Length, the page's progress bar counts against it): web.SIZED_FILES are the store's two
    files alone since store wave 4's item 5; map.html none."""
    a, anonymous = run_people["a"], run_people["anonymous"]
    assert web.SIZED_FILES == ("lines.arrow", "profiles.arrow")
    token = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/s/")[1].split("/")[0]
    for name in web.SIZED_FILES:
        for client, path in ((a, f"/runs/{RUN_A}/{name}"), (anonymous, f"/s/{token}/{name}")):
            answer = client.get(path)
            assert answer.status_code == 200 and answer.headers[web.SIZE_HEADER] == str(len(answer.content)), path
    assert web.SIZE_HEADER not in a.get(f"/runs/{RUN_A}/map.html").headers


def test_run_store_for_its_owner(run_people, tmp_path):
    """A run's store (lines.arrow, profiles.arrow) goes to its owner (and by the owner's share link) as a run's
    other files, with its media type and its size before compression (web.SIZE_HEADER); to no one else. A run
    of before, without a store, answers 404 for it and for its data.js (store wave 4's item 5: no reader of it), and is
    listed without lines (has_lines: lines.arrow alone)."""
    a, b, anonymous = run_people["a"], run_people["b"], run_people["anonymous"]
    token = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/s/")[1].split("/")[0]
    import old_scripts
    old_scripts.write_scripts(tmp_path / "runs" / RUN_B)  # what a run of before held
    for name in ("lines.arrow", "profiles.arrow"):
        stored = (tmp_path / "runs" / RUN_A / name).read_bytes()
        for client, path in ((a, f"/runs/{RUN_A}/{name}"), (anonymous, f"/s/{token}/{name}")):
            answer = client.get(path)
            assert answer.status_code == 200 and answer.content == stored, path
            assert answer.headers[web.SIZE_HEADER] == str(len(stored)), path
            assert answer.headers["content-type"] == "application/vnd.apache.arrow.file", path
        for who in ("b", "pending", "blocked", "anonymous"):
            assert run_people[who].get(f"/runs/{RUN_A}/{name}").status_code == 404, (who, name)
        os.remove(tmp_path / "runs" / RUN_B / name)
        assert b.get(f"/runs/{RUN_B}/{name}").status_code == 404
    assert b.get(f"/runs/{RUN_B}/data.js").status_code == 404 and (tmp_path / "runs" / RUN_B / "data.js").is_file()
    import runs as rn
    assert {r["id"]: r["has_lines"] for r in rn.list_runs(str(tmp_path / "runs"))}[RUN_B] is False  # no lines.arrow


def test_referrer_is_the_origin_only(run_people):
    """Every answer, a share page's too, asks for the origin only as the Referer: the browser's own
    requests from /s/<token>/map.html (favicon, cached tiles) do not carry the token."""
    a, anonymous = run_people["a"], run_people["anonymous"]
    token = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/s/")[1].split("/")[0]
    for client, path in ((anonymous, f"/s/{token}/map.html"), (a, "/"), (anonymous, "/cache/x/wm256/1.jpg"),
                         (a, f"/runs/{RUN_A}/map.html")):
        assert client.get(path).headers["referrer-policy"] == "strict-origin", path


def test_cache_control(run_people, tmp_path):
    """no-store for the answers with a user's data, private for the files of runs and share links,
    revalidation for the rest; the local app the same way (review C, I4)."""
    a, anonymous = run_people["a"], run_people["anonymous"]
    token = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/s/")[1].split("/")[0]
    expected = [(a, "/", "no-store"), (anonymous, "/", "no-cache"), (a, "/api/jobs", "no-store"),
                (anonymous, "/api/jobs", "no-store"), (a, "/runs/runs.js", "no-store"),
                (a, f"/runs/{RUN_A}/map.html", "private, no-cache"), (a, f"/runs/{RUN_A}/lines.arrow", "private, no-cache"),
                (anonymous, f"/s/{token}/map.html", "private, no-cache"), (anonymous, "/s/runs.js", "no-cache"),
                (anonymous, "/runs/_viewer/viewer.js", "no-cache"), (anonymous, "/app/app.js", "no-cache"),
                (anonymous, "/privacy", "no-cache"), (a, "/view3d", "no-store")]
    for client, path, value in expected:
        answer = client.get(path)
        assert answer.headers["cache-control"] == value, (path, answer.status_code, answer.headers["cache-control"])
    with TestClient(web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False), base_url=LOCAL) as local:
        for path, value in (("/", "no-store"), ("/api/schema", "no-store"), (f"/runs/{RUN_A}/map.html",
                            "private, no-cache"), ("/app/app.js", "no-cache")):
            answer = local.get(path)
            assert answer.status_code == 200 and answer.headers["cache-control"] == value, path


def test_web_process_keeps_off_the_workers_files(tmp_path, settings, account_settings, providers, monkeypatch,
                                                 run_people):
    """FINDALINE_ACCOUNTS_DIR moves accounts.sqlite off the data folder (default: the data folder);
    the public site serves the viewer from the code, not from runs/_viewer (which the worker
    writes); the web process never imports numba (no compiling, no numba cache), also when it serves the metrics
    (the shared memory budget's reservations counted through jobs.reserved_bytes) and the OSM tab's regions."""
    import subprocess
    anonymous = run_people["anonymous"]
    viewer = tmp_path / "runs" / "_viewer"
    viewer.mkdir(exist_ok=True)
    (viewer / "viewer.js").write_text("window.EVIL = 1;")
    with open(os.path.join(REPO, "viewer", "dist", "viewer.js"), "rb") as f:
        assert anonymous.get("/runs/_viewer/viewer.js").content == f.read()
    assert anonymous.get("/s/_viewer/viewer.js").content != b"window.EVIL = 1;"
    assert anonymous.get("/runs/_viewer/missing.js").status_code == 404

    elsewhere = tmp_path / "accounts"
    monkeypatch.setenv("FINDALINE_ACCOUNTS_DIR", str(elsewhere))
    moved = AccountSettings.load()
    data = tmp_path / "data"
    data.mkdir()
    with TestClient(_public_app(data, settings, moved, providers), base_url=URL) as client:
        assert client.get("/").status_code == 200
    assert (elsewhere / "accounts.sqlite").exists() and not (data / "accounts.sqlite").exists()
    assert ac.Accounts(str(data), account_settings).path == str(data / "accounts.sqlite")

    (tmp_path / "local").mkdir()
    code = (f"import json, sys; sys.path.insert(0, {REPO!r}); import web\n"
            "from fastapi.testclient import TestClient\n"
            f"c = TestClient(web.create_app({str(tmp_path / 'local')!r}, token='t', start_scheduler=False), "
            "base_url='http://127.0.0.1:8765')\n"
            "h = {'x-findaline-token': 't'}\n"
            "c.get('/api/schema'); c.get('/api/runs'); c.post('/api/estimate', json={'params': {'lat': 50, 'lon': 19}}, "
            "headers=h)\n"
            "j = c.post('/api/jobs', json={'params': {}, 'geometry': {'type': 'Polygon', 'coordinates': "
            "[[[19, 50], [19.01, 50], [19.01, 50.01], [19, 50]]]}}, headers=h).json()['id']\n"
            "assert c.delete(f'/api/jobs/{j}', headers=h).status_code == 200\n"  # cancelled, then removed
            "assert c.post(f'/api/jobs/{j}/remove', headers=h).status_code == 200\n"
            # the OSM tab without the cached index of Geofabrik's regions: no request, a job queued for the worker
            "o = c.get('/api/osm?lat=50&lon=19')\n"
            "assert o.status_code == 503 and o.json()['detail']['code'] == 'osm_index_missing', o.text\n"
            # the metrics too (the web process serves them), with a budget the worker published
            "import metrics; from prometheus_client import generate_latest\n"
            f"assert b'findaline_compute_reserved_bytes' in generate_latest(metrics.registry({str(tmp_path / 'local')!r}))\n"
            "print(json.dumps(sorted(m for m in sys.modules if m.split('.')[0] in ('numba', 'linesearch', 'search'))))")
    import jobs as jb  # the shared memory budget's file, as a worker with a budget writes it at its start
    jb._write_json(str(tmp_path / "local"), jb.BUDGET_FILE,
                   {"worker_id": "w", **jb.Budget(12e9, 1e9, 125.0)._asdict()})
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.strip().splitlines()[-1]) == []


def test_names_paths_and_profiles(run_people, clip_run, tmp_path, account_settings, capsys):
    """Display names lose control and bidi characters; the files of a run made from a local file name
    it, not its server path (run.json keeps the path for profiles); Redact takes a path after a
    colon (review B, poc_redact); profiles of a demo run from nasadem are for administrators (the
    server's OpenTopography key); the public worker warns without cgroup v2."""
    import jobs as jb
    import runs as rn
    assert ac.clean_name("Ann‮A​ B ") == "AnnA B" and ac.clean_name("‮") is None
    users = ac.Accounts(str(tmp_path), account_settings)
    assert users.sign_in("github", "99", "Eve‮gnp.exe").name == "Evegnp.exe"

    folder = os.path.join(REPO, "tests", "data")
    import clip_runs  # the run's own files, its store (the head data.js had before store wave 4) and its exports
    texts = {name: (clip_run / name).read_bytes().decode("utf-8", "replace")
             for name in ("ATTRIBUTION.txt", "lines.arrow", "profiles.arrow", "map.html")}
    texts["export.geojson"] = clip_runs.export_text(clip_run, "geojson").decode("utf-8")
    for name, text in texts.items():
        for form in (folder, folder.replace("\\", "/"), json.dumps(folder)[1:-1]):
            assert form not in text, (name, form)
    meta = json.loads((clip_run / "run.json").read_text("utf-8"))
    assert meta["source"]["description"] == "local files: zabi_kon_nmt.tif"
    assert os.path.isabs(meta["data"][0]["file"])  # profile_of_line reads it
    old = {**meta, "source": {**meta["source"], "description": f"local files: {meta['data'][0]['file']}"}}
    listed = json.dumps(rn._listed({**old, "has_map": True}))
    assert folder not in listed and json.dumps(folder)[1:-1] not in listed and "zabi_kon_nmt.tif" in listed

    redact = jb.Redact(str(tmp_path))
    assert redact("error at path:/tmp/tmpq1/x.part") == "error at path:<path>"
    assert redact("see https://a.example/b/c and http://x/y") == "see https://a.example/b/c and http://x/y"

    a, admin = run_people["a"], run_people["admin"]
    run_json = tmp_path / "runs" / RUN_B / "run.json"
    meta = json.loads(run_json.read_text("utf-8"))
    run_json.write_text(json.dumps({**meta, "source": {**meta["source"], "id": "nasadem"}}), "utf-8")
    run_people["jobs"].set_visibility(RUN_B, "demo")
    lat, lon = meta["area"]["lat"], meta["area"]["lon"]
    path = f"/api/profile?run={RUN_B}&line={lat},{lon},{lat + 0.0003},{lon}"
    answer = a.get(path, headers={"x-findaline-profile": "1"})
    assert answer.status_code == 400 and "administrators only" in answer.text
    assert admin.get(path, headers={"x-findaline-profile": "1"}).status_code == 503  # on to the (missing) worker

    capsys.readouterr()
    assert jb.warn_without_cgroup(str(tmp_path / "no-cgroup"))
    assert "no cgroup v2" in capsys.readouterr().err
    v1 = tmp_path / "v1" / "cpu,cpuacct"  # cgroup v1 with a CPU quota: the threads follow it, the tiles do not
    v1.mkdir(parents=True)
    (v1 / "cpu.cfs_quota_us").write_text("400000")
    (v1 / "cpu.cfs_period_us").write_text("100000")
    assert jb.warn_without_cgroup(str(tmp_path / "v1"))
    err = capsys.readouterr().err
    assert "of cgroup v1 only the CPU quota is read" in err and ": tiles are sized from the whole machine" in err
    cgroup = tmp_path / "cgroup"
    cgroup.mkdir()
    for name, value in (("cgroup.controllers", "cpu memory"), ("memory.max", "8000000000"),
                        ("memory.current", "1000"), ("cpu.max", "400000 100000")):
        (cgroup / name).write_text(value)
    assert not jb.warn_without_cgroup(str(cgroup))
    # cgroup v2 with one of the two limits, or neither: the warning names the missing limit and what is sized from
    # the whole machine
    for name, memory, cpu, missing, sized in (
            ("memory-only", "8000000000", "max 100000", "no CPU limit of the container found (cgroup v2: cpu.max): ",
             ": threads are sized"),
            ("cpu-only", "max", "400000 100000", "no memory limit of the container found (cgroup v2: memory.max): ",
             ": tiles are sized"),
            ("neither", "max", "max 100000",
             "no memory or CPU limit of the container found (cgroup v2: memory.max, cpu.max): ",
             ": tiles and threads are sized")):
        one = tmp_path / name
        one.mkdir()
        for file, value in (("cgroup.controllers", "cpu memory"), ("memory.max", memory), ("memory.current", "1000"),
                            ("cpu.max", cpu)):
            (one / file).write_text(value)
        assert jb.warn_without_cgroup(str(one)), name
        err = capsys.readouterr().err
        assert err.startswith("WARNING: " + missing) and sized in err, (name, err)
        assert err.count("limit of the container found") == 1 and err.count("sized from the whole machine") == 1, err


def test_disk_and_download_quota_in_the_worker(tmp_path, monkeypatch):
    """The worker checks the free disk again before each phase (also for a user without limits), counts
    the estimate of a download against the user's MB of 24 hours, and on the public site removes the
    work folder of a job that failed unexpectedly."""
    import jobs as jb
    import search
    from settings import Limits
    _phase_in_this_process(monkeypatch)
    jobs = jb.Jobs(str(tmp_path), public=True)
    clip = {"params": {**CLIP, "northing": 254608, "easting": 553966, "radius": 150}, "geometry": None}

    def phase(job, name, limits):
        jobs.claim("queued" if name == "download" else "ready", jb.PHASE_STATUS[name], "w1")
        jb.run_phase(str(tmp_path), job, name, limits, True)
        return jobs.get(job)

    class Disk:
        free = 5e9
    real = jb.shutil.disk_usage
    monkeypatch.setattr(jb.shutil, "disk_usage", lambda path: Disk())
    short = Limits(free_disk_gb_min=20)
    for unlimited in (False, True):
        job = jobs.add(clip, "short of disk", user_id=7, unlimited=unlimited)
        result = phase(job, "download", short)
        assert result["status"] == "failed" and "disk space" in result["error"], result
    job = jobs.add(clip, "ready", user_id=7)
    monkeypatch.setattr(jb.shutil, "disk_usage", real)
    assert phase(job, "download", Limits())["status"] == "ready"
    monkeypatch.setattr(jb.shutil, "disk_usage", lambda path: Disk())
    result = phase(job, "compute", short)
    assert result["status"] == "failed" and result["error"] == messages.text("error.disk_full_search")
    assert json.loads(result["error_info"]) == {"code": "disk_full_search", "params": {}}
    monkeypatch.setattr(jb.shutil, "disk_usage", real)

    monkeypatch.setattr(search, "estimate_search", lambda plan: search.Estimate(download_mb=600, work_gb=0))
    quota = Limits(download_mb_day_max=1000)
    first, second = jobs.add(clip, "first", user_id=8), jobs.add(clip, "second", user_id=8)
    assert phase(first, "download", quota)["status"] == "ready"
    result = phase(second, "download", quota)
    assert result["status"] == "failed" and "MB of data: you used 600 of 1000 MB" in result["error"], result
    assert phase(jobs.add(clip, "another user", user_id=9), "download", quota)["status"] == "ready"

    broken = jobs.add({"geometry": None}, "broken", user_id=8)  # no params: an unexpected KeyError
    jobs.claim("queued", "downloading", "w1")
    with pytest.raises(KeyError):
        jb.run_phase(str(tmp_path), broken, "download", None, True)
    assert jobs.get(broken)["error"] == f"internal error, ref {broken}"
    assert not os.path.exists(jobs.folder(broken))

    def unencodable(*args, **kwargs):  # a ValueError, but of our own texts: never the request's
        raise UnicodeEncodeError("charmap", "km²", 2, 3, "character maps to <undefined>")
    monkeypatch.setattr(search, "plan_search", unencodable)
    encoding = jobs.add(clip, "encoding", user_id=8)
    jobs.claim("queued", "downloading", "w1")
    with pytest.raises(UnicodeEncodeError):
        jb.run_phase(str(tmp_path), encoding, "download", None, True)
    assert jobs.get(encoding)["error"] == f"internal error, ref {encoding}"


def test_request_limits(monkeypatch, tmp_path):
    """The public site's limits on request values (each overridable, `none` for no limit) refuse
    values over them and fields it does not allow, and give the form its min/max; locally, and for
    limits=None (a user without limits, later), nothing applies."""
    from settings import PUBLIC, Limits
    assert Limits.load() == Limits() and Limits().max_length_max is None and Limits().not_allowed == []
    limits = Limits.load(public=True)
    assert limits.max_length_max == PUBLIC["max_length_max"] == 3000 and "threads" in limits.not_allowed
    monkeypatch.setenv("FINDALINE_LIMIT_MAX_LENGTH_MAX", "4000")
    monkeypatch.setenv("FINDALINE_LIMIT_BUFFER_MAX", "none")
    monkeypatch.setenv("FINDALINE_LIMIT_NOT_ALLOWED", '["update"]')
    changed = Limits.load(public=True)
    assert (changed.max_length_max, changed.buffer_max, changed.not_allowed) == (4000, None, ["update"])
    assert changed.slope_threshold_min == 30
    for key in ("FINDALINE_LIMIT_MAX_LENGTH_MAX", "FINDALINE_LIMIT_BUFFER_MAX", "FINDALINE_LIMIT_NOT_ALLOWED"):
        monkeypatch.delenv(key)

    point = {"lat": 50.1, "lon": 19.7}
    refused = [{**point, "max_length": 3001}, {"area": "coast", "within": "osm:Gozo", "buffer": 600},
               {**point, "prominence_span": 1500}, {**point, "drop_radius": 1001}, {**point, "slope_threshold": 20},
               {**point, "ortho_detail": 51}, {**point, "ortho": "always"}, {**point, "update": "stale"},
               {**point, "coastline": "world"}, {**point, "threads": 2}, {**point, "tile_size": 500},
               {**point, "resolution": 5, "group_distance": 9}, {**point, "group_distance": 1},
               {**point, "end_zone": 5.5}, {**point, "anchor_lift": 2.1}]
    for params in refused:
        with pytest.raises(ValueError):
            web.check_request({"params": params}, limits)
        web.check_request({"params": params}, None)  # no limits
    for params in ({**point, "max_length": 3000, "slope_threshold": 30},
                   {**point, "resolution": 5, "group_distance": 10}, {**point, "max_length": "1500"},
                   {**point, "end_zone": 5, "anchor_lift": 2}):
        web.check_request({"params": params}, limits)
    with pytest.raises(ValueError, match="end_zone: at most 5"):
        web.check_request({"params": {**point, "end_zone": 6}}, limits)
    # Beyond what the search allows anywhere (params.END_ZONE_MAX, ANCHOR_LIFT_MAX): refused without limits too
    for params in ({**point, "end_zone": 21}, {**point, "anchor_lift": 3.5}, {**point, "end_zone": -1}):
        with pytest.raises(ValueError):
            web.check_request({"params": params}, None)
    # The download fields are not allowed at all; a site that allows them again still has their bounds
    reopened = limits.model_copy(update={"not_allowed": []})
    with pytest.raises(ValueError, match="ortho_detail: at most 50"):
        web.check_request({"params": {**point, "ortho_detail": 51}}, reopened)
    web.check_request({"params": {**point, "ortho_detail": 50, "ortho": "always", "source": "geoportal"}}, reopened)
    with pytest.raises(ValueError) as error:
        web.check_request({"params": {**point, "max_length": 3001, "prominence_span": 1500}}, limits)
    assert "max_length: at most 3000" in str(error.value) and "prominence_span: at most 1000" in str(error.value)
    with pytest.raises(ValueError) as error:
        web.check_request({"params": {**point, "threads": 2, "update": "stale"}}, limits)
    assert "threads: not allowed" in str(error.value) and "update: not allowed" in str(error.value)

    fields = {f["name"]: f for f in web.schema(limits)}
    assert not {"threads", "tile_size", "update", "source", "water", "shore_buffer", "fill_gaps", "coastline",
                "ortho", "ortho_detail"} & set(fields)
    assert (fields["max_length"]["max"], fields["slope_threshold"]["min"], fields["group_distance"]["min"]) == (3000, 30, 2)
    assert (fields["end_zone"]["max"], fields["anchor_lift"]["max"]) == (5, 2)
    assert fields["end_zone"]["topic"] == fields["anchor_lift"]["topic"] == "rigging"
    # The page says the bounds in the hint (hint.bounds.*), the help is the catalogue's text alone
    assert fields["max_length"]["help"] == messages.text("field.max_length.help")
    assert fields["group_distance"]["min_factor"] == 2 and fields["max_length"]["min_factor"] is None
    local = {f["name"]: f for f in web.schema()}
    assert local["max_length"]["max"] is None and "threads" in local

    with TestClient(web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False, limits=limits), base_url=LOCAL) as client:
        headers = {"x-findaline-token": TOKEN}
        response = client.post("/api/jobs", json={"params": {**point, "max_length": 3001}}, headers=headers)
        assert response.status_code == 400 and "at most 3000" in response.text
        assert client.post("/api/estimate", json={"params": {**point, "threads": 2}}, headers=headers).status_code == 400
        names = {f["name"] for f in client.get("/api/schema").json()["fields"]}
        assert "threads" not in names
    with TestClient(web.create_app(str(tmp_path), token=TOKEN, start_scheduler=False), base_url=LOCAL) as client:
        assert "threads" in {f["name"] for f in client.get("/api/schema").json()["fields"]}  # locally all


# Numbers pydantic reads (the worker would use 5000) that Python's float() refuses (review A, 1)
SPELLINGS = ["5_e3", "5e_3", "+_5000", "5_000_.", "._5e4"]
POINT = {"lat": 50.1, "lon": 19.7, "radius": 100}


@pytest.mark.parametrize("spelling", SPELLINGS)
def test_request_limits_on_validated_values(tmp_path, settings, account_settings, providers, spelling):
    """The bounds of the request values are checked on the values pydantic read, on /api/jobs and
    /api/estimate: no spelling of a number skips them, a resolution spelled "1_e0" does not skip the
    other bounds, and a value pydantic cannot read is refused."""
    app = _public_app(tmp_path, settings, account_settings, providers)
    a = _clients(app, tmp_path, account_settings, ("a",))["a"]
    for path in ("/api/jobs", "/api/estimate"):
        answer = a.post(path, json={"params": {**POINT, "max_length": spelling}})
        assert answer.status_code == 400 and answer.json()["detail"] == {
            "message": "Longest line: at most 3000 m on this site.", "code": "at_most",
            "params": {"field": "max_length", "max": "3000 m"}}, (path, answer.text)
        answer = a.post(path, json={"params": {**POINT, "resolution": "1_e0", "slope_threshold": 1}})
        assert answer.status_code == 400 and answer.json()["detail"]["message"] ==             "Anchor steepness: at least 30° on this site.", (path, answer.text)
        answer = a.post(path, json={"params": {**POINT, "max_length": "5,000"}})  # pydantic cannot read it
        assert answer.status_code == 400 and answer.json()["detail"] == {
            "message": "Longest line: enter a number.", "code": "not_a_number",
            "params": {"field": "max_length"}}, answer.text
    assert app.state.jobs.all() == []
    a.close()


def _phase_in_this_process(monkeypatch):
    """jobs.run_phase called in the test's process: what it changes there (stdout, the progress
    listeners and text interval, the Nominatim hook) is put back after the test."""
    import osm
    import progress
    monkeypatch.setattr(sys, "stdout", sys.stdout)
    monkeypatch.setattr(progress, "TEXT_INTERVAL", progress.TEXT_INTERVAL)
    monkeypatch.setattr(progress, "_listeners", list(progress._listeners))
    monkeypatch.setattr(osm, "BEFORE_REQUEST", osm.BEFORE_REQUEST)


def test_worker_checks_the_request_limits(tmp_path, monkeypatch):
    """A request that skipped the web's check (written to the queue directly) is refused by the
    worker before any request to a service: plan_search(limits=) and the download phase."""
    import requests

    import jobs as jb
    import search
    from settings import Limits

    def no_network(*args, **kwargs):
        raise AssertionError("a request was sent")
    monkeypatch.setattr(requests.Session, "request", no_network)
    limits = Limits.load(public=True)
    params = jb.search_params({"params": {**POINT, "max_length": "5_e3", "resolution": "1_e0"}})
    with pytest.raises(search.SearchError) as error:
        search.plan_search(params, search.Paths(str(tmp_path), str(tmp_path / "work")), lambda k, t: None,
                           limits=limits)
    assert "max_length: at most 3000" in str(error.value)
    jobs = jb.Jobs(str(tmp_path), public=True)
    job = jobs.add({"params": {**POINT, "drop_radius": "5_e3"}, "geometry": None}, "skipped the web", user_id=7)
    jobs.claim("queued", "downloading", "w1")
    _phase_in_this_process(monkeypatch)
    jb.run_phase(str(tmp_path), job, "download", limits, True)
    assert jobs.get(job)["status"] == "failed" and "Drop: measured within: at most 1000 m" in jobs.get(job)["error"]


DATA = os.path.join(REPO, "tests", "data")
CLIP = {"elevation_file": os.path.join(DATA, "zabi_kon_nmt.tif"), "water": "off", "fill_gaps": "off",
        "ortho": "never", "nmpt": "off"}
SQUARE = {"type": "Polygon", "coordinates": [[[19.7522, 50.1546], [19.7590, 50.1546], [19.7590, 50.1580],
                                              [19.7522, 50.1580], [19.7522, 50.1546]]]}


def _plan(tmp_path, limits, **values):
    import search
    from params import SearchParams
    paths = search.Paths(str(tmp_path), str(tmp_path / "work"))
    return search.plan_search(SearchParams(**{**CLIP, **values}), paths, lambda kind, text: None, limits=limits)


def test_search_limits_before_requests(tmp_path, monkeypatch):
    """A `within` box or a Nominatim area over the limit is refused before OpenStreetMap is asked
    for its coastline or cliffs (a fake Nominatim counts the calls); the area, the pixels of a circle
    or a tile and the tiles before any data; nothing is checked without limits."""
    import osm
    import search
    from settings import Limits
    from shapely.geometry import box, mapping
    calls = {"search": 0, "theme": 0}

    def fake_search(name, cache_dir, whole=False):
        calls["search"] += 1
        return {"geojson": mapping(box(14.0, 35.7, 15.0, 36.5))}  # about 8000 km²

    def fake_theme(*args, **kwargs):
        calls["theme"] += 1
        return []
    monkeypatch.setattr(osm, "search", fake_search)
    monkeypatch.setattr(osm, "theme", fake_theme)
    limits = Limits(region_km2_max=2500)
    for values in ({"area": "coast", "within": "osm:Big island"}, {"area": "osm:Big island"},
                   {"geometry": SQUARE, "within": "osm:Big island"}):
        with pytest.raises(search.SearchError) as error:
            _plan(tmp_path, limits, **values)
        assert "at most 2500 km²" in str(error.value), error.value
    assert calls == {"search": 3, "theme": 0}
    with pytest.raises(search.SearchError):
        _plan(tmp_path, limits, area="cliffs", within="35.0,14.0,36.5,15.0")  # a box: no request at all
    assert calls == {"search": 3, "theme": 0}

    point = {"northing": 254608, "easting": 553966, "radius": 150}
    with pytest.raises(search.SearchError) as error:
        _plan(tmp_path, Limits(grid_mpx_max=0.1), **point)
    assert "million pixels" in str(error.value) and "--resolution" in str(error.value)
    assert _plan(tmp_path, Limits(grid_mpx_max=1), **point).grid.width < 1000
    with pytest.raises(search.SearchError) as error:
        _plan(tmp_path, Limits(area_km2_max=0.1), geometry=SQUARE)
    assert "km²" in str(error.value)
    with pytest.raises(search.SearchError) as error:
        _plan(tmp_path, Limits(tiles_max=2), geometry=SQUARE, max_length=150, tile_size=150)
    assert "tiles" in str(error.value)
    with pytest.raises(search.SearchError):  # the overlap alone is over the pixels
        _plan(tmp_path, Limits(grid_mpx_max=0.5), geometry=SQUARE, max_length=1000)
    with pytest.raises(search.SearchError) as error:
        _plan(tmp_path, Limits(group_distance_min_res=2), **point, resolution=5, group_distance=8)
    assert "group_distance: at least 10" in str(error.value)
    plan = _plan(tmp_path, Limits(grid_mpx_max=3), geometry=SQUARE, max_length=150)
    assert plan.grid.width * plan.grid.height <= 3e6
    plan.limits = Limits(download_mb_max=3000)
    with pytest.raises(search.SearchError) as error:
        search.check_estimate(plan, search.Estimate(download_mb=5000, work_gb=1))
    plan.limits = Limits(download_mb_max=6000)
    search.check_estimate(plan, search.Estimate(download_mb=5000, work_gb=1))


def test_box_grid_limit(tmp_path, monkeypatch):
    """box_mpx_max counts the whole grid of an area (its bounding box with the margin: 1090 x 984 pixels
    for SQUARE at the clip's 1 m): a grid just under it is planned, one just over refused with its code
    and both values; it comes after the area, the bounding box and the resolution, before the tiles' pixels and count;
    without limits (or without this one) the same area is planned. Its public value, the environment
    line over it, and the form's estimate, which words the refusal with its text."""
    import dataclasses
    from types import SimpleNamespace

    import jobs as jb
    import messages
    import search
    from settings import PUBLIC, Limits
    pixels = 1090 * 984
    plan = _plan(tmp_path, Limits(box_mpx_max=pixels / 1e6), geometry=SQUARE)  # exactly at the limit: planned
    assert plan.grid.width * plan.grid.height == pixels
    with pytest.raises(search.SearchError) as error:  # one pixel over it
        _plan(tmp_path, Limits(box_mpx_max=(pixels - 1) / 1e6), geometry=SQUARE)
    assert error.value.code == "box_grid_too_large" and error.value.params == {"mpx": 2, "max": 1.072559}, error.value
    assert "2 million pixels" in str(error.value) and "--resolution" in str(error.value), error.value
    # the public value: a grid of exactly 550 million pixels passes, one pixel more reads 551, over its limit
    search._check_box_grid(SimpleNamespace(width=25_000, height=22_000), Limits(box_mpx_max=PUBLIC["box_mpx_max"]))
    with pytest.raises(search.SearchError) as error:
        search._check_box_grid(SimpleNamespace(width=550_000_001, height=1), Limits(box_mpx_max=PUBLIC["box_mpx_max"]))
    assert error.value.params == {"mpx": 551, "max": 550} and "551 million pixels" in str(error.value), error.value
    for limits in (None, Limits(), Limits(grid_mpx_max=3, tiles_max=300)):
        grid = _plan(tmp_path, limits, geometry=SQUARE).grid
        assert grid.width * grid.height == pixels, limits
    # the order: the area, its bounding box, the resolution and the grid's own box first, then this one, then the
    # tiles' pixels and their count. SQUARE's own box is 0.49 by 0.38 km, its grid with the margin 1.09 by 0.98 km.
    for limits, values, code in (
            (Limits(box_mpx_max=1.07, area_km2_max=0.1), {}, "area_too_large"),
            (Limits(box_mpx_max=1.07, bbox_km_max=0.3), {}, "box_too_large"),
            (Limits(box_mpx_max=1.07, resolution_max=0.5), {}, "at_most"),  # the clip's 1 m over 0.5
            (Limits(box_mpx_max=1.07, bbox_km_max=0.6), {}, "box_too_large"),  # the grid's box, not the area's
            (Limits(box_mpx_max=1.07, grid_mpx_max=0.5), {"max_length": 1000}, "box_grid_too_large"),
            (Limits(grid_mpx_max=0.5), {"max_length": 1000}, "grid_too_large"),
            (Limits(box_mpx_max=1.07, tiles_max=2), {"max_length": 150, "tile_size": 150}, "box_grid_too_large"),
            (Limits(tiles_max=2), {"max_length": 150, "tile_size": 150}, "too_many_tiles")):
        with pytest.raises(search.SearchError) as error:
            _plan(tmp_path, limits, geometry=SQUARE, **values)
        assert error.value.code == code, (limits, error.value)
        if limits.bbox_km_max == 0.6:  # the grid's sides: 1.09 over the limit rounded up, 0.98 over it too
            assert error.value.params == {"width": 2, "height": 1, "max": 0.6}, error.value.params
    # a data source that cannot be fetched finer than its cells refuses a finer Grid size before this limit
    choose = search.src.choose_source

    def coarse_service(*args, **kwargs):
        source, reason = choose(*args, **kwargs)
        nmt = object.__new__(search.src.WcsTiles)  # a WCS layer of 2 m cells without a finer fetch
        nmt.fetch_res, nmt.native_res = None, 2.0
        return dataclasses.replace(source, nmt=nmt), reason
    monkeypatch.setattr(search.src, "choose_source", coarse_service)
    with pytest.raises(search.SearchError) as error:
        _plan(tmp_path, Limits(box_mpx_max=0.001), geometry=SQUARE, resolution=1)
    assert error.value.code == "resolution_finer_than_data", error.value
    monkeypatch.setattr(search.src, "choose_source", choose)

    assert PUBLIC["box_mpx_max"] == 550 and Limits.load(public=True).box_mpx_max == 550  # the user's, 2026-12-14
    assert PUBLIC["lines_max"] == 3_000_000 and Limits.load(public=True).lines_max == 3_000_000  # the user's, 2026-12-09
    # the disk margin holds the work folder's estimate of a box of box_mpx_max (the user's, 2026-12-09; 20 before)
    assert PUBLIC["free_disk_gb_min"] == 30 and Limits.load(public=True).free_disk_gb_min == 30
    assert Limits.load().box_mpx_max is None  # locally: no limit unless set
    monkeypatch.setenv("FINDALINE_LIMIT_BOX_MPX_MAX", "250")
    assert Limits.load(public=True).box_mpx_max == 250
    monkeypatch.setenv("FINDALINE_LIMIT_BOX_MPX_MAX", "none")
    assert Limits.load(public=True).box_mpx_max is None
    monkeypatch.setenv("FINDALINE_LIMIT_BOX_MPX_MAX", "0")
    with pytest.raises(ValueError):
        Limits.load(public=True)

    request = {"params": {**CLIP}, "geometry": SQUARE}
    with pytest.raises(search.SearchError) as error:
        jb.quick_estimate(str(tmp_path), request, Limits(box_mpx_max=1.07))
    detail = messages.user_error(error.value).detail(public=True)
    assert detail["code"] == "box_grid_too_large" and detail["params"] == {"mpx": 2, "max": 1.07}, detail
    assert detail["message"] == ("The box around the area is too large at this Grid size (2 million cells, limit "
                                 "1.07). Search parts of it one by one, or use a larger Grid size."), detail
    assert jb.quick_estimate(str(tmp_path), request, None)["tiles"] == 1


def _too_many_tiles(tmp_path):
    """The refusal of SQUARE in tiles of 150 m (Longest line 150 m) over a limit of 2 tiles: its code and values."""
    import search
    from settings import Limits
    with pytest.raises(search.SearchError) as error:
        _plan(tmp_path, Limits(tiles_max=2), geometry=SQUARE, max_length=150, tile_size=150)
    assert error.value.code == "too_many_tiles" and error.value.params == {"n": 12, "max": 2}, error.value
    return error.value


def test_too_many_tiles_advice_on_the_page(tmp_path):
    """The page's refusal of too many tiles names a shorter Longest line beside a smaller area and a larger Grid size
    (the user's text of 2026-12-14): a tile's overlap (the longest line and the terrain around its anchors) takes its
    share of the tile's pixels, so a shorter line leaves a larger core and fewer tiles."""
    import messages
    detail = messages.user_error(_too_many_tiles(tmp_path)).detail(public=True)
    assert detail == {"message": "The area needs 12 tiles, limit 2. Use a smaller area, a larger Grid size, or a "
                                 "shorter Longest line.", "code": "too_many_tiles", "params": {"n": 12, "max": 2}}, detail


def test_too_many_tiles_advice_on_the_command_line(tmp_path):
    """The command line's refusal of too many tiles names the overlap's two parts, --max-length and --prominence-span,
    beside a smaller area and a coarser --resolution (the user's text of 2026-12-14)."""
    assert str(_too_many_tiles(tmp_path)) == ("The area spans 12 tiles of 150 m, at most 2 on this site: a smaller "
                                              "area, a shorter --max-length, a smaller --prominence-span or a coarser "
                                              "--resolution")


def test_public_area_limit_at_its_edge(tmp_path):
    """The public area limit (200 km² since the user's choice of 2026-12-14; 100 before): a drawn square of 199.99 km²
    passes the area's check and one of 200.5 km² is refused by it with its code and both values, measured as the check
    measures (area.size_km2). A box limit of 1 Mpx refuses the first right after the area's check, so nothing of the
    square's terrain is needed."""
    import math

    import shapely.geometry

    import area as ar
    import search
    from settings import PUBLIC, Limits
    assert PUBLIC["area_km2_max"] == 200 and Limits.load(public=True).area_km2_max == 200

    def square(km2):  # around the clip, scaled until area.size_km2 gives km2
        lat, lon, side = 50.156, 19.755, math.sqrt(km2) * 1000
        for _ in range(3):
            dlat, dlon = side / 2 / 111_320, side / 2 / (111_320 * math.cos(math.radians(lat)))
            ring = [[lon - dlon, lat - dlat], [lon + dlon, lat - dlat], [lon + dlon, lat + dlat],
                    [lon - dlon, lat + dlat], [lon - dlon, lat - dlat]]
            geometry = {"type": "Polygon", "coordinates": [ring]}
            side *= math.sqrt(km2 / ar.size_km2(shapely.geometry.shape(geometry)))
        assert abs(ar.size_km2(shapely.geometry.shape(geometry)) - km2) < 0.005
        return geometry
    limits = Limits(area_km2_max=PUBLIC["area_km2_max"], box_mpx_max=1)
    with pytest.raises(search.SearchError) as error:
        _plan(tmp_path, limits, geometry=square(199.99))
    assert error.value.code == "box_grid_too_large", error.value  # past the area's check
    with pytest.raises(search.SearchError) as error:
        _plan(tmp_path, limits, geometry=square(200.5))
    assert error.value.code == "area_too_large" and error.value.params == {"km2": 200.5, "max": 200}, error.value
    assert "200.5 km², at most 200 km² on this site" in str(error.value), error.value


def test_public_disk_margin_holds_every_source():
    """The public disk margin (free_disk_gb_min) holds the largest work folder a search within the public limits can
    need by its own estimate, for every source: search.estimate_search's terms (work_bytes and AREA_TEMP_BYTES a pixel
    of the whole grid, the largest tile's copies at tile_bytes, ACCESS_DISK_BYTES a pixel with the access mark) at a
    box of box_mpx_max and a tile of grid_mpx_max, with every option a web search may get that writes: the water and
    the gaps filled, the surface model with its obstacles, the access mark (a slope file is the command line's only).
    docs/public-site.md's FREE_DISK_GB_MIN row and docs/performance.md ("The public site's `box_mpx_max`", 550 Mpx)
    state the result: at most 29.4 GB at 550 Mpx (british_columbia), a box of about 561 Mpx the edge."""
    from types import SimpleNamespace

    import search
    import sources as src
    from settings import PUBLIC
    box, tile = PUBLIC["box_mpx_max"] * 1e6, PUBLIC["grid_mpx_max"] * 1e6
    params = SimpleNamespace(water="fill", fill_gaps="on", slope_file=None)
    bounds = {}
    for sid, source in src.SOURCES.items():
        surface = source.nmpt is not None
        plan = SimpleNamespace(params=params, source=source, nmpt=surface, obstacles=surface and source.obstacles,
                               access_on=True)
        work = box * (search.work_bytes(plan) + search.AREA_TEMP_BYTES + search.ACCESS_DISK_BYTES)
        bounds[sid] = (work + tile * search.tile_bytes(plan)) / 1e9
    assert bounds
    margin = PUBLIC["free_disk_gb_min"]
    over = {sid: round(gb, 3) for sid, gb in bounds.items() if gb > margin}
    assert not over, f"the work folder's bound at {PUBLIC['box_mpx_max']:g} Mpx is over the {margin} GB margin: {over}"
    sid, gb = max(bounds.items(), key=lambda kv: kv[1])
    assert round(gb, 1) == 29.4, (f"the largest bound is now {gb:.2f} GB ({sid}): update docs/public-site.md's "
                                  "FREE_DISK_GB_MIN row and docs/performance.md (\"The public site's "
                                  "`box_mpx_max`\") to it")


def test_estimate_answer_for_the_form(tmp_path, monkeypatch):
    """/api/estimate's answer (jobs.quick_estimate): the facts the form's bar draws and two flags, `at_least`
    (search.Estimate's: the download is a lower bound) and `disk_shown` (the form shows the working disk). The disk is
    shown only where it passes the command line's bound (search.CONFIRM_DISK_GB: over it, not at it, as the command
    line's own question) and only off a public site: a public site's lane says no for its limits and for a task
    without limits (an administrator's, an account's set unlimited) alike (the user, 2026-12-03). `reasons` is there
    and always empty: the command line's cost lines (which the form counted as warnings until 2026-12-02, one naming
    the work folder) stay in search.Estimate for the command line's question, and no part of that folder's path is in
    the answer; the key stays for a page loaded before, whose bundle spreads it."""
    import math

    import jobs as jb
    import search
    from settings import Limits
    limits = Limits.load(public=True)
    monkeypatch.setattr(jb, "PUBLIC_TEXTS", True)  # a public site's lane (run_quick's `public`)
    request = {"params": {**CLIP}, "geometry": SQUARE}
    answer = jb.quick_estimate(str(tmp_path), request, limits)
    assert set(answer) == {"messages", "reasons", "download_mb", "at_least", "work_gb", "disk_shown", "source", "tiles",
                           "resolution", "km2", "area"}
    assert answer["reasons"] == [] and answer["at_least"] is False and answer["disk_shown"] is False, answer
    assert answer["download_mb"] == 0 and answer["work_gb"] < search.CONFIRM_DISK_GB and answer["tiles"] == 1, answer
    assert round(answer["km2"], 2) == 0.18, answer
    seen = {}
    estimate_search = search.estimate_search

    def lower_bound(plan):
        estimate = estimate_search(plan)
        seen["reasons"], seen["work"], seen["work_gb"] = list(estimate.reasons), plan.paths.work, estimate.work_gb
        estimate.at_least, estimate.download_mb = True, 310.4
        return estimate
    monkeypatch.setattr(search, "estimate_search", lower_bound)
    monkeypatch.setattr(search, "CONFIRM_DISK_GB", 0)  # the clip's working grids pass it
    # a public site: nobody sees the disk, whatever the task's limits
    for task_limits in (limits, None):
        answer = jb.quick_estimate(str(tmp_path), request, task_limits)
        assert answer["disk_shown"] is False and answer["at_least"] is True and answer["download_mb"] == 310, answer
        assert answer["reasons"] == [], answer
        # the command line's lines: an area is always asked about; the disk's line names the work folder
        assert len(seen["reasons"]) == 2 and seen["reasons"][0].startswith("area of 0.18 km² in 1 tile(s)"), seen
        assert seen["reasons"][1].startswith("working grids take about") and seen["reasons"][1].endswith(seen["work"]), seen
        text = json.dumps(answer)
        assert "working grids" not in text and "tile(s)" not in text, answer
        folder = os.path.basename(seen["work"])  # work/estimates/<a name per request>
        assert len(folder) == 32 and folder not in text and "estimates" not in text and str(tmp_path.name) not in text, text
    # the local app: the disk over the bound is shown; exactly at the bound it is not (nor asked about)
    monkeypatch.setattr(jb, "PUBLIC_TEXTS", False)
    local = jb.quick_estimate(str(tmp_path), request, None)
    assert local["disk_shown"] is True and local["reasons"] == [] and local["work_gb"] == round(seen["work_gb"], 2), local
    work = seen["work_gb"]
    assert work > 0
    monkeypatch.setattr(search, "CONFIRM_DISK_GB", work)
    assert jb.quick_estimate(str(tmp_path), request, None)["disk_shown"] is False and len(seen["reasons"]) == 1, seen
    monkeypatch.setattr(search, "CONFIRM_DISK_GB", math.nextafter(work, 0))
    assert jb.quick_estimate(str(tmp_path), request, None)["disk_shown"] is True and len(seen["reasons"]) == 2, seen
    assert jb.quick_estimate(str(tmp_path), request, Limits.load())["disk_shown"] is True  # local limits change nothing


def test_older_size_refusals_read_over_their_limit(tmp_path):
    """The refusals of a tile's or a grid's pixels, of a circle's grid and of the search's box show their numbers
    rounded up (a side within the box's limit rounded, never above the limit), so a search just over a limit never
    reads at or under it, nor a side within it over it; the comparison stays exact."""
    import math
    from types import SimpleNamespace

    import search
    from params import SearchParams
    from settings import Limits
    # grid_too_large: an area within one core is one grid, its own pixels count (64 000 001: 65, over 64)
    params = SearchParams(**CLIP, geometry=SQUARE)
    search._check_tiles(SimpleNamespace(width=8000, height=8000), params, 1.0, 1e9, Limits(grid_mpx_max=64))
    with pytest.raises(search.SearchError) as error:
        search._check_tiles(SimpleNamespace(width=64_000_001, height=1), params, 1.0, 1e9, Limits(grid_mpx_max=64))
    assert error.value.code == "grid_too_large" and error.value.params == {"mpx": 65, "max": 64}, error.value
    assert "65 million pixels" in str(error.value), error.value
    # circle_grid_too_large: the clip's circle of 250 m (about 1.2 Mpx with its margin: rounding to the nearest
    # would read 1, under the limit) one pixel over its limit reads 2
    point = {"northing": 254608, "easting": 553966, "radius": 250}
    grid = _plan(tmp_path, None, **point).grid
    pixels = grid.width * grid.height
    assert 1_000_000 < pixels < 1_500_000, pixels
    with pytest.raises(search.SearchError) as error:
        _plan(tmp_path, Limits(grid_mpx_max=(pixels - 1) / 1e6), **point)
    assert error.value.code == "circle_grid_too_large", error.value
    assert error.value.params["mpx"] == 2 > error.value.params["max"], error.value.params
    assert "2 million pixels" in str(error.value), error.value
    # box_too_large: 75.4 by 40.2 km at the equator reads 76 by 40 (the side within the limit as it is)
    limits = Limits(bbox_km_max=75)
    with pytest.raises(search.SearchError) as error:
        search._check_box(limits, 0.0, 0.0, 75.4 / 111.32, 40.2 / 110.57)
    assert error.value.code == "box_too_large" and error.value.params == {"width": 76, "height": 40, "max": 75}
    assert "76 × 40 km" in str(error.value), error.value
    with pytest.raises(search.SearchError) as error:  # the other side over it, one within it rounded up as before
        search._check_box(limits, 0.0, 0.0, 74.6 / 111.32, 75.01 / 110.57)
    assert error.value.params == {"width": 75, "height": 76, "max": 75}, error.value.params
    search._check_box(limits, 0.0, 0.0, 74.99 / 111.32, 74.99 / 110.57)  # within the limit: planned
    # a fractional limit: a side within it never reads above it (74.55 reads 74), the side over it reads above it
    with pytest.raises(search.SearchError) as error:
        search._check_box(Limits(bbox_km_max=74.6), 0.0, 0.0, 74.55 / 111.32, 74.7 / 110.57)
    assert error.value.params == {"width": 74, "height": 75, "max": 74.6}, error.value.params
    assert "74 × 75 km" in str(error.value), error.value


def _square(lon, lat, d=0.01):
    return [[lon, lat], [lon + d, lat], [lon + d, lat + d], [lon, lat + d], [lon, lat]]


# Review B: two 1 km² squares about 560 km apart (Gdańsk, Kraków), and a circle of 100 km at 40 m
FAR_APART = {"type": "MultiPolygon", "coordinates": [[_square(18.6, 54.35)], [_square(20.0, 49.3)]]}
HUGE_CIRCLE = {"lat": 52.0, "lon": 19.0, "radius": 100_000, "resolution": 40, "source": "geoportal"}


def test_bounding_box_limits_before_requests(tmp_path, monkeypatch, settings, account_settings, providers):
    """Under the public limits a huge circle (radius, resolution, area) and two small areas far apart
    (the bounding box) are refused by the web, by plan_search, by the quick lane's estimate and by
    the download phase, before a single request (each would have asked the sheet index and
    Overpass for every 0.25° tile of the box); without limits they are planned as before."""
    import requests

    import jobs as jb
    import search
    from settings import Limits
    sent = []

    def no_network(self, method, url, *args, **kwargs):
        sent.append(url)
        raise AssertionError(f"a request was sent: {url}")
    monkeypatch.setattr(requests.Session, "request", no_network)
    limits = Limits.load(public=True)
    assert (limits.radius_max, limits.resolution_max, limits.bbox_km_max) == (3500, 30, 75)
    far = {"params": {"resolution": 30, "source": "geoportal"}, "geometry": FAR_APART}
    huge = {"params": HUGE_CIRCLE, "geometry": None}

    def without_source(request):  # the web refuses the field itself (not_allowed); here the bounds are checked
        return {**request, "params": {k: v for k, v in request["params"].items() if k != "source"}}
    with pytest.raises(ValueError) as error:
        web.check_request(without_source(huge), limits)
    assert "radius: at most 3500" in str(error.value) and "resolution: at most 30" in str(error.value)
    web.check_request(without_source(far), limits)  # its values pass: its box is the plan's to refuse
    paths = search.Paths(str(tmp_path), str(tmp_path / "work"))
    for request, text in ((huge, "radius: at most 3500"), (far, "bounding box"),
                          ({"params": {**HUGE_CIRCLE, "radius": 3500, "resolution": 30}}, None)):
        params = jb.search_params(request)
        if text is None:  # within the bounds: planned (its estimate asks the index)
            search.plan_search(params, paths, lambda k, t: None, limits=limits)
            continue
        with pytest.raises(search.SearchError) as error:
            search.plan_search(params, paths, lambda k, t: None, limits=limits)
        assert text in str(error.value), error.value
        with pytest.raises(search.SearchError):
            jb.quick_estimate(str(tmp_path), request, limits)
    with pytest.raises(search.SearchError) as error:  # the area limit applies to circles too
        search.plan_search(jb.search_params({"params": {**HUGE_CIRCLE, "radius": 3000, "resolution": 30}}), paths,
                           lambda k, t: None, limits=limits.model_copy(update={"area_km2_max": 20}))
    assert "The circle covers 28.3 km², at most 20 km²" in str(error.value)
    jobs = jb.Jobs(str(tmp_path), public=True)
    _phase_in_this_process(monkeypatch)
    for request in (far, huge):
        job = jobs.add(request, "far apart", user_id=7)
        jobs.claim("queued", "downloading", "w1")
        jb.run_phase(str(tmp_path), job, "download", limits, True)
        assert jobs.get(job)["status"] == "failed", jobs.get(job)
    app = _public_app(tmp_path, settings, account_settings, providers)
    a = _clients(app, tmp_path, account_settings, ("a",))["a"]
    for path in ("/api/jobs", "/api/estimate"):
        answer = a.post(path, json=without_source(huge))
        assert answer.status_code == 400 and "radius: at most 3500" in answer.text
    fields = {f["name"]: f for f in a.get("/api/schema").json()["fields"]}
    assert fields["radius"]["max"] == 3500 and fields["resolution"]["max"] == 30
    a.close()
    assert sent == []
    plan = search.plan_search(jb.search_params(far), paths, lambda k, t: None, limits=Limits())  # locally
    assert plan.grid.height * plan.resolution > 500_000


def test_search_limits_of_anchors_and_lines(tmp_path, monkeypatch):
    """Too many anchors or lines stop the search with a hint, before the profiles; the lines' hint is
    the advice that applies to the search's settings (messages.line_advice)."""
    import messages
    import search
    from settings import Limits
    monkeypatch.setattr(search, "REFUSE_FACTOR", float("inf"))  # the checks of the search's own pairs (the
    # estimate before them refuses these first: tests/test_sample_estimate.py)
    point = {"northing": 254608, "easting": 553966, "radius": 150}
    for limits, text, code, extra in (
            (Limits(anchors_max=10), "anchors, at most 10", "too_many_anchors", {}),
            (Limits(lines_max=5, lines_early_stop=False), "lines, at most 5", "too_many_lines", {}),
            (Limits(lines_max=5), "more than 5 lines (the search stopped at", "too_many_lines_early",
             {"model": "sag", "end_zone": 3})):
        plan = _plan(tmp_path, limits, **point, **extra)
        with pytest.raises(search.SearchError) as error:
            search.find_lines(plan, search.prepare_data(plan))
        hint = "--resolution" if code == "too_many_anchors" else "a lower --max-length"
        assert text in str(error.value) and hint in str(error.value), error.value
        assert "--min-height" not in str(error.value) and "--min-drop" not in str(error.value), error.value
        assert error.value.code == code and error.value.params["max"] in (5, 10), error.value.params
        if code != "too_many_anchors":
            assert error.value.params["advice"] == messages.line_advice(plan.params), error.value.params
            assert ("--end-zone 0" in str(error.value)) == bool(extra), error.value
            assert "the strongest first: --same-line-square 5;" in str(error.value), error.value
        import gc
        gc.collect()


def test_lines_refused_for_memory(tmp_path, monkeypatch):
    """Lines that would not fit with the grids into the memory free when the search started are
    refused before their coordinates; the command line (no limits) never checks it."""
    from types import SimpleNamespace
    import params as pm
    import mapping
    import search
    from settings import Limits
    point = {"northing": 254608, "easting": 553966, "radius": 150}
    assert _plan(tmp_path, None, **point).memory is None
    monkeypatch.setattr(search, "REFUSE_FACTOR", float("inf"))  # the checks of the search's own pairs (the
    # estimate before them refuses these first: tests/test_sample_estimate.py)
    monkeypatch.setattr(search, "profile_points", lambda lines: 0)  # a circle's profiles: below
    monkeypatch.setattr(mapping, "coordify", lambda *a: pytest.fail("coordinates of lines over the memory"))
    for early, code in ((False, "too_many_lines_memory"), (True, "too_many_lines_memory_early")):
        plan = _plan(tmp_path, Limits(lines_early_stop=early), **point)
        assert plan.memory is not None
        pixels = plan.grid.width * plan.grid.height
        plan.memory = int(search.memory_needed(pixels, 4))  # the grids and 4 lines
        with pytest.raises(search.SearchError) as error:
            search.find_lines(plan, search.prepare_data(plan))
        assert error.value.code == code and error.value.params["max"] == 4, error.value
        assert ("more than 4 lines" in str(error.value)) == early, error.value
    # A user without limits (the worker plans with limits=None) keeps the compute slot's budget,
    # and the early stop at it, switched by the server's setting (Plan.early_stop)
    for early, code in ((True, "too_many_lines_memory_early"), (False, "too_many_lines_memory")):
        plan = _plan(tmp_path, None, **point)
        assert plan.limits is None and plan.early_stop
        plan.memory, plan.early_stop = int(search.memory_needed(pixels, 4)), early
        with pytest.raises(search.SearchError) as error:
            search.find_lines(plan, search.prepare_data(plan))
        assert error.value.code == code and error.value.params["max"] == 4, error.value
    import gc
    gc.collect()
    # A circle keeps the profile of every line: 10 lines fit without their profiles, 5 with them (each profile as
    # large as its line: 5 lines and their profiles take 2 x 5 x LINE_BYTES and the sectors' 4 B x 5², less than
    # 10 lines and 4 B x 10²; 6 lines more)
    plan = SimpleNamespace(limits=None, memory=int(search.memory_needed(0, 10)),
                           params=pm.with_slope(pm.SearchParams(lat=50, lon=19), 1.0))  # as plan_search resolves it
    search._check_lines(plan, 10)
    points = 10 * (search.LINE_BYTES // search.PROFILE_POINT_BYTES)  # each profile as large as its line
    assert plan.memory == 10 * search.LINE_BYTES + search.WARD_SPOT_BYTES * 10 ** 2
    with pytest.raises(search.SearchError) as error:
        search._check_lines(plan, 10, 0, points)
    assert error.value.params["max"] == 5, error.value.params


def test_large_circle_keeps_the_spots_profiles(tmp_path, monkeypatch):
    """A circle keeps the profile of every line while they fit into CIRCLE_PROFILES_BYTES, else only
    those of the lines shown for the spots (as an area), and its lines are then not refused for them."""
    import search
    from settings import Limits
    monkeypatch.setattr(search, "REFUSE_FACTOR", float("inf"))  # the checks of the search's own pairs (the
    # estimate before them could refuse the memory at its lines: tests/test_sample_estimate.py)
    point = {"northing": 254608, "easting": 553966, "radius": 150}
    plan = _plan(tmp_path / "small", Limits(), **point)
    every = search.find_lines(plan, search.prepare_data(plan))
    assert len(every.results.profiles) == len(every.results) > len(every.spot_groups)
    monkeypatch.setattr(search, "CIRCLE_PROFILES_BYTES", 1)
    plan = _plan(tmp_path / "large", Limits(), **point)
    plan.memory = int(search.memory_needed(plan.grid.width * plan.grid.height, len(every.results)))
    spots = search.find_lines(plan, search.prepare_data(plan))
    assert set(spots.results.profiles) == set(spots.spot_groups.rep.tolist())
    assert spots.results.profiles[spots.spot_groups.rep[0]] == every.results.profiles[every.spot_groups.rep[0]]
    import gc
    gc.collect()


def test_memory_warning(monkeypatch):
    """The worker warns at its start when the largest search the limits allow does not fit."""
    import mapping
    import search
    from settings import Limits
    limits = Limits(grid_mpx_max=36, lines_max=20_000_000)
    monkeypatch.setattr(search, "available_memory", lambda: 8 * 2 ** 30)
    warning = search.memory_warning(limits)
    sectors = search.WARD_SPOT_BYTES * mapping.SECTOR_WARD_SPOTS ** 2  # Ward's clustering at its cap: 400 MB
    fits = int((8 * 2 ** 30 - 36e6 * search.PIXEL_BYTES - sectors) // search.LINE_BYTES)
    assert fits > mapping.SECTOR_WARD_SPOTS
    assert warning and f"FINDALINE_LIMIT_LINES_MAX={fits}" in warning, warning
    assert search.memory_warning(Limits(grid_mpx_max=36, lines_max=fits)) is None
    assert search.memory_warning(Limits(grid_mpx_max=36, lines_max=fits + 1))
    assert search.memory_warning(Limits()) is None and search.memory_warning(None) is None


def test_public_limits_fit_the_worker_memory():
    """The public limits of grids and lines fit into compose.yaml's default WORKER_MEMORY."""
    import re
    import search
    from settings import PUBLIC
    compose = open(os.path.join(REPO, "compose.yaml"), encoding="utf-8").read()
    gib = int(re.search(r"mem_limit: \$\{WORKER_MEMORY:-(\d+)g\}", compose).group(1))
    assert search.memory_needed(PUBLIC["grid_mpx_max"] * 1e6, PUBLIC["lines_max"]) <= gib * 2 ** 30


def test_memory_of_compute_slots(tmp_path, monkeypatch):
    """Several compute slots share the memory free at the worker's start, less the quick lane's
    largest grid and the download processes: each search gets its slot's budget as Plan.memory and
    for its tiles (not the memory free when it starts), and the warning at the start is per slot.
    One slot (the local app, the default) and the command line are as before."""
    import search
    from settings import PUBLIC, Limits
    gib = 2 ** 30
    monkeypatch.setattr(search, "available_memory", lambda: 20 * gib)
    public = Limits(**PUBLIC)
    assert search.slot_memory(public) is None  # one slot
    vps = public.model_copy(update={"compute_slots": 2, "download_slots": 2})  # docs/deployment.md
    budget = search.slot_memory(vps)
    quick = search.memory_needed(search.MAX_MEASURED_PX ** 2, 0)
    assert budget == int((20 * gib - quick - 2 * search.DOWNLOAD_PROCESS_BYTES) // 2)
    assert 8 * gib < budget < 8.5 * gib
    # The room the slots share (the worker's shared memory budget, jobs.Scheduler.budget): what slot_memory divides,
    # whole; each search still gets its slot's share. With one slot no budget, and none without both values
    assert search.compute_room(public) is None and public.reservation() is None
    assert search.compute_room(vps) == int(20 * gib - quick - 2 * search.DOWNLOAD_PROCESS_BYTES)
    assert vps.reservation() == (PUBLIC["memory_fixed_gb"] * 1e9, PUBLIC["memory_pixel_bytes"]) == (3e9, 45)
    for unset in ("memory_fixed_gb", "memory_pixel_bytes"):
        assert vps.model_copy(update={unset: None}).reservation() is None
    assert Limits(compute_slots=3).reservation() is None  # the local app: no budget unless both are set
    # The largest public search fits into one of the VPS's two slots, not into one of three or of eight
    assert search.memory_warning(vps, budget) is None
    three = vps.model_copy(update={"compute_slots": 3})
    slot = search.slot_memory(three)
    assert 5.5 * gib < slot < 6 * gib
    fits = search.lines_fitting(slot, PUBLIC["grid_mpx_max"] * 1e6)
    # by hand at search.LINE_BYTES 1 000: (6 021 407 914 - 64e6 x 50 - 4 x 10 000²) // 1 000; the need 6.6e9 B
    assert search.LINE_BYTES == 1000 and fits == 2_421_407 < PUBLIC["lines_max"]
    warning = search.memory_warning(three, slot)
    assert warning and "needs about 6.1 GiB, 5.6 GiB for each of 3 compute slots" in warning, warning
    assert f"FINDALINE_LIMIT_LINES_MAX={fits} would fit" in warning and "FINDALINE_LIMIT_COMPUTE_SLOTS" in warning
    eight = vps.model_copy(update={"compute_slots": 8})
    warning = search.memory_warning(eight, search.slot_memory(eight))
    assert warning and "for each of 8 compute slots" in warning and "FINDALINE_LIMIT_COMPUTE_SLOTS" in warning
    assert search.memory_warning(vps) is None  # one slot's warning: the memory free now

    # The budget is the search's memory and sizes its tiles, with limits or without
    point = {"northing": 254608, "easting": 553966, "radius": 150}
    assert _plan(tmp_path, None, **point).memory is None and _plan(tmp_path, Limits(), **point).memory == 20 * gib
    paths = search.Paths(str(tmp_path), str(tmp_path / "work"))
    from params import SearchParams
    for limits in (None, Limits()):
        plan = search.plan_search(SearchParams(**CLIP, **point), paths, lambda k, t: None, limits=limits,
                                  memory=budget)
        assert plan.memory == budget
    wide = {"type": "Polygon", "coordinates": [[[19.74, 50.15], [19.77, 50.15], [19.77, 50.165], [19.74, 50.165],
                                                [19.74, 50.15]]]}  # 2.1 × 1.7 km, planned only
    area = SearchParams(**CLIP, geometry={"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {}, "geometry": wide}]}, max_length=150)
    small = 300 * 300 * search.PIXEL_BYTES // search.TILE_MEMORY_SHARE  # tiles of 300 px with their overlaps
    plan = search.plan_search(area, paths, lambda k, t: None, memory=int(small))
    assert plan.tile_core == search.tile_core_size(area, plan.resolution, None, int(small)) == 500  # the smallest
    assert plan.tiles and len(plan.tiles) > 1 and plan.memory == small
    whole = search.plan_search(area, paths, lambda k, t: None)  # the memory free now: one grid
    assert whole.tiles is None and whole.tile_core == search.tile_core_size(area, whole.resolution)


def test_public_budget_at_the_example_worker(tmp_path):
    """The public budget's values at docs/deployment.md's example worker (WORKER_MEMORY=20g, two compute and two
    download slots), by the real claim statement (Jobs.claim with the worker's Budget): of the pairs measured in
    docs/performance.md ("Blocks in files where the grid fits at once") and docs/search-limits/spec.md 5.7, the
    167 Mpx box beside the steep square and the coast of Gozo beside itself start together, the 167 Mpx box beside
    itself waits; the GB those passages state, and docs/deployment.md's marks (two grids of about 268 Mpx together,
    134 each; the whole room from about 335 Mpx)."""
    import jobs as jb
    import search
    from settings import PUBLIC, Limits
    from test_web import _boxed
    vps = Limits(**PUBLIC).model_copy(update={"compute_slots": 2, "download_slots": 2})  # docs/deployment.md
    room = search.compute_room(vps, 20 * 2 ** 30)
    budget = jb.Budget(room, *vps.reservation())
    assert round(room / 1e9, 2) == 18.06

    def reserved(jobs):  # GB, as the claim counts them
        with jobs._db() as db:
            return round(jb.reserved_bytes(db, "w", budget) / 1e9, 2)
    # Their grids' millions of pixels: the box 15 208 x 10 985, the coast 14 547 x 8 665, the steep 50 km² square
    # 7 674 x 7 673 (each case's grid at 1 m with its margin, as the download phase stores it: jobs.box_mpx)
    box, coast, square = 15208 * 10985 / 1e6, 14547 * 8665 / 1e6, 7674 * 7673 / 1e6
    for first, second, together, gb in ((box, square, True, (10.52, 16.17)), (coast, coast, True, (8.67, 17.34)),
                                        (box, box, False, (10.52, 21.04))):
        (tmp_path / f"{first}-{second}").mkdir()
        jobs = jb.Jobs(str(tmp_path / f"{first}-{second}"))
        a, b = _boxed(jobs, "first", first), _boxed(jobs, "second", second)
        assert jobs.claim("ready", "computing", "w", budget=budget)["id"] == a  # a search alone always starts
        assert reserved(jobs) == gb[0]
        claimed = jobs.claim("ready", "computing", "w", budget=budget)
        if together:
            assert claimed["id"] == b and reserved(jobs) == gb[1] <= room / 1e9
        else:
            assert claimed is None and jobs.get(b)["status"] == "ready" and 2 * gb[0] == gb[1] > room / 1e9
    fixed, per_pixel = vps.reservation()
    assert [round(mpx / 1e6) for mpx in ((room - 2 * fixed) / per_pixel, (room / 2 - fixed) / per_pixel,
                                         (room - fixed) / per_pixel)] == [268, 134, 335]


def test_lines_limit_counts_earlier_tiles(tmp_path, monkeypatch):
    """The limit of lines of a tiled area counts the lines of the tiles done already with the new
    tile's, and refuses before that tile's coordinates (step 4 holds them all in memory)."""
    import mapping
    import search
    from settings import Limits
    monkeypatch.setattr(search, "REFUSE_FACTOR", float("inf"))  # the checks of the search's own pairs (the
    # estimate before them could refuse it first: tests/test_sample_estimate.py)
    found = []
    coordify = mapping.coordify
    monkeypatch.setattr(mapping, "coordify", lambda lines, *a: (found.append(len(lines)), coordify(lines, *a))[1])
    area = {"geometry": {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {},
                                                                   "geometry": SQUARE}]},
            "max_length": 150, "tile_size": 150}
    search.search_lines(_plan(tmp_path / "all", Limits(), **area))
    counts = [n for n in found if n]
    limit = max(counts)  # each tile alone fits, not all of them together
    over = next(k for k in range(len(counts)) if sum(counts[:k + 1]) > limit)
    assert over > 0, counts
    for early, code in ((False, "too_many_lines"), (True, "too_many_lines_early")):
        found.clear()
        with pytest.raises(search.SearchError) as error:
            search.search_lines(_plan(tmp_path / f"limited-{early}", Limits(lines_max=limit, lines_early_stop=early),
                                      **area))
        # the tiles' lines are found in one part each: the early stop counts them all, as the final check
        assert error.value.code == code and error.value.params["n"] == sum(counts[:over + 1])
        assert [n for n in found if n] == counts[:over]  # that tile's lines never got their coordinates


def test_worker_orthophoto_limit(monkeypatch):
    """The worker answers no to orthophoto over Limits.ortho_minutes (the map loads it online), yes
    to everything without the limit."""
    import jobs
    import search
    from settings import Limits
    monkeypatch.setattr(search, "CONFIRM_MINUTES", search.CONFIRM_MINUTES)
    said = []
    assert jobs.ortho_confirm(Limits(), lambda kind, text: said.append(text))("ortho", "?")
    confirm = jobs.ortho_confirm(Limits(ortho_minutes=10), lambda kind, text: said.append(text))
    assert search.CONFIRM_MINUTES == 10 and not confirm("ortho", "?") and confirm("expensive", "?")
    assert "online" in said[0]


def test_redact():
    """Texts of the public site lose the data folder (paths in it become relative), the folder of the
    app and other absolute paths; URLs and ordinary slashes stay."""
    import jobs
    redact = jobs.Redact(r"C:\Data\find" if os.name == "nt" else "/srv/find")
    data = r"C:\Data\find" if os.name == "nt" else "/srv/find"
    assert redact(f"Run saved to {data}{os.sep}runs{os.sep}abc") == f"Run saved to runs{os.sep}abc"
    assert redact(f"in {data}") == "in <data folder>"
    assert redact(f'"{data}"') == '"<data folder>"'
    assert redact(f"old {data}-old{os.sep}x") == "old <path>"  # a sibling folder: not made relative
    assert redact("Terrain file: " + os.path.join(jobs.APP_DIR, "tests", "x.tif") + " (1 m)") == \
        "Terrain file: <path> (1 m)"
    assert redact("from /home/u/x.tif and D:/other/y via https://a.example/b/c?d=1") == \
        "from <path> and <path> via https://a.example/b/c?d=1"
    assert redact("50 km/h, 1/2, S,W,N,E, and/or") == "50 km/h, 1/2, S,W,N,E, and/or"
    assert redact({"a": [f"{data}{os.sep}x", 3]}) == {"a": ["x", 3]}


def test_no_server_paths_in_public_events(tmp_path, monkeypatch):
    """The public worker's events, errors and answers hold no server paths; an unexpected exception
    shows a reference only (its traceback goes to the log)."""
    import time

    from jobs import Jobs, Scheduler
    for key, value in {"HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": ""}.items():
        monkeypatch.setenv(key, value)
    jobs = Jobs(str(tmp_path), public=True)
    params = {**CLIP, "northing": 254608, "easting": 553966, "radius": 150, "name": "Clip"}
    job = jobs.add({"params": params, "geometry": None}, "clip", user_id=5)
    missing = str(tmp_path / "missing.tif")  # an expected error naming a file in the data folder: made relative
    failing = jobs.add({"params": {**params, "elevation_file": missing}, "geometry": None}, "fails")
    broken = jobs.add({"geometry": None}, "broken")  # no params: an unexpected KeyError
    scheduler = Scheduler(jobs, public=True)
    scheduler.start()
    try:
        deadline = time.time() + 300
        while any(jobs.get(j)["status"] not in ("done", "failed") for j in (job, failing, broken)) \
                and time.time() < deadline:
            time.sleep(0.5)
        task = jobs.quick_add("estimate", {"params": {**params, "radius": 100}})
        while (answer := jobs.quick_take(task)) is None and time.time() < deadline:
            time.sleep(0.2)
    finally:
        scheduler.stop()
    assert jobs.get(job)["status"] == "done", jobs.get(job)["error"]
    saved = jobs.run(jobs.get(job)["run_id"])  # the run belongs to the job's owner
    assert saved["user_id"] == 5 and saved["visibility"] == "private" and saved["bytes"] > 0
    assert jobs.get(broken)["error"] == f"internal error, ref {broken}"
    assert answer["code"] == 200, answer
    assert jobs.get(failing)["status"] == "failed" and "file not found: missing.tif" in jobs.get(failing)["error"]
    ended = [{k: jobs.get(j)[k] for k in ("status", "error", "run_id")} for j in (job, failing, broken)]
    texts = json.dumps([jobs.events(0), ended, answer])
    for folder in (str(tmp_path), REPO):
        for form in (folder, folder.replace("\\", "/"), json.dumps(folder)[1:-1]):
            assert form not in texts, form
    assert "saved to runs" in texts
    assert not os.path.exists(tmp_path / "runs" / "runs.js") and not os.path.exists(tmp_path / "runs" / "index.html")


def test_runs_list_written_locally_only(tmp_path, monkeypatch):
    """runs.write_index (runs.js of the runs folder, which only the local app and maps read; no index.html since
    store wave 4) after a local job's run, not after a public one's; the viewer is installed once a run (by its
    map)."""
    import jobs as jb
    import mapping
    _phase_in_this_process(monkeypatch)
    installed = []
    install = mapping.install_viewer
    monkeypatch.setattr(mapping, "install_viewer", lambda runs_dir: (installed.append(runs_dir), install(runs_dir)))
    clip = {"params": {**CLIP, "northing": 254608, "easting": 553966, "radius": 100}, "geometry": None}
    for public in (True, False):
        data = tmp_path / ("public" if public else "local")
        data.mkdir()
        jobs = jb.Jobs(str(data), public=public)
        job = jobs.add(clip, "clip", user_id=7 if public else None)
        for phase, waiting in (("download", "queued"), ("compute", "ready")):
            jobs.claim(waiting, jb.PHASE_STATUS[phase], "w1")
            jb.run_phase(str(data), job, phase, None, public)
        assert jobs.get(job)["status"] == "done", jobs.get(job)["error"]
        runs = data / "runs"
        assert os.path.exists(runs / "runs.js") == (not public) and not os.path.exists(runs / "index.html")
        # the run's files as the worker saves them since store wave 4: the store, map.html, ATTRIBUTION.txt and
        # run.json, no text file (the public worker and the local app's alike)
        run_folder = runs / jobs.get(job)["run_id"]
        assert set(os.listdir(run_folder)) == {"lines.arrow", "profiles.arrow", "map.html", "ATTRIBUTION.txt",
                                               "run.json"}, (public, os.listdir(run_folder))
        assert os.path.exists(runs / "_viewer" / "viewer.js") and installed == [str(runs)]
        installed.clear()
    listed = (tmp_path / "local" / "runs" / "runs.js").read_text("utf-8")
    assert jobs.get(job)["run_id"] in listed


@pytest.mark.parametrize("public", [True, False], ids=["public", "local"])
def test_a_run_not_saved_fails_its_job(tmp_path, monkeypatch, public):
    """A run that cannot be saved (its store's write failing) in the worker's compute phase: the job is "failed" with
    the code run_not_saved and the catalogue's text (no path of the server in it), and no run folder is left."""
    import jobs as jb
    import linestore
    import messages
    _phase_in_this_process(monkeypatch)

    def failing(run_path, lines, head, view=None):
        raise OSError(28, r"No space left on device: C:\secret\path")
    monkeypatch.setattr(linestore, "write", failing)
    jobs = jb.Jobs(str(tmp_path), public=public)
    job = jobs.add({"params": {**CLIP, "northing": 254608, "easting": 553966, "radius": 100}, "geometry": None},
                   "clip", user_id=7 if public else None)
    for phase, waiting in (("download", "queued"), ("compute", "ready")):
        jobs.claim(waiting, jb.PHASE_STATUS[phase], "w1")
        jb.run_phase(str(tmp_path), job, phase, None, public)
    row = next(j for j in jobs.all() if j["id"] == job)
    assert row["status"] == "failed" and row["error_info"] == {"code": "run_not_saved", "params": {}}, row
    from test_store_only import RUN_NOT_SAVED
    assert row["error"] == RUN_NOT_SAVED and "secret" not in row["error"]
    runs = tmp_path / "runs"
    assert not runs.exists() or not [d for d in os.listdir(runs) if not d.startswith(("_", "."))
                                      and (runs / d).is_dir()], os.listdir(runs)


def test_scheduler_warms_numba_up(tmp_path, monkeypatch):
    """Scheduler(warm_up=True) starts warmup.warm_up in a daemonic process of its own at its start,
    once; stop() kills it; FINDALINE_WARM_UP=0 turns it off for `findaline.py worker` and `web`;
    the housekeeping removes the folders of a killed warm-up after a day."""
    import jobs as jb
    import warmup
    made, killed = [], []

    class Process:
        def __init__(self, target, args, daemon):
            self.target, self.args, self.daemon, self.pid, self.started = target, args, daemon, 4242, False
            made.append(self)

        def start(self):
            self.started = True

        def is_alive(self):
            return True

        def join(self):
            pass

    monkeypatch.setattr(jb, "kill_tree", killed.append)
    jobs = jb.Jobs(str(tmp_path))
    off = jb.Scheduler(jobs)
    off.context = type("Context", (), {"Process": Process})()
    off._begin()
    off.stop()
    assert made == [] and killed == []
    scheduler = jb.Scheduler(jobs, warm_up=True)
    scheduler.context = type("Context", (), {"Process": Process})()
    scheduler._begin()
    scheduler._start_warm_up()  # once
    assert [(p.target, p.args, p.daemon, p.started) for p in made] == [(warmup.warm_up, (str(tmp_path),), True, True)]
    scheduler.stop()
    assert killed == [4242]
    monkeypatch.delenv("FINDALINE_WARM_UP", raising=False)
    assert jb.warm_up_wanted()
    monkeypatch.setenv("FINDALINE_WARM_UP", "0")
    assert not jb.warm_up_wanted()
    old = tmp_path / "work" / warmup.FOLDER / "killed"
    old.mkdir(parents=True)
    os.utime(old, (time.time() - 2 * 86400,) * 2)
    jb.Scheduler(jobs).housekeeping()
    assert not old.exists()


# test_numba_warm_up's second process: a square-rule search of the clip (the public page's Basic rig: the sag
# model, the no-fall zone, the square rule), then what numba did for every kernel of the search's modules
SQUARE_RULE_SEARCH = """
import json, os, sys
sys.path.insert(0, {repo!r})
import search
from params import SearchParams
folder = sys.argv[1]
params = SearchParams(elevation_file={nmt!r}, surface_file={nmpt!r}, northing=254608, easting=553966, radius=290,
                      water="off", fill_gaps="off", ortho="never", model="sag", end_zone=5, same_line_square=5)
paths = search.Paths(folder, os.path.join(folder, "work"))
os.makedirs(paths.work, exist_ok=True)
plan = search.plan_search(params, paths, lambda kind, text: None)
lines, run = search.search_lines(plan)
kept = len(lines.results)
search.save_run(plan, lines, run)
from numba.core.dispatcher import Dispatcher
kernels = {{}}
for module in ("linesearch", "lineprofiles", "terrain", "grouping", "access"):
    for name, value in vars(sys.modules[module]).items() if module in sys.modules else ():
        if isinstance(value, Dispatcher):
            stats = value.stats
            kernels[module + "." + name] = [sum(stats.cache_hits.values()), sum(stats.cache_misses.values())]
print("KERNELS " + json.dumps({{"kernels": kernels, "kept": kept, "square": plan.square}}))
"""


def test_numba_warm_up(tmp_path):
    """warmup.warm_up compiles every kernel of a search: afterwards a search (the Żabi Koń clip with its
    surface model, a circle) compiles nothing (no new file in numba's cache, NUMBA_CACHE_DIR: as on the
    public site, an empty folder before the warm-up). It writes nothing in the data folder but its own
    temporary folder under work/, removed afterwards.

    A kernel numba cannot cache at all is compiled by every process and leaves no file to miss (one that
    asks numba.get_num_threads() itself is such a kernel: the lanes are an argument for that). So also: the
    warm-up never hears numba say "Cannot cache compiled function"; and a square-rule search in a process of
    its own afterwards writes no cache file, compiles no kernel (numba's own count of cache misses, of every
    kernel of the search's modules) and loads the three parallel kernels of the pair search from the cache.
    Every failed check is named at the end, not only the first."""
    import glob
    import subprocess
    numba_dir, data = tmp_path / "numba", tmp_path / "data"
    env = {**os.environ, "NUMBA_CACHE_DIR": str(numba_dir), "HTTP_PROXY": "http://127.0.0.1:9",
           "HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": ""}
    result = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {REPO!r}); import warmup; "
                                                   f"warmup.warm_up({str(data)!r})"],
                            capture_output=True, text=True, encoding="utf-8", timeout=900, env=env)
    assert result.returncode == 0 and "warm-up failed" not in result.stderr, result.stdout + result.stderr
    assert result.stdout == ""
    problems = []
    not_cached = "Cannot cache compiled function"  # numba's warning, on stderr
    if not_cached in result.stderr:
        problems.append("the warm-up: " + "; ".join(line for line in result.stderr.splitlines() if not_cached in line))
    files = lambda pattern: {os.path.basename(p) for p in glob.glob(str(numba_dir / "**" / pattern),  # noqa: E731
                                                                  recursive=True)}
    kernels = {name.split("-")[0] for name in files("*.nbi")}
    missing = {"linesearch._free_rings", "linesearch._pairs", "linesearch._copy_buffered", "linesearch._evaluate",
               "linesearch._covered_pixels", "lineprofiles._profiles", "lineprofiles._compact", "terrain._prominence",
               "terrain._window", "terrain._min_rows", "terrain._min_cols_at", "grouping.greedy",
               "grouping.gather", "grouping._ward_chain", "grouping._ward_labels", "grouping._condensed",
               "grouping._ward_root", "access._walk", "access._sift_up", "access._stands_near",
               "access._stands_near_one"} - kernels
    if missing:
        problems.append(f"not in numba's cache after the warm-up: {sorted(missing)} (cached: {sorted(kernels)})")
    assert os.listdir(data) == ["work"] and os.listdir(data / "work") == ["warmup"]
    assert os.listdir(data / "work" / "warmup") == []
    cached = files("*.nbc") | files("*.nbi")
    result = subprocess.run(
        [sys.executable, "findaline.py", "--elevation-file", os.path.join(DATA, "zabi_kon_nmt.tif"),
         "--surface-file", os.path.join(DATA, "zabi_kon_nmpt.tif"), "--northing", "254608", "--easting", "553966",
         "--radius", "290", "--water", "off", "--fill-gaps", "off", "--ortho", "never", "--no-plot", "--yes",
         "--data-dir", str(tmp_path / "clip")],
        cwd=REPO, capture_output=True, text=True, encoding="utf-8", timeout=600, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    if files("*.nbc") | files("*.nbi") != cached:
        problems.append(f"a search after the warm-up wrote {sorted((files('*.nbc') | files('*.nbi')) - cached)}")
    if not_cached in result.stderr:
        problems.append("a search after the warm-up: numba could not cache a kernel")
    script = SQUARE_RULE_SEARCH.format(repo=REPO, nmt=os.path.join(DATA, "zabi_kon_nmt.tif"),
                                       nmpt=os.path.join(DATA, "zabi_kon_nmpt.tif"))
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path / "square")], cwd=str(tmp_path),
                            capture_output=True, text=True, encoding="utf-8", timeout=600, env=env)
    assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-4000:]
    said = json.loads([line for line in result.stdout.splitlines() if line.startswith("KERNELS ")][-1][8:])
    assert said["square"] == 5 and said["kept"] > 100, said
    if files("*.nbc") | files("*.nbi") != cached:
        problems.append("a square-rule search after the warm-up wrote "
                        f"{sorted((files('*.nbc') | files('*.nbi')) - cached)}")
    if not_cached in result.stderr:
        problems.append("a square-rule search after the warm-up: numba could not cache a kernel")
    compiled = {name: misses for name, (hits, misses) in said["kernels"].items() if misses}
    if compiled:
        problems.append(f"a square-rule search after the warm-up compiled {compiled} (a kernel: its signatures)")
    unloaded = [name for name in ("linesearch._free_rings", "linesearch._pairs", "linesearch._evaluate")
                if not said["kernels"][name][0]]
    if unloaded:
        problems.append(f"a square-rule search after the warm-up did not load {unloaded} from numba's cache")
    assert not problems, "\n".join(problems)


def test_usage(tmp_path, settings, account_settings, providers, monkeypatch):
    """GET /api/usage: a limited user's use of the last 24 hours (km², downloads, Nominatim, searches),
    the searches waiting or running and the size of the runs, each with its quota, and the limits of one
    search (area, radius, longest line, bounding box); users without limits
    and administrators get the counts of jobs and runs without quotas; the local app (no
    FINDALINE_LIMIT_*, or with them: its one user has no quotas) the same. Nothing is recorded."""
    from settings import Limits
    limits = Limits.load(public=True)
    app = _public_app(tmp_path, settings, account_settings, providers, limits=limits)
    people = _clients(app, tmp_path, account_settings, ("a", "unlimited", "admin"))
    jobs = app.state.jobs
    a = people["a"]
    point = {"params": {"lat": 50.1, "lon": 19.7, "radius": 100}, "geometry": None}
    assert a.post("/api/jobs", json=point).status_code == 200
    jobs.use(a.user_id, "mpx", 3.5, limits.mpx_day_max)
    jobs.use(a.user_id, "download_mb", 12, limits.download_mb_day_max)
    jobs.add_run("run-a", a.user_id, int(2e8))
    import sqlite3

    def audit_rows() -> int:
        db = sqlite3.connect(tmp_path / "audit.sqlite")
        try:
            return db.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
        finally:
            db.close()
    audited = audit_rows()
    answer = a.get("/api/usage")
    assert answer.status_code == 200
    usage = answer.json()
    assert usage["limited"] and usage["hours"] == 24
    assert usage["usage"]["mpx"] == {"used": 3.5, "limit": limits.mpx_day_max}
    assert usage["usage"]["km2"] == {"used": None, "limit": None}  # no km² quota: not counted
    assert usage["usage"]["download_mb"] == {"used": 12, "limit": limits.download_mb_day_max}
    assert usage["usage"]["nominatim"] == {"used": 0, "limit": limits.nominatim_day_max}
    assert usage["usage"]["jobs_day"] == {"used": 1, "limit": limits.jobs_day_max}
    assert usage["usage"]["jobs_active"] == {"used": 1, "limit": limits.jobs_active_max}
    assert usage["usage"]["runs_gb"] == {"used": 0.2, "limit": limits.runs_gb_max}
    assert usage["search"] == {"area_km2": limits.area_km2_max, "radius_m": limits.radius_max,
                               "max_length_m": limits.max_length_max, "bbox_km": limits.bbox_km_max,
                               "box_mpx": limits.box_mpx_max}
    assert audit_rows() == audited  # read-only: no audit event
    for who in ("unlimited", "admin"):
        usage = people[who].get("/api/usage").json()
        assert not usage["limited"], who
        assert all(item["limit"] is None for item in usage["usage"].values()), usage
        assert usage["usage"]["mpx"]["used"] is None and usage["usage"]["jobs_active"]["used"] == 0
        assert all(value is None for value in usage["search"].values()), usage
    anonymous = TestClient(app, base_url=URL)
    assert anonymous.get("/api/usage").status_code == 401
    for client in [*people.values(), anonymous]:
        client.close()
    for env in ({}, {"FINDALINE_LIMIT_KM2_DAY_MAX": "10"}):
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        local = tmp_path / ("local" + str(len(env)))
        local.mkdir()
        with TestClient(web.create_app(str(local), token=TOKEN, start_scheduler=False), base_url=LOCAL) as client:
            assert client.post("/api/jobs", json=point, headers={"x-findaline-token": TOKEN}).status_code == 200
            usage = client.get("/api/usage").json()
        assert not usage["limited"] and usage["usage"]["jobs_active"] == {"used": 1, "limit": None}, usage
        assert usage["usage"]["km2"] == {"used": None, "limit": None}
        assert usage["usage"]["mpx"] == {"used": None, "limit": None}
        assert all(value is None for value in usage["search"].values()), usage


ESRI_KEY = "AAPTfake-esri-key_0123456789"  # a fake ArcGIS Location Platform key
ESRI_TERMS = ('Satellite imagery: provided by Esri through ArcGIS Location Platform ("Powered by Esri"). By using '
              "the satellite imagery (in the map or in the 3D view of a line) you agree to comply with Esri's terms "
              "of use for it "
              "(<a href='https://www.esri.com/content/dam/esrisites/en-us/media/legal/platform/platform-legal.pdf'>"
              "https://www.esri.com/content/dam/esrisites/en-us/media/legal/platform/platform-legal.pdf</a>). In "
              "particular, it may only be viewed in this map and in the 3D view of a line: it may not be downloaded, "
              "stored, copied or passed on.")


def _app_flags(text: str) -> dict:
    return json.loads(text.split("window.FINDALINE_APP = ")[1].split(";\n")[0])


def test_satellite_key(tmp_path, clip_run, settings, account_settings, providers, monkeypatch):
    """The satellite map's key (settings.WebKeys, ESRI_API_KEY): without it nothing changes (no meta, no key in
    runs.js, no Esri on the about page); with it the app page's meta, the runs.js of the app and of share links
    and, locally, the runs folder's runs.js carry it (the file on disk not), and the about page names Esri with
    the approved sentence of its terms; the CSP lets the browser load its tiles."""
    from jobs import Jobs
    copy_run(clip_run, tmp_path, RUN_A, "A's run")
    (tmp_path / "jobs.sqlite").unlink(missing_ok=True)
    user_id, cookie, csrf = session_of(tmp_path, account_settings, "a")
    Jobs(str(tmp_path)).add_run(RUN_A, user_id, 100)

    def clients():
        app = _public_app(tmp_path, settings, account_settings, providers)
        signed, anonymous = TestClient(app, base_url=URL), TestClient(app, base_url=URL)
        signed.cookies.set(ac.SESSION_COOKIE, cookie, domain="lines.example.org")
        return signed, anonymous

    monkeypatch.delenv("ESRI_API_KEY", raising=False)
    monkeypatch.setattr("settings.SECRETS_DIR", str(tmp_path / "no-secrets"))
    signed, anonymous = clients()
    with signed, anonymous:
        assert "findaline-esri-key" not in signed.get("/").text
        assert _app_flags(signed.get("/runs/runs.js").text) == {"profiles": True, "favourites": True, "view3d": True}
        assert _app_flags(anonymous.get("/s/runs.js").text) == {"profiles": True, "favourites": False}
        about = anonymous.get("/about").text
        # Esri's host (other providers serve their data from ArcGIS servers of their own: Queensland)
        assert "Esri" not in about and "arcgis.com" not in about.lower()

    monkeypatch.setenv("ESRI_API_KEY", ESRI_KEY)
    signed, anonymous = clients()
    with signed, anonymous:
        page = signed.get("/")
        assert f'<meta name="findaline-esri-key" content="{ESRI_KEY}">' in page.text
        assert page.headers["cache-control"] == "no-store"
        assert _app_flags(signed.get("/runs/runs.js").text) == {"profiles": True, "favourites": True,
                                                                "view3d": True, "esri_key": ESRI_KEY}
        assert _app_flags(anonymous.get("/runs/runs.js").text)["esri_key"] == ESRI_KEY  # the demo runs' maps
        assert _app_flags(anonymous.get("/s/runs.js").text) == {"profiles": True, "favourites": False,
                                                                "esri_key": ESRI_KEY}
        about = anonymous.get("/about")
        assert ESRI_TERMS in about.text and "<script" not in about.text and ESRI_KEY not in about.text
        assert ("<li>Esri World Imagery: <a href='https://www.esri.com'>Powered by Esri</a>. Source: Esri, Vantor, "
                "Earthstar Geographics, and the GIS User Community</li>") in about.text
        img_src = next(d for d in about.headers["content-security-policy"].split(";") if d.strip().startswith("img-src"))
        assert {"https:", "https://ibasemaps-api.arcgis.com"} & set(img_src.split()), img_src
        for name in web.RUN_FILES:
            assert ESRI_KEY not in signed.get(f"/runs/{RUN_A}/{name}").text, name

    # Locally: the runs folder's runs.js with the key after it, the file itself without
    local = tmp_path / "local"
    (local / "runs").mkdir(parents=True)
    (local / "runs" / "runs.js").write_bytes(b"window.FINDALINE_RUNS = [];\n")
    with TestClient(web.create_app(str(local), token=TOKEN, start_scheduler=False),
                    base_url="http://127.0.0.1") as client:
        listed = client.get("/runs/runs.js")
        assert listed.text.startswith("window.FINDALINE_RUNS = [];\n") and _app_flags(listed.text) == {
            "esri_key": ESRI_KEY}
        assert listed.headers["cache-control"] == "no-store"
        assert f'content="{ESRI_KEY}"' in client.get("/").text
    assert ESRI_KEY not in (local / "runs" / "runs.js").read_text(encoding="utf-8")
    monkeypatch.delenv("ESRI_API_KEY")
    with TestClient(web.create_app(str(local), token=TOKEN, start_scheduler=False),
                    base_url="http://127.0.0.1") as client:
        assert client.get("/runs/runs.js").text == "window.FINDALINE_RUNS = [];\n"  # the file, as before


# The approved texts of the 3D view (docs/3d-view-contract.md, "Decisions at the wave-2 checkpoint")
PRIVACY_3D = ("Maps in your browser and the 3D view of a line load background tiles and imagery (OpenStreetMap, "
              "OpenTopoMap, Esri, orthophoto services) directly: those services see your IP address. The 3D view's "
              "terrain comes from this site; it is computed for the view and not stored.")
PRIVACY_RING = ("When the 3D view shows the terrain around its patch, your browser loads it from Mapterhorn "
                "(tiles.mapterhorn.com), which logs each request with its IP address, referrer and browser for up to "
                "30 days.")
SOFTWARE_3D = ("The maps, the app and the 3D view include open-source libraries (Leaflet, Preact, i18next, three.js "
               "and others); their licences and copyright notices: ")
ABOUT_RING = ("<p>Terrain around the 3D view: © Mapterhorn (<a href='https://mapterhorn.com/attribution'>"
              "mapterhorn.com/attribution</a>), from open elevation data under the licences of its sources.</p>")
RING_ORIGINS = ("https://ags.cuzk.gov.cz", "https://api.ellipsis-drive.com", "https://basemap.nationalmap.gov", "https://data.geopf.fr",
                "https://geo4.service24.rlp.de", "https://geodata.npolar.no", "https://geodienste.bremen.de",
                "https://geodienste.sachsen.de",
                "https://geoportal.saarland.de", "https://geoservices.bayern.de", "https://geoservices.buergernetz.bz.it",
                "https://geoservices.wallonie.be", "https://gis.natt.is", "https://gis.us.fo",
                "https://irig-sig.madeira.gov.pt",
                "https://isk.geobasis-bb.de", "https://malta.coverage.wetransform.eu", "https://mapas.ide.uy", "https://mapsneu.wien.gv.at",
                "https://mapy.geoportal.gov.pl", "https://opendata.lgln.niedersachsen.de", "https://owsproxy.lgl-bw.de",
                "https://service.gdi-sh.de", "https://service.pdok.nl", "https://services.thelist.tas.gov.au",
                "https://spatial-img.information.qld.gov.au", "https://storitve.eprostor.gov.si", "https://tiles.maaamet.ee",
                "https://wmts.geo.admin.ch", "https://wmts1.geoportail.lu", "https://www.gds-srv.hessen.de",
                "https://www.geodaten-mv.de", "https://www.geodatenportal.sachsen-anhalt.de", "https://www.ign.es",
                "https://www.wms.nrw.de", "https://zbgisws.skgeodesy.sk")


def test_view_settings(monkeypatch):
    """settings.ViewSettings: the ring off by default with Mapterhorn's template, FINDALINE_3D_RING (on/off) and
    FINDALINE_3D_RING_URL from the environment; the template https (http only to 127.0.0.1 or localhost) with
    {z}, {x} and {y}; wrong settings stop the app with their names."""
    for name in ("FINDALINE_3D_RING", "FINDALINE_3D_RING_URL"):
        monkeypatch.delenv(name, raising=False)
    default = ViewSettings.load()
    assert not default.ring and default.ring_url == "https://tiles.mapterhorn.com/{z}/{x}/{y}.webp"
    assert default.ring_origin == "https://tiles.mapterhorn.com"
    for value, on in (("on", True), ("off", False), ("true", True), ("0", False)):
        monkeypatch.setenv("FINDALINE_3D_RING", value)
        assert ViewSettings.load().ring is on, value
    monkeypatch.setenv("FINDALINE_3D_RING_URL", "http://127.0.0.1:8799/runs/tiles/{z}/{x}/{y}.png")
    assert ViewSettings.load().ring_origin == "http://127.0.0.1:8799"
    for good in ("http://localhost/{z}/{x}/{y}.png", "https://Tiles.Example.org:8443/t/{z}/{y}/{x}.webp?v=2"):
        assert ViewSettings(ring_url=good).ring_url == good
    assert ViewSettings(ring_url="https://Tiles.Example.org:8443/{z}/{x}/{y}").ring_origin == \
        "https://tiles.example.org:8443"
    for wrong in ("http://tiles.example.org/{z}/{x}/{y}.webp", "https://tiles.example.org/{z}/{x}.webp",
                  "tiles.example.org/{z}/{x}/{y}", "ftp://127.0.0.1/{z}/{x}/{y}", "https:///{z}/{x}/{y}",
                  "https://user@tiles.example.org/{z}/{x}/{y}", "https://tiles.example.org/{z}/{x}/{y} x",
                  'https://tiles.example.org/{z}/{x}/{y}"><script>'):
        with pytest.raises(ValueError):
            ViewSettings(ring_url=wrong)
    monkeypatch.setenv("FINDALINE_3D_RING", "maybe")
    with pytest.raises(SystemExit, match="FINDALINE_3D_RING"):
        ViewSettings.load()


def test_view3d_ring(tmp_path, settings, account_settings, providers, monkeypatch):
    """The 3D view's ring (settings.ViewSettings), read once by create_app: off, the page's meta says "off" and
    its CSP is every page's, the privacy and about pages name no Mapterhorn; on, the meta holds the escaped
    template, connect-src adds the ring's origin, Esri's imagery and every orthophoto service of the catalogue
    (nothing else changes), and the pages carry the approved Mapterhorn texts; / and /api/jobs keep their
    headers; a share link's 3D page (/s/<token>/view3d) gets the same meta and CSP (the user's D6). Locally the same
    meta and CSP."""
    import sources as src
    assert web.ortho_origins() == RING_ORIGINS  # the catalogue's today: a new orthophoto service changes both
    computed = {f"{urlsplit(u).scheme}://{urlsplit(u).netloc}" for s in src.SOURCES.values() if s.ortho is not None
                for u in (s.ortho.url, s.ortho.base_url) if u}
    assert set(web.ortho_origins()) == computed
    user_id, cookie, csrf = session_of(tmp_path, account_settings, "a")
    template = "https://tiles.example.org/t/{z}/{x}/{y}.webp?a=1&b=2"
    from jobs import Jobs
    (tmp_path / "runs" / RUN_A).mkdir(parents=True)
    token = "ring-link-" + "z" * 40
    Jobs(str(tmp_path)).add_run(RUN_A, user_id, 1)
    Jobs(str(tmp_path)).set_share(RUN_A, ac.digest(token))
    every_page = web.SECURITY_HEADERS["Content-Security-Policy"]

    def directives(policy: str) -> dict:
        return {part.split()[0]: part.split()[1:] for part in policy.split("; ")}

    for view in (ViewSettings(), ViewSettings(ring=True, ring_url=template)):
        app = _public_app(tmp_path, settings, account_settings, providers, view=view)
        with TestClient(app, base_url=URL) as signed, TestClient(app, base_url=URL) as anonymous:
            signed.cookies.set(ac.SESSION_COOKIE, cookie, domain="lines.example.org")
            page = signed.get("/view3d")
            assert page.status_code == 200
            policy = page.headers["content-security-policy"]
            shared = anonymous.get(f"/s/{token}/view3d")
            assert shared.status_code == 200 and shared.headers["content-security-policy"] == policy
            assert page.text.split('name="findaline-3d-ring"')[1] == shared.text.split('name="findaline-3d-ring"')[1]
            privacy, about = anonymous.get("/privacy").text, anonymous.get("/about").text
            assert web.html.escape(PRIVACY_3D) in privacy and web.html.escape(SOFTWARE_3D) in about
            if not view.ring:
                assert '<meta name="findaline-3d-ring" content="off">' in page.text
                assert policy == every_page == web.PAGE_CSP["/view3d"]
                assert "Mapterhorn" not in privacy and "Mapterhorn" not in about
            else:
                assert ('<meta name="findaline-3d-ring" content="https://tiles.example.org/t/{z}/{x}/{y}.webp?a=1'
                        '&amp;b=2">') in page.text
                ring, base = directives(policy), directives(every_page)
                assert ring["connect-src"] == (["'self'", "https://tiles.example.org",
                                                "https://ibasemaps-api.arcgis.com"] + list(RING_ORIGINS))
                assert {k: v for k, v in ring.items() if k != "connect-src"} == \
                    {k: v for k, v in base.items() if k != "connect-src"}
                assert web.html.escape(PRIVACY_RING) in privacy
                # the facts in order: the 3D view's, then Mapterhorn's
                assert privacy.index(web.html.escape(PRIVACY_3D)) < privacy.index(web.html.escape(PRIVACY_RING))
                assert ABOUT_RING in about and "<script" not in about and "<script" not in privacy
            for path in ("/", "/api/jobs"):
                assert signed.get(path).headers["content-security-policy"] == every_page, path
    # locally: read from the environment once, at the start
    local = tmp_path / "local"
    local.mkdir()
    monkeypatch.setenv("FINDALINE_3D_RING", "on")
    monkeypatch.delenv("FINDALINE_3D_RING_URL", raising=False)
    app = web.create_app(str(local), token=TOKEN, start_scheduler=False)
    monkeypatch.setenv("FINDALINE_3D_RING", "off")  # too late: the app keeps what it read
    with TestClient(app, base_url=LOCAL) as client:
        page = client.get("/view3d")
        assert '<meta name="findaline-3d-ring" content="https://tiles.mapterhorn.com/{z}/{x}/{y}.webp">' in page.text
        assert ("connect-src 'self' https://tiles.mapterhorn.com https://ibasemaps-api.arcgis.com"
                in page.headers["content-security-policy"])
        assert client.get("/").headers["content-security-policy"] == every_page
    with TestClient(web.create_app(str(local), token=TOKEN, start_scheduler=False), base_url=LOCAL) as client:
        page = client.get("/view3d")
        assert '<meta name="findaline-3d-ring" content="off">' in page.text
        assert page.headers["content-security-policy"] == every_page


def test_view3d_permissions_policy(tmp_path, settings, account_settings, providers):
    """The 3D view's own Permissions-Policy (docs/3d-view-contract.md, "Wave F": the phone's motion turns the
    walker's gaze): accelerometer, gyroscope and magnetometer for this origin, every other feature off as on every
    page; the other pages keep every page's (all off), on the public site and locally."""
    every_page = ("accelerometer=(), camera=(), geolocation=(), gyroscope=(), magnetometer=(), microphone=(), "
                  "payment=(), usb=()")
    view3d = ("accelerometer=(self), camera=(), geolocation=(), gyroscope=(self), magnetometer=(self), "
              "microphone=(), payment=(), usb=()")
    assert web.SECURITY_HEADERS["Permissions-Policy"] == every_page and web.PAGE_PERMISSIONS == {"/view3d": view3d}
    _, cookie, _ = session_of(tmp_path, account_settings, "a")
    app = _public_app(tmp_path, settings, account_settings, providers)
    with TestClient(app, base_url=URL) as signed, TestClient(app, base_url=URL) as anonymous:
        signed.cookies.set(ac.SESSION_COOKIE, cookie, domain="lines.example.org")
        page = signed.get("/view3d")
        assert page.status_code == 200 and page.headers["permissions-policy"] == view3d
        visitor = anonymous.get("/view3d", follow_redirects=False)
        assert visitor.status_code == 200 and visitor.headers["permissions-policy"] == view3d
        for client, path in ((signed, "/"), (signed, "/api/jobs"), (anonymous, "/privacy"), (signed, "/app/view3d.js")):
            assert client.get(path).headers["permissions-policy"] == every_page, path
    local = tmp_path / "local"
    local.mkdir()
    with TestClient(web.create_app(str(local), token=TOKEN, start_scheduler=False), base_url=LOCAL) as client:
        assert client.get("/view3d").headers["permissions-policy"] == view3d
        assert client.get("/").headers["permissions-policy"] == every_page


def test_satellite_key_in_no_saved_file(tmp_path):
    """A search run with the satellite map's key in its environment writes it nowhere: not into the run's files
    (map.html, the store, ATTRIBUTION.txt, ...), the runs' list, the cache or the work folders."""
    import subprocess
    env = {**os.environ, "HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": "",
           "ESRI_API_KEY": ESRI_KEY}
    result = subprocess.run(
        [sys.executable, "findaline.py", "--elevation-file", os.path.join(DATA, "zabi_kon_nmt.tif"),
         "--northing", "254608", "--easting", "553966", "--radius", "100", "--water", "off", "--fill-gaps", "off",
         "--no-plot", "--yes", "--ortho", "never", "--nmpt", "off", "--data-dir", str(tmp_path)],
        cwd=REPO, capture_output=True, text=True, encoding="utf-8", timeout=600, env=env)
    assert result.returncode == 0, result.stdout + result.stderr
    assert ESRI_KEY not in result.stdout + result.stderr
    files = [os.path.join(top, name) for top, _, names in os.walk(tmp_path) for name in names]
    assert any(f.endswith("lines.arrow") for f in files) and any(f.endswith("ATTRIBUTION.txt") for f in files)
    for path in files:
        with open(path, "rb") as f:
            assert ESRI_KEY.encode() not in f.read(), path


def test_exports_of_the_public_site(run_people, tmp_path, monkeypatch):
    """Exports (store wave 3, store U9): the owner, an administrator and a signed-in visitor of a demo run make
    one (POST /api/runs/<run>/export through the public quick lane, whose answer passes Redact as it is) and
    download it once; another user, a pending or blocked one, a visitor without a session and a share link's
    visitor are refused (also with the link's header: a link computes profiles, 3D views and reaches, no
    exports), and another user's GET leaves the file; each export made (not one refused) is a `run_export` event of the
    audit log with its format; one waiting quick task at most per user; the runs row's bytes stay."""
    import audit
    from test_export import exported, exports_of, quick_lane
    from settings import Limits
    a, b, admin, anonymous = run_people["a"], run_people["b"], run_people["admin"], run_people["anonymous"]
    jobs, ids = run_people["jobs"], run_people["ids"]
    csv = exported(tmp_path / "runs" / RUN_A, "csv", tmp_path / "expected")
    token = a.post(f"/api/runs/{RUN_A}/share").json()["url"].split("/s/")[1].split("/")[0]
    for who, code in (("anonymous", 401), ("pending", 403), ("blocked", 403), ("b", 404)):
        assert run_people[who].post(f"/api/runs/{RUN_A}/export", json={"format": "csv"}).status_code == code, who
    shared = TestClient(a.app, base_url=URL)  # a share link's visitor: the link, no session
    shared.headers["origin"] = URL
    assert shared.get(f"/s/{token}/map.html").status_code == 200
    assert shared.post(f"/api/runs/{RUN_A}/export", json={"format": "csv"}).status_code == 401
    assert shared.post(f"/api/runs/{RUN_A}/export", json={"format": "csv"},
                       headers={web.SHARE_HEADER: token}).status_code == 401
    assert shared.post(f"/s/{token}/export", json={"format": "csv"}).status_code in (401, 404, 405)
    assert a.post(f"/api/runs/{RUN_A}/export", json={"format": "csv"}).status_code == 503  # no worker
    jobs.register("busy-worker")
    jobs.quick_add("estimate", {}, ids["a"], one_waiting=True)
    waiting = a.post(f"/api/runs/{RUN_A}/export", json={"format": "csv"})
    assert waiting.status_code == 429 and waiting.json()["detail"]["code"] == "quick_waiting"
    jobs._db().execute("DELETE FROM quick").connection.commit()
    jobs.unregister("busy-worker")
    jobs.set_visibility(RUN_B, "demo")
    with quick_lane(tmp_path, monkeypatch, public=True, limits=Limits()):
        url = a.post(f"/api/runs/{RUN_A}/export", json={"format": "csv"}).json()["url"]
        name = url.rsplit("/", 1)[1]
        for who in ("b", "anonymous", "pending"):
            assert run_people[who].get(url).status_code in (401, 403, 404), who
        assert shared.get(url).status_code == 401
        assert exports_of(tmp_path) == [f"{RUN_A}-{name}"]  # still there for its owner
        sent = a.get(url)
        assert sent.status_code == 200 and sent.content == csv
        assert sent.headers["content-disposition"].startswith("attachment; filename=\"A's run.csv\"")
        assert a.get(url).status_code == 404 and exports_of(tmp_path) == []
        by_admin = admin.post(f"/api/runs/{RUN_A}/export", json={"format": "geojson"}).json()["url"]
        assert admin.get(by_admin).content == exported(tmp_path / "runs" / RUN_A, "geojson", tmp_path)
        demo = a.post(f"/api/runs/{RUN_B}/export", json={"format": "csv"}).json()["url"]  # a demo run of B's
        assert a.get(demo).content == exported(tmp_path / "runs" / RUN_B, "csv", tmp_path / "expected")
        assert anonymous.post(f"/api/runs/{RUN_B}/export", json={"format": "csv"}).status_code == 401
    events = [e for e in audit.Audit(str(tmp_path)).entries() if e["action"] == "run_export"]
    assert [(e["user_id"], e["target"], e["detail"]) for e in events] == [
        (ids["a"], RUN_A, {"format": "csv"}), (ids["admin"], RUN_A, {"format": "geojson"}),
        (ids["a"], RUN_B, {"format": "csv"})]
    assert jobs.run(RUN_A)["bytes"] == 100 and jobs.run(RUN_B)["bytes"] == 100


def test_export_rate(run_people, monkeypatch):
    """Exports have their rate (Limits.export_rate, the public default 4 a minute and 30 an hour, the user's
    choice of 2026-11-16): a limited user's fifth in a minute is refused (429 rate_export) before the quick lane
    is asked, a user without limits is not; each user counts alone."""
    _hold_rate_clock(monkeypatch)
    from settings import Limits
    assert Limits.load(public=True).export_rate == "4/minute;30/hour"
    a, unlimited, b = run_people["a"], run_people["unlimited"], run_people["b"]
    export = lambda client, run=RUN_A: client.post(f"/api/runs/{run}/export", json={"format": "csv"})  # noqa: E731
    assert [export(a).status_code for _ in range(5)] == [503] * 4 + [429]  # on to the (missing) worker, then the rate
    refused = export(a).json()["detail"]
    assert refused["code"] == "rate_export" and refused["message"] == messages.text("error.rate_export") == (
        "Too many downloads in a short time. Wait a minute and try again.")
    run_people["jobs"].set_visibility(RUN_B, "demo")
    assert [export(unlimited, RUN_B).status_code for _ in range(6)] == [503] * 6
    assert export(b, RUN_B).status_code == 503  # B's own count


def test_privacy_page_names_the_exports(run_people):
    """The privacy page states the exports as the user approved the words (2026-11-16): the audit log's event and
    the file kept until it is fetched, for one hour at most (jobs.EXPORT_KEEP_SECONDS)."""
    import jobs as jb
    text = run_people["anonymous"].get("/privacy").text
    assert web.html.escape("runs renamed (not their names) and deleted, exports of a run's lines made (CSV or "
                           "GeoJSON: the format, not the content), the demo flag") in text
    assert "A file made for a download is kept on the server until it is fetched, for one hour at most." in text
    assert jb.EXPORT_KEEP_SECONDS == 3600 and 0 < jb.EXPORT_SWEEP < jb.EXPORT_KEEP_SECONDS


def test_delete_route_in_use_and_a_leftover(run_people, monkeypatch, capsys):
    """The public site's Delete: the runs lock not taken in time (filelock.Timeout, an OSError) answers 409 and keeps
    the run; a folder left after the rename is logged by the run id alone (no user data) and the run is gone."""
    import filelock
    import jobs as jb
    a = run_people["a"]
    real = jb.Jobs.delete_run

    def timeout(self, run_id, runs_dir):
        raise filelock.Timeout(os.path.join(runs_dir, "_runs.lock"))
    monkeypatch.setattr(jb.Jobs, "delete_run", timeout)
    assert a.delete(f"/api/runs/{RUN_A}").status_code == 409
    assert run_people["jobs"].run(RUN_A)

    def left(self, run_id, runs_dir):
        real(self, run_id, runs_dir)
        return os.path.join(runs_dir, "_removing-" + run_id)
    monkeypatch.setattr(jb.Jobs, "delete_run", left)
    capsys.readouterr()
    assert a.delete(f"/api/runs/{RUN_A}").status_code == 200 and not run_people["jobs"].run(RUN_A)
    said = capsys.readouterr().err
    assert f"run_delete: the folder of run {RUN_A} could not be deleted yet" in said
    assert "A's run" not in said and "@" not in said
