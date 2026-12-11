# betaseries_etl.py
import logging
import os
import sys
import time
import hashlib

from getpass import getpass
import psycopg2
import requests
from dotenv import load_dotenv
from psycopg2.extras import Json, execute_values

load_dotenv()
logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

BASE = "https://api.betaseries.com"

MAIN_CAST_SIZE = 8   # nombre d'acteurs gardés par série


def api_get(path, headers, **params):
    """Requester"""
    for attempt in range(3):
        try:
            req = requests.get(BASE + path, headers=headers,
                             params=params, timeout=30)
            req.raise_for_status()
            time.sleep(0.3)               # on reste poli avec l'API
            return req.json()
        except requests.RequestException:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)      # 1 s, 2 s, puis abandon


def extract_show(show_id, headers):
    """Extract data"""
    info_data = api_get("/shows/display", headers=headers, id=show_id)
    if info_data is None:
        print("Missing show info:", show_id)
    info = info_data["show"] if info_data is not None else []
    chars_data = api_get("/shows/characters", headers=headers, id=show_id)
    if chars_data is None:
        print("Missing show characters:", show_id)
    chars = chars_data["characters"] if chars_data is not None else []
    eps_data = api_get("/shows/episodes", headers=headers, id=show_id)
    if eps_data is None:
        print("Missing show episodes:", show_id)
    eps = eps_data["episodes"] if eps_data is not None else []
    return info, chars, eps


def transform_show(info, chars):
    """Show data formattor"""
    genres = info.get("genres") or []
    if isinstance(genres, dict):          # certains formats renvoient un dict
        genres = list(genres.values())
    cast = [{"actor": c.get("actor"), "character": c.get("name")}
            for c in chars if c.get("actor")][:MAIN_CAST_SIZE]
    return (info["id"], info["title"], genres, Json(cast))


def transform_episodes(show_id, eps):
    """Episodes data formattor"""
    rows = []
    for e in eps:
        user = e.get("user") or {}
        rows.append((
            show_id, e["season"], e["episode"], e["id"], e.get("title"),
            e.get("date") or None,        # '' -> NULL
            bool(user.get("seen")), user.get("date") or None,
        ))
    return rows


def load(show_rows, episode_rows):
    """Loder to SQL"""
    sql_shows = """
        INSERT INTO shows (show_id, title, genres, main_cast)
        VALUES %s
        ON CONFLICT (show_id) DO UPDATE SET
            title = EXCLUDED.title, genres = EXCLUDED.genres,
            main_cast = EXCLUDED.main_cast, updated_at = now()
    """
    sql_eps = """
        INSERT INTO episode_tracking
            (show_id, season, episode, episode_id, title,
             air_date, seen, seen_at)
        VALUES %s
        ON CONFLICT (show_id, season, episode) DO UPDATE SET
            episode_id = EXCLUDED.episode_id, title = EXCLUDED.title,
            air_date = EXCLUDED.air_date, seen = EXCLUDED.seen,
            seen_at = EXCLUDED.seen_at, updated_at = now()
    """
    with psycopg2.connect(os.environ["DATABASE_URL"]) as conn:
        execute_values(conn.cursor(), sql_shows, show_rows)
        execute_values(conn.cursor(), sql_eps, episode_rows)


def main():
    login = input("Login BetaSeries : ")
    password = getpass("Mot de passe : ")   # n'apparaît pas à l'écran

    token_req = requests.post("https://api.betaseries.com/members/auth",
        headers={"X-BetaSeries-Key": os.environ["BETASERIES_KEY"],
                "X-BetaSeries-Version": "3.0"},
        data={"login": login,
            "password": hashlib.md5(password.encode()).hexdigest()},
        timeout=30,
    )
    token_req.raise_for_status()
    betaseries_token = token_req.json()["token"]

    headers = {
        "X-BetaSeries-Key": os.environ["BETASERIES_KEY"],
        "X-BetaSeries-Version": "3.0",
        "Authorization": f"Bearer {betaseries_token}",
    }
    my_shows = api_get("/shows/member", headers)["shows"]
    log.info("%d séries dans ma liste", len(my_shows))

    show_rows, episode_rows, failed = [], [], []
    for s in my_shows:
        try:
            info, chars, eps = extract_show(s["id"], headers)
            show_rows.append(transform_show(info, chars))
            episode_rows += transform_episodes(s["id"], eps)
            log.info("%s : %d épisodes", s["title"], len(eps))
        except Exception:
            log.exception("Échec pour %s", s.get("title"))
            failed.append(s.get("title"))

    if show_rows:
        load(show_rows, episode_rows)
        log.info("Chargé : %d séries, %d épisodes",
                 len(show_rows), len(episode_rows))
    if failed:
        log.error("Séries en échec : %s", failed)
        sys.exit(1)


if __name__ == "__main__":
    main()