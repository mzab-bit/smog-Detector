"""
AI part of the project: loads the trained model (.pkl) and makes predictions.

The .pkl file was created in the AI course. It is a dictionary with two objects:
    {"scaler": StandardScaler, "model": LinearRegression}

Input features (statistics of one day's PM2.5 readings):
    min, max, q1, q3, stdev, count
Output:
    predicted daily PM2.5 level (µg/m³), which is then converted to AQI.
"""
import json
import statistics
import warnings
from functools import lru_cache

from django.conf import settings

from . import aqi as aqi_engine

FEATURES = ["min", "max", "q1", "q3", "stdev", "count"]

FEATURE_LABELS = {
    "min": "Minimum PM2.5",
    "max": "Maximum PM2.5",
    "q1": "Q1 (25th percentile)",
    "q3": "Q3 (75th percentile)",
    "stdev": "Standard deviation",
    "count": "Number of readings",
}

FEATURE_HELP = {
    "min": "Lowest PM2.5 reading of the day (µg/m³)",
    "max": "Highest PM2.5 reading of the day (µg/m³)",
    "q1": "25% of readings are below this value",
    "q3": "75% of readings are below this value",
    "stdev": "How much the readings vary during the day",
    "count": "How many readings were taken (usually 24 hourly)",
}


class ModelNotAvailable(Exception):
    pass


PARAMS_PATH_NAME = "model_params.json"


@lru_cache(maxsize=1)
def load_model():
    """
    Load the trained model once and keep it in memory.

    Normally the .pkl file is loaded with joblib (scikit-learn). If scikit-learn
    cannot run on this computer (for example Windows blocks its DLL files), the
    same learned numbers are read from ml/model_params.json, which was exported
    from the .pkl. Both give exactly the same predictions.

    Returns a dict: engine, scaler, model (or None), and the learned parameters.
    """
    path = settings.ML_MODEL_PATH
    try:
        import joblib

        with warnings.catch_warnings():
            # The model was trained with a slightly different scikit-learn version.
            warnings.simplefilter("ignore")
            bundle = joblib.load(path)
        scaler, model = bundle["scaler"], bundle["model"]
        return {
            "engine": "scikit-learn (.pkl)",
            "scaler": scaler,
            "model": model,
            "algorithm": type(model).__name__,
            "preprocessing": type(scaler).__name__,
            "mean": [float(x) for x in scaler.mean_],
            "scale": [float(x) for x in scaler.scale_],
            "coef": [float(x) for x in model.coef_],
            "intercept": float(model.intercept_),
        }
    except Exception:
        params_path = path.parent / PARAMS_PATH_NAME
        if not params_path.exists():
            raise ModelNotAvailable(f"Model could not be loaded: {path}")
        with open(params_path, encoding="utf-8") as fh:
            params = json.load(fh)
        params.update(engine="saved model parameters (.json)", scaler=None, model=None)
        return params


def model_info():
    """Details about the trained model for the 'How the AI works' section."""
    params = load_model()
    coefs = params["coef"]
    total = sum(abs(c) for c in coefs) or 1
    return {
        "algorithm": params["algorithm"],
        "preprocessing": params["preprocessing"],
        "engine": params["engine"],
        "intercept": round(params["intercept"], 2),
        "features": [
            {
                "name": name,
                "label": FEATURE_LABELS[name],
                "coef": round(coef, 3),
                "importance": round(abs(coef) / total * 100, 1),
                "mean": round(mean, 2),
                "scale": round(scale, 2),
            }
            for name, coef, mean, scale in zip(FEATURES, coefs, params["mean"], params["scale"])
        ],
    }


def validate(values):
    """Check the input features. Returns a list of error messages."""
    errors = []
    for name in FEATURES:
        if values.get(name) is None:
            errors.append(f"{FEATURE_LABELS[name]} is required.")
        elif values[name] < 0:
            errors.append(f"{FEATURE_LABELS[name]} cannot be negative.")
    if errors:
        return errors
    if values["count"] < 1 or values["count"] != int(values["count"]):
        errors.append("Number of readings must be a whole number of at least 1.")
    if not (values["min"] <= values["q1"] <= values["q3"] <= values["max"]):
        errors.append("Values must satisfy: Minimum ≤ Q1 ≤ Q3 ≤ Maximum.")
    return errors


def predict(values):
    """Predict daily PM2.5 from the six features and convert it to AQI."""
    params = load_model()
    x = [float(values[name]) for name in FEATURES]
    if params["model"] is not None:
        import pandas as pd

        frame = pd.DataFrame([x], columns=FEATURES)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            pm25 = float(params["model"].predict(params["scaler"].transform(frame))[0])
    else:
        # same maths as StandardScaler + LinearRegression
        z = [(xi - m) / sd for xi, m, sd in zip(x, params["mean"], params["scale"])]
        pm25 = params["intercept"] + sum(w * zi for w, zi in zip(params["coef"], z))
    pm25 = max(pm25, 0.0)
    aqi_value = aqi_engine.sub_index("pm25", pm25)
    level = aqi_engine.level_for(aqi_value)
    return {"pm25": round(pm25, 1), "aqi": aqi_value, "level": level}


def features_from_values(pm25_values):
    """Build the six model features from a list of PM2.5 readings (e.g. the last 24 hours)."""
    values = sorted(float(v) for v in pm25_values if v is not None)
    if len(values) < 2:
        return None
    q1, _median, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return {
        "min": round(values[0], 1),
        "max": round(values[-1], 1),
        "q1": round(q1, 1),
        "q3": round(q3, 1),
        "stdev": round(statistics.stdev(values), 1),
        "count": len(values),
    }