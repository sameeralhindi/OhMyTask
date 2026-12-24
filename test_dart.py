"""Self-check for OhMyTask: python test_dart.py  (temp database, real HTTP on a spare port)."""
import io, json, os, sqlite3, tempfile, threading, time, urllib.error, urllib.request, zipfile
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
import dart, tasks

TMP = tempfile.mkdtemp()

# an old DART database (old types, priorities, statuses) is moved over and converted on first start
dart.HERE, dart.OLD_DB, dart.DB = TMP, os.path.join(TMP, "dart.db"), os.path.join(TMP, "ohmytask.db")
old = sqlite3.connect(dart.OLD_DB)
old.executescript("""CREATE TABLE dart_items(id INTEGER PRIMARY KEY, kind TEXT, title TEXT NOT NULL, notes TEXT DEFAULT '', assignee TEXT NOT NULL,
  created_by TEXT, status TEXT, priority TEXT, due TEXT DEFAULT '', customer TEXT DEFAULT '', location TEXT DEFAULT '', minutes INTEGER DEFAULT 0,
  created REAL, updated REAL, done REAL);
  INSERT INTO dart_items(kind,title,assignee,status,priority,created,updated) VALUES('visit','old visit','Ali','pending','urgent',1,1),
  ('troubleshooting','old fix','Ali','cancelled','normal',1,5),('other','old misc','Ali','pending','low',1,1);""")
old.commit(); old.close()
dart.init()
assert not os.path.exists(dart.OLD_DB) and os.path.exists(dart.DB)
with dart.db() as c:
    rows = {r["title"]: dict(r) for r in c.execute("SELECT * FROM dart_items")}
    assert (rows["old visit"]["kind"], rows["old visit"]["priority"]) == ("Site-Survey", "high")
    assert (rows["old fix"]["kind"], rows["old fix"]["status"], rows["old fix"]["priority"], rows["old fix"]["done"]) == ("Support Call", "done", "medium", 5)
    assert tasks.types(c) == list(tasks.DEFAULT_TYPES) + ["Other"]       # a type still in use is kept
    c.execute("DELETE FROM dart_items")

srv = ThreadingHTTPServer(("127.0.0.1", 0), dart.H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_port}/api/"


def http(path, body=None, cookie=None, ctype="application/json", raw=None):
    data = raw if raw is not None else None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, headers={"Content-Type": ctype, **({"Cookie": cookie} if cookie else {})})
    try:
        with urllib.request.urlopen(req) as r:
            ck = r.headers.get("Set-Cookie")
            return r.status, json.loads(r.read() or b"null"), ck.split(";")[0] if ck else None
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read() or b"null")
        except OSError:          # the server refused a big upload without reading it and closed the connection
            body = None
        return e.code, body, None


