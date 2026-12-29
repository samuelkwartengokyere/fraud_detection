"""Fraud monitoring dashboard.  Set ADMIN_PASSWORD, then:  python app.py"""
import hmac, json, os, secrets, sqlite3, time
from pathlib import Path

import joblib
import pandas as pd
import sklearn
from flask import Flask, abort, flash, g, jsonify, redirect, render_template, request, session, url_for

import checks
import intel
import store
from explain import Explainer, top
from features import LABELS, TYPES, build_features, required_columns

BASE = Path(__file__).parent
DB = BASE / "fraud.db"
STATUSES = ["New", "Under investigation", "Confirmed fraud", "False alarm"]
MAX_ROWS = 5000

app = Flask(__name__)
app.config.update(SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
                  MAX_CONTENT_LENGTH=5 * 1024 * 1024, SESSION_COOKIE_SAMESITE="Lax")
PASSWORD = os.environ.get("ADMIN_PASSWORD")

MODEL_PATH = BASE / "model" / "model.joblib"
if not MODEL_PATH.exists():
    raise SystemExit("No model found. Train one first:  python train.py --data data/paysim.csv")
bundle = joblib.load(MODEL_PATH)     # only ever load model files you created yourself
if bundle["sklearn_version"] != sklearn.__version__:
    print(f"WARNING: model trained with scikit-learn {bundle['sklearn_version']}, "
          f"this computer has {sklearn.__version__}. Install the same version.")
explainer = Explainer(bundle)
FIELDS = required_columns(bundle["feature_set"])


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB, timeout=30)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA busy_timeout=30000")
        store.ensure(g.db)
    return g.db


@app.teardown_appcontext
def close_db(_):
    if "db" in g:
        g.db.close()


@app.before_request
def guard():
    session.setdefault("csrf", secrets.token_hex(16))
    if request.method == "POST" and not hmac.compare_digest(
            request.form.get("csrf", "").encode(), session["csrf"].encode()):
        abort(400)
    if request.endpoint not in ("login", "static", "manifest") and not session.get("user"):
        return redirect(url_for("login"))


@app.route("/manifest.webmanifest")
def manifest():
    return app.send_static_file("manifest.webmanifest")


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user"):
        return redirect(url_for("index"))
    if request.method == "POST":
        if hmac.compare_digest(request.form.get("password", "").encode(), PASSWORD.encode()):
            session["user"] = "analyst"
            store.audit(db(), "analyst", "login", "session", "success")
            return redirect(url_for("index"))
        time.sleep(1)
        store.audit(db(), "anonymous", "login.failed", "session", "invalid password")
        flash("Wrong password")
    return render_template("login.html")


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


