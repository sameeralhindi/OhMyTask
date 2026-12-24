"""OhMyTask - task tracker for the communications department (stdlib only).
Run: python dart.py [port]   then open http://<this-pc>:8900 from any machine on the LAN.
Built into OhMyTask.exe by build.bat (launcher.py adds the app window and the tray icon).
"""
import hashlib, json, os, re, secrets, sqlite3, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse, unquote
import mailer, tasks

APP = "OhMyTask"
VERSION = "2026.12.24.01"     # bump on every release (date + number); a newer exe replaces an older running copy
FROZEN = getattr(sys, "frozen", False)
HERE = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))   # database lives here
ASSETS = getattr(sys, "_MEIPASS", HERE)                                                             # bundled page + logo
DB = os.path.join(HERE, "ohmytask.db")
OLD_DB = os.path.join(HERE, "dart.db")              # the DART-era database: moved over on first start
QUIT_KEY_FILE = os.path.join(HERE, ".ohmytask-key")  # local secret: only a copy started from this folder may stop this one
SESSION_DAYS, MIN_PW, LOCK_AFTER, LOCK_SECS = 7, 8, 5, 900
NAME = re.compile(r"^[\w.@' -]{2,40}$")
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
fails = {}           # ip -> [count, first_fail_ts]


def db():
    c = sqlite3.connect(DB, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    return c


def move_old_db():
    """Keep everything from a DART install: flush its write-ahead log into the file, then rename it."""
    if DB != os.path.join(HERE, "ohmytask.db") or os.path.exists(DB) or not os.path.exists(OLD_DB):
        return
    old = sqlite3.connect(OLD_DB)
    old.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    old.execute("PRAGMA journal_mode=DELETE")
    old.close()
    os.replace(OLD_DB, DB)
    for ext in ("-wal", "-shm"):
        try:
            os.remove(OLD_DB + ext)
        except OSError:
            pass


def init():
    move_old_db()
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY COLLATE NOCASE, salt TEXT, hash TEXT, role TEXT DEFAULT 'employee', created REAL);
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user TEXT, created REAL);""")
        tasks.init(c)
        if "email" not in {r[1] for r in c.execute("PRAGMA table_info(users)")}:
            c.execute("ALTER TABLE users ADD COLUMN email TEXT DEFAULT ''")


def pw_hash(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 200_000).hex()


def set_user(c, name, pw, role):
    salt = secrets.token_hex(8)
    c.execute("INSERT INTO users(name,salt,hash,role,created) VALUES(?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET salt=excluded.salt,hash=excluded.hash,role=excluded.role",
              (name, salt, pw_hash(pw, salt), role, time.time()))


def quit_key():
    try:
        with open(QUIT_KEY_FILE) as f:
            return f.read().strip()
    except OSError:
        k = secrets.token_hex(16)
        with open(QUIT_KEY_FILE, "w") as f:
            f.write(k)
        return k


def install_update(data):
    """Swap in an uploaded OhMyTask.exe and restart. Windows allows renaming a running exe, not overwriting it."""
    if not FROZEN:
        raise RuntimeError("this copy runs from source (python dart.py): replace the files by hand")
    if len(data) < 1_000_000 or data[:2] != b"MZ" or b"dart.html" not in data:   # the bundled page's name sits uncompressed in every build
        raise RuntimeError("that file is not an OhMyTask.exe")
    import subprocess
    exe = sys.executable
    with open(exe + ".new", "wb") as f:
        f.write(data)
    try:
        os.remove(exe + ".old")
    except OSError:
        pass
    os.replace(exe, exe + ".old")
    os.replace(exe + ".new", exe)
    args = [exe] + [a for a in sys.argv[1:] if a != "--background"] + ["--background"]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEI"))}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"   # else the new exe attaches to this copy's unpacked files and the old one never exits
    subprocess.Popen(args, cwd=HERE, close_fds=True, env=env, creationflags=0x00000008 | 0x00000200)   # detached, own group
    threading.Timer(1.0, lambda: os._exit(0)).start()


class H(BaseHTTPRequestHandler):
    server_version, sys_version, timeout = APP, "", 30

    def log_message(self, *a):
        pass

    def end_headers(self):
        for k, v in (("X-Frame-Options", "DENY"), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"),
                     ("Content-Security-Policy", CSP), ("Cache-Control", "no-store")):
            self.send_header(k, v)
        super().end_headers()

    def db(self):
        """This request's database connection: send() commits it first, so a reply never arrives before its change is saved."""
        self._conn = db()
        return self._conn

    def send(self, obj, code=200, ctype="application/json", extra=()):
        conn = getattr(self, "_conn", None)
        if conn is not None and conn.in_transaction:
            conn.commit()
        body = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def loopback(self):
        return self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

    def token(self):
        c = self.headers.get("Cookie", "")
        return dict(x.strip().split("=", 1) for x in c.split(";") if "=" in x).get("dart", "")

    def who(self):
        """(user, role) of the signed-in account, or (None, None)."""
        if not self.token():
            return None, None
        with db() as c:
            r = c.execute("SELECT u.name,u.role FROM sessions s JOIN users u ON u.name=s.user WHERE s.token=? AND s.created>?",
                          (self.token(), time.time() - SESSION_DAYS * 86400)).fetchone()
        return tuple(r) if r else (None, None)

    def login(self, c, name):
        tok = secrets.token_urlsafe(32)
        c.execute("INSERT INTO sessions VALUES(?,?,?)", (tok, name, time.time()))
        return ("Set-Cookie", f"dart={tok}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_DAYS * 86400}"),

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path in ("/", "/index.html"):
            with open(os.path.join(ASSETS, "dart.html"), "rb") as f:
                return self.send(f.read(), ctype="text/html; charset=utf-8")
        if u.path in ("/logo.svg", "/favicon.ico"):
            with open(os.path.join(ASSETS, u.path[1:]), "rb") as f:
                return self.send(f.read(), ctype="image/svg+xml" if u.path.endswith(".svg") else "image/x-icon")
        if u.path == "/api/version":             # public: the launcher and the update screen ask which copy is running
            return self.send({"app": APP, "version": VERSION})
        user, role = self.who()
        if u.path == "/api/me":
            with self.db() as c:
                setup = not c.execute("SELECT 1 FROM users").fetchone()
                email = (c.execute("SELECT COALESCE(email,'') FROM users WHERE name=?", (user,)).fetchone() or [""])[0] if user else ""
            return self.send(dict(user=user, role=role, setup=setup, email=email, local=self.loopback(), version=VERSION, frozen=FROZEN))
        if not user:
            return self.send({"error": "please sign in"}, 401)
        with self.db() as c:
            if u.path == "/api/users":
                if role != "manager":
                    return self.send({"error": "managers only"}, 403)
                return self.send([dict(r) for r in c.execute("SELECT name,role,created,COALESCE(email,'') email FROM users ORDER BY name COLLATE NOCASE")])
            if u.path == "/api/dart/export.csv":
                try:
                    data = tasks.export_csv(c, q, user, role == "manager")
                except ValueError as e:
                    return self.send({"error": str(e)}, 400)
                return self.send(data, ctype="text/csv; charset=utf-8",
                                 extra=[("Content-Disposition", f'attachment; filename="ohmytask-{q.get("from", "")}-{q.get("to", "")}.csv"')])
            if u.path == "/api/dart/report.xlsx":
                try:
                    import xlreport
                except ImportError:
                    return self.send({"error": "the Excel report needs openpyxl (pip install openpyxl)"}, 500)
                mgr = role == "manager"
                try:
                    rows = tasks.items(c, q, user, mgr)
                except ValueError as e:
                    return self.send({"error": str(e)}, 400)
                person = q.get("user") or (None if mgr else user)
                who = person or "department"
                dmy = lambda d: tasks.day(d, tasks.date.today()).strftime("%d %b %Y")
                period = dmy(q.get("from")) if q.get("from") == q.get("to") else f"{dmy(q.get('from'))} – {dmy(q.get('to'))}"
                data = xlreport.build(rows, tasks.org(c), period, person, user, tasks.date.today().isoformat())
                return self.send(data, ctype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                 extra=[("Content-Disposition", f'attachment; filename="OhMyTask report {q.get("from", "")} {re.sub(r"[^A-Za-z0-9 ._-]", "", who)[:60]}.xlsx"')])
            if u.path.startswith("/api/dart/"):
                return self.dart("GET", u.path, q, {}, user, role, c)
        self.send({"error": "not found"}, 404)

    def dart(self, method, path, q, body, user, role, c):
        try:
            parts = path.split("/")[3:]
            n0 = c.execute("SELECT COALESCE(MAX(id),0) FROM dart_notes").fetchone()[0] if method == "POST" else None
            out = tasks.route(c, method, parts, q, body, user, role == "manager")
            if (method == "POST" and body.get("notify") and role == "manager" and parts[:1] == ["items"] and len(parts) <= 2
                    and isinstance(out, dict)):
                c.commit()                                      # the task is saved whatever happens to the email
                out["email"] = self.notify(c, out.get("id") or int(parts[1]), user)
            if n0 is not None and tasks.setting(c, "mail_updates") == "1":
                self.mail_updates(c, n0, out)
        except PermissionError as e:
            return self.send({"error": str(e)}, 403)
        except KeyError:
            return self.send({"error": "not found"}, 404)
        except ValueError as e:
            return self.send({"error": str(e)}, 400)
        return self.send(out) if out is not None else self.send({"error": "not found"}, 404)

    def mail_updates(self, c, n0, out):
        """Every bell notice this request made also goes by email, in the background so saving stays instant."""
        c.commit()
        # shortcut: notes from a request saved at the same moment could be mailed twice; fine for a team-sized app
        rows = [tuple(r) for r in c.execute("SELECT n.text, u.name, u.email FROM dart_notes n JOIN users u ON u.name=n.user COLLATE NOCASE"
                                            " WHERE n.id>? AND COALESCE(u.email,'')<>''", (n0,))]
        if isinstance(out, dict) and (out.get("email") or {}).get("ok"):
            rows = [r for r in rows if " gave you " not in r[0]]          # the full task email already went
        link = f"http://{self.headers.get('Host', 'localhost:8900')}/"
        def go():
            conn = db()
            try:
                for text, name, email in rows:
                    try:
                        mailer.send(conn, email, f"OhMyTask: {text[:150]}", f"Hello {name},\n\n{text}\n\nOpen OhMyTask to see it: {link}\n")
                    except ValueError as e:
                        print("update email not sent:", e)
            finally:
                conn.close()
        if rows:
            threading.Thread(target=go, daemon=True).start()

    def notify(self, c, iid, manager):
        """Email the task to the person it's assigned to. Returns what happened, for the manager's message."""
        t = c.execute("SELECT * FROM dart_items WHERE id=?", (iid,)).fetchone()
        r = c.execute("SELECT name, COALESCE(email,'') email FROM users WHERE name=? COLLATE NOCASE", (t["assignee"],)).fetchone()
        if not r or not r["email"]:
            return {"ok": False, "msg": f"no email address saved for {t['assignee']} (add it in Team)"}
        line = lambda k, v: f"  {k}: {v}\n" if v else ""
        text = (f"Hello {r['name']},\n\n{manager} gave you a task in OhMyTask:\n\n  TSK-{t['id']:03d}  {t['title']}\n"
                + line("Type", t["kind"]) + line("Customer", t["customer"]) + line("Project", t["project"]) + line("Location", t["location"])
                + line("Priority", t["priority"].title()) + line("Due date", t["due"]) + line("Notes", t["notes"])
                + f"\nOpen OhMyTask to see it: http://{self.headers.get('Host', 'localhost:8900')}/\n")
        try:
            mailer.send(c, r["email"], f"New task for you: TSK-{t['id']:03d} {t['title']}", text)
        except ValueError as e:
            return {"ok": False, "msg": f"email not sent: {e}"}
        return {"ok": True, "msg": f"emailed {r['email']}"}

    def upload(self, u, n):
        """Raw file uploads (new exe, Excel sheet). octet-stream needs a CORS preflight, so other sites can't send one."""
        if self.who()[1] != "manager":                      # decide before reading megabytes from a stranger
            self.close_connection = True
            return self.send({"error": "managers only"}, 403 if self.who()[0] else 401)
        limit = 300_000_000 if u.path == "/api/update/upload" else 20_000_000
        if not 0 < n < limit:
            self.close_connection = True
            return self.send({"error": "that file is empty or too big"}, 400)
        data = self.rfile.read(n)
        if u.path == "/api/update/upload":
            try:
                install_update(data)
            except Exception as e:
                return self.send({"error": str(e)}, 400)
            return self.send({"ok": True})
        dry = parse_qs(u.query).get("dry", ["1"])[0] != "0"
        with self.db() as c:
            try:
                return self.send(tasks.import_xlsx(c, data, self.who()[0], dry=dry))
            except ValueError as e:
                return self.send({"error": str(e)}, 400)
            except Exception:
                return self.send({"error": "couldn't read that workbook. Open it in Excel, Save As 'Excel Workbook (.xlsx)', and import that file"}, 400)

    def do_POST(self):
        u = urlparse(self.path)
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            return self.send({"error": "refused"}, 403)
        if u.path in ("/api/update/upload", "/api/dart/import") and self.headers.get("Content-Type", "").startswith("application/octet-stream"):
            return self.upload(u, n)
        # JSON only: a foreign web page can't make a signed-in browser change anything
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self.send({"error": "refused"}, 403)
        if not 0 <= n <= 1_000_000:
            return self.send({"error": "too big"}, 413)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
            assert isinstance(body, dict)
        except (ValueError, AssertionError):
            return self.send({"error": "bad request"}, 400)
        ip = self.client_address[0]
        if u.path == "/api/quit":                # a newer copy started from this same folder is taking over
            if not (self.loopback() and secrets.compare_digest(str(body.get("key", "")), quit_key())):
                return self.send({"error": "refused"}, 403)
            self.send({"ok": True})
            threading.Timer(0.3, lambda: os._exit(0)).start()
            return
        with self.db() as c:
            if u.path == "/api/setup":           # the very first account is the manager, made at the OhMyTask PC itself
                if c.execute("SELECT 1 FROM users").fetchone():
                    return self.send({"error": "already set up"}, 400)
                if not self.loopback():
                    return self.send({"error": "create the first account on the PC that runs OhMyTask"}, 403)
                name, pw = str(body.get("name", "")).strip(), str(body.get("password", ""))
                if not NAME.match(name) or len(pw) < MIN_PW:
                    return self.send({"error": f"name 2-40 letters, password at least {MIN_PW} characters"}, 400)
                set_user(c, name, pw, "manager")
                return self.send({"ok": True}, extra=self.login(c, name))
            if u.path == "/api/login":
                f = fails.get(ip)
                if f and f[0] >= LOCK_AFTER and time.time() - f[1] < LOCK_SECS:
                    return self.send({"error": "too many wrong passwords, try again in 15 minutes"}, 429)
                r = c.execute("SELECT * FROM users WHERE name=?", (str(body.get("name", "")).strip(),)).fetchone()
                if not r or not secrets.compare_digest(pw_hash(str(body.get("password", "")), r["salt"]), r["hash"]):
                    f = fails[ip] = [1, time.time()] if not f or time.time() - f[1] >= LOCK_SECS else [f[0] + 1, f[1]]
                    return self.send({"error": "wrong name or password"}, 403)
                fails.pop(ip, None)
                return self.send({"ok": True}, extra=self.login(c, r["name"]))
            user, role = self.who()
            if not user:
                return self.send({"error": "please sign in"}, 401)
            if u.path == "/api/logout":
                c.execute("DELETE FROM sessions WHERE token=?", (self.token(),))
                return self.send({"ok": True}, extra=[("Set-Cookie", "dart=; Path=/; Max-Age=0")])
            if u.path == "/api/password":
                r = c.execute("SELECT * FROM users WHERE name=?", (user,)).fetchone()
                if not secrets.compare_digest(pw_hash(str(body.get("old", "")), r["salt"]), r["hash"]):
                    return self.send({"error": "current password is wrong"}, 403)
                if len(str(body.get("new", ""))) < MIN_PW:
                    return self.send({"error": f"new password needs at least {MIN_PW} characters"}, 400)
                set_user(c, user, str(body["new"]), role)
                c.execute("DELETE FROM sessions WHERE user=? AND token<>?", (user, self.token()))
                return self.send({"ok": True})
            if u.path == "/api/me/email":            # everyone keeps their own address for task emails
                try:
                    email = mailer.check_address(body.get("email"))
                except ValueError as e:
                    return self.send({"error": str(e)}, 400)
                c.execute("UPDATE users SET email=? WHERE name=?", (email, user))
                return self.send({"ok": True})
            if u.path.startswith("/api/dart/"):
                return self.dart("POST", u.path, {}, body, user, role, c)
            if role != "manager":
                return self.send({"error": "managers only"}, 403)
            if u.path == "/api/users":           # add a person, or reset password / change role
                name, pw = str(body.get("name", "")).strip(), str(body.get("password", ""))
                new_role = "manager" if body.get("role") == "manager" else "employee"
                prev = c.execute("SELECT role FROM users WHERE name=?", (name,)).fetchone()
                if not NAME.match(name):
                    return self.send({"error": "name: 2-40 letters, digits, spaces, . _ @ -"}, 400)
                try:
                    email = mailer.check_address(body.get("email")) if "email" in body else None
                except ValueError as e:
                    return self.send({"error": str(e)}, 400)
                if name.lower() == user.lower() and new_role != "manager":
                    return self.send({"error": "you can't remove your own manager role"}, 400)
                if pw:
                    if len(pw) < MIN_PW:
                        return self.send({"error": f"password needs at least {MIN_PW} characters"}, 400)
                    set_user(c, name, pw, new_role)
                    c.execute("UPDATE dart_items SET assignee=? WHERE assignee=? COLLATE NOCASE", (name, name))   # imported as 'ali ahmed' -> 'Ali Ahmed'
                    c.execute("DELETE FROM sessions WHERE user=? AND token<>?", (name, self.token()))
                elif prev:
                    c.execute("UPDATE users SET role=? WHERE name=?", (new_role, name))
                else:
                    return self.send({"error": "a new person needs a password"}, 400)
                if email is not None:
                    c.execute("UPDATE users SET email=? WHERE name=?", (email, name))
                return self.send({"ok": True})
            m = re.fullmatch(r"/api/users/(.+)/delete", u.path)
            if m:
                name = unquote(m.group(1))
                if name.lower() == user.lower():
                    return self.send({"error": "you can't delete yourself"}, 400)
                c.execute("DELETE FROM users WHERE name=?", (name,))          # their work history stays in the reports
                c.execute("DELETE FROM sessions WHERE user=?", (name,))
                return self.send({"ok": True})
        self.send({"error": "not found"}, 404)


def serve(port):
    ThreadingHTTPServer(("", port), H).serve_forever()


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8900
    init()
    print(f"{APP} {VERSION} running: http://localhost:{port}   (Ctrl+C to stop)")
    serve(port)


if __name__ == "__main__":
    main()