def xlsx(rows):
    """A minimal .xlsx: rows of (cell ref, value); numbers stay numbers, text is inline."""
    cells = {}
    for ref, v in rows:
        cells.setdefault(int("".join(ch for ch in ref if ch.isdigit())), []).append((ref, v))
    xml = "".join(f'<row r="{n}">' + "".join(f'<c r="{ref}"><v>{v}</v></c>' if isinstance(v, (int, float)) else
                                             f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>' for ref, v in cs) + "</row>"
                  for n, cs in sorted(cells.items()))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{xml}</sheetData></worksheet>')
    return b.getvalue()


today = date.today().isoformat()
assert http("version")[1] == {"app": "OhMyTask", "version": dart.VERSION}
assert http("dart/stats")[0] == 401                                   # nothing without sign-in
assert http("me")[1]["setup"] is True
code, _, boss = http("setup", {"name": "Sara", "password": "manager123"})
assert code == 200 and boss
assert http("setup", {"name": "X", "password": "whatever12"})[0] == 400  # only once
assert http("users", {"name": "Ali", "password": "employee1"}, boss)[0] == 200
assert http("users", {"name": "Omar", "password": "employee2"}, boss)[0] == 200
assert http("users", {"name": "Bad", "password": "short"}, boss)[0] == 400
_, _, ali = http("login", {"name": "ali", "password": "employee1"})   # names are not case sensitive
assert ali and http("login", {"name": "Ali", "password": "nope"})[0] == 403
assert http("users", cookie=ali)[0] == 403                             # employees can't manage the team
assert http("items", {"title": "x"}, ali, ctype="text/plain")[0] == 403  # forms from other sites refused
assert http("me", cookie=ali)[1]["version"] == dart.VERSION

# manager assigns (with a deadline), employee logs own work (never a deadline)
yesterday = (date.today() - timedelta(days=1)).isoformat()
t1 = http("dart/items", {"title": "Fix uplink", "kind": "Support Call", "assignee": "Ali", "priority": "high", "due": yesterday}, boss)[1]["id"]
t2 = http("dart/items", {"title": "Visit branch", "kind": "Site-Survey", "assignee": "Omar"}, boss)[1]["id"]
c1 = http("dart/items", {"title": "Called ISP", "kind": "Support Call", "status": "done"}, ali)[1]["id"]
assert http("dart/items", {"title": "sneaky", "assignee": "Omar"}, ali)[0] == 403
assert http("dart/items", {"title": "my own deadline", "due": today}, ali)[0] == 403
assert http(f"dart/items/{t1}", {"due": today}, ali)[0] == 403           # can't move the manager's deadline
assert http(f"dart/items/{t1}", {"due": yesterday, "notes": "on it"}, ali)[0] == 200   # sending it back unchanged is fine
assert http("dart/items", {"title": ""}, ali)[0] == 400
assert http("dart/items", {"title": "x", "kind": "party"}, ali)[0] == 400
assert http("dart/items", {"title": "x", "priority": "urgent"}, ali)[0] == 400
assert http("dart/items", {"title": "x", "due": "tomorrow"}, boss)[0] == 400
assert http(f"dart/items/{http('dart/items', {'title': 'default type'}, ali)[1]['id']}", cookie=ali)[1]["kind"] == "Meeting"

mine = http("dart/items", cookie=ali)[1]
assert {i["title"] for i in mine} == {"Fix uplink", "Called ISP", "default type"}   # Ali can't see Omar's work
assert http(f"dart/items/{t2}", cookie=ali)[0] == 403
assert http(f"dart/items/{t2}", {"status": "done"}, ali)[0] == 403
assert [i["id"] for i in http("dart/items?q=TSK-%03d" % t2, cookie=boss)[1]] == [t2]   # search by task number

# Start stamps the start time, Complete the finish time; back to Pending clears both
assert http(f"dart/items/{t1}", {"status": "in_progress"}, ali)[0] == 200
a = http(f"dart/items/{t1}", cookie=ali)[1]
assert a["started"] and not a["done"]
time.sleep(0.01)
assert http(f"dart/items/{t1}", {"status": "done"}, ali)[0] == 200
b = http(f"dart/items/{t1}", cookie=ali)[1]
assert b["started"] == a["started"] and b["done"] >= b["started"]
s = http("dart/stats", cookie=boss)[1]
assert (s["done"], s["open"], s["by_kind"]["Support Call"]) == (2, 2, 2), s
assert s["by_person"]["Ali"]["done"] == 2 and s["by_person"]["Omar"]["open"] == 1
assert sum(s["per_day"][today].values()) == 2 and sum(s["hours"]) == 2
assert http("dart/stats?user=Omar", cookie=boss)[1]["done"] == 0
assert http("dart/stats?from=2026-01-01&to=2027-06-01", cookie=boss)[0] == 400  # over a year
assert http(f"dart/items/{t1}", {"status": "pending"}, ali)[0] == 200
b = http(f"dart/items/{t1}", cookie=ali)[1]
assert b["started"] is None and b["done"] is None

# done items outside the range drop off; open ones always show
with dart.db() as c:
    c.execute("UPDATE dart_items SET done=? WHERE id=?", (time.time() - 10 * 86400, c1))
old = (date.today() - timedelta(days=3)).isoformat()
assert c1 not in {i["id"] for i in http(f"dart/items?from={old}&to={today}", cookie=boss)[1]}

# every list comes back in date order: soonest deadline first, blank deadlines last
dues = [i["due"] for i in http("dart/items", cookie=boss)[1]]
assert dues == sorted(d for d in dues if d) + [d for d in dues if not d], dues

# employees can't delete work a manager gave them
assert http(f"dart/items/{t1}/delete", {}, ali)[0] == 403
assert http(f"dart/items/{c1}/delete", {}, ali)[0] == 200

# task types: only managers change them; a rename moves every task with it; a removed type stays on its tasks
assert http("dart/types", {"types": [{"name": "X"}]}, ali)[0] == 403
assert http("dart/types", {"types": [{"name": "A"}, {"name": "a"}]}, boss)[0] == 400
assert http("dart/types", {"types": []}, boss)[0] == 400
assert http("dart/types", {"types": [{"name": "Support / Fault", "was": "Support Call"}, {"name": "Meeting", "was": "Meeting"},
                                     {"name": "Training", "was": None}]}, boss)[0] == 200
assert http("dart/meta", cookie=ali)[1]["kinds"] == ["Support / Fault", "Meeting", "Training"]
assert http(f"dart/items/{t1}", cookie=boss)[1]["kind"] == "Support / Fault"
assert http(f"dart/items/{t2}", {"title": "still Site-Survey"}, boss)[0] == 200       # removed type kept on its task
assert http("dart/items", {"title": "x", "kind": "Site-Survey"}, boss)[0] == 400      # but can't be picked for new ones

# lockout after 5 wrong passwords
for _ in range(5):
    http("login", {"name": "Omar", "password": "wrong"})
assert http("login", {"name": "Omar", "password": "employee2"})[0] == 429
dart.fails.clear()

# saved names come back as suggestions, most used first, one per spelling
for cu in ("Acme Telecom", "acme telecom", "Beta Bank"):
    http("dart/items", {"title": "Site check", "customer": cu, "location": "HQ"}, boss)
sg = http("dart/suggest", cookie=ali)[1]
assert sg["customer"][0].lower() == "acme telecom" and len(sg["customer"]) == 2 and sg["location"] == ["HQ"], sg

# CSV: the Excel tracker's columns, formulas defused, empty cells stay empty
x = http("dart/items", {"title": "=HYPERLINK(1)", "customer": "", "assignee": "Omar"}, boss)[1]["id"]
with dart.db() as c:
    csv_text = tasks.export_csv(c, {}, "Sara", True).decode("utf-8-sig")
assert csv_text.startswith("Task ID,Date,Customer Name,Task Type,Assigned Employee,Priority,Due Date,Status,Remarks,")
assert f"TSK-{x:03d}" in csv_text and "'=HYPERLINK(1)" in csv_text and ",'," not in csv_text

# Excel import: header found below a title, dates as Excel day numbers, words mapped, preview first, no double import
sheet = xlsx([("A2", "Communication Department Task Management"),
              ("A5", "Task ID"), ("B5", "Date"), ("C5", "Customer Name"), ("D5", "Task Type"), ("E5", "Assigned Employee"),
              ("F5", "Priority"), ("G5", "Due Date"), ("H5", "Status"), ("I5", "Remarks"), ("L5", "Task Status Summary"),
              ("A6", "TSK-001"), ("B6", 46296), ("C6", "Northwind"), ("D6", "Meeting"), ("E6", "ali"), ("F6", "High"), ("G6", 46297), ("H6", "In-Progress"), ("I6", "Initial requirement gathering"),
              ("A7", "TSK-002"), ("B7", 46297), ("C7", "Contoso"), ("D7", "Installation"), ("E7", "Lina Haddad"), ("F7", "Medium"), ("G7", 46298), ("H7", "Complete"), ("I7", "Awaiting client specs"),
              ("E8", "Ali"), ("F8", "Medium"), ("H8", "Pending")])
assert http("dart/import?dry=1", cookie=ali, ctype="application/octet-stream", raw=sheet)[0] == 403
assert http("dart/import?dry=1", cookie=boss, ctype="application/octet-stream", raw=b"not a workbook")[0] == 400
code, prev, _ = http("dart/import?dry=1", cookie=boss, ctype="application/octet-stream", raw=sheet)
assert code == 200 and prev["add"] == 2 and prev["new_types"] == ["Installation"] and prev["unknown_people"] == ["Lina Haddad"], prev
assert len(prev["skipped"]) == 1 and prev["sample"][0]["assignee"] == "Ali" and prev["sample"][0]["status"] == "in_progress"
assert "Installation" not in http("dart/meta", cookie=boss)[1]["kinds"]         # the preview changed nothing
assert http("dart/import?dry=0", cookie=boss, ctype="application/octet-stream", raw=sheet)[1]["add"] == 2
got = {i["customer"]: i for i in http("dart/items?q=Northwind", cookie=boss)[1] + http("dart/items?q=Contoso", cookie=boss)[1]}
assert (got["Northwind"]["due"], got["Northwind"]["priority"], got["Northwind"]["kind"]) == ("2026-10-02", "high", "Meeting") and got["Northwind"]["started"]
assert got["Contoso"]["status"] == "done" and got["Contoso"]["done"]
assert "Installation" in http("dart/meta", cookie=boss)[1]["kinds"]
again = http("dart/import?dry=1", cookie=boss, ctype="application/octet-stream", raw=sheet)[1]
assert (again["add"], again["duplicates"]) == (0, 2)

# saved companies and places: remembered from tasks, picked later, renamed everywhere, managers edit the list
r = http("dart/items", {"title": "zq-bank-visit", "customer": "Harbor Bank", "location": "Riyadh HQ"}, ali)[1]
assert (r["new_company"], r["new_place"]) == ("Harbor Bank", "Riyadh HQ"), r
assert http("dart/items", {"title": "again", "customer": "harbor bank"}, ali)[1]["new_company"] is None   # already saved, any spelling case
zid = http("dart/items", {"title": "zq-edit"}, ali)[1]["id"]
assert http(f"dart/items/{zid}", {"customer": "Edited Co"}, ali)[1]["new_company"] == "Edited Co"          # editing a task saves it too
cos = {c["name"]: c for c in http("dart/companies", cookie=ali)[1]}
assert cos["Harbor Bank"]["location"] == "Riyadh HQ" and "Riyadh HQ" in [p["name"] for p in http("dart/places", cookie=ali)[1]]
assert http("dart/suggest", cookie=ali)[1]["companies"]["Harbor Bank"]["location"] == "Riyadh HQ"
assert http("dart/companies", {"name": "x"}, ali)[0] == 403
assert http("dart/companies", {"name": "Harbor Bank Ltd", "was": "Harbor Bank", "contact": "Huda", "phone": "0500", "location": "Riyadh HQ"}, boss)[0] == 200
got = [(i["title"], i["customer"]) for i in http("dart/items?q=zq-bank", cookie=boss)[1]]; assert got == [("zq-bank-visit", "Harbor Bank Ltd")], got
assert http("dart/companies", {"name": "Northwind", "was": "Harbor Bank Ltd"}, boss)[0] == 400          # no merging by accident
assert http("dart/places", {"name": "Riyadh Head Office", "was": "Riyadh HQ"}, boss)[0] == 200
assert http("dart/items?q=zq-bank", cookie=boss)[1][0]["location"] == "Riyadh Head Office"
assert http("dart/companies/delete", {"name": "Harbor Bank Ltd"}, boss)[0] == 200
assert "Harbor Bank Ltd" not in [c["name"] for c in http("dart/companies", cookie=boss)[1]]
assert http("dart/items?q=zq-bank", cookie=boss)[1][0]["customer"] == "Harbor Bank Ltd"             # tasks keep the name

# anyone can add a task type from the task form; a differently-cased name reuses the existing type
k = http("dart/items", {"title": "audit", "kind": "Network Audit", "new_type": 1}, ali)
assert k[0] == 200 and "Network Audit" in http("dart/meta", cookie=ali)[1]["kinds"]
assert http("dart/items", {"title": "audit 2", "kind": "network audit", "new_type": 1}, ali)[0] == 200
assert http("dart/meta", cookie=ali)[1]["kinds"].count("Network Audit") == 1

# team name: shown everywhere, set by managers
assert http("dart/meta", cookie=ali)[1]["org"] == "Technical Department"
assert http("dart/settings", {"org": "IT Support"}, ali)[0] == 403
assert http("dart/settings", {"org": ""}, boss)[0] == 400
assert http("dart/settings", {"org": "IT Support"}, boss)[0] == 200 and http("dart/meta", cookie=ali)[1]["org"] == "IT Support"

# the Excel report: a real workbook with a summary sheet (and its charts) and the task list
req = urllib.request.Request(BASE + f"dart/report.xlsx?from={old}&to={today}", headers={"Cookie": boss})
with urllib.request.urlopen(req) as r:
    data = r.read()
    assert r.headers["Content-Type"].startswith("application/vnd.openxmlformats")
import openpyxl
wb = openpyxl.load_workbook(io.BytesIO(data))
assert wb.sheetnames == ["Summary", "Tasks"] and wb["Tasks"]["A1"].value == "Task ID" and (wb["Summary"]["A1"].value, wb["Summary"]["A2"].value) == ("DEPARTMENT TASK REPORT", "IT Support")
assert wb["Tasks"].max_row > 3 and len(wb["Summary"]._charts) == 3

# ---- regression checks for the pre-handover review ----
# type renames are a swap, not a merge
m1 = http("dart/items", {"title": "rv-meet", "kind": "Meeting"}, boss)[1]["id"]
t_before = http("dart/types", cookie=boss)[1]
assert http("dart/types", {"types": [{"name": "Installation", "was": "Meeting"}, {"name": "Meeting", "was": "Installation"}] +
            [{"name": t, "was": t} for t in t_before if t not in ("Meeting", "Installation")]}, boss)[0] == 200
assert http(f"dart/items/{m1}", cookie=boss)[1]["kind"] == "Installation"
# a typed type name is capped and never becomes a formula in the Excel report
k = http("dart/items", {"title": "rv-x", "kind": '=HYPERLINK("http://x","y")' + "x" * 50, "new_type": 1}, ali)
assert k[0] == 200 and len(http(f"dart/items/{k[1]['id']}", cookie=ali)[1]["kind"]) == 40
req = urllib.request.Request(BASE + f"dart/report.xlsx?from={old}&to={today}", headers={"Cookie": boss})
with urllib.request.urlopen(req) as r:
    wb = openpyxl.load_workbook(io.BytesIO(r.read()))
assert not [c.coordinate for ws in wb for row in ws.iter_rows() for c in row if c.data_type == "f"], "a typed name became a formula"
# bad dates on downloads answer with a message
assert http("dart/report.xlsx?from=2026-13-01&to=2026-12-01", cookie=boss)[0] == 400
assert http("dart/export.csv?from=nonsense", cookie=boss)[0] == 400
# employees see only work assigned to them, even work they created and the manager then gave away
own = http("dart/items", {"title": "rv-mine-then-given"}, ali)[1]["id"]
assert http(f"dart/items/{own}", {"assignee": "Sara"}, boss)[0] == 200
assert http(f"dart/items/{own}", cookie=ali)[0] == 403 and http(f"dart/items/{own}/delete", {}, ali)[0] == 403
assert own not in [i["id"] for i in http("dart/items", cookie=ali)[1]]
# titles of other people's tasks never show up in an employee's suggestions
http("dart/items", {"title": "rv-secret-job", "assignee": "Sara"}, boss)
assert "rv-secret-job" not in http("dart/suggest", cookie=ali)[1]["title"] and "rv-secret-job" in http("dart/suggest", cookie=boss)[1]["title"]
# adding a customer that already exists never wipes its details
http("dart/companies", {"name": "RV Co", "phone": "555", "contact": "Omar"}, boss)
assert http("dart/companies", {"name": "rv co", "location": "X"}, boss)[0] == 400
assert {c["name"]: c for c in http("dart/companies", cookie=boss)[1]}["RV Co"]["phone"] == "555"
# a deleted saved customer stays deleted after a restart
http("dart/items", {"title": "rv-gone", "customer": "RV Gone Ltd"}, boss)
http("dart/companies/delete", {"name": "RV Gone Ltd"}, boss)
dart.init()
assert "RV Gone Ltd" not in [c["name"] for c in http("dart/companies", cookie=boss)[1]]
# names match whatever the capitals: tasks imported for 'rv nadia' show up for the account 'RV Nadia'
def raw_xlsx(sheet_xml):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + sheet_xml + '</sheetData></worksheet>')
    return b.getvalue()
