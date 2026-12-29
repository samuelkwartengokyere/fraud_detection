"""TOY data in PaySim's column format, only to check the system runs. Do NOT report results from it."""
import numpy as np
import pandas as pd

rng = np.random.default_rng(7)
N = 20_000
types = rng.choice(["CASH_IN", "CASH_OUT", "DEBIT", "PAYMENT", "TRANSFER"], N, p=[.22, .35, .01, .34, .08])
fraud = (np.isin(types, ["TRANSFER", "CASH_OUT"]) & (rng.random(N) < 0.03)).astype(int)
old = rng.lognormal(9, 2, N).round(2)
amount = rng.lognormal(8, 1.4, N).round(2)
amount = np.where((fraud == 1) & (rng.random(N) < .8), old * rng.uniform(.8, 1, N), amount).round(2)
dest_old = np.where(types == "PAYMENT", 0, rng.lognormal(9, 2, N)).round(2)
cash_in = types == "CASH_IN"
df = pd.DataFrame({
    "step": np.sort(rng.integers(1, 745, N)), "type": types, "amount": amount,
    "nameOrig": [f"C{i:09d}" for i in rng.integers(1, 10**9, N)],
    "oldbalanceOrg": old,
    "newbalanceOrig": np.where(cash_in, old + amount, np.maximum(old - amount, 0)).round(2),
    "nameDest": [("M" if t == "PAYMENT" else "C") + f"{i:09d}"
                 for t, i in zip(types, rng.integers(1, 10**9, N))],
    "oldbalanceDest": dest_old,
    "newbalanceDest": np.where(types == "PAYMENT", 0, dest_old + amount).round(2),
    "isFraud": fraud, "isFlaggedFraud": 0})
df.to_csv("data/sample_transactions.csv", index=False)
print("Wrote data/sample_transactions.csv")
