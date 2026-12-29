"""
Train and compare fraud models on PaySim, then save the best one for the web app.

    python train.py --data data/paysim.csv
    python train.py --data data/sample_transactions.csv      # quick smoke test
"""
import argparse, json, time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, confusion_matrix, f1_score,
                             precision_recall_curve, precision_score, recall_score, roc_auc_score)
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

from features import FEATURE_SETS, REQUIRED, build_features

try:
    from xgboost import XGBClassifier
except ImportError:
    XGBClassifier = None
try:
    from imblearn.over_sampling import SMOTE
except ImportError:
    SMOTE = None

SEED = 42


def time_split(df):
    """Train on the past, tune on the next period, test on the latest period."""
    a, b = df["step"].quantile([0.70, 0.85])
    return df[df.step <= a], df[(df.step > a) & (df.step <= b)], df[df.step > b]


def resample(X, y, strategy):
    rng = np.random.default_rng(SEED)
    if strategy == "undersample":
        pos = np.flatnonzero(y == 1)
        neg = np.flatnonzero(y == 0)
        neg = rng.choice(neg, size=min(len(neg), len(pos) * 10), replace=False)
        keep = np.sort(np.concatenate([pos, neg]))
        return X.iloc[keep], y[keep]
    if strategy == "smote":
        ratio = y.sum() / (len(y) - y.sum())
        if ratio >= 0.1:
            return X, y
        Xs, ys = SMOTE(sampling_strategy=0.1, random_state=SEED).fit_resample(X, y)
        return Xs, np.asarray(ys)
    return X, y


def make_model(name, weighted, y):
    weight = "balanced" if weighted else None
    if name == "LogisticRegression":
        return LogisticRegression(max_iter=2000, class_weight=weight)
    if name == "DecisionTree":
        return DecisionTreeClassifier(max_depth=8, min_samples_leaf=20,
                                      class_weight=weight, random_state=SEED)
    if name == "RandomForest":
        return RandomForestClassifier(n_estimators=100, max_depth=14, min_samples_leaf=3,
                                      class_weight=weight, n_jobs=-1, random_state=SEED)
    spw = (len(y) - y.sum()) / max(y.sum(), 1) if weighted else 1.0
    return XGBClassifier(n_estimators=300, max_depth=6, learning_rate=0.08, subsample=0.9,
                         colsample_bytree=0.9, scale_pos_weight=spw, eval_metric="aucpr",
                         n_jobs=-1, random_state=SEED)


def best_threshold(y, p):
    precision, recall, thresholds = precision_recall_curve(y, p)
    f1 = 2 * precision[:-1] * recall[:-1] / np.clip(precision[:-1] + recall[:-1], 1e-12, None)
    return float(thresholds[int(np.argmax(f1))])


def evaluate(y, p, threshold):
    pred = (p >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {"precision": precision_score(y, pred, zero_division=0),
            "recall": recall_score(y, pred, zero_division=0),
            "f1": f1_score(y, pred, zero_division=0),
            "pr_auc": average_precision_score(y, p),
            "roc_auc": roc_auc_score(y, p),
            "false_negative_rate": fn / max(fn + tp, 1),
            "tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--legit-sample", type=int, default=300_000,
                    help="max legitimate rows used for training (all fraud is kept)")
    ap.add_argument("--deploy", choices=FEATURE_SETS, default="pretransaction",
                    help="feature set for the model the web app uses")
    ap.add_argument("--out", default="model")
    args = ap.parse_args()

    df = pd.read_csv(args.data, usecols=REQUIRED + ["isFraud"])
    print(f"Loaded {len(df):,} rows, {int(df.isFraud.sum()):,} fraud ({df.isFraud.mean():.3%})")
    train, valid, test = time_split(df)
    for name, part in [("train", train), ("validation", valid), ("test", test)]:
        print(f"  {name}: {len(part):,} rows, {int(part.isFraud.sum()):,} fraud")
        if part.isFraud.nunique() < 2:
            raise SystemExit(f"The {name} period needs both fraud and legitimate rows.")

    # Down-sample legitimate rows in TRAINING only. Validation and test stay untouched.
    legit = train[train.isFraud == 0]
    if len(legit) > args.legit_sample:
        legit = legit.sample(args.legit_sample, random_state=SEED)
    train = pd.concat([train[train.isFraud == 1], legit]).sample(frac=1, random_state=SEED)

    names = ["LogisticRegression", "DecisionTree", "RandomForest"]
    if XGBClassifier is None:
        print("WARNING: xgboost not installed, skipping it")
    else:
        names.append("XGBoost")
    strategies = ["none", "class_weight", "undersample"]
    if SMOTE is None:
        print("WARNING: imbalanced-learn not installed, skipping SMOTE")
    else:
        strategies.append("smote")

    results, best = [], None
    y_train, y_valid, y_test = (d.isFraud.to_numpy() for d in (train, valid, test))
    for fs in FEATURE_SETS:
        Xtr, Xva, Xte = (build_features(d, fs) for d in (train, valid, test))
        for strategy in strategies:
            Xs, ys = resample(Xtr, y_train, strategy)
            for name in names:
                model = make_model(name, strategy == "class_weight", ys)
                scaler = StandardScaler().fit(Xs) if name == "LogisticRegression" else None
                tx = scaler.transform if scaler else (lambda x: x)
                t0 = time.time()
                model.fit(tx(Xs), ys)
                seconds = time.time() - t0
                pv = model.predict_proba(tx(Xva))[:, 1]
                threshold = best_threshold(y_valid, pv)
                pt = model.predict_proba(tx(Xte))[:, 1]
                row = {"features": fs, "model": name, "imbalance": strategy,
                       "valid_pr_auc": average_precision_score(y_valid, pv),
                       "threshold": threshold, "train_seconds": seconds,
                       **evaluate(y_test, pt, threshold)}
                results.append(row)
                print(f"{fs:15s} {name:19s} {strategy:13s} P={row['precision']:.3f} "
                      f"R={row['recall']:.3f} F1={row['f1']:.3f} PR-AUC={row['pr_auc']:.3f}")
                # Choose on VALIDATION data only, never on test data.
                if fs == args.deploy and (best is None or row["valid_pr_auc"] > best[0]["valid_pr_auc"]):
                    ref = Xtr[y_train == 0]
                    background = Xtr.sample(min(1000, len(Xtr)), random_state=SEED)
                    best = (row, {"model": model, "scaler": scaler, "feature_names": list(Xtr.columns),
                                  "feature_set": fs, "threshold": threshold, "model_name": name,
                                  "imbalance": strategy, "background": background,
                                  "legit_medians": ref.median(),
                                  "sklearn_version": sklearn.__version__})

    out = Path(args.out)
    out.mkdir(exist_ok=True)
    joblib.dump(best[1], out / "model.joblib", compress=3)
    pd.DataFrame(results).to_csv(out / "results.csv", index=False)
    (out / "metrics.json").write_text(json.dumps(
        {"data_file": Path(args.data).name, "selected": best[0], "results": results}, indent=2))
    # Untouched test rows, for explanation checks and demo uploads
    demo = pd.concat([test[test.isFraud == 1].head(50), test[test.isFraud == 0].head(450)])
    demo.sample(frac=1, random_state=SEED).to_csv(out / "test_sample.csv", index=False)
    s = best[0]
    print(f"\nSaved {s['model']} ({s['imbalance']}, {s['features']}) to {out/'model.joblib'}")


if __name__ == "__main__":
    main()