cell = lambda v, t="inlineStr": f'<c t="inlineStr"><is><t>{v}</t></is></c>' if t == "inlineStr" else f'<c t="{t}"><v>{v}</v></c>'
row = lambda *cs: "<row>" + "".join(cs) + "</row>"          # no r= on rows or cells: valid, and some programs write it that way
head = row(*(cell(h) for h in ("Date", "Customer Name", "Task Type", "Assigned Employee", "Due Date", "Status", "Remarks")))
sheet = raw_xlsx(head + row(cell("2026-11-01T00:00:00", "d"), cell("Acme"), cell("Meeting"), cell("rv nadia"), cell("2026-11-05T00:00:00", "d"), cell("Pending"), cell("Weekly review")))
got = http("dart/import?dry=0", cookie=boss, ctype="application/octet-stream", raw=sheet)
assert got[0] == 200 and got[1]["add"] == 1, got
wk = [i for i in http("dart/items?q=Weekly%20review", cookie=boss)[1]]
assert wk[0]["due"] == "2026-11-05" and time.strftime("%Y-%m-%d", time.localtime(wk[0]["created"])) == "2026-11-01"
# the same weekly task a week later is a new task, not a duplicate
sheet2 = raw_xlsx(head + row(cell("2026-11-01T00:00:00", "d"), cell("Acme"), cell("Meeting"), cell("rv nadia"), cell("2026-11-05T00:00:00", "d"), cell("Pending"), cell("Weekly review"))
                  + row(cell("2026-11-08T00:00:00", "d"), cell("Acme"), cell("Meeting"), cell("rv nadia"), cell("2026-11-05T00:00:00", "d"), cell("Pending"), cell("Weekly review")))
