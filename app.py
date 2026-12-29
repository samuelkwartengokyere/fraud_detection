"""Fraud monitoring dashboard.  Set ADMIN_PASSWORD, then:  python app.py"""
import hmac, json, os, secrets, sqlite3, time
from pathlib import Path

import joblib
import pandas as pd
import sklearn
from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for

import checks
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
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
        g.db.execute("""CREATE TABLE IF NOT EXISTS tx (
            id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP, data TEXT,
            type TEXT, amount REAL, score REAL, flagged INTEGER, ms REAL,
            status TEXT DEFAULT 'New', note TEXT DEFAULT '')""")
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
            return redirect(url_for("index"))
        time.sleep(1)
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
    start = time.perf_counter()
    scores = explainer.score(build_features(df, bundle["feature_set"]))
    ms = 1000 * (time.perf_counter() - start) / len(df)
    ids = []
    for record, p in zip(df.to_dict("records"), scores):
        cur = db().execute(
            "INSERT INTO tx (data, type, amount, score, flagged, ms) VALUES (?,?,?,?,?,?)",
            (json.dumps(record), record["type"], float(record["amount"]), float(p),
             int(p >= bundle["threshold"]), ms))
        ids.append(cur.lastrowid)
    db().commit()
    return ids, int((scores >= bundle["threshold"]).sum())


@app.route("/")
def index():
    only_alerts = request.args.get("alerts") == "1"
    where = "WHERE flagged = 1" if only_alerts else ""
    rows = db().execute(f"SELECT * FROM tx {where} ORDER BY id DESC LIMIT 200").fetchall()
    stats = db().execute("""SELECT COUNT(*) total, COALESCE(SUM(flagged),0) alerts,
        COALESCE(SUM(CASE WHEN flagged=0 THEN 1 ELSE 0 END),0) legit,
        COALESCE(SUM(flagged AND status='New'),0) open,
        COALESCE(SUM(status='Confirmed fraud'),0) confirmed,
        COALESCE(SUM(status='False alarm'),0) false_alarms,
        COALESCE(AVG(ms),0) ms FROM tx""").fetchone()
    recent = db().execute("SELECT id, type, amount, score, flagged FROM tx ORDER BY id DESC LIMIT 80").fetchall()
    return render_template("index.html", rows=rows, stats=stats, only_alerts=only_alerts,
                           recent=list(reversed(recent)), threshold=bundle["threshold"])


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

if __name__ == "__main__":
    if not PASSWORD:
        raise SystemExit("Set the ADMIN_PASSWORD environment variable first (see PROJECT_GUIDE.md).")
    app.run(host="127.0.0.1", port=5000)
