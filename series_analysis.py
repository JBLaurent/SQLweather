# analyse.py
import os

import matplotlib.pyplot as plt
import psycopg2
from dotenv import load_dotenv
from collections import defaultdict
from itertools import combinations

import networkx as nx
from pyvis.network import Network

load_dotenv()

TOP_N = 30          # nombre d'acteurs affichés
MIN_SERIES = 2  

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

    # un acteur doit apparaître dans au moins N séries

SQL = """
WITH watched AS (
    SELECT show_id, COUNT(*) FILTER (WHERE seen) AS eps_seen
    FROM episode_tracking
    GROUP BY show_id
    HAVING COUNT(*) FILTER (WHERE seen) > 0
)
SELECT c->>'actor', s.show_id, s.title, w.eps_seen::int
FROM watched w
JOIN shows s ON s.show_id = w.show_id
CROSS JOIN LATERAL jsonb_array_elements(s.main_cast) AS c
WHERE c->>'actor' IS NOT NULL
"""


def load_data():
    actor_shows = defaultdict(dict)       # acteur -> {show_id: (titre, épisodes vus)}
    with psycopg2.connect(os.environ["DATABASE_URL"]) as conn:
        with conn.cursor() as cur:
            cur.execute(SQL)
            for actor, show_id, title, eps in cur.fetchall():
                actor_shows[actor][show_id] = (title, eps)
    return actor_shows


def build_graph(actor_shows):
    ranked = sorted(
        (a for a, s in actor_shows.items() if len(s) >= MIN_SERIES),
        key=lambda a: (len(actor_shows[a]),
                       sum(eps for _, eps in actor_shows[a].values())),
        reverse=True,
    )[:TOP_N]

    G = nx.Graph()
    for a in ranked:
        titles = sorted(t for t, _ in actor_shows[a].values())
        G.add_node(
            a, label=a, size=12 + 6 * len(titles),
            title=f"<b>{a}</b><br>{len(titles)} séries :<br>" + "<br>".join(titles),
        )

    for a, b in combinations(ranked, 2):
        shared = set(actor_shows[a]) & set(actor_shows[b])
        if shared:
            names = sorted(actor_shows[a][sid][0] for sid in shared)
            G.add_edge(a, b, value=len(shared), width=1 + 2 * len(shared),
                       title=f"{a} + {b}<br>" + "<br>".join(names))

    G.remove_nodes_from(list(nx.isolates(G)))   # acteurs sans aucun lien

    # communautés -> couleurs
    for i, group in enumerate(nx.community.greedy_modularity_communities(G)):
        for node in group:
            G.nodes[node]["group"] = i
    return G


def export_html(K, filename="reseau_acteurs.html"):
    net = Network(height="800px", width="100%", bgcolor="#ffffff",
                  font_color="#222222", cdn_resources="in_line")
    net.from_nx(K)
    net.force_atlas_2based(gravity=-60, spring_length=140)
    html = net.generate_html(notebook=False)
    with open(filename, "w", encoding="utf-8") as f:   # utf-8 : accents sous Windows
        f.write(html)

def export_png(K, filename="reseau_acteurs.png"):
    pos = nx.spring_layout(K, k=0.9, seed=42)          # seed : rendu reproductible
    sizes = [K.nodes[n]["size"] * 25 for n in K]
    colors = [K.nodes[n]["group"] for n in K]
    widths = [K[u][v]["width"] / 2 for u, v in K.edges]
    fig, ax = plt.subplots(figsize=(12, 9))
    nx.draw_networkx_edges(G, pos, width=widths, alpha=0.35, ax=ax)
    nx.draw_networkx_nodes(G, pos, node_size=sizes, node_color=colors,
                           cmap="tab10", ax=ax)
    nx.draw_networkx_labels(G, pos, font_size=8, ax=ax)
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(filename, dpi=150)

if __name__ == "__main__":
    barh(query(GENRES), "Mes genres les plus regardés",
         "Épisodes vus", "genres.png")
    barh(query(ACTORS), "Acteurs les plus présents dans mes séries",
         "Nombre de séries regardées", "acteurs.png")
    print("genres.png et acteurs.png générés")
    G = build_graph(load_data())
    print(f"{G.number_of_nodes()} acteurs, {G.number_of_edges()} liens")
    export_html(G)
    print("reseau_acteurs.html généré : ouvre-le dans ton navigateur")
    