assert (lambda r: (r["add"], r["duplicates"]))(http("dart/import?dry=1", cookie=boss, ctype="application/octet-stream", raw=sheet2)[1]) == (1, 1)
assert http("users", {"name": "RV Nadia", "password": "employee9"}, boss)[0] == 200
_, _, nad = http("login", {"name": "RV Nadia", "password": "employee9"})
assert [i["title"] for i in http("dart/items", cookie=nad)[1]] == ["Weekly review"]
# a workbook it can't understand gets a clear message, not a dropped connection
hp = row(*(cell(h) for h in ("Date", "Customer", "Project", "Task Type", "Employee", "Remarks")))
rowp = lambda j: row(cell("2026-11-02T00:00:00", "d"), cell("Acme"), cell(j), cell("Meeting"), cell("Ali"), cell("Kickoff"))
imp = lambda dry, *j: (lambda r: (r["add"], r["duplicates"]))(http(f"dart/import?dry={dry}", cookie=boss, ctype="application/octet-stream", raw=raw_xlsx(hp + "".join(map(rowp, j))))[1])
assert imp(0, "North", "South") == (2, 0) and imp(1, "North", "South", "") == (0, 3) and imp(1, "West") == (1, 0)      # the project is read and tells rows apart
broken = raw_xlsx("<row><c><v>1</v></c></row>").replace(b"sheetData", b"sheetDatx")
assert http("dart/import?dry=1", cookie=boss, ctype="application/octet-stream", raw=broken)[0] == 400

