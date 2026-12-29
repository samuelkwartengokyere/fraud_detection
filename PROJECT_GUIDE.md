# Explainable ML Fraud Detection: Build Guide

## 1. What you need
**Hardware:** a laptop with 8 GB RAM or more (16 GB is more comfortable for the full PaySim file). Google Colab also works.
**Software:** Python 3.10+, VS Code, a browser. SQLite comes with Python.
**Dataset:** PaySim, "Synthetic Financial Datasets For Fraud Detection": https://www.kaggle.com/datasets/ealaxi/paysim1 (free Kaggle account).
About 6.36 million simulated mobile money transactions, about 0.13% fraud.

| Part | Tool |
|---|---|
| Models | Logistic Regression and Decision Tree (baselines), Random Forest, XGBoost |
| Imbalance | none, class weights, undersampling, SMOTE |
| Explanations | SHAP, LIME |
| Web app | Flask, SQLite, HTML/CSS (FraudShield AI console) |

## 2. Files
| File | Purpose |
|---|---|
| `train.py` | Trains and compares all models, saves the best to `model/` |
| `features.py` | Feature preparation used by both training and the app |
| `evaluate_explanations.py` | Fidelity, stability, SHAP/LIME agreement, explanation time |
| `app.py`, `templates/`, `static/` | The web dashboard |
| `explain.py` | SHAP and LIME |
| `make_sample_data.py` | Makes toy data to check that everything runs |

## 3. Run it
```
python -m venv venv
venv\Scripts\activate            # Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
```
Put the Kaggle CSV in `data/` and rename it `paysim.csv`, then:
```
python train.py --data data/paysim.csv
python evaluate_explanations.py
set ADMIN_PASSWORD=choose-a-password      # PowerShell: $env:ADMIN_PASSWORD="..."   Mac/Linux: export ADMIN_PASSWORD=...
python app.py
```
Open http://127.0.0.1:5000. For a demo, upload `model/test_sample.csv`.
For a quick trial first, use `--data data/sample_transactions.csv`. **Never report toy-data results.**

**If you train in Colab:** upload the code and CSV, run `pip install lime`, train, and download the whole `model/` folder into your project.
Your laptop must have the same scikit-learn and XGBoost versions as Colab (`pip install scikit-learn==X.Y.Z xgboost==X.Y.Z`), or the model may not load.

## 4. A point your supervisor may ask about: data leakage
The dataset authors warn that fraudulent transactions are cancelled, so the four balance columns should not be used for fraud detection.
`train.py` therefore compares three feature sets:

| Set | Uses | How to treat it |
|---|---|---|
| `strict` | No balances | Follows the authors' warning |
| `pretransaction` (app default) | Balances before the transaction | A bank would know these, but the warning still covers them in PaySim |
| `all` | Also balances after | Leaky. Show for comparison only |

Report all three and discuss the difference. To deploy the strictest model: `python train.py --data data/paysim.csv --deploy strict`.

## 5. How the method works
- **Split by time:** oldest 70% of hours to train, next 15% to choose model and threshold, latest 15% to test.
- **Sampling:** training keeps all fraud and up to 300,000 legitimate rows. Validation and test are not resampled.
- **Selection:** highest PR-AUC on validation, within the deployed feature set. Threshold: best F1 on validation.
- **Metrics:** precision, recall, F1, PR-AUC, ROC-AUC, false-negative rate. Not accuracy.
- **Explanation tests:** fidelity (does neutralising the top 3 features lower the score more than 3 random ones?), stability, SHAP/LIME agreement, seconds per explanation.

## 6. Objectives mapped to the work
| Objective (from your review) | Where it is done |
|---|---|
| 1. Examine existing techniques | Your literature review |
| 2. Develop and compare models | `train.py`, `model/results.csv` |
| 3. Integrate SHAP and LIME | `explain.py`, transaction page |
| 4. Evaluate performance and explanation quality | `evaluate_explanations.py`, performance page |
| 5. Web dashboard | `app.py` |

## 7. Suggested report chapters
1. Introduction: problem, aim, objectives, scope
2. Literature review
3. Methodology: data, features, split, models, imbalance, explanations, system design (use case, data flow, database diagrams)
4. Implementation and results: comparison tables, screenshots, explanation tests, system test cases
5. Conclusion, limitations, future work

## 8. State these limitations honestly
- PaySim is simulated and is not Ghanaian bank or mobile money data.
- Transactions are scored when submitted or uploaded. There is no live banking or mobile money integration.
- The risk score is not a calibrated probability.
- The login is a single shared password on your own computer. It is not production security.
- The human-centred gap is only addressed if you run a user test, for example 5 to 10 people rating explanation clarity (get ethics approval if your school requires it).

## 9. Before you submit your literature review
- Items 7 to 20 in the comparison table are marked unverified. Find each paper or remove it.
- The text mentions ten core publications, but only six reference links are listed. Fix this.
- Open and read the six listed papers and confirm authors, year, venue and DOI.

## 10. Other fraud types
| Type | Method | Data to download | Save as |
|---|---|---|---|
| Card payment | ML model | https://www.kaggle.com/datasets/kartik2112/fraud-detection (simulated, US) | `data/fraudTrain.csv` |
| Account opening | ML model | Bank Account Fraud (NeurIPS 2022), links at https://github.com/feedzai/bank-account-fraud | `data/Base.csv` |
| Scam SMS | Text model | https://data.mendeley.com/datasets/f45bkkt8pr/1 | `data/sms.csv` (columns LABEL, TEXT) |
| SIM swap | Fixed rules | none | built in |

```
python train_other.py --module card --data data/fraudTrain.csv
python train_other.py --module account --data data/Base.csv
python train_other.py --module sms --data data/sms.csv
```
Restart the app after training. To try it with toy data first: `python make_other_toy_data.py`, then use `data/toy_card.csv`, `data/toy_account.csv`, `data/toy_sms.csv`.

**Limits to state in your report**
- The SIM swap weights are assumptions, not learned or validated. A real system needs data from a mobile operator.
- The card data is simulated US data, the account data is synthetic and from a bank outside this study, and the SMS data is mostly not Ghanaian.
- Extra types widen your topic. Agree the new scope with your supervisor, for example "Explainable fraud detection for digital financial services".
