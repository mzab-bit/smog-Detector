# Smog Detector — Web-Based Smog & Air Quality Monitoring System

One project, two subjects:

* **Artificial Intelligence** — the trained smog model (`mysite/ml/lahore_smog_regression_model.pkl`, StandardScaler + LinearRegression) predicts the daily PM2.5 level.
* **Web Engineering** — the Django website around it: dashboard, charts, alerts, accounts, admin panel, REST API, database.

## How to run

```bash
cd smog_detector
python -m venv venv
venv\Scripts\activate          # Windows   (Linux/Mac: source venv/bin/activate)
pip install -r requirements.txt

cd mysite
python manage.py migrate        # already done in the included db.sqlite3, safe to run again
python manage.py seed_data      # 5 cities + 30 days of hourly readings (already included)
python manage.py runserver
```

Open http://127.0.0.1:8000/

* Admin panel: http://127.0.0.1:8000/admin/ — your existing superuser (`malikahsan`) still works.
  To make a new one: `python manage.py createsuperuser`
* Run the tests: `python manage.py test` (20 tests)

## Pages

| URL | Feature (proposal section 5) |
|---|---|
| `/` | Dashboard: AQI gauge, six-colour meter, pollutants, weather, 24 h chart, AI estimate, health advice, city ranking, smog alert banner, auto-refresh |
| `/history/` | Charts and history: 24 hours, 7 days, 30 days (line + bar) |
| `/compare/` | City comparison |
| `/map/` | Map of Pakistan with clickable coloured markers (needs internet for map tiles) |
| `/predict/` | **AI predictor** using the `.pkl` model + "How the AI model works" |
| `/health/` | Health advice for all six levels + AQI formula |
| `/account/` | Favourite cities and email alert settings (login required) |
| `/signup/`, `/login/` | User accounts |
| `/service/` | About the project, architecture, team |
| `/contact/` | Contact form (messages saved, read in admin) |
| `/admin/` | Admin panel: cities, alert limits, readings, users, alerts, logs, predictions, messages |

## REST API (JSON)

| Endpoint | Returns |
|---|---|
| `/api/` | list of endpoints |
| `/api/cities/` | all cities with latest reading |
| `/api/cities/lahore/latest/` | latest reading for a city |
| `/api/cities/lahore/history/?range=24h` | history (`24h`, `7d`, `30d`) |
| `/api/levels/` | the six AQI levels and advice |
| `/api/predict/?min=60&max=260&q1=110&q3=190&stdev=55&count=24` | AI prediction (GET, or POST JSON) |

## Data: demo vs live

Without an API key the site generates **realistic demo readings** (labelled "Demo data" on the site) so it always works in class.
For live data, get a free token from https://aqicn.org/data-platform/token/ and set it before running:

```bash
set AQICN_TOKEN=your_token        # Windows   (Linux/Mac: export AQICN_TOKEN=your_token)
python manage.py fetch_readings   # schedule hourly with Task Scheduler / cron
```

If the API fails, the last saved reading is shown with its time.

## Email alerts

Users set a city and AQI limit on `/account/`. When the AQI reaches the limit an email is sent (max once per 6 hours).
In development emails are printed in the terminal (`EMAIL_BACKEND` console). For real email, set SMTP settings in `mysite/settings.py`.

## Project structure

```
mysite/
├── ml/lahore_smog_regression_model.pkl   ← AI model (from the AI course)
├── mysite/settings.py, urls.py
└── myapp/
    ├── aqi.py        AQI calculation (EPA breakpoints, 6 levels, health advice)
    ├── ml.py         loads the .pkl model and makes predictions
    ├── services.py   collect → process → store → alert (AQICN API + demo data)
    ├── models.py     City, Reading, Favourite, Alert, AlertLog, Prediction, ContactMessage (+ old models)
    ├── views.py      pages + REST API
    ├── forms.py, admin.py, tests.py
    ├── management/commands/seed_data.py, fetch_readings.py
    ├── templates/    HTML pages
    └── static/       CSS, Chart.js, Leaflet, fonts (all local — works offline except map tiles)
```

## Note about the proposal

The proposal lists Java/JSP/MySQL. This build uses **Python + Django + SQLite** because the AI model is a Python `.pkl` file and it can only be loaded natively in Python. Each proposal technology has a Django equivalent: Servlets → Django views, JSP → Django templates, JDBC/MySQL → Django ORM (switch to MySQL by changing `DATABASES`), JFreeChart → Chart.js, Jakarta Mail → `django.core.mail`, HttpSession + PBKDF2 → Django sessions + PBKDF2 password hashing, JUnit → Django `TestCase`.