# ---- email: addresses on accounts, the manager's mail server, "send an email to the employee" ----
import mailer
SENT = []
class FakeSMTP:                                   # stands in for the mail server: records instead of sending
    fail = False
    def __init__(self, host, port, timeout=None, context=None): self.host, self.port = host, port
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def starttls(self, context=None): pass
    def login(self, u, p): self.user = (u, p)
    def send_message(self, m):
        if FakeSMTP.fail:
            raise OSError("connection refused")
        SENT.append(m)
mailer.smtplib.SMTP = mailer.smtplib.SMTP_SSL = FakeSMTP
assert http("users", {"name": "Ali", "role": "employee", "email": "not-an-email"}, boss)[0] == 400
assert http("users", {"name": "Ali", "role": "employee", "email": "ali@example.com"}, boss)[0] == 200
assert {u["name"]: u for u in http("users", cookie=boss)[1]}["Ali"]["email"] == "ali@example.com"
assert http("users", {"name": "Mona", "password": "employee5", "email": "mona@example.com"}, boss)[0] == 200   # email when adding
assert http("dart/mail", cookie=ali)[0] == 403 and http("dart/meta", cookie=boss)[1]["mail"] is False
assert http("dart/mail", {"smtp_host": "smtp.example.com", "smtp_port": "abc", "smtp_from": "t@example.com"}, boss)[0] == 400
mset = http("dart/mail", {"smtp_host": "smtp.example.com", "smtp_port": "587", "smtp_security": "starttls", "smtp_user": "u",
                          "smtp_pass": "secret-pw", "smtp_from": "tasks@example.com"}, boss)[1]
