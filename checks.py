"""Web pages for the extra fraud types."""
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

import modules
from explain import Explainer, top

BASE = Path(__file__).parent
DATASETS = {"card": "data/fraudTrain.csv", "account": "data/Base.csv", "sms": "data/sms.csv"}


def register(app, db, statuses):
    bp = Blueprint("checks", __name__, url_prefix="/checks")
    bundles = {}
    for kind in DATASETS:                      # only load model files you trained yourself
        path = BASE / "model" / f"{kind}.joblib"
        if path.exists():
            bundles[kind] = joblib.load(path)

    def table():
        db().execute("""CREATE TABLE IF NOT EXISTS checks (id INTEGER PRIMARY KEY,
            created TEXT DEFAULT CURRENT_TIMESTAMP, kind TEXT, data TEXT, score REAL,
            threshold REAL, flagged INTEGER, reasons TEXT, status TEXT DEFAULT 'New', note TEXT DEFAULT '')""")
        return db()

    def read_values(kind):
        values = {}
        for name, label, options, *_ in modules.FIELDS[kind]:
            raw = request.form.get(name, "").strip()
            if not raw:
                raise ValueError(f"Fill in: {label}")
            if options:
                allowed = {str(v): v for v, _ in options}
                if raw not in allowed:
                    raise ValueError(f"Choose a listed value for: {label}")
                values[name] = allowed[raw]
            elif kind == "sms":
                values[name] = raw[:2000]
            else:
                try:
                    values[name] = float(raw)
                except ValueError:
                    raise ValueError(f"Enter a number for: {label}")
                if not np.isfinite(values[name]):
                    raise ValueError(f"Enter a normal number for: {label}")
        return values

    def assess(kind, values):
        """Return score, alert threshold and explanation panels."""
        if kind == "sim":
            score, hits = modules.sim_swap(values)
            return score, 0.5, [("Rules that fired", [{"label": t, "weight": w} for t, w in hits])]
        b = bundles[kind]
        if kind == "sms":
            x = b["vectorizer"].transform([values["text"]])
            score = float(b["model"].predict_proba(x)[0, 1])
            words = b["vectorizer"].get_feature_names_out()
            weights = x.multiply(b["model"].coef_[0]).tocsr()
            pairs = sorted(zip(weights.indices, weights.data), key=lambda p: -abs(p[1]))[:8]
            panels = [("Words that moved the score", [{"label": f"“{words[i]}”", "weight": float(w)}
                                                      for i, w in pairs])]
            signs = modules.sms_signs(values["text"])
            if signs:
                panels.append(("Warning signs (simple rules)", [{"label": s, "weight": None} for s in signs]))
            return score, b["threshold"], panels
        X = modules.build(kind, pd.DataFrame([values]))
        ex = Explainer(b)
        panels = [(name, top(v, X)) for name, v in
                  (("SHAP", ex.shap_values(X)), ("LIME", ex.lime_values(X))) if v]
        if not panels:
            panels = [("Basic what-if check", top(ex.perturbation_values(X), X))]
        return float(ex.score(X)[0]), b["threshold"], panels

    @bp.route("/")
    def home():
        rows = table().execute("SELECT * FROM checks ORDER BY id DESC LIMIT 100").fetchall()
        metrics = {}
        for kind in DATASETS:
            path = BASE / "model" / f"{kind}_metrics.json"
            if path.exists():
                metrics[kind] = json.loads(path.read_text())
        counts = table().execute("""SELECT COUNT(*) total, COALESCE(SUM(flagged),0) flagged,
            COALESCE(SUM(flagged AND status='New'),0) pending FROM checks""").fetchone()
        return render_template("checks.html", rows=rows, titles=modules.TITLES,
                               ready=set(bundles) | {"sim"}, metrics=metrics, datasets=DATASETS,
                               counts=counts)

    @bp.route("/<kind>", methods=["GET", "POST"])
    def new(kind):
        if kind not in modules.TITLES:
            abort(404)
        if kind != "sim" and kind not in bundles:
            flash(f"Train this model first: python train_other.py --module {kind} --data {DATASETS[kind]}")
            return redirect(url_for("checks.home"))
        if request.method == "POST":
            try:
                values = read_values(kind)
                score, threshold, panels = assess(kind, values)
                cur = table().execute(
                    "INSERT INTO checks (kind,data,score,threshold,flagged,reasons) VALUES (?,?,?,?,?,?)",
                    (kind, json.dumps(values), score, threshold, int(score >= threshold),
                     json.dumps([[t, [{"label": i["label"], "weight": i["weight"]} for i in items]]
                                 for t, items in panels])))
                db().commit()
                return redirect(url_for("checks.detail", check_id=cur.lastrowid))
            except ValueError as e:
                flash(str(e))
        fields = modules.FIELDS[kind]
        examples = {key: {f[0]: f[i] for f in fields} for key, i in (("normal", 3), ("risky", 4))}
        return render_template("check_form.html", kind=kind, title=modules.TITLES[kind],
                               fields=fields, examples=examples)

    @bp.route("/result/<int:check_id>", methods=["GET", "POST"])
    def detail(check_id):
        row = table().execute("SELECT * FROM checks WHERE id=?", (check_id,)).fetchone() or abort(404)
        if request.method == "POST":
            status = request.form.get("status")
            if status not in statuses:
                abort(400)
            db().execute("UPDATE checks SET status=?, note=? WHERE id=?",
                         (status, request.form.get("note", "")[:1000], check_id))
            db().commit()
            flash("Saved")
            return redirect(url_for("checks.detail", check_id=check_id))
        panels = []
        for title, items in json.loads(row["reasons"]):
            biggest = max((abs(i["weight"] or 0) for i in items), default=0) or 1
            for i in items:
                i["width"] = None if i["weight"] is None else round(50 * abs(i["weight"]) / biggest)
            panels.append((title, items))
        labels = {f[0]: f[1] for f in modules.FIELDS[row["kind"]]}
        record = [(labels[k], v) for k, v in json.loads(row["data"]).items()]
        return render_template("check_result.html", c=row, title=modules.TITLES[row["kind"]],
                               record=record, panels=panels, statuses=statuses)

    app.register_blueprint(bp)
