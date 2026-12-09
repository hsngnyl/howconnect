"""
5.000–10.000 kişilik sentetik sosyal ağ üreterek NetworkXGraphRepository performansını ölçer.
Kullanım:
  cd backend
  .venv/bin/python scripts/benchmark_synthetic_graph.py
"""
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.models.entities import (
    Connection,
    Profile,
    ProfileType,
    RELATIONSHIP_BASE_STRENGTH,
    RelationshipType,
)
from app.repositories.graph_repository import NetworkXGraphRepository


def run_benchmark(num_nodes: int = 5000, avg_degree: int = 8) -> None:
    print(f"Sentetik ağ üretiliyor: {num_nodes} düğüm, ortalama derece ~{avg_degree}...")
    t0 = time.perf_counter()

    rel_types = list(RelationshipType)
    platforms_pool = [["linkedin"], ["instagram"], ["x"], ["linkedin", "instagram"], ["linkedin", "x", "facebook"]]
    cities = ["İstanbul", "Ankara", "İzmir", "Zürih", "San Francisco", "Londra", "Berlin"]
    sectors = ["Yazılım", "Finans", "Enerji", "Üretim", "Akademi", "Sağlık"]

    profiles = []
    for i in range(num_nodes):
        profiles.append(
            Profile(
                id=f"u_{i}",
                full_name=f"Kullanıcı {i}",
                profile_type=ProfileType.REGISTERED if i % 3 == 0 else ProfileType.SHADOW,
                is_verified=(i % 3 == 0),
                is_hidden=False,
                allow_path_visibility=True,
                allow_intro_requests=True,
                blocked_user_ids=[],
                city=cities[i % len(cities)],
                sector=sectors[i % len(sectors)],
            )
        )

    num_edges = (num_nodes * avg_degree) // 2
    seen_pairs = set()
    connections = []
    rng = random.Random(42)

    for _ in range(num_edges):
        u = rng.randrange(num_nodes)
        v = rng.randrange(num_nodes)
        if u == v:
            continue
        pair = (min(u, v), max(u, v))
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        rel = rng.choice(rel_types)
        connections.append(
            Connection(
                source_id=f"u_{pair[0]}",
                target_id=f"u_{pair[1]}",
                relationship_type=rel,
                base_strength=RELATIONSHIP_BASE_STRENGTH[rel],
                platforms=rng.choice(platforms_pool),
            )
        )

    repo = NetworkXGraphRepository()
    t_build_start = time.perf_counter()
    repo.rebuild_from_db(profiles, connections)
    t_build = (time.perf_counter() - t_build_start) * 1000

    # 20 rastgele kaynak-hedef çifti için yol bulma süresi
    t_search_start = time.perf_counter()
    found = 0
    for _ in range(20):
        s = f"u_{rng.randrange(num_nodes)}"
        t = f"u_{rng.randrange(num_nodes)}"
        res = repo.find_paths(s, t, k_alternatives=3)
        if res["reachable"]:
            found += 1
    t_search_avg = ((time.perf_counter() - t_search_start) * 1000) / 20

    total_ms = (time.perf_counter() - t0) * 1000
    print(f"Graf kurulumu ({len(profiles)} düğüm, {len(connections)} kenar): {t_build:.1f} ms")
    print(f"Ortalama yol arama (BFS + Dijkstra + K-Shortest): {t_search_avg:.2f} ms (bulunan: {found}/20)")
    print(f"Toplam süre: {total_ms:.1f} ms")


if __name__ == "__main__":
    run_benchmark(5000, 8)