assert mset["ready"] and mset["has_password"] and "secret-pw" not in json.dumps(mset) and http("dart/meta", cookie=ali)[1]["mail"] is True
assert "smtp_pass" not in http("dart/mail", {"smtp_host": "smtp.example.com", "smtp_from": "tasks@example.com"}, boss)[1]   # empty box keeps it
with dart.db() as c:
    assert mailer.get(c)["smtp_pass"] == "secret-pw"
r = http("dart/items", {"title": "Fix the\nswitch", "assignee": "Ali", "due": today, "notify": True}, boss)[1]
assert r["email"]["ok"] and SENT[-1]["To"] == "ali@example.com" and f"TSK-{r['id']:03d}" in SENT[-1]["Subject"] and "\n" not in SENT[-1]["Subject"]
assert "Sara gave you a task" in SENT[-1].get_content() and "Due date: " + today in SENT[-1].get_content()
n = len(SENT)
assert "email" not in http("dart/items", {"title": "quiet", "assignee": "Ali"}, boss)[1] and len(SENT) == n      # not ticked: no email
assert "email" not in http("dart/items", {"title": "mine", "notify": True}, ali)[1] and len(SENT) == n          # employees can't send
r = http("dart/items", {"title": "no address", "assignee": "Sara", "notify": True}, boss)[1]
assert r["email"]["ok"] is False and "no email address" in r["email"]["msg"] and len(SENT) == n
FakeSMTP.fail = True
r = http(f"dart/items/{r['id']}", {"assignee": "Ali", "notify": True}, boss)[1]
assert r["ok"] and r["email"]["ok"] is False and "couldn't reach" in r["email"]["msg"]            # mail down: the task is still saved
assert http(f"dart/items/{r and http('dart/items?q=no%20address', cookie=boss)[1][0]['id']}", cookie=boss)[1]["assignee"] == "Ali"
FakeSMTP.fail = False
assert http("dart/mail/test", {"to": "boss@example.com"}, boss)[1]["to"] == "boss@example.com" and SENT[-1]["Subject"] == "OhMyTask test email"
assert http("dart/mail/test", {"to": "boss@example.com"}, ali)[0] == 403
assert http("me/email", {"email": "nope"}, ali)[0] == 400                                # everyone sets their own address
assert http("me/email", {"email": "ali.h@example.com"}, ali)[0] == 200 and http("me", cookie=ali)[1]["email"] == "ali.h@example.com"
assert http("me/email", {"email": "ali@example.com"}, ali)[0] == 200

