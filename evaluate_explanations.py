"""
Test the explanations themselves (research gap 2). Run after training:
    python evaluate_explanations.py
"""
import json, time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from explain import Explainer
from features import build_features

N_CASES, K, RUNS = 30, 3, 5


def top_k(values):
    return set(sorted(values, key=lambda n: abs(values[n]), reverse=True)[:K])


def jaccard(a, b):
    return len(a & b) / len(a | b)


def main():
    bundle = joblib.load("model/model.joblib")
    ex = Explainer(bundle)
    df = pd.read_csv("model/test_sample.csv")
    X = build_features(df, bundle["feature_set"])
    X = X[ex.score(X) >= bundle["threshold"]].head(N_CASES)
    if X.empty:
        raise SystemExit("No flagged transactions in the test sample.")
    rng = np.random.default_rng(42)

    methods = {"SHAP": ex.shap_values, "LIME": ex.lime_values}
    methods = {m: f for m, f in methods.items() if f(X.iloc[[0]]) is not None}
    if not methods:
        raise SystemExit("Install shap and lime first: pip install shap lime")

    stats = {m: {"fidelity_drop": [], "random_drop": [], "seconds": [], "stability": []} for m in methods}
    agreement = []
    for i in range(len(X)):
        row = X.iloc[[i]]
        base = ex.score(row)[0]
        found = {}
        for name, method in methods.items():
            t0 = time.time()
            values = method(row)
            stats[name]["seconds"].append(time.time() - t0)
            found[name] = top_k(values)
            # Fidelity: neutralising the "important" features should lower the score
            # more than neutralising random ones.
            for key, chosen in [("fidelity_drop", found[name]),
                                ("random_drop", rng.choice(ex.names, K, replace=False))]:
                changed = row.copy()
                for f in chosen:
                    changed[f] = ex.medians[f]
                stats[name][key].append(base - ex.score(changed)[0])
        if "LIME" in methods:   # stability across random seeds
            sets = [top_k(ex.lime_values(row, seed=s)) for s in range(RUNS)]
            stats["LIME"]["stability"].append(np.mean(
                [jaccard(sets[a], sets[b]) for a in range(RUNS) for b in range(a + 1, RUNS)]))
        if "SHAP" in methods:   # stability under a 1% change in amount
            near = row.copy()
            near["amount"] *= 1.01
            near["log_amount"] = np.log1p(near["amount"])
            if "amount_to_balance" in near:
                near["amount_to_balance"] *= 1.01
            stats["SHAP"]["stability"].append(jaccard(found["SHAP"], top_k(ex.shap_values(near))))
        if len(found) == 2:
            agreement.append(jaccard(found["SHAP"], found["LIME"]))

    report = {"cases": len(X), "top_k": K,
              **{m: {k: float(np.mean(v)) for k, v in s.items() if v} for m, s in stats.items()},
              "shap_lime_agreement": float(np.mean(agreement)) if agreement else None,
              "note": "SHAP stability = small input change; LIME stability = different random seeds."}
    Path("model/explanation_metrics.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
