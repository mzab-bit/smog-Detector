"""
AQI calculation (proposal section 8).

Uses the US EPA breakpoints (PM2.5 table updated in 2024) and linear interpolation:

    AQI = (I_high - I_low) / (C_high - C_low) * (C - C_low) + I_low

Each pollutant gets its own sub-index; the highest one is the reported AQI.
"""
import math

# (C_low, C_high, I_low, I_high)
BREAKPOINTS = {
    # µg/m³, 24-hour, truncated to 1 decimal
    "pm25": [
        (0.0, 9.0, 0, 50),
        (9.1, 35.4, 51, 100),
        (35.5, 55.4, 101, 150),
        (55.5, 125.4, 151, 200),
        (125.5, 225.4, 201, 300),
        (225.5, 325.4, 301, 500),
    ],
    # µg/m³, 24-hour, truncated to integer
    "pm10": [
        (0, 54, 0, 50),
        (55, 154, 51, 100),
        (155, 254, 101, 150),
        (255, 354, 151, 200),
        (355, 424, 201, 300),
        (425, 604, 301, 500),
    ],
    # ppm, 8-hour, truncated to 1 decimal
    "co": [
        (0.0, 4.4, 0, 50),
        (4.5, 9.4, 51, 100),
        (9.5, 12.4, 101, 150),
        (12.5, 15.4, 151, 200),
        (15.5, 30.4, 201, 300),
        (30.5, 50.4, 301, 500),
    ],
    # ppb, 1-hour, truncated to integer
    "no2": [
        (0, 53, 0, 50),
        (54, 100, 51, 100),
        (101, 360, 101, 150),
        (361, 649, 151, 200),
        (650, 1249, 201, 300),
        (1250, 2049, 301, 500),
    ],
}

DECIMALS = {"pm25": 1, "pm10": 0, "co": 1, "no2": 0}

POLLUTANT_NAMES = {"pm25": "PM2.5", "pm10": "PM10", "co": "CO", "no2": "NO₂"}

# Six levels with colours, short advice and detailed health tips.
LEVELS = [
    {
        "key": "good",
        "name": "Good",
        "min": 0,
        "max": 50,
        "color": "#22c55e",
        "advice": "Safe for everyone.",
        "general": "Air quality is satisfactory. Enjoy outdoor activities.",
        "children": "Normal outdoor play is fine.",
        "asthma": "No special precautions needed.",
        "mask": False,
    },
    {
        "key": "moderate",
        "name": "Moderate",
        "min": 51,
        "max": 100,
        "color": "#eab308",
        "advice": "Sensitive people take care.",
        "general": "Air is acceptable. Unusually sensitive people should reduce long outdoor exertion.",
        "children": "Outdoor play is fine; watch for coughing.",
        "asthma": "Keep your reliever inhaler with you.",
        "mask": False,
    },
    {
        "key": "sensitive",
        "name": "Unhealthy for sensitive groups",
        "min": 101,
        "max": 150,
        "color": "#f97316",
        "advice": "Children and elderly limit outdoor time.",
        "general": "Most people are fine, but reduce long or heavy outdoor exercise.",
        "children": "Shorten outdoor play and avoid sports near busy roads.",
        "asthma": "Limit outdoor activity and follow your asthma action plan.",
        "mask": True,
    },
    {
        "key": "unhealthy",
        "name": "Unhealthy",
        "min": 151,
        "max": 200,
        "color": "#ef4444",
        "advice": "Wear a mask, avoid outdoor exercise.",
        "general": "Everyone may feel effects. Wear an N95 mask outside and avoid outdoor exercise.",
        "children": "Keep children indoors as much as possible; no outdoor sports.",
        "asthma": "Stay indoors, keep windows closed, use an air purifier if you have one.",
        "mask": True,
    },
    {
        "key": "very-unhealthy",
        "name": "Very unhealthy",
        "min": 201,
        "max": 300,
        "color": "#a855f7",
        "advice": "Stay indoors.",
        "general": "Health alert: everyone should stay indoors and keep doors and windows shut.",
        "children": "Children should stay indoors; schools may close.",
        "asthma": "Stay indoors and contact your doctor if symptoms get worse.",
        "mask": True,
    },
    {
        "key": "hazardous",
        "name": "Hazardous",
        "min": 301,
        "max": 500,
        "color": "#881337",
        "advice": "Emergency, do not go out.",
        "general": "Health emergency. Avoid all outdoor activity. Use N95 masks if you must go out.",
        "children": "Keep children indoors in a clean room.",
        "asthma": "Seek medical help immediately if you have breathing difficulty.",
        "mask": True,
    },
]


def _truncate(value, decimals):
    factor = 10 ** decimals
    return math.floor(value * factor) / factor


def sub_index(pollutant, concentration):
    """Return the AQI sub-index for one pollutant, or None if no value."""
    if concentration is None:
        return None
    concentration = max(0.0, float(concentration))
    c = _truncate(concentration, DECIMALS[pollutant])
    table = BREAKPOINTS[pollutant]
    for c_low, c_high, i_low, i_high in table:
        if c_low <= c <= c_high:
            return round((i_high - i_low) / (c_high - c_low) * (c - c_low) + i_low)
    # above the top of the scale
    return 500


def level_for(aqi):
    """Return the level dict for an AQI value."""
    aqi = max(0, int(aqi))
    for level in LEVELS:
        if aqi <= level["max"]:
            return level
    return LEVELS[-1]


def calculate(pm25=None, pm10=None, co=None, no2=None):
    """Calculate the overall AQI. Returns dict with aqi, main pollutant, sub-indices and level."""
    values = {"pm25": pm25, "pm10": pm10, "co": co, "no2": no2}
    subs = {key: sub_index(key, val) for key, val in values.items() if val is not None}
    if not subs:
        return None
    main = max(subs, key=subs.get)
    aqi = subs[main]
    return {
        "aqi": aqi,
        "main_pollutant": main,
        "main_pollutant_name": POLLUTANT_NAMES[main],
        "sub_indices": subs,
        "level": level_for(aqi),
    }


def estimate_aqi(pm25):
    """Backwards-compatible helper used by the simple PM2.5 estimator form."""
    if pm25 is None:
        return None
    value = sub_index("pm25", float(pm25))
    level = level_for(value)
    return {"value": value, "category": level["name"], "level": level}


def concentration_from_index(pollutant, index):
    """Convert an AQI sub-index back to a concentration (AQICN returns indices, not concentrations)."""
    if index is None:
        return None
    index = max(0.0, float(index))
    for c_low, c_high, i_low, i_high in BREAKPOINTS[pollutant]:
        if index <= i_high:
            value = (index - i_low) * (c_high - c_low) / (i_high - i_low) + c_low
            return round(max(value, 0.0), 1)
    return float(BREAKPOINTS[pollutant][-1][1])


def scale_position(aqi):
    """Position (0-100 %) on a meter where each of the six levels has equal width."""
    aqi = max(0, min(500, int(aqi)))
    for index, level in enumerate(LEVELS):
        if aqi <= level["max"]:
            low = 0 if index == 0 else LEVELS[index - 1]["max"]
            fraction = (aqi - low) / (level["max"] - low)
            return round((index + fraction) / len(LEVELS) * 100, 1)
    return 100.0