# remarks: dated notes on a task; "close with a remark"; the bell tells the other side, never the person who did it
p0 = http("dart/poll", cookie=ali)[1]
rm = http("dart/items", {"title": "Call customer back", "assignee": "Ali"}, boss)[1]["id"]
p1 = http("dart/poll", cookie=ali)[1]
assert p1["unread"] == p0["unread"] + 1 and p1["stamp"] != p0["stamp"]
assert http(f"dart/items/{rm}/remarks", {"text": " "}, ali)[0] == 400
assert http(f"dart/items/{t2}/remarks", {"text": "peek"}, ali)[0] == 403                 # someone else's task
http("dart/notes/seen", {}, boss)
assert http(f"dart/items/{rm}/remarks", {"text": "Customer didn't answer", "status": "done"}, ali)[0] == 200
it = http(f"dart/items/{rm}", cookie=boss)[1]
assert it["status"] == "done" and it["done"] and [(x["author"], x["text"]) for x in it["remarks"]] == [("Ali", "Customer didn't answer")]
row = next(i for i in http("dart/items", cookie=boss)[1] if i["id"] == rm)
assert row["last_remark"] == "Customer didn't answer" and row["remarks"] == 1
bn = http("dart/notes", cookie=boss)[1]
assert bn["unread"] == 1 and bn["items"][0]["text"] == f"Ali completed TSK-{rm:03d}: Customer didn't answer", bn
assert http("dart/notes/seen", {}, boss)[0] == 200 and http("dart/poll", cookie=boss)[1]["unread"] == 0
assert http("dart/poll", cookie=ali)[1]["unread"] == p1["unread"]                       # nothing for Ali's own remark
assert http(f"dart/items/{rm}/remarks", {"text": "Called again, fixed"}, boss)[0] == 200
assert http("dart/notes", cookie=ali)[1]["items"][0]["text"].startswith(f"Sara on TSK-{rm:03d}")
# the bell gets the latest few and marks only those read; the Notifications tab gets them all
http("dart/notes/seen", {}, ali)
for k in range(12):
    assert http(f"dart/items/{rm}/remarks", {"text": f"note {k}"}, boss)[0] == 200
rec, every = http("dart/notes?recent=1", cookie=ali)[1], http("dart/notes", cookie=ali)[1]
assert len(rec["items"]) == 8 and rec["items"][0]["text"].endswith("note 11") and len(every["items"]) > 12 and rec["unread"] == 12
assert http("dart/notes/seen", {"ids": [x["id"] for x in rec["items"]]}, boss)[0] == 200 and http("dart/poll", cookie=ali)[1]["unread"] == 12   # not hers
assert http("dart/notes/seen", {"ids": [x["id"] for x in rec["items"]]}, ali)[1]["unread"] == 4
assert http("dart/notes/seen", {"ids": ["x"]}, ali)[0] == 400
assert http("dart/notes/seen", {}, ali)[1]["unread"] == 0
# calendar drag: a manager moves a completed task to an earlier day; the clock time stays and it never ends before it starts
k = http("dart/items", {"title": "Late entry", "assignee": "Ali", "status": "in_progress"}, boss)[1]["id"]
back = (date.today() - timedelta(days=40)).isoformat()
move = lambda d, who=boss: http(f"dart/items/{k}", {"done_on": d}, who)[0]
assert move(back) == 400                                                   # not complete yet
http(f"dart/items/{k}", {"status": "done"}, ali)
was = http(f"dart/items/{k}", cookie=boss)[1]
assert move(back, ali) == 403 and move((date.today() + timedelta(days=1)).isoformat()) == 400 and move("nope") == 400
assert move(back) == 200
now_ = http(f"dart/items/{k}", cookie=boss)[1]
clock = lambda t: time.strftime("%H:%M:%S", time.localtime(t))
assert date.fromtimestamp(now_["done"]).isoformat() == back and clock(now_["done"]) == clock(was["done"]) and now_["status"] == "done"
assert date.fromtimestamp(now_["started"]).isoformat() == back and now_["started"] <= now_["done"] and now_["created"] == was["created"]
assert k in [i["id"] for i in http(f"dart/items?status=done&from={back}&to={back}", cookie=boss)[1]]
assert any("completion date" in n["text"] for n in http("dart/notes", cookie=ali)[1]["items"])
http(f"dart/items/{k}/delete", {}, boss)
# projects: several people's tasks under one customer and project, filtered whatever the capitals; only a manager renames
j1 = http("dart/items", {"title": "Survey", "customer": "Falcon", "project": "Branch link", "assignee": "Ali"}, boss)[1]["id"]
j2 = http("dart/items", {"title": "Install", "customer": "falcon", "project": "branch LINK", "assignee": "Omar"}, boss)[1]["id"]
j3 = http("dart/items", {"title": "Other customer", "customer": "Heron", "project": "Branch link", "assignee": "Omar"}, boss)[1]["id"]
ids = lambda q, who: sorted(i["id"] for i in http("dart/items?" + q, cookie=who)[1])
assert ids("customer=Falcon&project=Branch%20link", boss) == [j1, j2] and ids("project=branch%20link", ali) == [j1] and ids("q=branch%20li", boss) == [j1, j2, j3]
assert sorted((x["customer"].lower(), x["tasks"]) for x in http("dart/suggest", cookie=ali)[1]["projects"] if x["customer"] != "Acme") == [("falcon", 2), ("heron", 1)]
assert http("dart/projects", {"was": "Branch link", "customer": "Falcon", "name": "x"}, ali)[0] == 403
assert http("dart/projects", {"was": "nope", "customer": "Falcon", "name": "x"}, boss)[0] == 400 and http("dart/projects", {"was": "", "customer": "", "name": "x"}, boss)[0] == 400
assert http("dart/projects", {"was": "branch link", "customer": "FALCON", "name": "Phase 1"}, boss)[1]["tasks"] == 2
assert ids("project=Phase%201", boss) == [j1, j2] and ids("project=Branch%20link", boss) == [j3]
with dart.db() as c:
    assert ",Phase 1," in tasks.export_csv(c, {"project": "Phase 1"}, "Sara", True).decode("utf-8-sig")
    import xlreport
    pw = openpyxl.load_workbook(io.BytesIO(xlreport.build(tasks.items(c, {"customer": "Falcon"}, "Sara", True), "IT", "now", None, "Sara", today)))
