# ML & health scoring
## Health indicator (RULE_BASED_V1, not ML)
score = 100 − Σ penalties. Temperature: 0 below `temp_warn`, linear to 30 at `temp_critical`, +10 beyond; Loading: 0 up to 80 %, linear to 25 at `loading_critical`; Current imbalance (max deviation from mean ÷ mean): 0 up to 5 %, linear to 15 at `imbalance_critical`; Voltage deviation from nominal: 0 up to 5 %, linear to 15 at `voltage_dev_critical`; Oil LOW (or < 20 %): 15. ≥80 Healthy, 50–79 Warning, <50 Critical. **Thresholds in `core/config.py` are placeholders; set them from transformer/sensor specifications** (per transformer via PUT /transformers/{code}).
## Failure-risk model
1. Fill `backend/app/ml/schema.json` from the official data dictionary (`configured: true`). Until then validation/training refuse to run.
2. Upload + validate + import via Data Management, or train directly: `python -m app.ml.train --csv ../private_data/<file>.csv`.
3. Candidates: majority baseline, logistic regression, random forest, XGBoost (binary, if installed). Selected on the validation split; the test split is used once, for the selected model. Group split (unseen transformers) by default; `chronological` optional.
4. Metrics stored: precision, recall, F1, PR-AUC (binary), confusion matrix. Training accuracy is never reported.
5. Status: TRAINED after training. **VALIDATED only by explicit human promotion** (`--promote <version>`), refused if the test split has fewer than `min_test_positives` positives. Only a VALIDATED, active model produces PREDICTED results.
6. Probability is exposed only if the model is flagged calibrated (calibration is not implemented, so it is never shown). Prediction horizon is shown only if set in the schema for a model trained for that horizon. "Contributing parameters" are global feature importances, labelled as such.
7. Live ESP32 data is never fed to the model: inference uses only `historical_transformer_records` (HACKATHON_DATASET).
