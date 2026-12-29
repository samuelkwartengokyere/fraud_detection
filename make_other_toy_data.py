"""TOY data only, to check the extra modules run. Never report results from it."""
import numpy as np
import pandas as pd

import modules

rng = np.random.default_rng(3)
N = 6000
y = (rng.random(N) < 0.05).astype(int)

lat, lon = rng.uniform(30, 45, N), rng.uniform(-110, -80, N)
spread = np.where(y, 0.8, 0.2)
pd.DataFrame({
    "trans_date_trans_time": pd.date_range("2019-01-01", periods=N, freq="97min"),
    "amt": rng.lognormal(np.where(y, 6, 3.6), 0.8).round(2),
    "category": rng.choice(modules.CATEGORIES, N),
    "dob": pd.to_datetime("1950-01-01") + pd.to_timedelta(rng.integers(0, 18000, N), "D"),
    "lat": lat, "long": lon, "merch_lat": lat + rng.normal(0, spread), "merch_long": lon + rng.normal(0, spread),
    "city_pop": rng.integers(200, 900000, N), "is_fraud": y}).to_csv("data/toy_card.csv", index=False)

account = {}
for name, _, options, normal, risky in modules.ACCOUNT_FIELDS:
    if options:
        account[name] = (rng.random(N) < np.where(y, 0.2 + 0.6 * risky, 0.2 + 0.6 * normal)).astype(int)
    else:
        scale = abs(risky - normal) * 0.6 + 0.1
        account[name] = rng.normal(np.where(y, risky, normal), scale)
pd.DataFrame({**account, "month": np.sort(rng.integers(0, 8, N)), "fraud_bool": y}).to_csv(
    "data/toy_account.csv", index=False)

ham = ["are we meeting at {}", "please bring the notes at {}", "I will call you after class {}",
       "your order arrives on day {}", "happy birthday see you {}"]
scam = ["your account is suspended verify your pin at http://v{}.example",
        "you have won a prize claim now at www.win{}.example", "I sent money wrongly please send it back ref {}",
        "urgent confirm your otp code {} to avoid being blocked"]
pd.DataFrame([{"LABEL": "smishing" if f else "ham", "TEXT": rng.choice(scam if f else ham).format(i)}
              for i, f in enumerate((rng.random(1500) < 0.2))]).to_csv("data/toy_sms.csv", index=False)
print("Wrote data/toy_card.csv, data/toy_account.csv, data/toy_sms.csv")