assert any(r[0].value == "Falcon · Phase 1" and [x.value for x in r[1:4]] == [2, 0, 2] for r in pw["Summary"].iter_rows()) and pw["Tasks"]["J2"].value == "Phase 1"
for j in (j1, j2, j3):
    http(f"dart/items/{j}/delete", {}, boss)
# with "email updates" on, each notice also goes by email (in the background)
n = len(SENT)
assert http("dart/mail", {"smtp_host": "smtp.example.com", "smtp_from": "tasks@example.com", "mail_updates": True}, boss)[1]["mail_updates"] == "1"
assert http(f"dart/items/{rm}", {"status": "pending"}, boss)[0] == 200
for _ in range(50):
    if len(SENT) > n: break
    time.sleep(0.05)
assert SENT[-1]["To"] == "ali@example.com" and f"Sara reopened TSK-{rm:03d}" in SENT[-1]["Subject"], [m["Subject"] for m in SENT[n:]]
assert http("dart/mail/me", {}, ali)[1]["to"] == "ali@example.com" and SENT[-1]["To"] == "ali@example.com"   # anyone: test to own address
assert "save your email" in http("dart/mail/me", {}, boss)[1]["error"]
assert http("dart/meta", cookie=ali)[1]["mail_updates"] is True

# updates: managers only, and a copy running from source refuses them
assert http("update/upload", cookie=ali, ctype="application/octet-stream", raw=b"MZ" + b"0" * 2_000_000)[0] == 403
assert "from source" in http("update/upload", cookie=boss, ctype="application/octet-stream", raw=b"MZ" + b"0" * 2_000_000)[1]["error"]

# a bad request size is refused straight away
import http.client as hcl
hc = hcl.HTTPConnection("127.0.0.1", srv.server_port)
hc.putrequest("POST", "/api/login"); hc.putheader("Content-Type", "application/json"); hc.putheader("Content-Length", "-1"); hc.endheaders()
assert hc.getresponse().status == 413

assert http("users/Sara/delete", {}, boss)[0] == 400                    # can't delete yourself
assert http("users/Omar/delete", {}, boss)[0] == 200
assert "Omar" not in http("dart/meta", cookie=boss)[1]["people"]
assert http(f"dart/items/{x}", {"title": "edited", "assignee": "Omar"}, boss)[0] == 200   # removed person's work stays editable
assert http(f"dart/items/{x}", {"assignee": "Ghost"}, boss)[0] == 400
assert http("logout", {}, ali)[0] == 200 and http("dart/items", cookie=ali)[0] == 401
print("OhMyTask self-check passed")
