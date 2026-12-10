# etl.py
import os
import requests
import psycopg2
from psycopg2.extras import execute_values
from dotenv import load_dotenv

load_dotenv()


def extract():
    r = requests.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": 48.85, "longitude": 2.35,
            "hourly": "temperature_2m",
            "past_days": 1, "timezone": "UTC",
        },
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["hourly"]


def transform(hourly):
    return [
        ("Paris", t, temp)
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


if __name__ == "__main__":
    rows = transform(extract())
    load(rows)
    print(f"{len(rows)} lignes traitées")
