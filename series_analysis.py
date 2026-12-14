# analyse.py
import os

import matplotlib.pyplot as plt
import psycopg2
from dotenv import load_dotenv

load_dotenv()

WATCHED = """
WITH watched AS (
    SELECT show_id, COUNT(*) FILTER (WHERE seen) AS eps_seen
    FROM episode_tracking
    GROUP BY show_id
    HAVING COUNT(*) FILTER (WHERE seen) > 0
)
"""

GENRES = WATCHED + """
SELECT g.genre, SUM(w.eps_seen)::int
FROM watched w
JOIN shows s ON s.show_id = w.show_id
CROSS JOIN LATERAL unnest(s.genres) AS g(genre)
GROUP BY g.genre ORDER BY 2 DESC LIMIT 10
"""

ACTORS = WATCHED + """
SELECT c->>'actor', COUNT(*)::int
FROM watched w
JOIN shows s ON s.show_id = w.show_id
CROSS JOIN LATERAL jsonb_array_elements(s.main_cast) AS c
WHERE c->>'actor' IS NOT NULL
GROUP BY c->>'actor' ORDER BY 2 DESC, 1 LIMIT 15
"""


def query(sql):
    with psycopg2.connect(os.environ["DATABASE_URL"]) as conn:
        with conn.cursor() as cur:
            cur.execute(sql)
            return cur.fetchall()


def barh(rows, title, xlabel, filename):
    labels = [r[0] for r in rows][::-1]      # inversé : le n°1 en haut
    values = [r[1] for r in rows][::-1]
    fig, ax = plt.subplots(figsize=(9, 6))
    bars = ax.barh(labels, values, color="#4C72B0")
    ax.bar_label(bars, padding=3)
    ax.set_title(title, fontsize=14, fontweight="bold")
    ax.set_xlabel(xlabel)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(filename, dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    barh(query(GENRES), "Mes genres les plus regardés",
         "Épisodes vus", "genres.png")
    barh(query(ACTORS), "Acteurs les plus présents dans mes séries",
         "Nombre de séries regardées", "acteurs.png")
    print("genres.png et acteurs.png générés")