def score_and_save(df):
    """Validate, score and store a table of transactions."""
    missing = [c for c in FIELDS if c not in df.columns]
    if missing:
        raise ValueError("Missing columns: " + ", ".join(missing))
    df = df[FIELDS].copy()
    for col in FIELDS:
        if col not in ("type", "nameDest"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
    numeric = df.drop(columns=["type", "nameDest"])
    if df.isna().any().any() or (numeric < 0).any().any() or (numeric == float("inf")).any().any():
        raise ValueError("Every field is required and numbers must be zero or more.")
    if not df["type"].isin(TYPES).all():
        raise ValueError("Type must be one of " + ", ".join(TYPES))
    ids, flagged = [], 0
    for record in df.to_dict("records"):
        start = time.perf_counter()
        p = float(explainer.score(build_features(pd.DataFrame([record]), bundle["feature_set"]))[0])
        ms = 1000 * (time.perf_counter() - start)
        cur = db().execute(
            "INSERT INTO tx (data, type, amount, score, flagged, ms) VALUES (?,?,?,?,?,?)",
            (json.dumps(record), record["type"], float(record["amount"]), p,
             int(p >= bundle["threshold"]), ms))
        ids.append(cur.lastrowid)
        flagged += int(p >= bundle["threshold"])
        if p >= bundle["threshold"]:
            store.notify(db(), "Suspicious transaction", f"Transaction #{cur.lastrowid} scored {p:.3f}", f"/tx/{cur.lastrowid}")
    db().commit()
    store.backfill_cases(db())
    store.audit(db(), session.get("user") or "analyst", "prediction.generate", ",".join(map(str, ids)), f"{len(ids)} scored")
    return ids, flagged


def remasure_stored_latency():
    """Replace batch-averaged timings with a fresh per-row measurement. Scores stay unchanged."""
    conn = sqlite3.connect(DB, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    try:
        rows = conn.execute("SELECT id, data, ms FROM tx").fetchall()
        if not rows:
            return
        values = sorted(float(r["ms"] or 0) for r in rows)
        if values[len(values) // 2] >= 1:
            return
        for i, row in enumerate(rows, 1):
            record = json.loads(row["data"])
            start = time.perf_counter()
            explainer.score(build_features(pd.DataFrame([record]), bundle["feature_set"]))
            conn.execute("UPDATE tx SET ms=? WHERE id=?", (1000 * (time.perf_counter() - start), row["id"]))
            if i % 20 == 0:
                conn.commit()
        conn.commit()
    finally:
        conn.close()


def model_info():
    items = []
    specs = [
        ("Mobile money", BASE / "model" / "model.joblib", BASE / "model" / "metrics.json", True),
        ("Card", BASE / "model" / "card.joblib", BASE / "model" / "card_metrics.json", False),
        ("Account", BASE / "model" / "account.joblib", BASE / "model" / "account_metrics.json", False),
        ("SMS", BASE / "model" / "sms.joblib", BASE / "model" / "sms_metrics.json", False),
    ]
    for name, path, metrics_path, active in specs:
        if not path.exists():
            continue
        loaded = joblib.load(path)
        metrics = json.loads(metrics_path.read_text()) if metrics_path.exists() else {}
        selected = metrics.get("selected") or {}
        algorithm = selected.get("model") or type(loaded.get("model")).__name__
        items.append({
            "name": name, "file": path.name, "algorithm": algorithm,
            "threshold": loaded.get("threshold"), "status": "ACTIVE" if active or path.exists() else "MISSING",
            "pr_auc": selected.get("pr_auc"),
        })
    items.append({"name": "SIM swap", "file": "rules", "algorithm": "Rules",
                  "threshold": 0.5, "status": "ACTIVE", "pr_auc": None})
    return items


@app.context_processor
def inject_shell():
    unread = 0
    if session.get("user"):
        try:
            unread = db().execute("SELECT COUNT(*) n FROM notifications WHERE seen=0").fetchone()["n"]
        except sqlite3.Error:
            unread = 0
    return {"unread": unread, "updated": store.now()}


@app.route("/api/pulse")
def pulse():
    days = request.args.get("range", type=int)
    if days not in (7, 30):
        days = None
    stats = store.dashboard(db(), days)
    unread = db().execute("SELECT COUNT(*) n FROM notifications WHERE seen=0").fetchone()["n"]
    latest = db().execute("SELECT id FROM tx ORDER BY id DESC LIMIT 1").fetchone()
    return jsonify({
        "updated": store.now(),
        "unread": unread,
        "tx_total": stats["tx"]["total"],
        "tx_legit": stats["tx"]["legit"],
        "tx_suspicious": stats["tx"]["suspicious"],
        "pending": stats["tx"]["pending"] + stats["checks"]["pending"],
        "confirmed": stats["tx"]["confirmed"] + stats["checks"]["confirmed"],
        "false_alarms": stats["tx"]["false_alarms"] + stats["checks"]["false_alarms"],
        "avg_ms": stats["tx"]["ms"],
        "cases_open": stats["cases_open"],
        "latest_id": latest["id"] if latest else 0,
    })


@app.route("/api/dashboard")
def dashboard_api():
    days = request.args.get("range", type=int)
    if days not in (7, 30):
        days = None
    risk = store.risk_distribution(db(), days)
    risk_total = sum(risk.values()) or 1
    latest = db().execute("SELECT id FROM tx ORDER BY id DESC LIMIT 1").fetchone()
    return jsonify({
        "trend": store.trend(db(), days),
        "risk": risk,
        "channels": store.channels(db(), days),
        "spark": store.spark_series(db(), days),
        "suspicious_share": 100 * (risk["MEDIUM"] + risk["HIGH"]) / risk_total,
        "latest_id": latest["id"] if latest else 0,
    })


@app.route("/")
def index():
    days = request.args.get("range", type=int)
    if days not in (7, 30):
        days = None
    stats = store.dashboard(db(), days)
    metrics = json.loads((BASE / "model" / "metrics.json").read_text()) if (BASE / "model" / "metrics.json").exists() else {}
    results = metrics.get("results") or []
    feature_set = (metrics.get("selected") or {}).get("features")
    top_models = sorted([r for r in results if r.get("features") == feature_set],
                        key=lambda r: r.get("pr_auc") or 0, reverse=True)[:4]
    risk = store.risk_distribution(db(), days)
    risk_total = sum(risk.values()) or 1
    suspicious_share = 100 * (risk["MEDIUM"] + risk["HIGH"]) / risk_total
    org = db().execute("SELECT value FROM settings WHERE key='org_name'").fetchone()
    return render_template("index.html", stats=stats, trend=store.trend(db(), days),
                           spark=store.spark_series(db(), days), deltas=store.kpi_deltas(db(), days),
                           risk=risk, risk_total=risk_total, suspicious_share=suspicious_share,
                           channels=store.channels(db(), days),
                           alerts=store.recent_alerts(db(), 5), top_models=top_models,
                           selected=metrics.get("selected"), threshold=bundle["threshold"],
                           model_loaded=True, days=days,
                           org_name=org["value"] if org else "Demonstration organisation")


@app.route("/new", methods=["GET", "POST"])
def new():
    if request.method == "POST":
        try:
            ids, _ = score_and_save(pd.DataFrame([{c: request.form.get(c, "").strip() for c in FIELDS}]))
            return redirect(url_for("detail", tx_id=ids[0]))
        except ValueError as e:
            flash(str(e))
    return render_template("new.html", fields=FIELDS, types=TYPES, labels=LABELS)


@app.post("/upload")
def upload():
    try:
        file = request.files.get("file")
        if not file or not file.filename:
            raise ValueError("Choose a CSV file first.")
        df = pd.read_csv(file, nrows=MAX_ROWS + 1)
        if df.empty or len(df) > MAX_ROWS:
            raise ValueError(f"The file must have 1 to {MAX_ROWS} rows.")
        ids, flagged = score_and_save(df)
        db().execute("INSERT INTO imports (filename, rows, flagged, source) VALUES (?,?,?,?)",
                     (file.filename, len(ids), flagged, "mobile-money-csv"))
        db().commit()
        store.audit(db(), session.get("user") or "analyst", "transaction.upload", file.filename, f"{len(ids)} rows")
        flash(f"Scored {len(ids)} transactions, {flagged} flagged.")
    except (ValueError, UnicodeDecodeError) as e:
        flash(str(e))
    return redirect(url_for("index"))


@app.route("/tx/<int:tx_id>", methods=["GET", "POST"])
def detail(tx_id):
    row = db().execute("SELECT * FROM tx WHERE id=?", (tx_id,)).fetchone() or abort(404)
    if request.method == "POST":
        status = request.form.get("status")
        if status not in STATUSES:
            abort(400)
        db().execute("UPDATE tx SET status=?, note=? WHERE id=?",
                     (status, request.form.get("note", "")[:1000], tx_id))
        db().commit()
        store.audit(db(), session.get("user") or "analyst", "alert.review", f"tx:{tx_id}", status)
        flash("Saved")
        return redirect(url_for("detail", tx_id=tx_id))
    record = json.loads(row["data"])
    X = build_features(pd.DataFrame([record]), bundle["feature_set"])
    panels = []
    shap_v = explainer.shap_values(X)
    lime_v = explainer.lime_values(X)
    if shap_v:
        panels.append(("SHAP", top(shap_v, X)))
    if lime_v:
        panels.append(("LIME", top(lime_v, X)))
    if not panels:
        panels.append(("Basic what-if check (install shap and lime)", top(explainer.perturbation_values(X), X)))
    return render_template("detail.html", tx=row, record=record, panels=panels,
                           statuses=STATUSES, threshold=bundle["threshold"])


@app.route("/performance")
def performance():
    def read(name):
        path = BASE / "model" / name
        return json.loads(path.read_text()) if path.exists() else None
    return render_template("performance.html", m=read("metrics.json"),
                           x=read("explanation_metrics.json"))


checks.register(app, db, STATUSES)
intel.register(app, db, bundle, explainer, model_info)

if __name__ == "__main__":
    if not PASSWORD:
        raise SystemExit("Set the ADMIN_PASSWORD environment variable first (see PROJECT_GUIDE.md).")
    import threading
    threading.Thread(target=remasure_stored_latency, daemon=True).start()
    app.run(host="127.0.0.1", port=5000)
