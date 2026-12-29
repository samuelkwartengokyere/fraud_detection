"""
Train the extra fraud models.
    python train_other.py --module card    --data data/fraudTrain.csv
    python train_other.py --module account --data data/Base.csv
    python train_other.py --module sms     --data data/sms.csv
"""
import argparse, json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.model_selection import train_test_split
from sklearn.naive_bayes import MultinomialNB

import modules
from train import best_threshold, evaluate, make_model, XGBClassifier

SEED = 42


def time_split(df):
    """Oldest 70% to train, next 15% to choose, latest 15% to test."""
    df = df.sort_values("order", kind="stable").reset_index(drop=True)
    if df["order"].nunique() <= 12:                 # account data: split by whole months
        months = sorted(df["order"].unique())
        return df[df.order < months[-2]], df[df.order == months[-2]], df[df.order == months[-1]]
    a, b = int(len(df) * 0.70), int(len(df) * 0.85)
    return df[:a], df[a:b], df[b:]


def tabular(kind, path):
    raw = pd.read_csv(path)
    df = (modules.prepare_card if kind == "card" else modules.prepare_account)(raw)
    train, valid, test = time_split(df)
    legit = train[train.label == 0]
    train = pd.concat([train[train.label == 1], legit.sample(min(len(legit), 200_000), random_state=SEED)])
    Xtr, Xva, Xte = (modules.build(kind, d) for d in (train, valid, test))
    ytr, yva, yte = (d.label.to_numpy() for d in (train, valid, test))
    names = ["LogisticRegression", "RandomForest"] + (["XGBoost"] if XGBClassifier else [])
    results, best = [], None
    from sklearn.preprocessing import StandardScaler
    for name in names:
        scaler = StandardScaler().fit(Xtr) if name == "LogisticRegression" else None
        tx = scaler.transform if scaler else (lambda x: x)
        model = make_model(name, True, ytr).fit(tx(Xtr), ytr)
        pv = model.predict_proba(tx(Xva))[:, 1]
        t = best_threshold(yva, pv)
        row = {"model": name, "valid_pr_auc": average_precision_score(yva, pv),
               **evaluate(yte, model.predict_proba(tx(Xte))[:, 1], t)}
        results.append(row)
        if best is None or row["valid_pr_auc"] > best[0]["valid_pr_auc"]:
            best = (row, {"model": model, "scaler": scaler, "threshold": t,
                          "feature_names": list(Xtr.columns),
                          "background": Xtr.sample(min(1000, len(Xtr)), random_state=SEED),
                          "legit_medians": Xtr[ytr == 0].median()})
    return results, best


def sms(path):
    df = pd.read_csv(path, encoding_errors="replace")
    df.columns = [c.upper() for c in df.columns]
    df = df.drop_duplicates("TEXT").dropna(subset=["TEXT", "LABEL"])
    y = (df.LABEL.str.lower().str.strip() == "smishing").astype(int)
    Xtr, Xrest, ytr, yrest = train_test_split(df.TEXT, y, test_size=0.30, stratify=y, random_state=SEED)
    Xva, Xte, yva, yte = train_test_split(Xrest, yrest, test_size=0.50, stratify=yrest, random_state=SEED)
    vec = TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)
    A, B, C = vec.fit_transform(Xtr), vec.transform(Xva), vec.transform(Xte)
    results, best = [], None
    for name, model in [("LogisticRegression", LogisticRegression(C=5, class_weight="balanced", max_iter=2000)),
                        ("NaiveBayes (comparison)", MultinomialNB())]:
        model.fit(A, ytr)
        pv = model.predict_proba(B)[:, 1]
        t = best_threshold(yva, pv)
        row = {"model": name, "valid_pr_auc": average_precision_score(yva, pv),
               **evaluate(yte, model.predict_proba(C)[:, 1], t)}
        results.append(row)
        if name == "LogisticRegression":      # deployed: its word weights can be explained exactly
            best = (row, {"model": model, "vectorizer": vec, "threshold": t})
    return results, best


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--module", required=True, choices=["card", "account", "sms"])
    ap.add_argument("--data", required=True)
    args = ap.parse_args()
    results, (selected, bundle) = sms(args.data) if args.module == "sms" else tabular(args.module, args.data)
    bundle["sklearn_version"] = sklearn.__version__
    out = Path("model")
    out.mkdir(exist_ok=True)
    joblib.dump(bundle, out / f"{args.module}.joblib", compress=3)
    (out / f"{args.module}_metrics.json").write_text(json.dumps(
        {"data_file": Path(args.data).name, "selected": selected, "results": results}, indent=2))
    for r in results:
        print(f"{r['model']:26s} P={r['precision']:.3f} R={r['recall']:.3f} PR-AUC={r['pr_auc']:.3f}")
    print(f"Saved model/{args.module}.joblib")
