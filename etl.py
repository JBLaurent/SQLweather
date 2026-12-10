# etl.py
import logging
import os
import sys

import psycopg2
import requests
from dotenv import load_dotenv
from psycopg2.extras import execute_values

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger(__name__)

# Nom de la ville -> (latitude, longitude)
CITIES = {
    "Paris": (48.85, 2.35),
    "Lyon": (45.76, 4.84),
    "Marseille": (43.30, 5.37),
    "Lille": (50.63, 3.06),
    "Toulouse": (43.60, 1.44),
}

def extract(lat, lon):
    """Extraction de données"""
    r = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": lat, "longitude": lon,
            "hourly": "temperature_2m",
            "past_days": 1, "timezone": "UTC",
        },
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["hourly"]


def transform(city, hourly):
    """Formate la ligne, vide la ligne si valeur manquante"""
    return [
        (city, t, temp)
        for t, temp in zip(hourly["time"], hourly["temperature_2m"])
        if temp is not None          # on écarte les valeurs manquantes
    ]


def load(rows):
    sql = """
        INSERT INTO weather (city, ts, temperature_c)
        VALUES %s
        ON CONFLICT (city, ts) DO NOTHING
    """
    with psycopg2.connect(os.environ["DATABASE_URL"]) as conn:
        with conn.cursor() as cur:
            execute_values(cur, sql, rows)

def main():
    all_rows = []
    failed = []

    for city, (lat, lon) in CITIES.items():
        try:
            rows = transform(city, extract(lat, lon))
            all_rows.extend(rows)
            log.info("%s : %d lignes extraites", city, len(rows))
        except Exception:
            log.exception("%s : échec de l'extraction", city)
            failed.append(city)

    if all_rows:
        load(all_rows)
        log.info("%d lignes envoyées à la base", len(all_rows))

    if failed:
        log.error("Villes en échec : %s", ", ".join(failed))
        sys.exit(1)

if __name__ == "__main__":
    main()
