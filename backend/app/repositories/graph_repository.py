from abc import ABC, abstractmethod
from typing import Any, Optional
import networkx as nx

from app.models.entities import Connection, Profile, RELATIONSHIP_BASE_STRENGTH, RelationshipType


class GraphRepository(ABC):
    """
    Soyut Graf Veritabanı Arayüzü.
    Yerel MVP'de NetworkX ile çalışır; canlı ortamda Neo4j (Cypher) implementasyonu
    doğrudan bu arayüzü uygulayarak tak-çalıştır şeklinde değiştirilebilir.
    """

    @abstractmethod
    def rebuild_from_db(self, profiles: list[Profile], connections: list[Connection]) -> None:
        pass

    @abstractmethod
    def upsert_node(self, profile: Profile) -> None:
        pass

    @abstractmethod
    def remove_node(self, node_id: str) -> None:
        pass

    @abstractmethod
    def upsert_edge(self, connection: Connection) -> None:
        pass

    @abstractmethod
    def get_mutual_friends_count(self, node_a: str, node_b: str) -> int:
        pass

    @abstractmethod
    def compute_warmth_score(self, node_a: str, node_b: str) -> float:
        pass

    @abstractmethod
    def find_paths(
        self,
        viewer_id: str,
        target_id: str,
        k_alternatives: int = 4,
    ) -> dict[str, Any]:
        pass

    @abstractmethod
    def get_ego_network(self, viewer_id: str, depth: int = 2, max_nodes: int = 80) -> dict[str, Any]:
        pass


