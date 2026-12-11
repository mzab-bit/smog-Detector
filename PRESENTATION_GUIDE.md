# How to present Smog Detector in two subjects

Same project, but each subject looks at it from a different angle.

---

## 1. AI subject — "We solved a problem with machine learning"

**Problem:** Lahore has dangerous smog every winter (Oct–Jan). People need a simple estimate of how bad the day's PM2.5 level is.

**Show these steps (slides or live):**

1. **Dataset** — Lahore PM2.5 readings, grouped by day.
2. **Features (6):** min, max, Q1, Q3, standard deviation, count of readings in the day.
   **Target:** the day's PM2.5 level.
3. **Preprocessing:** `StandardScaler` → z = (x − mean) / std.
4. **Model:** `LinearRegression` → y = b + Σ wᵢ·zᵢ (intercept b = 81.86).
5. **Saved model:** `joblib.dump({"scaler": ..., "model": ...}, "lahore_smog_regression_model.pkl")`.
6. **Interpretation:** open `/predict/` → "Feature weights". Q3 (~62%) and Q1 (~25%) matter most — the middle of the day's readings decides the daily level; min and count barely matter.
7. **Post-processing:** predicted PM2.5 → US EPA AQI → one of six levels → health advice.
8. **Live demo:** `/predict/` → click **Lahore** (auto-fills from the last 24 h) → **Predict**. Then "Use example values".
   Point out "Measured 24-hour average" next to the prediction — compare prediction with real data.
9. **Deployment:** the model is used inside a website and as an API (`/api/predict/`).

**Likely viva questions:**
* *Why linear regression?* Simple, fast, explainable; features are strongly linear with the target.
* *Why scale features?* Different ranges (count ≈ 24, max ≈ 300); scaling makes coefficients comparable.
* *Limitations:* trained only on Lahore; it estimates today's level from today's readings, it is not a multi-day forecast. Future work: LSTM / Random Forest forecasting with weather data.

Files to show: `mysite/ml/lahore_smog_regression_model.pkl`, `myapp/ml.py`, `/predict/` page.

---

## 2. Web Engineering subject — "We built a complete web system"

Follow your proposal sections:

| Proposal item | Show |
|---|---|
| Three-tier architecture | `/service/` page diagram: templates (presentation) → views/services (application) → SQLite via ORM (data) |
| Dashboard + auto-refresh | `/` — JavaScript calls `/api/cities/<city>/latest/` every 60 s |
| AQI colour meter | gauge + six-colour bar made with pure CSS (`conic-gradient`, grid) |
| Charts & history | `/history/` — 24 h / 7 d / 30 d |
| Health advice | `/health/` |
| Smog alerts | banner on dashboard when AQI ≥ city limit; email from `/account/` (printed in terminal) |
| City comparison | `/compare/` |
| Map view | `/map/` (Leaflet) |
| User accounts | sign up → log in → favourite a city → set alert |
| Admin panel | `/admin/` — change a city's alert limit, view readings, alert logs, predictions, contact messages |
| REST API | open `/api/cities/` and `/api/predict/?...` in the browser (or Postman) |
| Database design | `myapp/models.py`: users, cities, readings, favourites, alerts (+ logs, predictions) |
| Security | hashed passwords (PBKDF2), CSRF tokens, ORM (no raw SQL → no SQL injection), form validation, login-required pages |
| Responsive | resize the browser / open on phone — menu becomes a hamburger |
| Testing | run `python manage.py test` live — 20 tests pass (unit, integration, system) |
| Reliability | if the API fails the last saved reading is shown with a warning |

**Demo order (≈5 min):** Dashboard → switch city → History 30 days → Compare → Map → Sign up & set alert → Admin panel → API JSON → run tests.

**Be ready to explain the tech change:** the proposal says Java/JSP; you used Django because the AI model is Python. Mapping: Servlet → view, JSP → template, JDBC → ORM, JFreeChart → Chart.js, Jakarta Mail → Django mail, JUnit → Django tests.

---

## Team split (from the proposal)

* **Zubair (106):** backend + REST API — `views.py`, `services.py`, `/api/`
* **Abdul Rehman (117):** design, dashboard, charts — templates + `site.css`
* **Ahsan (086):** database, authentication, alerts — `models.py`, login/signup, `check_alerts`
* **Hussnain (105):** data integration, testing, docs — AQICN/demo data, `tests.py`, README
