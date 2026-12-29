"""Enterprise modules that sit on top of the existing Flask fraud app."""
import csv
import io
import json
from pathlib import Path

import numpy as np
import pandas as pd
from flask import (Blueprint, Response, abort, flash, jsonify, redirect,
                   render_template, request, send_file, session, url_for)

import store
from explain import Explainer
from features import LABELS

BASE = Path(__file__).parent
EVIDENCE_DIR = BASE / "evidence"


def register(app, db, bundle, explainer, model_info):
    bp = Blueprint("intel", __name__)
    shap_cache = BASE / "model" / "shap_global.json"

    def actor():
        return session.get("user") or "anonymous"

    def global_shap():
        if shap_cache.exists():
            return json.loads(shap_cache.read_text())
        sample = explainer.background.head(40)
        totals = {name: 0.0 for name in explainer.names}
        used = 0
        for i in range(len(sample)):
            values = explainer.shap_values(sample.iloc[[i]])
            if not values:
                return []
            for name, weight in values.items():
                totals[name] += abs(weight)
            used += 1
        rows = [{"feature": n, "label": LABELS.get(n, n), "importance": totals[n] / used}
                for n in explainer.names]
        rows.sort(key=lambda r: r["importance"], reverse=True)
        shap_cache.write_text(json.dumps(rows))
        return rows

    @bp.route("/live")
    def live():
        events = store.recent_alerts(db(), 20)
        latest = db().execute("SELECT id, created, type, amount, score, flagged, ms FROM tx ORDER BY id DESC LIMIT 25").fetchall()
        stats = store.dashboard(db())
        return render_template("live.html", events=events, latest=latest, stats=stats,
                               score_series=[float(r["score"]) for r in latest])

    @bp.route("/api/live-state")
    def live_state():
        latest = db().execute("SELECT id, created, type, amount, score, flagged, ms FROM tx ORDER BY id DESC LIMIT 25").fetchall()
        return jsonify({
            "latest": [dict(r) for r in latest],
            "alerts": store.recent_alerts(db(), 20),
        })

    @bp.route("/api/live")
    def live_feed():
        def stream():
            import sqlite3
            import time
            conn = sqlite3.connect(BASE / "fraud.db", timeout=30)
            conn.execute("PRAGMA busy_timeout=30000")
            conn.row_factory = sqlite3.Row
            last_row = conn.execute("SELECT COALESCE(MAX(id),0) n FROM tx").fetchone()
            last = last_row["n"]
            try:
                while True:
                    rows = conn.execute(
                        "SELECT id, created, type, amount, score, flagged, ms FROM tx WHERE id>? ORDER BY id",
                        (last,)).fetchall()
                    for r in rows:
                        last = r["id"]
                        payload = {"id": r["id"], "created": r["created"], "type": r["type"],
                                   "amount": r["amount"], "score": r["score"], "flagged": r["flagged"],
                                   "ms": r["ms"], "simulated": False}
                        yield f"data: {json.dumps(payload)}\n\n"
                    yield ": keepalive\n\n"
                    time.sleep(2)
            finally:
                conn.close()
        return Response(stream(), mimetype="text/event-stream")

    @bp.route("/threats")
    def threats():
        recipients = {}
        for r in db().execute("SELECT data, flagged, amount FROM tx"):
            dest = json.loads(r["data"]).get("nameDest", "unknown")
            item = recipients.setdefault(dest, {"dest": dest, "n": 0, "flagged": 0, "amount": 0})
            item["n"] += 1
            item["flagged"] += int(r["flagged"])
            item["amount"] += r["amount"]
        ranked = sorted(recipients.values(), key=lambda x: (x["flagged"], x["n"]), reverse=True)
        types = store.type_distribution(db())
        channels = store.channels(db())
        return render_template("threats.html", recipients=ranked[:40], types=types,
                               channels=channels,
                               channel_bars=[{"label": k.replace("Mobile Money", "Mobile").replace("SIM Swap", "SIM"),
                                              "n": v} for k, v in channels.items()],
                               type_bars=[{"label": t["type"], "n": t["n"]} for t in types])

    @bp.route("/mobile-money")
    def mobile_money():
        rows = db().execute("SELECT * FROM tx ORDER BY id DESC LIMIT 200").fetchall()
        types = store.type_distribution(db())
        return render_template("mobile_money.html", rows=rows, threshold=bundle["threshold"],
                               stats=store.dashboard(db()),
                               type_bars=[{"label": t["type"], "n": t["n"]} for t in types])

    @bp.route("/alerts")
    def alerts():
        status = request.args.get("status", "")
        items = store.recent_alerts(db(), 200)
        if status:
            items = [i for i in items if i["status"] == status]
        stats = store.dashboard(db())
        counts = {s: 0 for s in store.STATUSES}
        for item in store.recent_alerts(db(), 1000):
            counts[item["status"]] = counts.get(item["status"], 0) + 1
        colors = {"New": "#e11d48", "Under investigation": "#d97706", "Confirmed fraud": "#7c3aed", "False alarm": "#0f9f8a"}
        return render_template("alerts.html", items=items, status=status, statuses=store.STATUSES, stats=stats,
                               status_bars=[{"label": s, "n": counts[s], "color": colors[s]} for s in store.STATUSES])

    @bp.route("/cases")
    def cases():
        store.backfill_cases(db())
        rows = db().execute("SELECT * FROM cases ORDER BY id DESC").fetchall()
        counts = {s: 0 for s in store.CASE_STATUSES}
        for r in rows:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        colors = {"OPEN": "#e11d48", "ASSIGNED": "#2563eb", "IN_PROGRESS": "#d97706",
                  "PENDING_REVIEW": "#7c3aed", "ESCALATED": "#be123c", "RESOLVED": "#16a34a", "CLOSED": "#0f9f8a"}
        return render_template("cases.html", rows=rows, counts=counts, total=len(rows),
                               status_bars=[{"label": s.replace("_", " "), "n": counts[s], "color": colors[s]}
                                            for s in store.CASE_STATUSES if counts[s]])

    @bp.route("/cases/<int:case_id>", methods=["GET", "POST"])
    def case_detail(case_id):
        row = db().execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone() or abort(404)
        if request.method == "POST":
            status = request.form.get("status")
            if status not in store.CASE_STATUSES:
                abort(400)
            db().execute("UPDATE cases SET status=?, assignee=?, updated=? WHERE id=?",
                         (status, request.form.get("assignee", "Analyst")[:80], store.now(), case_id))
            note = request.form.get("note", "").strip()[:1000]
            if note:
                db().execute("INSERT INTO case_notes (case_id, actor, body) VALUES (?,?,?)",
                             (case_id, actor(), note))
            db().commit()
            store.audit(db(), actor(), "case.update", row["ref"], status)
            flash("Case updated")
            return redirect(url_for("intel.case_detail", case_id=case_id))
        notes = db().execute("SELECT * FROM case_notes WHERE case_id=? ORDER BY id DESC", (case_id,)).fetchall()
        evidence = db().execute("SELECT * FROM evidence WHERE case_id=? ORDER BY id DESC", (case_id,)).fetchall()
        source = None
        if row["source"] == "tx":
            source = db().execute("SELECT * FROM tx WHERE id=?", (row["source_id"],)).fetchone()
        else:
            source = db().execute("SELECT * FROM checks WHERE id=?", (row["source_id"],)).fetchone()
        return render_template("case_detail.html", case=row, notes=notes, evidence=evidence,
                               source=source, statuses=store.CASE_STATUSES)

    @bp.route("/network")
    def network():
        graph = store.network(db(), focus=True)
        return render_template("network.html", graph=graph)

    @bp.route("/network/export.csv")
    def network_export():
        graph = store.network(db())
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["from", "to", "amount", "score"])
        for e in graph["edges"]:
            writer.writerow([e["from"], e["to"], e["amount"], e["score"]])
        buf.seek(0)
        store.audit(db(), actor(), "report.export", "network", "csv")
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=network.csv"})

    @bp.route("/evidence", methods=["GET", "POST"])
    def evidence():
        if request.method == "POST":
            case_id = request.form.get("case_id", type=int)
            note = request.form.get("note", "").strip()[:500]
            file = request.files.get("file")
            if not case_id or not db().execute("SELECT id FROM cases WHERE id=?", (case_id,)).fetchone():
                flash("Choose a valid case.")
                return redirect(url_for("intel.evidence"))
            EVIDENCE_DIR.mkdir(exist_ok=True)
            filename = ""
            if file and file.filename:
                safe = "".join(ch for ch in Path(file.filename).name if ch.isalnum() or ch in "._-")[:80]
                if not safe:
                    flash("That file name is not allowed.")
                    return redirect(url_for("intel.evidence"))
                filename = f"{case_id}_{safe}"
                file.save(EVIDENCE_DIR / filename)
            db().execute("INSERT INTO evidence (case_id, filename, note) VALUES (?,?,?)",
                         (case_id, filename, note))
            db().commit()
            store.audit(db(), actor(), "evidence.add", str(case_id), filename or note)
            flash("Evidence saved")
            return redirect(url_for("intel.evidence"))
        rows = db().execute("""SELECT e.*, c.ref FROM evidence e
                               LEFT JOIN cases c ON c.id=e.case_id ORDER BY e.id DESC""").fetchall()
        cases = db().execute("SELECT id, ref, title FROM cases ORDER BY id DESC").fetchall()
        notes = db().execute("""SELECT id, 'tx' source, status, note FROM tx WHERE note!=''
                                UNION ALL
                                SELECT id, 'check', status, note FROM checks WHERE note!=''""").fetchall()
        return render_template("evidence.html", rows=rows, cases=cases, notes=notes)

    @bp.route("/explain")
    def explain_home():
        rows = db().execute("SELECT id, created, type, amount, score, flagged FROM tx ORDER BY id DESC LIMIT 100").fetchall()
        return render_template("explain_home.html", rows=rows, stats=store.dashboard(db()))

    @bp.route("/explain/shap")
    def shap_page():
        return render_template("shap.html", rows=global_shap(), model=bundle.get("model_name", "model"))

    @bp.route("/explain/lime")
    def lime_page():
        rows = db().execute("SELECT id, type, amount, score, flagged FROM tx ORDER BY id DESC LIMIT 50").fetchall()
        return render_template("lime.html", rows=rows, stats=store.dashboard(db()))

    @bp.route("/explain/compare")
    def compare_page():
        tx_id = request.args.get("id", type=int)
        tx = None
        panels = []
        agreement = None
        if tx_id:
            tx = db().execute("SELECT * FROM tx WHERE id=?", (tx_id,)).fetchone() or abort(404)
            record = json.loads(tx["data"])
            from features import build_features
            X = build_features(pd.DataFrame([record]), bundle["feature_set"])
            shap_v = explainer.shap_values(X) or {}
            lime_v = explainer.lime_values(X) or {}
            names = sorted(set(shap_v) | set(lime_v), key=lambda n: abs(shap_v.get(n, 0)) + abs(lime_v.get(n, 0)), reverse=True)
            panels = [{"feature": n, "label": LABELS.get(n, n),
                       "shap": shap_v.get(n), "lime": lime_v.get(n)} for n in names[:10]]
            if shap_v and lime_v:
                same = sum(1 for n in shap_v if n in lime_v and np.sign(shap_v[n]) == np.sign(lime_v[n]))
                agreement = same / max(len(shap_v), 1)
        choices = db().execute("SELECT id, type, amount, score FROM tx ORDER BY id DESC LIMIT 50").fetchall()
        metrics = None
        path = BASE / "model" / "explanation_metrics.json"
        if path.exists():
            metrics = json.loads(path.read_text())
        return render_template("compare.html", tx=tx, panels=panels, agreement=agreement,
                               choices=choices, metrics=metrics)

    @bp.route("/models")
    def models():
        return render_template("models.html", models=model_info())

    @bp.route("/models/deploy", methods=["GET", "POST"])
    def deploy():
        if request.method == "POST":
            file = request.files.get("file")
            if not file or not file.filename.endswith(".joblib"):
                flash("Upload a .joblib artifact trained for this project.")
                return redirect(url_for("intel.deploy"))
            dest = BASE / "model" / "uploads"
            dest.mkdir(exist_ok=True)
            path = dest / Path(file.filename).name
            file.save(path)
            try:
                import joblib
                loaded = joblib.load(path)
                needed = {"model", "feature_names", "threshold"}
                if not isinstance(loaded, dict) or not needed.issubset(loaded):
                    path.unlink(missing_ok=True)
                    raise ValueError("The artifact is missing model, feature_names or threshold.")
                sample = pd.DataFrame([{n: 0.0 for n in loaded["feature_names"]}])
                model = loaded["model"]
                data = loaded["scaler"].transform(sample) if loaded.get("scaler") is not None else sample
                proba = model.predict_proba(data)
                if proba.shape[1] < 2:
                    raise ValueError("The model did not return a two-class probability.")
            except Exception as e:
                path.unlink(missing_ok=True)
                flash(f"Validation failed: {e}")
                return redirect(url_for("intel.deploy"))
            store.audit(db(), actor(), "model.upload", path.name, "validated, not activated")
            flash("Model validated and stored. It is not active until an administrator replaces the deployed file.")
            return redirect(url_for("intel.deploy"))
        uploads = sorted((BASE / "model" / "uploads").glob("*.joblib")) if (BASE / "model" / "uploads").exists() else []
        return render_template("deploy.html", models=model_info(), uploads=uploads)

    @bp.route("/models/monitor")
    def monitor():
        stats = db().execute("""SELECT COUNT(*) n, COALESCE(AVG(ms),0) ms,
            COALESCE(AVG(score),0) avg_score, COALESCE(SUM(flagged),0) flagged FROM tx""").fetchone()
        recent = db().execute("SELECT score, ms, created FROM tx ORDER BY id DESC LIMIT 50").fetchall()
        return render_template("monitor.html", stats=stats, recent=recent, threshold=bundle["threshold"],
                               model=bundle.get("model_name", "RandomForest"),
                               series=[{"score": r["score"], "ms": r["ms"]} for r in recent])

    @bp.route("/data/transactions")
    def transactions():
        q = request.args.get("q", "").strip()
        sql = "SELECT * FROM tx"
        args = []
        if q:
            sql += " WHERE CAST(id AS TEXT) LIKE ? OR type LIKE ? OR status LIKE ?"
            args = [f"%{q}%"] * 3
        sql += " ORDER BY id DESC LIMIT 300"
        rows = db().execute(sql, args).fetchall()
        return render_template("transactions.html", rows=rows, q=q, stats=store.dashboard(db()))

    @bp.route("/data/datasets")
    def datasets():
        files = []
        for folder in (BASE / "data", BASE / "model"):
            if folder.exists():
                for p in sorted(folder.glob("*")):
                    if p.is_file():
                        files.append({"name": p.name, "path": str(p.relative_to(BASE)),
                                      "bytes": p.stat().st_size})
        return render_template("datasets.html", files=files)

    @bp.route("/data/quality")
    def quality():
        reports = []
        for path in sorted((BASE / "data").glob("*.csv")) if (BASE / "data").exists() else []:
            df = pd.read_csv(path, nrows=5000)
            reports.append({
                "name": path.name, "rows": len(df), "cols": list(df.columns),
                "missing": int(df.isna().sum().sum()),
                "duplicates": int(df.duplicated().sum()),
            })
        tx_missing = db().execute("SELECT COUNT(*) n FROM tx WHERE data IS NULL OR data=''").fetchone()["n"]
        return render_template("quality.html", reports=reports, tx_missing=tx_missing,
                               tx_count=db().execute("SELECT COUNT(*) n FROM tx").fetchone()["n"])

    @bp.route("/data/pipelines")
    def pipelines():
        rows = db().execute("SELECT * FROM imports ORDER BY id DESC LIMIT 100").fetchall()
        return render_template("pipelines.html", rows=rows)

    @bp.route("/reports")
    def reports():
        stats = store.dashboard(db())
        channels = store.channels(db())
        return render_template("reports.html", stats=stats, trend=store.trend(db()),
                               channel_bars=[{"label": k.replace("Mobile Money", "Mobile").replace("SIM Swap", "SIM"),
                                              "n": v} for k, v in channels.items()])

    @bp.route("/reports/export.csv")
    def reports_export():
        kind = request.args.get("kind", "transactions")
        buf = io.StringIO()
        writer = csv.writer(buf)
        if kind == "alerts":
            writer.writerow(["ref", "label", "score", "status", "created"])
            for item in store.recent_alerts(db(), 1000):
                writer.writerow([item["ref"], item["label"], f"{item['score']:.4f}", item["status"], item["created"]])
        elif kind == "cases":
            writer.writerow(["ref", "title", "priority", "status", "assignee", "updated"])
            for r in db().execute("SELECT * FROM cases ORDER BY id"):
                writer.writerow([r["ref"], r["title"], r["priority"], r["status"], r["assignee"], r["updated"]])
        else:
            writer.writerow(["id", "created", "type", "amount", "score", "flagged", "status"])
            for r in db().execute("SELECT id, created, type, amount, score, flagged, status FROM tx ORDER BY id"):
                writer.writerow([r["id"], r["created"], r["type"], r["amount"], r["score"], r["flagged"], r["status"]])
        store.audit(db(), actor(), "report.export", kind, "csv")
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename={kind}.csv"})

    @bp.route("/research")
    def research():
        metrics = json.loads((BASE / "model" / "metrics.json").read_text()) if (BASE / "model" / "metrics.json").exists() else None
        explain = json.loads((BASE / "model" / "explanation_metrics.json").read_text()) if (BASE / "model" / "explanation_metrics.json").exists() else None
        return render_template("research.html", metrics=metrics, explain=explain)

    @bp.route("/audit")
    def audit_log():
        rows = db().execute("SELECT * FROM audit ORDER BY id DESC LIMIT 300").fetchall()
        return render_template("audit.html", rows=rows)

    @bp.route("/admin/users")
    def users():
        return render_template("users.html")

    @bp.route("/admin/organisation")
    def organisation():
        settings = {r["key"]: r["value"] for r in db().execute("SELECT key, value FROM settings")}
        return render_template("organisation.html", settings=settings)

    @bp.route("/admin/roles")
    def roles():
        return render_template("roles.html")

    @bp.route("/admin/settings", methods=["GET", "POST"])
    def settings():
        if request.method == "POST":
            name = request.form.get("org_name", "").strip()[:80] or "Demonstration organisation"
            db().execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('org_name', ?)", (name,))
            db().commit()
            store.audit(db(), actor(), "settings.update", "org_name", name)
            flash("Settings saved")
            return redirect(url_for("intel.settings"))
        settings = {r["key"]: r["value"] for r in db().execute("SELECT key, value FROM settings")}
        return render_template("settings.html", settings=settings, threshold=bundle["threshold"],
                               model=bundle.get("model_name"), feature_set=bundle.get("feature_set"))

    @bp.route("/api/search")
    def api_search():
        return jsonify(store.search(db(), request.args.get("q", "")))

    @bp.route("/notifications")
    def notifications():
        rows = db().execute("SELECT * FROM notifications ORDER BY id DESC LIMIT 50").fetchall()
        db().execute("UPDATE notifications SET seen=1")
        db().commit()
        return render_template("notifications.html", rows=rows)

    @bp.route("/profile")
    def profile():
        return render_template("profile.html")

    app.register_blueprint(bp)