class NetworkXGraphRepository(GraphRepository):
    """
    Bellek içi NetworkX graf motoru.
    10.000+ düğümde milisaniyeler içinde BFS, Dijkstra ve Yen's K-Shortest Paths hesaplar.
    """

    def __init__(self) -> None:
        self.graph = nx.Graph()

    def rebuild_from_db(self, profiles: list[Profile], connections: list[Connection]) -> None:
        self.graph.clear()
        for p in profiles:
            self.upsert_node(p)
        for c in connections:
            self.upsert_edge(c)
        self._refresh_all_edge_weights()

    def upsert_node(self, profile: Profile) -> None:
        self.graph.add_node(
            profile.id,
            id=profile.id,
            full_name=profile.full_name,
            profile_type=profile.profile_type.value if hasattr(profile.profile_type, "value") else profile.profile_type,
            is_verified=profile.is_verified,
            is_hidden=profile.is_hidden,
            allow_path_visibility=profile.allow_path_visibility,
            allow_intro_requests=profile.allow_intro_requests,
            blocked_user_ids=list(profile.blocked_user_ids or []),
            city=profile.city,
            country=profile.country,
            avatar_url=getattr(profile, "avatar_url", None),
            sector=profile.sector,
            company=profile.company,
            job_title=profile.job_title,
            university=profile.university,
            is_notable=profile.is_notable,
        )

    def remove_node(self, node_id: str) -> None:
        if self.graph.has_node(node_id):
            self.graph.remove_node(node_id)

    def upsert_edge(self, connection: Connection) -> None:
        if not self.graph.has_node(connection.source_id) or not self.graph.has_node(connection.target_id):
            return
        rel_val = (
            connection.relationship_type.value
            if hasattr(connection.relationship_type, "value")
            else str(connection.relationship_type)
        )
        base_strength = connection.base_strength or RELATIONSHIP_BASE_STRENGTH.get(
            RelationshipType(rel_val), 40
        )
        platforms = list(dict.fromkeys(connection.platforms or ["manual"]))

        if self.graph.has_edge(connection.source_id, connection.target_id):
            existing = self.graph[connection.source_id][connection.target_id]
            merged_platforms = list(dict.fromkeys(existing.get("platforms", []) + platforms))
            if base_strength < existing.get("base_strength", 0):
                base_strength = existing["base_strength"]
                rel_val = existing["relationship_type"]
            platforms = merged_platforms

        self.graph.add_edge(
            connection.source_id,
            connection.target_id,
            relationship_type=rel_val,
            platforms=platforms,
            base_strength=base_strength,
            mutual_friends_count=0,
            warmth_score=float(base_strength),
            cost=1000.0 / max(1.0, float(base_strength)),
        )
        self._refresh_edge_weight(connection.source_id, connection.target_id)

    def _refresh_all_edge_weights(self) -> None:
        for u, v in list(self.graph.edges()):
            self._refresh_edge_weight(u, v)

    def _refresh_edge_weight(self, u: str, v: str) -> None:
        if not self.graph.has_edge(u, v):
            return
        data = self.graph[u][v]
        mutual = self.get_mutual_friends_count(u, v)
        extra_platforms = max(0, len(data.get("platforms", [])) - 1)
        platform_bonus = extra_platforms * 10
        mutual_bonus = min(25, mutual * 4)
        warmth = min(135.0, float(data.get("base_strength", 40) + platform_bonus + mutual_bonus))
        data["mutual_friends_count"] = mutual
        data["warmth_score"] = round(warmth, 1)
        # En sıcak yolu bulmak için kenar maliyeti sıcaklık skorunun tersidir
        data["cost"] = round(1000.0 / max(1.0, warmth), 4)

    def get_mutual_friends_count(self, node_a: str, node_b: str) -> int:
        if not (self.graph.has_node(node_a) and self.graph.has_node(node_b)):
            return 0
        neighbors_a = set(self.graph.neighbors(node_a))
        neighbors_b = set(self.graph.neighbors(node_b))
        neighbors_a.discard(node_b)
        neighbors_b.discard(node_a)
        return len(neighbors_a & neighbors_b)

    def compute_warmth_score(self, node_a: str, node_b: str) -> float:
        if not self.graph.has_edge(node_a, node_b):
            return 0.0
        self._refresh_edge_weight(node_a, node_b)
        return float(self.graph[node_a][node_b]["warmth_score"])

    def _build_privacy_subgraph(self, viewer_id: str, target_id: Optional[str] = None) -> nx.Graph:
        allowed_nodes = []
        for node_id, attrs in self.graph.nodes(data=True):
            if node_id == viewer_id:
                allowed_nodes.append(node_id)
                continue
            if attrs.get("is_hidden", False):
                continue
            if viewer_id in (attrs.get("blocked_user_ids") or []):
                continue
            if node_id != target_id and not attrs.get("allow_path_visibility", True):
                continue
            allowed_nodes.append(node_id)
        return self.graph.subgraph(allowed_nodes)

    def _summarize_path(self, sub: nx.Graph, node_ids: list[str], label: str, is_warmest: bool = False) -> dict[str, Any]:
        edges = []
        warmths = []
        for idx in range(len(node_ids) - 1):
            u, v = node_ids[idx], node_ids[idx + 1]
            self._refresh_edge_weight(u, v)
            e = sub[u][v]
            w = float(e["warmth_score"])
            warmths.append(w)
            edges.append(
                {
                    "source_id": u,
                    "target_id": v,
                    "relationship_type": e["relationship_type"],
                    "platforms": e["platforms"],
                    "base_strength": e["base_strength"],
                    "mutual_friends_count": e["mutual_friends_count"],
                    "warmth_score": w,
                }
            )
        total_w = round(sum(warmths), 1)
        avg_w = round(total_w / len(warmths), 1) if warmths else 0.0
        bottleneck_w = round(min(warmths), 1) if warmths else 0.0
        return {
            "label": label,
            "is_recommended_warmest": is_warmest,
            "hop_count": len(node_ids) - 1,
            "total_warmth": total_w,
            "avg_warmth": avg_w,
            "bottleneck_warmth": bottleneck_w,
            "node_ids": node_ids,
            "edges": edges,
        }

    def find_paths(
        self,
        viewer_id: str,
        target_id: str,
        k_alternatives: int = 4,
    ) -> dict[str, Any]:
        if not self.graph.has_node(viewer_id) or not self.graph.has_node(target_id):
            return {"reachable": False, "reason": "Kullanıcı graf üzerinde bulunamadı.", "paths": []}

        if viewer_id == target_id:
            return {"reachable": False, "reason": "Kendi profilinize yol arayamazsınız.", "paths": []}

        target_attrs = self.graph.nodes[target_id]
        if target_attrs.get("is_hidden", False):
            return {"reachable": False, "reason": "Bu kullanıcı gizlilik ayarları nedeniyle haritada görünmüyor.", "paths": []}
        if viewer_id in (target_attrs.get("blocked_user_ids") or []):
            return {"reachable": False, "reason": "Bu kullanıcıya erişim izniniz bulunmuyor.", "paths": []}

        sub = self._build_privacy_subgraph(viewer_id, target_id=target_id)
        if not sub.has_node(target_id) or not nx.has_path(sub, viewer_id, target_id):
            return {"reachable": False, "reason": "Gizlilik kuralları dahilinde bağlantı yolu bulunamadı.", "paths": []}

        # 1. En Kısa Yol (BFS)
        bfs_path = nx.shortest_path(sub, source=viewer_id, target=target_id)

        # 2. En Sıcak / En Güçlü Yol (Ağırlıklı Dijkstra)
        warmest_path = nx.dijkstra_path(sub, source=viewer_id, target=target_id, weight="cost")

        # 3. Yen's K-Shortest Paths (Alternatif Yollar)
        seen_tuples: set[tuple[str, ...]] = set()
        results: list[dict[str, Any]] = []

        # Önerilen En Sıcak Yol önce eklenir
        warmest_tuple = tuple(warmest_path)
        seen_tuples.add(warmest_tuple)
        results.append(self._summarize_path(sub, warmest_path, "Önerilen En Sıcak Yol", is_warmest=True))

        bfs_tuple = tuple(bfs_path)
        if bfs_tuple not in seen_tuples:
            seen_tuples.add(bfs_tuple)
            results.append(self._summarize_path(sub, bfs_path, "En Kısa Yol (Minimum Adım)", is_warmest=False))

        try:
            gen = nx.shortest_simple_paths(sub, source=viewer_id, target=target_id, weight="cost")
            for candidate in gen:
                if len(candidate) - 1 > 6:
                    continue
                t = tuple(candidate)
                if t not in seen_tuples:
                    seen_tuples.add(t)
                    results.append(
                        self._summarize_path(sub, candidate, f"Alternatif Rota #{len(results)}", is_warmest=False)
                    )
                if len(results) >= k_alternatives + 1:
                    break
        except nx.NetworkXNoPath:
            pass

        return {"reachable": True, "reason": None, "paths": results}

    def get_ego_network(self, viewer_id: str, depth: int = 2, max_nodes: int = 180) -> dict[str, Any]:
        if not self.graph.has_node(viewer_id):
            return {"nodes": [], "edges": []}

        sub = self._build_privacy_subgraph(viewer_id)
        if not sub.has_node(viewer_id):
            return {"nodes": [], "edges": []}

        direct_neighbors = set(sub.neighbors(viewer_id))

        # 1) Kendi ağına (1. derece) ve kendi bileşenindeki köprülere (2-3. derece) öncelikli kota
        own_budget = max(40, int(max_nodes * 0.6))
        visited = {viewer_id}
        frontier = [viewer_id]
        for _ in range(depth):
            next_frontier = []
            for u in frontier:
                # Yüksek dereceli köprü komşuları öne al
                nbs = sorted(sub.neighbors(u), key=lambda x: sub.degree(x), reverse=True)
                for v in nbs:
                    if v not in visited:
                        visited.add(v)
                        next_frontier.append(v)
                        if len(visited) >= own_budget:
                            break
                if len(visited) >= own_budget:
                    break
            frontier = next_frontier
            if not frontier or len(visited) >= own_budget:
                break

        # 2) Kalan kotayla sistemdeki diğer indekslenen köprüleri / ağ merkezlerini de (silik görünüm için) ekle
        if len(visited) < max_nodes:
            other_candidates = [
                nid for nid in sub.nodes() if nid not in visited
            ]
            other_candidates.sort(
                key=lambda nid: (
                    1 if sub.nodes[nid].get("profile_type") == "REGISTERED" else 0,
                    1 if sub.nodes[nid].get("is_notable") else 0,
                    sub.degree(nid),
                ),
                reverse=True,
            )
            # En önemli dış merkezleri ve her birinden birkaç komşuyu dengeli seç (milyon ölçeğinde sabit O(max_nodes))
            top_external_hubs = other_candidates[:20]
            for hub in top_external_hubs:
                if len(visited) >= max_nodes:
                    break
                visited.add(hub)
                hub_nbs = sorted(sub.neighbors(hub), key=lambda x: sub.degree(x), reverse=True)
                added_nbs = 0
                for nb in hub_nbs:
                    if len(visited) >= max_nodes or added_nbs >= 6:
                        break
                    if nb not in visited:
                        visited.add(nb)
                        added_nbs += 1

            for cand in other_candidates:
                if len(visited) >= max_nodes:
                    break
                visited.add(cand)

        ego = sub.subgraph(visited)
        nodes = []
        for nid, attrs in ego.nodes(data=True):
            is_own = nid == viewer_id or nid in direct_neighbors
            is_masked = (
                not is_own
                and attrs.get("profile_type") == "SHADOW"
            )
            nodes.append(
                {
                    "id": nid,
                    "full_name": "Gizli Ara Kişi" if is_masked else attrs.get("full_name", ""),
                    "profile_type": attrs.get("profile_type", "SHADOW"),
                    "avatar_url": None if is_masked else attrs.get("avatar_url"),
                    "job_title": None if is_masked else attrs.get("job_title"),
                    "company": None if is_masked else attrs.get("company"),
                    "city": attrs.get("city"),
                    "country": attrs.get("country"),
                    "sector": attrs.get("sector"),
                    "is_notable": attrs.get("is_notable", False),
                    "is_verified": attrs.get("is_verified", False),
                    "degree": sub.degree(nid),
                    "is_self": nid == viewer_id,
                    "is_own_network": is_own,
                }
            )
        edges = []
        for u, v, e in ego.edges(data=True):
            self._refresh_edge_weight(u, v)
            edges.append(
                {
                    "source": u,
                    "target": v,
                    "relationship_type": e.get("relationship_type", "ACQUAINTANCE"),
                    "platforms": e.get("platforms", ["manual"]),
                    "warmth_score": e.get("warmth_score", 40.0),
                    "mutual_friends_count": e.get("mutual_friends_count", 0),
                    "is_own_network": (u == viewer_id or v == viewer_id),
                }
            )
        return {"nodes": nodes, "edges": edges}


# Singleton graf motoru örneği
graph_repo: GraphRepository = NetworkXGraphRepository()
