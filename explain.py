"""SHAP and LIME explanations, with a simple fallback if a library is not installed."""
import numpy as np
import pandas as pd

from features import LABELS

try:
    import shap
except ImportError:
    shap = None
try:
    from lime.lime_tabular import LimeTabularExplainer
except ImportError:
    LimeTabularExplainer = None


class Explainer:
    def __init__(self, bundle):
        self.model = bundle["model"]
        self.scaler = bundle.get("scaler")
        self.names = bundle["feature_names"]
        self.background = bundle["background"]          # DataFrame of training rows
        self.medians = bundle["legit_medians"]          # Series
        self._shap = None
        self._lime = None

    # ---- prediction ----
    def score(self, X):
        X = pd.DataFrame(np.asarray(X, dtype="float64"), columns=self.names)
        data = self.scaler.transform(X) if self.scaler is not None else X
        return self.model.predict_proba(data)[:, 1]

    def _proba(self, arr):
        p = self.score(arr)
        return np.column_stack([1 - p, p])

    # ---- SHAP ----
    def shap_values(self, row):
        if shap is None:
            return None
        if self.scaler is not None:     # linear model
            if self._shap is None:
                self._shap = shap.LinearExplainer(self.model, self.scaler.transform(self.background))
            values = self._shap.shap_values(self.scaler.transform(row))
        else:                           # tree models
            if self._shap is None:
                self._shap = shap.TreeExplainer(self.model)
            values = self._shap.shap_values(row)
        if isinstance(values, list):    # older SHAP: one array per class
            values = values[-1]
        values = np.asarray(values)
        if values.ndim == 3:            # (rows, features, classes)
            values = values[:, :, -1]
        return dict(zip(self.names, values[0].astype(float)))

    # ---- LIME ----
    def lime_values(self, row, seed=42):
        if LimeTabularExplainer is None:
            return None
        cats = [i for i, n in enumerate(self.names)
                if n.startswith("type_") or n == "dest_is_merchant"]
        if self._lime is None or self._lime[0] != seed:
            self._lime = (seed, LimeTabularExplainer(
                self.background.to_numpy(), feature_names=self.names,
                class_names=["legitimate", "fraud"], categorical_features=cats,
                mode="classification", random_state=seed))
        exp = self._lime[1].explain_instance(
            row.to_numpy()[0], self._proba, num_features=len(self.names), num_samples=3000)
        return {self.names[i]: float(w) for i, w in exp.as_map()[1]}

    # ---- fallback: change one feature to a typical legitimate value ----
    def perturbation_values(self, row):
        variants = pd.concat([row] * len(self.names), ignore_index=True)
        for i, name in enumerate(self.names):
            variants.loc[i, name] = self.medians[name]
        drop = self.score(row)[0] - self.score(variants)
        return dict(zip(self.names, drop.astype(float)))


def top(values, row, k=6):
    """Largest contributions, ready for display."""
    items = sorted(values.items(), key=lambda kv: abs(kv[1]), reverse=True)[:k]
    biggest = max((abs(v) for _, v in items), default=0) or 1
    return [{"feature": n, "label": LABELS.get(n, n), "value": float(row.iloc[0][n]),
             "weight": v, "width": round(100 * abs(v) / biggest)} for n, v in items]
