"""OhMyTask demo: python demo.py  then open http://localhost:8901
Runs on its own database (demo.db), never touches ohmytask.db. Delete demo.db to start the demo over.

Demo accounts (password for all: demo-pass-1)
  Manager:   Sara                                                  (manager console)
  Employees: Ali Hassan, Omar Saleh, Hina Khan, Lina Haddad   (my workspace)
"""
import os, random, sys, time
from datetime import date, datetime, timedelta
import dart

dart.DB = os.path.join(dart.HERE, "demo.db")
PW = "demo-pass-1"
TEAM = ["Ali Hassan", "Omar Saleh", "Hina Khan", "Lina Haddad"]   # made-up people
CUSTOMERS = ["Northwind", "Contoso", "Fabrikam", "Blue Harbor", "Cedar Clinic", "Atlas Mall"]   # made-up companies
PLACES = ["Head office", "Riyadh branch", "Data center", "Server room", "Warehouse"]
PROJECTS = {"Northwind": ["Branch network upgrade", "CCTV rollout"], "Contoso": ["Data center move"], "Fabrikam": ["Wi-Fi refresh", "SLA 2026"],
            "Blue Harbor": ["Radio link"], "Cedar Clinic": ["Phone system"], "Atlas Mall": ["Access points, phase 2"]}
WORK = {"Meeting": ["Initial requirement gathering", "Quarterly review meeting", "Vendor meeting"],
        "Installation": ["Install access point", "New PBX extension", "Install radio link"],
        "Site-Survey": ["Site survey for new link", "Cable route check", "Survey before installation"],
        "Project/SLA": ["Phase 1 execution", "SLA renewal follow-up", "Sent proposal draft"],
        "Support Call": ["Awaiting client specs", "Router not responding", "Slow internet complaint", "Schedule quarterly review"]}


def seed():
    rnd = random.Random(7)
    with dart.db() as c:
        if c.execute("SELECT 1 FROM users").fetchone():
            return
        dart.set_user(c, "Sara", PW, "manager")
        for n in TEAM:
            dart.set_user(c, n, PW, "employee")
        now, today = time.time(), date.today()

        def at(d, h):
            return datetime.combine(d, datetime.min.time()).timestamp() + h * 3600 + rnd.randint(0, 3000)

        def add(kind, who, status, due, done=None, started=None, by="Sara", prio="medium"):
            created = min((started or done or now) - rnd.randint(3600, 3 * 86400), now)
            c.execute("""INSERT INTO dart_items(kind,title,notes,assignee,created_by,status,priority,due,customer,location,created,updated,started,done)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (kind, rnd.choice(WORK[kind]), rnd.choice(["", "Checked cabling, all fine.", "Waiting for spare part.", "Customer happy."]),
                       who, by, status, prio, due, rnd.choice(CUSTOMERS), rnd.choice(PLACES), created, now, started, done))
        kinds = list(WORK)
        for back in range(20, -1, -1):                       # three weeks of completed work
            d = today - timedelta(days=back)
            if d.weekday() == 4 and back:                     # Friday off
                continue
            for who in TEAM:
                for _ in range(rnd.randint(1, 4) if back else 1):
                    t = at(d, rnd.randint(9, 16))
                    if t < now:
                        add(rnd.choice(kinds), who, "done", rnd.choice(["", d.isoformat()]), done=t, started=t - rnd.randint(1800, 4 * 3600),
                            by=rnd.choice([who, "Sara"]), prio=rnd.choice(["medium", "medium", "high", "low"]))
        for i in range(16):                                   # open work: overdue, today, coming days, some with no deadline
            who = TEAM[i % 4]
            due = "" if i % 4 == 3 else (today + timedelta(days=rnd.randint(-3, 10))).isoformat()
            started = now - rnd.randint(3600, 2 * 86400) if i % 3 == 0 else None
            add(rnd.choice(kinds), who, "in_progress" if started else "pending", due, started=started,
                prio=rnd.choice(["medium", "medium", "high", "low"]), by="Sara")
        for iid, cu in c.execute("SELECT id, customer FROM dart_items").fetchall():      # most tasks belong to a project
            c.execute("UPDATE dart_items SET project=? WHERE id=?", (rnd.choice(PROJECTS[cu] * 2 + [""]), iid))
        lines = ["Customer didn't answer, will call again tomorrow", "On site, waiting for the building manager",
                 "Part ordered, arrives Sunday", "Spoke to their IT contact, needs approval first"]
        for iid, who in c.execute("SELECT id, assignee FROM dart_items WHERE status<>'done' ORDER BY id LIMIT 8").fetchall():
            t, text = now - rnd.randint(600, 86400), rnd.choice(lines)           # a remark and Sara's bell notice for it
            c.execute("INSERT INTO dart_remarks(item_id,author,text,created) VALUES(?,?,?,?)", (iid, who, text, t))
            c.execute("INSERT INTO dart_notes(user,text,item_id,actor,created) VALUES('Sara',?,?,?,?)", (f"{who} on TSK-{iid:03d}: {text}", iid, who, t))


def save_names():
    """Fill the saved customers/places lists from the demo tasks, with contacts on a few."""
    import tasks
    with dart.db() as c:
        for cu, lo in c.execute("SELECT customer, location FROM dart_items GROUP BY customer").fetchall():
            tasks.remember(c, cu, lo)
        for name, who, phone in (("Northwind", "Khalid Nasser", "011 410 2200"), ("Contoso", "Maha Fahad", "013 882 1700"),
                                 ("Cedar Clinic", "Dr. Rana Saad", "012 655 3040")):
            c.execute("UPDATE dart_companies SET contact=?, phone=? WHERE name=?", (who, phone, name))
        for n in TEAM:                                  # example.com addresses never reach anyone
            c.execute("UPDATE users SET email=? WHERE name=?", (n.split()[0].lower() + "@example.com", n))


if __name__ == "__main__":
    dart.init()
    seed()
    save_names()
    sys.argv = [sys.argv[0], sys.argv[1] if len(sys.argv) > 1 else "8901"]
    print(__doc__)
    dart.main()
