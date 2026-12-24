"""OhMyTask: tasks, meetings, installations, site surveys and support calls for the communications
department. Managers assign work to anyone and see the whole team; employees log their own work and see
their own items. dart.py does logins and permissions; this file is the task data.
"""
import csv, io, json, re, time, zipfile
import mailer
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

DEFAULT_TYPES = ("Meeting", "Installation", "Site-Survey", "Project/SLA", "Support Call")   # from the department's Excel tracker
STATUSES = ("pending", "in_progress", "done")
PRIORITIES = ("low", "medium", "high")
FIELDS = ("kind", "title", "notes", "assignee", "status", "priority", "due", "customer", "project", "location")
OLD_KINDS = {"visit": "Site-Survey", "call": "Support Call", "troubleshooting": "Support Call", "installation": "Installation",
             "maintenance": "Project/SLA", "meeting": "Meeting", "other": "Other"}     # DART's fixed types -> the department's


def init(c):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS dart_items(id INTEGER PRIMARY KEY, kind TEXT DEFAULT 'Meeting', title TEXT NOT NULL,
      notes TEXT DEFAULT '', assignee TEXT NOT NULL, created_by TEXT, status TEXT DEFAULT 'pending',
      priority TEXT DEFAULT 'medium', due TEXT DEFAULT '', customer TEXT DEFAULT '', location TEXT DEFAULT '',
      minutes INTEGER DEFAULT 0, created REAL, updated REAL, done REAL);
    CREATE INDEX IF NOT EXISTS dart_assignee ON dart_items(assignee, status);
    CREATE INDEX IF NOT EXISTS dart_done ON dart_items(done);
    CREATE TABLE IF NOT EXISTS dart_settings(key TEXT PRIMARY KEY, value TEXT);
    CREATE TABLE IF NOT EXISTS dart_companies(name TEXT PRIMARY KEY COLLATE NOCASE, contact TEXT DEFAULT '', phone TEXT DEFAULT '',
      email TEXT DEFAULT '', location TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS dart_places(name TEXT PRIMARY KEY COLLATE NOCASE);
    CREATE TABLE IF NOT EXISTS dart_remarks(id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL, author TEXT, text TEXT NOT NULL, created REAL);
    CREATE INDEX IF NOT EXISTS dart_remarks_item ON dart_remarks(item_id);
    CREATE TABLE IF NOT EXISTS dart_notes(id INTEGER PRIMARY KEY, user TEXT COLLATE NOCASE, text TEXT, item_id INTEGER, actor TEXT,
      created REAL, seen INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS dart_notes_user ON dart_notes(user, seen);""")
    # saved companies and places start out as every name already typed on a task
    if not c.execute("SELECT 1 FROM dart_settings WHERE key='saved_seeded'").fetchone():    # once only: a deleted one must stay deleted
        c.execute("INSERT OR IGNORE INTO dart_companies(name) SELECT DISTINCT customer FROM dart_items WHERE customer<>''")
        c.execute("INSERT OR IGNORE INTO dart_places(name) SELECT DISTINCT location FROM dart_items WHERE location<>''")
        c.execute("INSERT OR REPLACE INTO dart_settings VALUES('saved_seeded','1')")
    if "started" not in {r[1] for r in c.execute("PRAGMA table_info(dart_items)")}:
        c.execute("ALTER TABLE dart_items ADD COLUMN started REAL")       # when someone pressed Start
    if "project" not in {r[1] for r in c.execute("PRAGMA table_info(dart_items)")}:
        c.execute("ALTER TABLE dart_items ADD COLUMN project TEXT DEFAULT ''")   # which job for that customer
    # upgrade a DART database in place: old types, priorities and statuses become the department's words
    for old, new in OLD_KINDS.items():
        if c.execute("UPDATE dart_items SET kind=? WHERE kind=?", (new, old)).rowcount and new not in types(c):
            set_types(c, types(c) + [new])
    c.execute("UPDATE dart_items SET priority='medium' WHERE priority='normal'")
    c.execute("UPDATE dart_items SET priority='high' WHERE priority='urgent'")
    c.execute("UPDATE dart_items SET status='done', done=COALESCE(done,updated) WHERE status='cancelled'")


def types(c):
    r = c.execute("SELECT value FROM dart_settings WHERE key='types'").fetchone()
    return json.loads(r[0]) if r else list(DEFAULT_TYPES)


def set_types(c, names):
    c.execute("INSERT OR REPLACE INTO dart_settings VALUES('types',?)", (json.dumps(names),))


def setting(c, key, default=""):
    r = c.execute("SELECT value FROM dart_settings WHERE key=?", (key,)).fetchone()
    return r[0] if r else default


def org(c):
    return setting(c, "org", "Technical Department")


def remember(c, customer, location):
    """A company or place typed on a task is saved, so next time it's one click (the first location typed sticks to the company)."""
    new_co = new_pl = None
    if customer:
        if c.execute("INSERT OR IGNORE INTO dart_companies(name, location) VALUES(?,?)", (customer, location or "")).rowcount:
            new_co = customer
        if location:
            c.execute("UPDATE dart_companies SET location=? WHERE name=? AND location=''", (location, customer))
    if location and c.execute("INSERT OR IGNORE INTO dart_places(name) VALUES(?)", (location,)).rowcount:
        new_pl = location
    return new_co, new_pl


def companies(c):
    return [dict(r) for r in c.execute("""SELECT co.*, (SELECT COUNT(*) FROM dart_items WHERE customer=co.name COLLATE NOCASE) tasks
                                          FROM dart_companies co ORDER BY tasks DESC, name COLLATE NOCASE""")]


def places(c):
    return [dict(r) for r in c.execute("""SELECT pl.name, (SELECT COUNT(*) FROM dart_items WHERE location=pl.name COLLATE NOCASE) tasks
                                          FROM dart_places pl ORDER BY tasks DESC, name COLLATE NOCASE""")]


def projects(c):
    """Every project name in use, with its customer: the list is simply what the tasks say."""
    return [dict(r) for r in c.execute("""SELECT project name, customer, COUNT(*) tasks FROM dart_items WHERE project<>''
                                          GROUP BY project COLLATE NOCASE, customer COLLATE NOCASE ORDER BY MAX(created) DESC""")]


def rename_project(c, b):
    """New name for a project on every task; a name that exists merges the two, an empty one takes the tasks out of the project."""
    name = str(b.get("name") or "").strip()[:200]
    n = c.execute("UPDATE dart_items SET project=?, updated=? WHERE project=? COLLATE NOCASE AND customer=? COLLATE NOCASE AND project<>''",
                  (name, time.time(), str(b.get("was") or ""), str(b.get("customer") or ""))).rowcount
    if not n:
        raise ValueError("that project isn't on any task")
    return {"ok": True, "tasks": n}


def save_company(c, b):
    f = {k: str(b.get(k) or "").strip()[:200] for k in ("name", "contact", "phone", "email", "location")}
    was = str(b.get("was") or "").strip()
    if not f["name"]:
        raise ValueError("the company needs a name")
    if (not was or was.lower() != f["name"].lower()) and c.execute("SELECT 1 FROM dart_companies WHERE name=?", (f["name"],)).fetchone():
        raise ValueError(f"'{f['name']}' is already saved: edit it in the list instead")
    if was:
        c.execute("UPDATE dart_items SET customer=? WHERE customer=? COLLATE NOCASE", (f["name"], was))   # a rename fixes every task
        c.execute("DELETE FROM dart_companies WHERE name=?", (was,))
    c.execute("INSERT OR REPLACE INTO dart_companies(name,contact,phone,email,location) VALUES(?,?,?,?,?)", tuple(f.values()))
    remember(c, "", f["location"])
    return {"ok": True}


def save_place(c, b):
    name, was = str(b.get("name") or "").strip()[:200], str(b.get("was") or "").strip()
    if not name:
        raise ValueError("the place needs a name")
    if was:
        c.execute("UPDATE dart_items SET location=? WHERE location=? COLLATE NOCASE", (name, was))
        c.execute("UPDATE dart_companies SET location=? WHERE location=? COLLATE NOCASE", (name, was))
        c.execute("DELETE FROM dart_places WHERE name=?", (was,))
    c.execute("INSERT OR IGNORE INTO dart_places(name) VALUES(?)", (name,))
    return {"ok": True}


def save_types(c, rows):
    """rows: [{name, was}] in the order the manager wants. A changed name renames that type on every task."""
    names = [str(r.get("name") or "").strip()[:40] for r in rows]
    if not names or any(not n for n in names):
        raise ValueError("every task type needs a name, and you need at least one")
    if len({n.lower() for n in names}) != len(names):
        raise ValueError("two task types have the same name")
    have = types(c)
    moves = [(r["was"], n) for r, n in zip(rows, names) if r.get("was") in have and r["was"] != n]
    for k, (old, _) in enumerate(moves):                # pass 1: park each renamed type under a name no task can have
        c.execute("UPDATE dart_items SET kind=? WHERE kind=?", (f"\x00rename{k}", old))
    for k, (_, new) in enumerate(moves):                # pass 2: give them their new names
        c.execute("UPDATE dart_items SET kind=? WHERE kind=?", (new, f"\x00rename{k}"))
    set_types(c, names)
    return {"ok": True, "types": names}


def day(s, default):
    s = str(s or "").strip()
    if not s:
        return default
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise ValueError(f"'{s}' is not a date (use YYYY-MM-DD)")


def ts(d):
    return datetime.combine(d, datetime.min.time()).timestamp()


def managers(c):
    return [r[0] for r in c.execute("SELECT name FROM users WHERE role='manager'")]


def tid(iid):
    return f"TSK-{iid:03d}"


def tell(c, who, actor, iid, text):
    """Bell notifications for everyone in who, except the person who did it."""
    for u in {w.lower(): w for w in who if w}.values():
        if u.lower() != actor.lower():
            c.execute("INSERT INTO dart_notes(user,text,item_id,actor,created) VALUES(?,?,?,?,?)", (u, text, iid, actor, time.time()))


def people(c):
    return [r[0] for r in c.execute("SELECT name FROM users WHERE role IN ('manager','employee') ORDER BY name COLLATE NOCASE")]


def clean(c, b, user, manager, old=None):
    """Validated fields from a request body; employees can only put work on themselves."""
    out = {}
    for k in FIELDS:
        if k not in b:
            continue
        v = b[k]
        v = str(v or "").strip()[:2000 if k == "notes" else 200]
        if k == "kind" and v not in types(c) and not (old and v == old["kind"]):   # a removed type stays on its old tasks
            v = v[:40]
            if not (b.get("new_type") and v):
                raise ValueError(f"type must be one of: {', '.join(types(c))}")
            if v.lower() in (t.lower() for t in types(c)):
                v = next(t for t in types(c) if t.lower() == v.lower())
            else:
                set_types(c, types(c) + [v[:40]])
                v = v[:40]
        if k == "status" and v not in STATUSES:
            raise ValueError("unknown status")
        if k == "priority" and v not in PRIORITIES:
            raise ValueError("unknown priority")
        if k == "due" and v:
            v = day(v, None).isoformat()
        if k == "due" and not manager and v != (old["due"] if old else ""):
            raise PermissionError("only a manager can set a due date")
        if k == "assignee":
            if not manager and v != user:
                raise PermissionError("only a manager can give work to someone else")
            if v not in people(c) and v != user and not (old and v == old["assignee"]):   # keep work of a removed person editable
                raise ValueError(f"'{v}' is not a user")
        out[k] = v
    if old is None:
        out.setdefault("assignee", user)
        out.setdefault("kind", types(c)[0])
        out.setdefault("status", "pending")
        out.setdefault("priority", "medium")
        if not out.get("title"):
            raise ValueError("give it a short title")
    elif "title" in out and not out["title"]:
        raise ValueError("title can't be empty")
    return out


def visible(user, manager):
    return ("1=1", []) if manager else ("assignee=? COLLATE NOCASE", [user])


def items(c, q, user, manager):
    where, args = visible(user, manager)
    sql = (f"SELECT *, (SELECT text FROM dart_remarks WHERE item_id=dart_items.id ORDER BY id DESC LIMIT 1) AS last_remark,"
           f" (SELECT COUNT(*) FROM dart_remarks WHERE item_id=dart_items.id) AS remarks FROM dart_items WHERE {where}")
    if q.get("user"):
        sql, args = sql + " AND assignee=? COLLATE NOCASE", args + [q["user"]]
    if q.get("status") == "open":
        sql += " AND status IN ('pending','in_progress')"
    elif q.get("status") in STATUSES:
        sql, args = sql + " AND status=?", args + [q["status"]]
    if q.get("kind"):
        sql, args = sql + " AND kind=?", args + [q["kind"]]
    for k in ("customer", "project"):
        if q.get(k):
            sql, args = sql + f" AND {k}=? COLLATE NOCASE", args + [q[k]]
    if q.get("from") or q.get("to"):                     # open items always show; finished ones only inside the range
        a = ts(day(q.get("from"), date.today()))
        z = ts(day(q.get("to"), date.today()) + timedelta(days=1))
        sql += " AND (status IN ('pending','in_progress') OR COALESCE(done,created) BETWEEN ? AND ?)"
        args += [a, z]
    if q.get("q"):
        like = f"%{q['q']}%"
        num = re.fullmatch(r"\s*(?:tsk-?)?0*(\d+)\s*", q["q"], re.I)     # "TSK-012" or "12" finds task 12
        sql += (" AND (title LIKE ? OR notes LIKE ? OR customer LIKE ? OR location LIKE ? OR kind LIKE ? OR project LIKE ? OR id=?"
                " OR id IN (SELECT item_id FROM dart_remarks WHERE text LIKE ?))")
        args += [like] * 6 + [int(num.group(1)) if num else -1, like]
    # one order for every list: soonest deadline first, no deadline last, then oldest first (status/priority mixing made dates jump)
    sql += " ORDER BY CASE WHEN due='' THEN 1 ELSE 0 END, due, created, id"
    return [dict(r) for r in c.execute(sql, args)]


def get(c, iid, user, manager):
    r = c.execute("SELECT * FROM dart_items WHERE id=?", (iid,)).fetchone()
    if not r:
        raise KeyError(iid)
    if not manager and r["assignee"].lower() != user.lower():
        raise PermissionError("that item belongs to someone else")
    return dict(r)


STATUS_DID = {"in_progress": "started", "done": "completed", "pending": "reopened"}


def save(c, iid, b, user, manager, quiet=False):
    now = time.time()
    if iid is None:
        f = clean(c, b, user, manager)
        if f.get("status") == "done":
            f["done"] = now
        if f.get("status") == "in_progress":
            f["started"] = now
        f.update(created_by=user, created=now, updated=now)
        co, pl = remember(c, f.get("customer"), f.get("location"))
        cur = c.execute(f"INSERT INTO dart_items({','.join(f)}) VALUES({','.join('?' * len(f))})", list(f.values()))
        n = cur.lastrowid
        if f["assignee"].lower() != user.lower():
            tell(c, [f["assignee"]], user, n, f"{user} gave you {tid(n)}: {f['title']}")
        elif not manager:
            tell(c, managers(c), user, n, f"{user} added {tid(n)}: {f['title']}")
        return {"id": n, "new_company": co, "new_place": pl}
    old = get(c, iid, user, manager)
    f = clean(c, b, user, manager, old)
    if "status" in f:                                  # the clock times: Start stamps started, Complete stamps done
        f["done"] = (old["done"] or now) if f["status"] == "done" else None
        f["started"] = None if f["status"] == "pending" else (old["started"] or now) if f["status"] == "in_progress" else old["started"]
    if b.get("done_on"):                               # a completed task moved to the day the work was really finished
        if not manager:
            raise PermissionError("only a manager can change a completion date")
        if f.get("status", old["status"]) != "done":
            raise ValueError("the task isn't complete yet")
        to = day(b["done_on"], None)
        if to > date.today():
            raise ValueError("a task can't be completed on a day that hasn't come yet")
        on_day = lambda t, d: datetime.combine(d, datetime.fromtimestamp(t).time()).timestamp()   # same clock time, other day
        was = f.get("done") or old["done"] or now
        f["done"] = min(on_day(was, to), now)
        if old["started"] and old["started"] > f["done"]:   # never finished before it started: the start moves along
            f["started"] = min(on_day(old["started"], datetime.fromtimestamp(old["started"]).date() + (to - datetime.fromtimestamp(was).date())), f["done"])
    f["updated"] = now
    co, pl = remember(c, f.get("customer"), f.get("location"))
    c.execute(f"UPDATE dart_items SET {','.join(k + '=?' for k in f)} WHERE id=?", [*f.values(), iid])
    title, who = f.get("title") or old["title"], f.get("assignee") or old["assignee"]
    if who.lower() != old["assignee"].lower():
        tell(c, [who], user, iid, f"{user} gave you {tid(iid)}: {title}")
    if f.get("status", old["status"]) != old["status"] and not quiet:
        tell(c, managers(c) + [who], user, iid, f"{user} {STATUS_DID[f['status']]} {tid(iid)}: {title}")
    if f.get("due", old["due"]) != old["due"]:
        tell(c, [who], user, iid, f"{user} set the due date of {tid(iid)} to {f['due'] or 'none'}")
    if b.get("done_on") and to != datetime.fromtimestamp(was).date():
        tell(c, [who], user, iid, f"{user} set the completion date of {tid(iid)} to {to}")
    return {"ok": True, "new_company": co, "new_place": pl}


def delete(c, iid, user, manager):
    r = get(c, iid, user, manager)
    if not manager and (r["created_by"] or "").lower() != user.lower():
        raise PermissionError("only a manager can delete work they gave you")
    c.execute("DELETE FROM dart_items WHERE id=?", (iid,))
    c.execute("DELETE FROM dart_remarks WHERE item_id=?", (iid,))
    c.execute("DELETE FROM dart_notes WHERE item_id=?", (iid,))
    return {"ok": True}


def remarks(c, iid):
    return [dict(r) for r in c.execute("SELECT author, text, created FROM dart_remarks WHERE item_id=? ORDER BY id", (iid,))]


def add_remark(c, iid, b, user, manager):
    """A dated remark on a task ("customer didn't answer"); with status it also closes or starts the task."""
    it = get(c, iid, user, manager)
    text = str(b.get("text") or "").strip()[:2000]
    if not text:
        raise ValueError("write the remark first")
    c.execute("INSERT INTO dart_remarks(item_id,author,text,created) VALUES(?,?,?,?)", (iid, user, text, time.time()))
    st = b.get("status")
    if st and st != it["status"]:
        save(c, iid, {"status": st}, user, manager, quiet=True)
    did = f" {STATUS_DID[st]} {tid(iid)}" if st in STATUS_DID and st != it["status"] else f" on {tid(iid)}"
    tell(c, managers(c) + [it["assignee"]], user, iid, f"{user}{did}: {text[:150]}")
    return {"ok": True}


def notes(c, user, limit):
    # shortcut: the tab filters in the browser, up to 2000 notices of the two months kept; filter here if a team outgrows that
    rows = [dict(r) for r in c.execute("SELECT id, text, item_id, actor, created, seen FROM dart_notes WHERE user=? ORDER BY id DESC LIMIT ?", (user, limit))]
    return {"items": rows, **poll(c, user)}


def poll(c, user):
    """Unread count for the bell, and a stamp that changes whenever any task or remark does (pages redraw on change)."""
    unread = c.execute("SELECT COUNT(*) FROM dart_notes WHERE user=? AND seen=0", (user,)).fetchone()[0]
    a = c.execute("SELECT MAX(updated), COUNT(*) FROM dart_items").fetchone()
    r = c.execute("SELECT MAX(id) FROM dart_remarks").fetchone()[0]
    return {"unread": unread, "stamp": f"{a[0]}-{a[1]}-{r}"}


def stats(c, q, user, manager):
    """Everything the dashboard draws, for one date range (default: today)."""
    today = date.today()
    d0, d1 = day(q.get("from"), today), day(q.get("to"), today)
    if d1 < d0:
        d0, d1 = d1, d0
    if (d1 - d0).days > 366:
        raise ValueError("pick at most one year")
    where, args = visible(user, manager)
    if q.get("user"):
        where, args = where + " AND assignee=? COLLATE NOCASE", args + [q["user"]]
    a, z = ts(d0), ts(d1 + timedelta(days=1))
    done = [dict(r) for r in c.execute(f"SELECT kind,assignee,done,minutes FROM dart_items WHERE {where} AND status='done' AND done>=? AND done<?", (*args, a, z))]
    opened = c.execute(f"SELECT COUNT(*) FROM dart_items WHERE {where} AND created>=? AND created<?", (*args, a, z)).fetchone()[0]
    open_rows = [dict(r) for r in c.execute(f"SELECT kind,assignee,status,priority,due FROM dart_items WHERE {where} AND status IN ('pending','in_progress')", args)]
    kinds = types(c) + sorted({r["kind"] for r in done + open_rows} - set(types(c)))    # removed types still count on old tasks
    iso = today.isoformat()
    days = [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]
    per_day = {d: {k: 0 for k in kinds} for d in days}
    by_kind, by_person = {k: 0 for k in kinds}, {}
    hours = [0] * 24
    for r in done:
        dt = datetime.fromtimestamp(r["done"])
        per_day[dt.date().isoformat()][r["kind"]] += 1
        by_kind[r["kind"]] += 1
        hours[dt.hour] += 1
        p = by_person.setdefault(r["assignee"], dict(done=0, open=0, overdue=0, minutes=0))
        p["done"] += 1
        p["minutes"] += r["minutes"] or 0
    for r in open_rows:
        p = by_person.setdefault(r["assignee"], dict(done=0, open=0, overdue=0, minutes=0))
        p["open"] += 1
        p["overdue"] += bool(r["due"] and r["due"] < iso)
    total = len(done)
    return dict(start=d0.isoformat(), end=d1.isoformat(), done=total, opened=opened,
                open=len(open_rows), in_progress=sum(r["status"] == "in_progress" for r in open_rows),
                overdue=sum(bool(r["due"] and r["due"] < iso) for r in open_rows),
                due_today=sum(r["due"] == iso for r in open_rows),
                urgent=sum(r["priority"] == "high" for r in open_rows),
                minutes=sum(r["minutes"] or 0 for r in done),
                by_kind=by_kind, per_day=per_day, hours=hours,
                open_by_kind={k: sum(r["kind"] == k for r in open_rows) for k in kinds},
                by_person=dict(sorted(by_person.items(), key=lambda kv: -kv[1]["done"])),
                completion=round(100 * total / (total + len(open_rows))) if total + len(open_rows) else None)


STATUS_WORD = {"pending": "Pending", "in_progress": "In-Progress", "done": "Complete"}


def export_csv(c, q, user, manager):
    """Same columns as the department's Excel tracker first, then OhMyTask's extras."""
    head = ("Task ID", "Date", "Customer Name", "Task Type", "Assigned Employee", "Priority", "Due Date", "Status", "Remarks",
            "Project", "Notes", "Location", "Added by", "Started", "Completed")
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(head)
    t = lambda v, f="%Y-%m-%d %H:%M": datetime.fromtimestamp(v).strftime(f) if v else ""
    safe = lambda v: "'" + v if isinstance(v, str) and v[:1] and v[0] in "=+-@" else v   # a leading = + - @ would run as a formula in Excel
    for r in items(c, q, user, manager):
        w.writerow([safe(v) for v in (f"TSK-{r['id']:03d}", t(r["created"], "%Y-%m-%d"), r["customer"], r["kind"], r["assignee"],
                                      r["priority"].title(), r["due"], STATUS_WORD.get(r["status"], r["status"]), r["title"],
                                      r["project"], r["notes"], r["location"], r["created_by"], t(r["started"]), t(r["done"]))])
    return buf.getvalue().encode("utf-8-sig")       # BOM so Excel opens it with the right characters


# ---------- Excel import (the department's tracker layout, or anything with the same column names) ----------

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
COLS = {"date": ("date", "start date", "created"), "customer": ("customer name", "customer", "company", "client"),
        "kind": ("task type", "type"), "assignee": ("assigned employee", "employee", "assigned to", "assignee"),
        "priority": ("priority",), "due": ("due date", "due", "deadline"), "status": ("status",),
        "title": ("remarks", "task", "title", "description"), "notes": ("notes",), "location": ("location",),
        "project": ("project", "project name")}


def read_xlsx(data):
    """Rows of the first sheet as {column letter: value}, stdlib only. Refuses anything that isn't a sane .xlsx."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        if sum(i.file_size for i in z.infolist()) > 100_000_000:      # zip bomb guard
            raise ValueError
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    except (zipfile.BadZipFile, KeyError, ET.ParseError, ValueError):
        raise ValueError("that file is not an Excel .xlsx workbook (in Excel: File > Save As > Excel Workbook)")
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        shared = ["".join(t.text or "" for t in si.iter(NS + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(NS + "si")]
    if wb.find(NS + "sheets") is None:
        raise ValueError("this workbook is saved as 'Strict Open XML'. In Excel: File > Save As > Excel Workbook (.xlsx), then import that")
    first = wb.find(NS + "sheets")[0].get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
    target = next(r.get("Target") for r in rels if r.get("Id") == first).lstrip("/")
    sheet = ET.fromstring(z.read(target if target.startswith("xl/") else "xl/" + target))
    rows, rn = [], 0
    letters = lambda n: (letters((n - 1) // 26) if n > 26 else "") + chr(65 + (n - 1) % 26)
    for row in sheet.iter(NS + "row"):
        cells, cn = {}, 0
        rn = int(row.get("r") or rn + 1)                 # "r" is optional in the file format: count when it's missing
        for cell in row.findall(NS + "c"):
            ref = re.match(r"[A-Z]+", cell.get("r") or "")
            cn = col_num(ref.group()) if ref else cn + 1
            v, typ = cell.find(NS + "v"), cell.get("t")
            if typ == "inlineStr":
                val = "".join(t.text or "" for t in cell.iter(NS + "t"))
            elif v is None or v.text is None:
                continue
            else:
                val = shared[int(v.text)] if typ == "s" else v.text
            cells[letters(cn)] = val.strip()
        rows.append((rn, cells))
        if len(rows) > 20000:
            raise ValueError("that sheet has more than 20,000 rows; split it up")
    return rows


def col_num(letters_):
    n = 0
    for ch in letters_:
        n = n * 26 + ord(ch) - 64
    return n


def xl_date(v):
    """An Excel date cell (a day number like 46296), an ISO date cell (2026-11-05T00:00:00) or typed text -> date, or None."""
    v = str(v or "").strip()
    if not v:
        return None
    try:
        return datetime.fromisoformat(v).date()
    except ValueError:
        pass
    try:
        n = float(v)
        if 20000 < n < 80000:
            return date(1899, 12, 30) + timedelta(days=int(n))
    except ValueError:
        pass
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%m/%d/%Y", "%d %b %Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(v, f).date()
        except ValueError:
            pass
    return None


def import_xlsx(c, data, user, dry=True):
    """Add every task row of the sheet. dry=True only reports what would happen."""
    rows = read_xlsx(data)
    norm = lambda s: re.sub(r"\s+", " ", str(s).strip().lower())
    head_at, col = None, {}
    for rn, cells in rows[:50]:                       # the header row is the one naming a type and an employee column
        names = {norm(v): k for k, v in cells.items()}
        found = {f: next((names[a] for a in alts if a in names), None) for f, alts in COLS.items()}
        if found["kind"] and found["assignee"]:
            head_at, col = rn, {f: k for f, k in found.items() if k}
            break
    if not head_at:
        raise ValueError("couldn't find the header row: the sheet needs columns named 'Task Type' and 'Assigned Employee'")
    users = {p.lower(): p for p in people(c)}
    have_types = {t.lower(): t for t in types(c)}
    new_types, unknown, skipped, add, dup = [], set(), [], [], 0
    for rn, cells in rows:
        if rn <= head_at:
            continue
        get_ = lambda f: cells.get(col.get(f), "")
        if not (get_("kind") or get_("customer") or get_("title")):
            if any(get_(f) for f in ("assignee", "priority", "status", "date")):
                skipped.append(f"row {rn}: no task type, customer or remarks")
            continue
        kind = (get_("kind") or "Other")[:40]
        if kind.lower() not in have_types:
            have_types[kind.lower()] = kind
            new_types.append(kind)
        who = get_("assignee")
        if not who:
            skipped.append(f"row {rn}: no assigned employee")
            continue
        if who.lower() not in users:
            unknown.add(who)
        st = norm(get_("status")).replace("-", " ")
        status = "done" if st in ("complete", "completed", "done", "closed") else "in_progress" if st in ("in progress", "ongoing", "started") else "pending"
        pr = norm(get_("priority"))
        prio = "high" if pr in ("high", "urgent", "critical") else "low" if pr == "low" else "medium"
        made, due = xl_date(get_("date")) or date.today(), xl_date(get_("due"))
        t = dict(kind=have_types[kind.lower()], customer=get_("customer")[:200], assignee=users.get(who.lower(), who)[:200],
                 status=status, priority=prio, due=due.isoformat() if due else "",
                 title=(get_("title") or f"{kind} for {get_('customer') or 'customer'}")[:200], notes=get_("notes")[:2000],
                 location=get_("location")[:200], project=get_("project")[:200], created_by=user, created=ts(made) + 9 * 3600, updated=time.time(),
                 started=ts(made) + 9 * 3600 if status == "in_progress" else None,
                 done=ts(due or made) + 17 * 3600 if status == "done" else None)
        if c.execute("SELECT 1 FROM dart_items WHERE title=? AND customer=? AND assignee=? COLLATE NOCASE AND due=? AND kind=? AND created>=? AND created<?"
                     " AND (?='' OR project IN ('',?))",        # a project added here by hand later is still the same task
                     (t["title"], t["customer"], t["assignee"], t["due"], t["kind"], ts(made), ts(made) + 86400, t["project"], t["project"])).fetchone() or \
                any(all(a[k] == t[k] for k in ("title", "customer", "project", "assignee", "due", "kind", "created")) for a in add):
            dup += 1                                   # already imported (or exported from OhMyTask and brought back)
            continue
        add.append(t)
    if not dry:
        if new_types:
            set_types(c, types(c) + new_types)
        for t in add:
            remember(c, t["customer"], t["location"])
            c.execute(f"INSERT INTO dart_items({','.join(t)}) VALUES({','.join('?' * len(t))})", list(t.values()))
    return dict(rows=len(add) + dup + len(skipped), add=len(add), duplicates=dup, skipped=skipped[:20], new_types=new_types,
                unknown_people=sorted(unknown), sample=[{k: t[k] for k in ("kind", "customer", "project", "assignee", "status", "priority", "due", "title")} for t in add[:6]])


def route(c, method, p, q, b, user, manager):
    if p == ["meta"]:
        return dict(kinds=types(c), statuses=STATUSES, priorities=PRIORITIES, people=people(c) if manager else [user], org=org(c),
                    mail=mailer.public(c)["ready"], mail_updates=setting(c, "mail_updates") == "1")
    if p == ["mail", "me"] and method == "POST":         # anyone: a test email to their own saved address
        to = (c.execute("SELECT COALESCE(email,'') FROM users WHERE name=?", (user,)).fetchone() or [""])[0]
        if not to:
            raise ValueError("save your email address first")
        mailer.send(c, to, "OhMyTask test email", f"Hello {user},\n\nThis is a test from OhMyTask ({org(c)}). Task emails will reach you at this address.\n")
        return {"ok": True, "to": to}
    if p[:1] == ["mail"]:
        if not manager:
            raise PermissionError("only a manager can change the email settings")
        if p == ["mail"]:
            return mailer.public(c) if method == "GET" else mailer.save(c, b)
        if p == ["mail", "test"] and method == "POST":
            to = mailer.check_address(b.get("to"))
            mailer.send(c, to, "OhMyTask test email", f"This is a test from OhMyTask ({org(c)}).\nIf you can read this, task emails will reach your team.")
            return {"ok": True, "to": to}
    if p == ["settings"] and method == "POST":
        if not manager:
            raise PermissionError("only a manager can change settings")
        name = str(b.get("org") or "").strip()[:80]
        if not name:
            raise ValueError("give the team or department a name")
        c.execute("INSERT OR REPLACE INTO dart_settings VALUES('org',?)", (name,))
        return {"ok": True}
    if p[:1] in (["companies"], ["places"]):
        if method == "GET":
            return companies(c) if p == ["companies"] else places(c)
        if not manager:
            raise PermissionError("only a manager can edit the saved companies and places")
        if p[1:] == ["delete"]:
            c.execute(f"DELETE FROM dart_{p[0]} WHERE name=?", (str(b.get("name") or ""),))   # tasks keep the name they have
            return {"ok": True}
        return save_company(c, b) if p == ["companies"] else save_place(c, b)
    if p == ["projects"] and method == "POST":
        if not manager:
            raise PermissionError("only a manager can rename a project")
        return rename_project(c, b)
    if p == ["types"]:
        if method == "GET":
            return types(c)
        if not manager:
            raise PermissionError("only a manager can change the task types")
        return save_types(c, b.get("types") or [])
    if p == ["items"]:
        return items(c, q, user, manager) if method == "GET" else save(c, None, b, user, manager)
    if p[:1] == ["items"] and len(p) >= 2:
        iid = int(p[1])
        if p[2:] == ["delete"] and method == "POST":
            return delete(c, iid, user, manager)
        if p[2:] == ["remarks"] and method == "POST":
            return add_remark(c, iid, b, user, manager)
        if len(p) == 2:
            return dict(get(c, iid, user, manager), remarks=remarks(c, iid)) if method == "GET" else save(c, iid, b, user, manager)
    if p == ["suggest"]:                                # saved names, so people pick instead of retyping
        return dict(customer=[r["name"] for r in companies(c)], location=[r["name"] for r in places(c)], projects=projects(c),
                    title=[r[0] for r in c.execute(f"SELECT title FROM dart_items WHERE {visible(user, manager)[0]} GROUP BY title COLLATE NOCASE ORDER BY COUNT(*) DESC, MAX(created) DESC LIMIT 500", visible(user, manager)[1])],
                    companies={r["name"]: {k: r[k] for k in ("contact", "phone", "email", "location")} for r in companies(c)})
    if p == ["stats"]:
        return stats(c, q, user, manager)
    if p == ["poll"]:
        return poll(c, user)
    if p == ["notes"]:
        return notes(c, user, 8 if q.get("recent") else 2000)
    if p == ["notes", "seen"] and method == "POST":
        ids = b.get("ids")                                # only these, or everything when none are named
        if ids is None:
            c.execute("UPDATE dart_notes SET seen=1 WHERE user=? AND seen=0", (user,))
        else:
            c.executemany("UPDATE dart_notes SET seen=1 WHERE user=? AND id=?", [(user, int(i)) for i in ids])
        c.execute("DELETE FROM dart_notes WHERE user=? AND created<?", (user, time.time() - 60 * 86400))   # keep two months
        return poll(c, user)
    return None
