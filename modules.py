"""The extra fraud types: card payments, account opening, scam SMS and SIM swap."""
import re

import numpy as np
import pandas as pd

import features

CATEGORIES = ["misc_net", "grocery_pos", "entertainment", "gas_transport", "misc_pos", "grocery_net",
              "shopping_net", "shopping_pos", "food_dining", "personal_care", "health_fitness",
              "travel", "kids_pets", "home"]

YESNO = [(0, "No"), (1, "Yes")]

# Form fields: (name, label, options or None, normal example, suspicious example)
CARD_FIELDS = [
    ("amt", "Amount (USD)", None, 42.5, 980),
    ("category", "Merchant category", [(c, c.replace("_", " ").title()) for c in CATEGORIES],
     "grocery_pos", "shopping_net"),
    ("hour", "Hour of day (0-23)", None, 13, 23),
    ("weekday", "Day of week (0 = Monday)", None, 2, 5),
    ("age", "Cardholder age", None, 35, 62),
    ("distance_km", "Home to merchant distance (km)", None, 12, 95),
    ("city_pop", "Population of home city", None, 50000, 1500),
]
ACCOUNT_FIELDS = [
    ("income", "Income level (0 to 1)", None, 0.5, 0.9),
    ("name_email_similarity", "Name and email similarity (0 to 1)", None, 0.85, 0.08),
    ("customer_age", "Applicant age", None, 30, 50),
    ("days_since_request", "Days since application started", None, 0.02, 0.01),
    ("intended_balcon_amount", "Intended first transfer", None, 40, -1),
    ("velocity_6h", "Applications in the last 6 hours (rate)", None, 3000, 9000),
    ("credit_risk_score", "Credit risk score", None, 110, 260),
    ("email_is_free", "Free email provider", YESNO, 0, 1),
    ("phone_home_valid", "Home phone is valid", YESNO, 1, 0),
    ("phone_mobile_valid", "Mobile phone is valid", YESNO, 1, 0),
    ("bank_months_count", "Months with previous bank (-1 = none)", None, 24, -1),
    ("has_other_cards", "Has other cards with us", YESNO, 1, 0),
    ("foreign_request", "Applied from abroad", YESNO, 0, 1),
    ("session_length_in_minutes", "Minutes spent on the form", None, 8, 1.5),
    ("device_distinct_emails_8w", "Emails used on this device (8 weeks)", None, 1, 2),
    ("keep_alive_session", "Stayed signed in", YESNO, 1, 0),
]
SIM_FIELDS = [
    ("hours_since_swap", "Hours since the SIM was replaced", None, 2000, 3),
    ("new_device", "Signing in from a new phone", YESNO, 0, 1),
    ("pin_reset", "PIN reset in the last 24 hours", YESNO, 0, 1),
    ("failed_pins", "Wrong PIN attempts today", None, 0, 3),
    ("amount", "Amount being sent", None, 100, 4800),
    ("balance", "Wallet balance", None, 1500, 5000),
    ("new_recipient", "First payment to this recipient", YESNO, 0, 1),
]
FIELDS = {"card": CARD_FIELDS, "account": ACCOUNT_FIELDS, "sim": SIM_FIELDS,
          "sms": [("text", "Message", None,
                   "Are we still meeting at 4pm? I will bring the notes.",
                   "Your account is suspended. Verify your PIN now at http://secure-verify.example to avoid charges.")]}

TITLES = {"card": "Card payment", "account": "New account application",
          "sms": "SMS message", "sim": "SIM swap takeover"}

features.LABELS.update({name: label for spec in (CARD_FIELDS, ACCOUNT_FIELDS) for name, label, *_ in spec})
features.LABELS.update({"log_amt": "Amount (log scale)",
                        **{f"category_{c}": f"Category is {c.replace('_', ' ')}" for c in CATEGORIES}})


def prepare_card(df):
    """Turn the Sparkov dataset columns into the simple columns the form also uses."""
    when = pd.to_datetime(df["trans_date_trans_time"])
    lat1, lon1, lat2, lon2 = (np.radians(df[c].astype(float))
                              for c in ["lat", "long", "merch_lat", "merch_long"])
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return pd.DataFrame({
        "amt": df["amt"], "category": df["category"], "hour": when.dt.hour,
        "weekday": when.dt.weekday, "age": (when - pd.to_datetime(df["dob"])).dt.days // 365,
        "distance_km": 12742 * np.arcsin(np.sqrt(a)), "city_pop": df["city_pop"],
        "order": when, "label": df["is_fraud"]})


def prepare_account(df):
    out = df[[f[0] for f in ACCOUNT_FIELDS]].copy()
    out["order"], out["label"] = df["month"], df["fraud_bool"]
    return out


def build(kind, df):
    if kind == "card":
        X = df[["amt", "hour", "weekday", "age", "distance_km", "city_pop"]].astype(float)
        X.insert(1, "log_amt", np.log1p(X["amt"]))
        for c in CATEGORIES:
            X[f"category_{c}"] = (df["category"] == c).astype(float)
        return X
    return df[[f[0] for f in ACCOUNT_FIELDS]].astype(float)


# ---- SIM swap: transparent rules, no training data. Weights are assumptions to discuss. ----
def sim_swap(v):
    rules = [
        (v["hours_since_swap"] <= 24, 35, "SIM was replaced within the last 24 hours"),
        (24 < v["hours_since_swap"] <= 72, 20, "SIM was replaced within the last 3 days"),
        (v["new_device"] == 1, 20, "Signing in from a new phone"),
        (v["pin_reset"] == 1, 15, "PIN was just reset"),
        (v["failed_pins"] >= 3, 10, "Several wrong PIN attempts"),
        (v["balance"] > 0 and v["amount"] >= 0.8 * v["balance"], 15, "Sending 80% or more of the balance"),
        (v["new_recipient"] == 1, 10, "Recipient has never been paid before"),
    ]
    hits = [(text, points / 100) for hit, points, text in rules if hit]
    return min(sum(p for _, p in hits), 1.0), hits


# ---- SMS warning signs shown next to the model's words ----
def sms_signs(text):
    checks = [(r"https?://|www\.|bit\.ly", "Contains a link"),
              (r"\b(pin|otp|password|code)\b", "Mentions a PIN, password or code"),
              (r"\b(urgent|immediately|suspended|blocked|expires?)\b", "Uses pressure or urgency"),
              (r"\b(won|winner|prize|promo|reward)\b", "Promises a prize or reward"),
              (r"\b(wrong(ly)?|reverse|refund|send (it )?back)\b", "Asks about reversing or returning money")]
    return [label for pattern, label in checks if re.search(pattern, text, re.I)]
