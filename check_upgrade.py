"""Upgrade check: copies every dist/backup-before-* database to a temp folder, starts this version on each copy and
confirms no task, user or row is lost. Never touches the real files. Run: python check_upgrade.py"""
import os, shutil, sqlite3, sys, glob, json
SRC = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SRC)
import dart, tasks
root = os.path.join(os.environ.get("TEMP", "."), "ohmytask-upgrade-check"); shutil.rmtree(root, ignore_errors=True); os.makedirs(root)
def counts(path):
    c = sqlite3.connect(path)
    t = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    out = {n: c.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in t}
    items = [tuple(r) for r in c.execute("SELECT id,title,assignee,status,due,customer,created,done FROM dart_items ORDER BY id")] if "dart_items" in t else []
    users = [tuple(r) for r in c.execute("SELECT name,role,hash FROM users ORDER BY name")]
    c.close(); return out, items, users
bad = 0
for d in sorted(glob.glob(SRC + "/dist/backup-before-*")):
    tag = os.path.basename(d); dst = os.path.join(root, tag); os.makedirs(dst)
    for f in glob.glob(d + "/ohmytask.db*"): shutil.copy(f, dst)
    db = os.path.join(dst, "ohmytask.db")
    b, bi, bu = counts(db)
    dart.DB = db; dart.OLD_DB = os.path.join(dst, "dart.db")
    dart.init(); dart.init()                       # twice: a second start must change nothing
    a, ai, au = counts(db)
    with dart.db() as c:
        q = tasks.items(c, {}, "x", True); tasks.poll(c, "x"); tasks.stats(c, {}, "x", True)
    lost = {k: (b[k], a.get(k)) for k in b if k not in ("sessions",) and a.get(k, 0) < b[k]}
    ok = not lost and ai == bi and au == bu and len(q) == len(bi) and {"dart_remarks", "dart_notes"} <= set(a)
    bad += not ok
    print(f"{tag}: {'OK ' if ok else 'FAIL'} tasks {len(bi)}->{len(ai)} users {len(bu)}->{len(au)} tables {len(b)}->{len(a)} {lost or ''}")
print("ALL OK" if not bad else f"{bad} FAILED")
shutil.rmtree(root, ignore_errors=True)
