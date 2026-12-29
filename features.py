"""Feature engineering shared by training and the web app (so they can never drift apart)."""
import numpy as np
import pandas as pd

TYPES = ["CASH_IN", "CASH_OUT", "DEBIT", "PAYMENT", "TRANSFER"]
REQUIRED = ["step", "type", "amount", "nameOrig", "oldbalanceOrg", "newbalanceOrig",
            "nameDest", "oldbalanceDest", "newbalanceDest"]
FEATURE_SETS = ["strict", "pretransaction", "all"]

LABELS = {
    "amount": "Transaction amount", "log_amount": "Amount (log scale)",
    "hour": "Hour of day", "dest_is_merchant": "Recipient is a merchant",
    "oldbalanceOrg": "Sender balance before", "amount_to_balance": "Amount / sender balance",
    "oldbalanceDest": "Recipient balance before", "newbalanceOrig": "Sender balance after",
    "newbalanceDest": "Recipient balance after", "error_orig": "Sender balance mismatch",
    "error_dest": "Recipient balance mismatch",
    **{f"type_{t}": f"Type is {t}" for t in TYPES},
}


def required_columns(feature_set):
    base = ["step", "type", "amount", "nameDest"]
    if feature_set == "pretransaction":
        base += ["oldbalanceOrg", "oldbalanceDest"]
    if feature_set == "all":
        base += ["oldbalanceOrg", "oldbalanceDest", "newbalanceOrig", "newbalanceDest"]
    return base


def build_features(df, feature_set="pretransaction"):
    """
    strict         : no balance columns (follows the PaySim authors' warning)
    pretransaction : adds balances known BEFORE the transaction
    all            : adds post-transaction balances. LEAKY in PaySim; comparison only.
    """
    if feature_set not in FEATURE_SETS:
        raise ValueError(f"Unknown feature set: {feature_set}")
    X = pd.DataFrame(index=df.index)
    amount = df["amount"].astype("float64")
    X["amount"] = amount
    X["log_amount"] = np.log1p(amount)
    X["hour"] = (df["step"].astype("int64") - 1) % 24
    X["dest_is_merchant"] = df["nameDest"].astype(str).str.startswith("M").astype(int)
    kind = df["type"].astype(str)
    for t in TYPES:
        X[f"type_{t}"] = (kind == t).astype(int)
    if feature_set in ("pretransaction", "all"):
        X["oldbalanceOrg"] = df["oldbalanceOrg"].astype("float64")
        X["amount_to_balance"] = amount / (X["oldbalanceOrg"] + 1.0)
        X["oldbalanceDest"] = df["oldbalanceDest"].astype("float64")
    if feature_set == "all":
        X["newbalanceOrig"] = df["newbalanceOrig"].astype("float64")
        X["newbalanceDest"] = df["newbalanceDest"].astype("float64")
        X["error_orig"] = X["newbalanceOrig"] + amount - X["oldbalanceOrg"]
        X["error_dest"] = X["oldbalanceDest"] + amount - X["newbalanceDest"]
    return X.astype("float64")
