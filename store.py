"""SQLite helpers for audit, cases, notifications and dashboard queries."""
import json
from datetime import datetime, timezone

STATUSES = ["New", "Under investigation", "Confirmed fraud", "False alarm"]
CASE_STATUSES = ["OPEN", "ASSIGNED", "IN_PROGRESS", "PENDING_REVIEW", "ESCALATED", "RESOLVED", "CLOSED"]


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def ensure(db):
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA busy_timeout=30000")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS tx (
        id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP, data TEXT,
        type TEXT, amount REAL, score REAL, flagged INTEGER, ms REAL,
        status TEXT DEFAULT 'New', note TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS checks (
        id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP, kind TEXT, data TEXT,
        score REAL, threshold REAL, flagged INTEGER, reasons TEXT,
        status TEXT DEFAULT 'New', note TEXT DEFAULT '');
    CREATE TABLE IF NOT EXISTS audit (
        id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
        actor TEXT, action TEXT, target TEXT, detail TEXT);
    CREATE TABLE IF NOT EXISTS cases (
        id INTEGER PRIMARY KEY, ref TEXT UNIQUE, source TEXT, source_id INTEGER,
        title TEXT, priority TEXT, status TEXT DEFAULT 'OPEN', assignee TEXT DEFAULT 'Analyst',
        created TEXT DEFAULT CURRENT_TIMESTAMP, updated TEXT DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS case_notes (
        id INTEGER PRIMARY KEY, case_id INTEGER, created TEXT DEFAULT CURRENT_TIMESTAMP,
        actor TEXT, body TEXT);
    CREATE TABLE IF NOT EXISTS notifications (
        id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
        title TEXT, body TEXT, href TEXT, seen INTEGER DEFAULT 0);
    CREATE TABLE IF NOT EXISTS evidence (
        id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
        case_id INTEGER, filename TEXT, note TEXT);
    CREATE TABLE IF NOT EXISTS imports (
        id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP,
        filename TEXT, rows INTEGER, flagged INTEGER, source TEXT);
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY, value TEXT);
    """)
    db.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('org_name', 'Demonstration organisation')")
    db.execute("INSERT OR IGNORE INTO settings (key, value) VALUES ('environment', 'Local demonstration')")
    db.commit()
    backfill_cases(db)


def audit(db, actor, action, target="", detail=""):
    db.execute("INSERT INTO audit (actor, action, target, detail) VALUES (?,?,?,?)",
               (actor, action, target, detail[:1000]))
    db.commit()


def notify(db, title, body, href="/"):
    db.execute("INSERT INTO notifications (title, body, href) VALUES (?,?,?)", (title, body, href))
    db.commit()


def backfill_cases(db):
    for row in db.execute("SELECT id, type, amount, score, status FROM tx WHERE flagged=1"):
        ref = f"FS-TX-{row['id']:04d}"
        db.execute("""INSERT OR IGNORE INTO cases (ref, source, source_id, title, priority, status)
                      VALUES (?,?,?,?,?,?)""",
                   (ref, "tx", row["id"], f"{row['type']} {row['amount']:.2f}",
                    "HIGH" if row["score"] >= 0.7 else "MEDIUM",
                    "IN_PROGRESS" if row["status"] == "Under investigation" else "OPEN"))
    for row in db.execute("SELECT id, kind, score, status FROM checks WHERE flagged=1"):
        ref = f"FS-CK-{row['id']:04d}"
        db.execute("""INSERT OR IGNORE INTO cases (ref, source, source_id, title, priority, status)
                      VALUES (?,?,?,?,?,?)""",
                   (ref, "check", row["id"], f"{row['kind']} check",
                    "HIGH" if row["score"] >= 0.7 else "MEDIUM",
                    "IN_PROGRESS" if row["status"] == "Under investigation" else "OPEN"))
    db.commit()


def risk_band(score):
    pct = float(score) * 100
    if pct >= 70:
        return "HIGH"
    if pct >= 30:
        return "MEDIUM"
    return "LOW"


def _range_sql(days):
    if days in (7, 30):
        return f"created >= datetime('now', '-{int(days)} day')"
    return "1=1"


def dashboard(db, days=None):
    where = _range_sql(days)
    tx = db.execute(f"""SELECT COUNT(*) total,
        COALESCE(SUM(CASE WHEN flagged=0 THEN 1 ELSE 0 END),0) legit,
        COALESCE(SUM(flagged),0) suspicious,
        COALESCE(SUM(flagged AND status='New'),0) pending,
        COALESCE(SUM(status='Confirmed fraud'),0) confirmed,
        COALESCE(SUM(status='False alarm'),0) false_alarms,
        COALESCE(SUM(status='Under investigation'),0) investigating,
        COALESCE(SUM(amount),0) value_all,
        COALESCE(SUM(CASE WHEN flagged=1 THEN amount ELSE 0 END),0) value_flagged,
        COALESCE(AVG(ms),0) ms FROM tx WHERE {where}""").fetchone()
    checks = db.execute(f"""SELECT COUNT(*) total,
        COALESCE(SUM(flagged),0) suspicious,
        COALESCE(SUM(flagged AND status='New'),0) pending,
        COALESCE(SUM(status='Confirmed fraud'),0) confirmed,
        COALESCE(SUM(status='False alarm'),0) false_alarms,
        COALESCE(SUM(status='Under investigation'),0) investigating FROM checks WHERE {where}""").fetchone()
    cases_open = db.execute("SELECT COUNT(*) n FROM cases WHERE status NOT IN ('RESOLVED','CLOSED')").fetchone()["n"]
    return {"tx": tx, "checks": checks, "cases_open": cases_open}


def trend(db, days=None):
    where = _range_sql(days)
    day_rows = db.execute(f"""SELECT substr(created,1,10) day, COUNT(*) n, COALESCE(SUM(flagged),0) alerts
                              FROM tx WHERE {where} GROUP BY day ORDER BY day""").fetchall()
    if len(day_rows) >= 3:
        return [{"label": r["day"][5:], "n": r["n"], "alerts": r["alerts"]} for r in day_rows]
    rows = db.execute(f"SELECT data, flagged, created FROM tx WHERE {where}").fetchall()
    buckets = {}
    for row in rows:
        try:
            step = int(json.loads(row["data"]).get("step") or 0)
        except (TypeError, ValueError, json.JSONDecodeError):
            step = 0
        key = step or row["created"][:10]
        item = buckets.setdefault(key, {"label": str(key), "n": 0, "alerts": 0})
        item["n"] += 1
        item["alerts"] += int(row["flagged"] or 0)
    return [buckets[k] for k in sorted(buckets, key=lambda x: (isinstance(x, str), x))]


def spark_series(db, days=None):
    points = trend(db, days)
    return {
        "total": [p["n"] for p in points],
        "alerts": [p["alerts"] for p in points],
        "legit": [max(p["n"] - p["alerts"], 0) for p in points],
    }


def _half_delta(values):
    if len(values) < 4:
        return None
    mid = len(values) // 2
    earlier, later = sum(values[:mid]), sum(values[mid:])
    if earlier == 0:
        return None
    return 100.0 * (later - earlier) / earlier


def kpi_deltas(db, days=None):
    series = spark_series(db, days)
    return {
        "total": _half_delta(series["total"]),
        "legit": _half_delta(series["legit"]),
        "alerts": _half_delta(series["alerts"]),
    }


def risk_distribution(db, days=None):
    where = _range_sql(days)
    bands = {"LOW": 0, "MEDIUM": 0, "HIGH": 0}
    for row in db.execute(f"SELECT score FROM tx WHERE {where}"):
        bands[risk_band(row["score"])] += 1
    for row in db.execute(f"SELECT score FROM checks WHERE {where}"):
        bands[risk_band(row["score"])] += 1
    return bands


def channels(db, days=None):
    where = _range_sql(days)
    out = {"Mobile Money": db.execute(f"SELECT COUNT(*) n FROM tx WHERE {where}").fetchone()["n"]}
    for kind, label in (("card", "Card"), ("account", "Account"), ("sms", "SMS"), ("sim", "SIM Swap")):
        out[label] = db.execute(f"SELECT COUNT(*) n FROM checks WHERE kind=? AND {where}", (kind,)).fetchone()["n"]
    return out


def type_distribution(db):
    return [dict(r) for r in db.execute("SELECT type, COUNT(*) n FROM tx GROUP BY type ORDER BY n DESC")]


def ago(created):
    try:
        then = datetime.strptime(created[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return created or ""
    seconds = max(int((datetime.now(timezone.utc) - then).total_seconds()), 0)
    if seconds < 60:
        return f"{seconds}s ago"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600}h ago"
    return f"{seconds // 86400}d ago"


def recent_alerts(db, limit=8):
    items = []
    for r in db.execute("""SELECT id, created, type, amount, score, status FROM tx
                           WHERE flagged=1 ORDER BY id DESC LIMIT ?""", (limit,)):
        items.append({"kind": "tx", "id": r["id"], "ref": f"FS-TX-{r['id']:04d}",
                      "label": f"{r['type']} {r['amount']:,.2f}", "score": r["score"],
                      "status": r["status"], "created": r["created"], "ago": ago(r["created"]),
                      "href": f"/tx/{r['id']}"})
    for r in db.execute("""SELECT id, created, kind, score, status FROM checks
                           WHERE flagged=1 ORDER BY id DESC LIMIT ?""", (limit,)):
        items.append({"kind": "check", "id": r["id"], "ref": f"FS-CK-{r['id']:04d}",
                      "label": r["kind"].replace("_", " ").title(), "score": r["score"], "status": r["status"],
                      "created": r["created"], "ago": ago(r["created"]), "href": f"/checks/result/{r['id']}"})
    items.sort(key=lambda x: x["created"], reverse=True)
    return items[:limit]


def search(db, q, limit=20):
    q = (q or "").strip()
    if not q:
        return []
    like = f"%{q}%"
    hits = []
    for r in db.execute("""SELECT id, type, amount, score, status FROM tx
                           WHERE CAST(id AS TEXT) LIKE ? OR type LIKE ? OR status LIKE ?
                           OR CAST(amount AS TEXT) LIKE ? ORDER BY id DESC LIMIT ?""",
                        (like, like, like, like, limit)):
        hits.append({"label": f"Transaction #{r['id']} · {r['type']} {r['amount']:,.2f}",
                     "meta": f"Score {r['score']:.3f} · {r['status']}", "href": f"/tx/{r['id']}"})
    for r in db.execute("""SELECT id, kind, score, status FROM checks
                           WHERE CAST(id AS TEXT) LIKE ? OR kind LIKE ? OR status LIKE ?
                           ORDER BY id DESC LIMIT ?""", (like, like, like, limit)):
        hits.append({"label": f"Check #{r['id']} · {r['kind']}",
                     "meta": f"Score {r['score']:.3f} · {r['status']}",
                     "href": f"/checks/result/{r['id']}"})
    for r in db.execute("""SELECT id, ref, title, status FROM cases
                           WHERE ref LIKE ? OR title LIKE ? OR status LIKE ? LIMIT ?""",
                        (like, like, like, limit)):
        hits.append({"label": f"{r['ref']} · {r['title']}", "meta": r["status"],
                     "href": f"/cases/{r['id']}"})
    return hits[:limit]


def network(db, focus=False):
    nodes, edges = {}, []
    dest_stats = {}
    rows = db.execute("SELECT id, data, amount, score, flagged FROM tx").fetchall()
    for r in rows:
        rec = json.loads(r["data"])
        dest = str(rec.get("nameDest") or "unknown")
        item = dest_stats.setdefault(dest, {"n": 0, "flagged": 0})
        item["n"] += 1
        item["flagged"] += int(r["flagged"] or 0)
        tx_id = f"tx-{r['id']}"
        dest_id = f"dest-{dest}"
        nodes[tx_id] = {"id": tx_id, "label": f"TX {r['id']}", "group": "flagged" if r["flagged"] else "tx"}
        nodes[dest_id] = {"id": dest_id, "label": dest, "group": "recipient"}
        edges.append({"from": tx_id, "to": dest_id, "amount": r["amount"], "score": r["score"]})
    full = {"nodes": list(nodes.values()), "edges": edges,
            "totals": {"nodes": len(nodes), "edges": len(edges),
                       "flagged": sum(1 for n in nodes.values() if n["group"] == "flagged")}}
    if not focus:
        return full
    keep_dest = {dest for dest, item in dest_stats.items() if item["n"] > 1 or item["flagged"]}
    keep_nodes, keep_edges = {}, []
    for edge in edges:
        dest = edge["to"][5:]
        tx_flagged = nodes[edge["from"]]["group"] == "flagged"
        if tx_flagged or dest in keep_dest:
            keep_nodes[edge["from"]] = nodes[edge["from"]]
            keep_nodes[edge["to"]] = nodes[edge["to"]]
            keep_edges.append(edge)
    if not keep_nodes:
        return full
    return {"nodes": list(keep_nodes.values()), "edges": keep_edges, "totals": full["totals"],
            "focused": True, "shown_nodes": len(keep_nodes), "shown_edges": len(keep_edges)}


def tx_record(row):
    return json.loads(row["data"])
