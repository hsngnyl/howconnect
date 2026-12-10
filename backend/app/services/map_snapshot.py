from collections import Counter
import json
import time
from typing import Any, Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models.entities import Connection, Profile

LANGUAGE_COUNTRY_FALLBACK = {
    "türkçe": "Türkiye",
    "turkce": "Türkiye",
    "turkish": "Türkiye",
    "ingilizce": "ABD",
    "english": "ABD",
    "almanca": "Almanya",
    "german": "Almanya",
    "fransızca": "Fransa",
    "fransizca": "Fransa",
    "french": "Fransa",
    "arapça": "BAE",
    "arapca": "BAE",
    "arabic": "BAE",
    "rusça": "Rusya",
    "rusca": "Rusya",
    "russian": "Rusya",
    "ispanyolca": "İspanya",
    "spanish": "İspanya",
    "italyanca": "İtalya",
    "italian": "İtalya",
    "japonca/çince": "Japonya",
    "japonca": "Japonya",
    "çince": "Çin",
    "farsça": "İran",
    "farsca": "İran",
    "persian": "İran",
    "farsi": "İran",
}

CLUSTER_COLORS = [
    "#06b6d4", "#f59e0b", "#ec4899", "#10b981", "#a855f7",
    "#3b82f6", "#f97316", "#84cc16", "#14b8a6", "#e11d48",
    "#eab308", "#8b5cf6", "#22d3ee", "#fb7185", "#34d399",
]

_BASE_MAP_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_BASE_MAP_TTL_SEC = 60.0


def invalidate_map_cache() -> None:
    _BASE_MAP_CACHE["ts"] = 0.0
    _BASE_MAP_CACHE["data"] = None


def _parse_json_list(val: Any) -> list:
    if isinstance(val, list):
        return val
    if isinstance(val, str) and val:
        try:
            parsed = json.loads(val)
            return parsed if isinstance(parsed, list) else []
        except Exception:
            return []
    return []


def _compute_base_map_data(db: Session, use_graph_repo: bool = True) -> dict[str, Any]:
    """
    Tüm görünür profilleri ve bağlantıları derler; konum çözümlemesi, küme renkleri
    ve konum-çifti yaylarını tek seferde hesaplar.
    """
    from app.repositories.graph_repository import graph_repo

    prof_map: dict[str, tuple] = {}
    conn_pairs: list[tuple[str, str]] = []

    if use_graph_repo and graph_repo.graph.number_of_nodes() >= 1000:
        for pid, attrs in graph_repo.graph.nodes(data=True):
            if attrs.get("is_hidden"):
                continue
            prof_map[pid] = (
                pid,
                attrs.get("full_name") or "",
                attrs.get("profile_type") or "SHADOW",
                attrs.get("city"),
                attrs.get("country"),
                attrs.get("languages") or [],
                bool(attrs.get("is_notable")),
                bool(attrs.get("is_verified")),
                attrs.get("created_by_id"),
                bool(attrs.get("allow_path_visibility", True)),
                attrs.get("blocked_user_ids") or [],
            )
        for u, v in graph_repo.graph.edges():
            if u in prof_map and v in prof_map:
                conn_pairs.append((u, v))
    else:
        rows = db.execute(
            text(
                "SELECT id, full_name, profile_type, city, country, languages, "
                "is_notable, is_verified, created_by_id, allow_path_visibility, blocked_user_ids "
                "FROM profiles WHERE is_hidden = 0"
            )
        ).fetchall()
        for r in rows:
            prof_map[r[0]] = (
                r[0],
                r[1] or "",
                r[2] or "SHADOW",
                r[3],
                r[4],
                _parse_json_list(r[5]),
                bool(r[6]),
                bool(r[7]),
                r[8],
                bool(r[9]) if r[9] is not None else True,
                _parse_json_list(r[10]),
            )
        raw_conns = db.execute(text("SELECT source_id, target_id FROM connections")).fetchall()
        for s, t in raw_conns:
            if s in prof_map and t in prof_map:
                conn_pairs.append((s, t))

    neighbors_map: dict[str, Any] = {}
    parent: dict[str, str] = {pid: pid for pid in prof_map}

    def find_root(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    deg: Counter[str] = Counter()
    use_existing_adj = use_graph_repo and graph_repo.graph.number_of_nodes() >= 1000
    if use_existing_adj:
        neighbors_map = graph_repo.graph._adj
    for s, t in conn_pairs:
        if not use_existing_adj:
            neighbors_map.setdefault(s, set()).add(t)
            neighbors_map.setdefault(t, set()).add(s)
        deg[s] += 1
        deg[t] += 1
        ra, rb = find_root(s), find_root(t)
        if ra != rb:
            parent[rb] = ra

    comp_sizes: Counter[str] = Counter()
    for pid in prof_map:
        comp_sizes[find_root(pid)] += 1
    root_to_cid: dict[str, int] = {
        root: idx for idx, (root, _) in enumerate(comp_sizes.most_common())
    }

    loc_map: dict[tuple[str, str, str], int] = {}
    locations: list[list[str]] = []

    def get_loc_idx(city_val: Optional[str], country_val: Optional[str], src_val: str) -> int:
        k = (city_val or "", country_val or "", src_val)
        idx = loc_map.get(k)
        if idx is None:
            idx = len(locations)
            loc_map[k] = idx
            locations.append([k[0], k[1], k[2]])
        return idx

    nodes_meta: list[tuple] = []
    node_loc: dict[str, int] = {}
    admin_packed_nodes: list[list[Any]] = []

    for pid, r in prof_map.items():
        (
            _,
            full_name,
            profile_type,
            city,
            country,
            languages,
            is_notable,
            is_verified,
            created_by_id,
            allow_vis,
            blocked,
        ) = r

        map_city = city
        map_country = country
        location_source = "explicit"

        if not (map_city or "").strip() and not (map_country or "").strip():
            owner = prof_map.get(created_by_id) if created_by_id else None
            if owner and ((owner[3] or "").strip() or (owner[4] or "").strip()):
                map_city = owner[3]
                map_country = owner[4]
                location_source = "network"
            else:
                found_nb = None
                for nid in neighbors_map.get(pid, ()):
                    nb = prof_map.get(nid)
                    if nb and ((nb[3] or "").strip() or (nb[4] or "").strip()):
                        found_nb = nb
                        break
                if found_nb:
                    map_city = found_nb[3]
                    map_country = found_nb[4]
                    location_source = "network"
                else:
                    inferred_country = None
                    for lang in languages:
                        lk = str(lang or "").strip().lower()
                        if lk in LANGUAGE_COUNTRY_FALLBACK:
                            inferred_country = LANGUAGE_COUNTRY_FALLBACK[lk]
                            break
                    if inferred_country:
                        map_city = None
                        map_country = inferred_country
                        location_source = "language"
                    else:
                        map_city = None
                        map_country = None
                        location_source = "unlocated"

        lidx = get_loc_idx(map_city, map_country, location_source)
        node_loc[pid] = lidx
        cid = root_to_cid[find_root(pid)]
        cidx = cid % len(CLUSTER_COLORS)
        d = deg.get(pid, 0)
        ptype_str = profile_type.value if hasattr(profile_type, "value") else str(profile_type)
        base_flags = (
            (1 if ptype_str == "REGISTERED" else 0)
            | (2 if is_notable else 0)
            | (4 if is_verified else 0)
        )
        blocked_set = tuple(blocked) if blocked else ()
        nodes_meta.append((pid, full_name, lidx, d, cidx, base_flags, allow_vis, blocked_set))
        admin_packed_nodes.append([pid, full_name, lidx, d, cidx, base_flags | 8])

    # Konum-çifti bazında yayları topla (175k kenarı ~1-3k yaya indirir)
    arc_counts: Counter[tuple[int, int]] = Counter()
    arc_color: dict[tuple[int, int], int] = {}
    for s, t in conn_pairs:
        la = node_loc[s]
        lb = node_loc[t]
        if la == lb:
            continue
        pair = (la, lb) if la < lb else (lb, la)
        arc_counts[pair] += 1
        if pair not in arc_color:
            arc_color[pair] = root_to_cid[find_root(s)] % len(CLUSTER_COLORS)

    location_arc_tuples = [
        (la, lb, cnt, arc_color[pair])
        for pair, cnt in arc_counts.items()
        for la, lb in (pair,)
    ]
    admin_arcs = [[la, lb, cnt, cidx, 1] for la, lb, cnt, cidx in location_arc_tuples]

    admin_payload = {
        "compact": True,
        "degree_mode": False,
        "total_profiles": len(admin_packed_nodes),
        "total_connections": len(conn_pairs),
        "total_clusters": len(root_to_cid),
        "colors": CLUSTER_COLORS,
        "locations": locations,
        "packed_nodes": admin_packed_nodes,
        "location_arcs": admin_arcs,
    }
    admin_json = json.dumps(admin_payload, separators=(",", ":"))

    return {
        "admin_json": admin_json,
        "nodes_meta": nodes_meta,
        "node_loc": node_loc,
        "neighbors_map": neighbors_map,
        "locations": locations,
        "location_arc_tuples": location_arc_tuples,
        "total_connections": len(conn_pairs),
        "total_clusters": len(root_to_cid),
    }


def _get_cached_base_map(db: Session, refresh: bool = False) -> dict[str, Any]:
    now = time.monotonic()
    if (
        not refresh
        and _BASE_MAP_CACHE["data"] is not None
        and (now - _BASE_MAP_CACHE["ts"]) < _BASE_MAP_TTL_SEC
    ):
        return _BASE_MAP_CACHE["data"]

    data = _compute_base_map_data(db, use_graph_repo=not refresh)
    _BASE_MAP_CACHE["ts"] = time.monotonic()
    _BASE_MAP_CACHE["data"] = data
    return data


def _compute_hop_distances(
    neighbors_map: dict[str, set[str]] | dict[str, list[str]],
    start_id: str,
    max_depth: int = 3,
) -> dict[str, int]:
    """start_id merkezli max_depth adımlık BFS ile her düğümün bağlantı derecesini (0..max_depth) hesaplar."""
    if not start_id:
        return {}
    dist: dict[str, int] = {start_id: 0}
    frontier = [start_id]
    for depth in range(1, max_depth + 1):
        next_frontier: list[str] = []
        for u in frontier:
            for v in neighbors_map.get(u, ()):
                if v not in dist:
                    dist[v] = depth
                    next_frontier.append(v)
        frontier = next_frontier
        if not frontier:
            break
    return dist


def build_compact_global_map_json(
    db: Session,
    viewer: Optional[Profile] = None,
    owner_id: str = "",
    mask_non_direct: bool = False,
    refresh: bool = False,
) -> str:
    """
    100k+ ölçekli Dünya Haritası için <5MB gzip'li kompakt JSON string üretir.
    Normal kullanıcılar da sistemdeki tüm görünür profilleri (yöneticiyle aynı sayıda) görür:
      - 0. derece (Ben), 1., 2. ve 3. derece bağlantılar farklı renklerde ve isimleriyle görünür.
      - 4+ derece / bağlantısız kişiler ayrı renkte ve isim olmaksızın görünür.
    """
    base = _get_cached_base_map(db, refresh=refresh)
    is_masked_mode = bool(mask_non_direct and viewer and not viewer.is_admin)

    if not is_masked_mode and not owner_id:
        return base["admin_json"]

    viewer_id = viewer.id if viewer else ""
    neighbors_map: dict[str, set[str]] = base["neighbors_map"]
    node_loc: dict[str, int] = base["node_loc"]
    hop_dist = _compute_hop_distances(neighbors_map, viewer_id, max_depth=3) if is_masked_mode else {}
    owner_neighbors = neighbors_map.get(owner_id, set()) if owner_id else set()

    packed_nodes: list[list[Any]] = []
    visible_locs: set[int] = set()
    distant_by_loc: Counter[int] = Counter()
    total_profiles_count = 0

    for pid, full_name, lidx, deg, cidx, base_flags, _allow_vis, blocked_set in base["nodes_meta"]:
        if owner_id and pid != owner_id and pid not in owner_neighbors:
            continue
        total_profiles_count += 1
        visible_locs.add(lidx)

        is_self = bool(is_masked_mode and pid == viewer_id)
        if is_masked_mode:
            if is_self:
                hop = 0
            elif viewer_id in blocked_set:
                hop = 4
            else:
                hop = hop_dist.get(pid, 4)
            if hop >= 4:
                # 4+ derece (isimsiz) bağlantıları konum bazlı kümele (130k nokta -> ~400 küme, 20x hızlanma)
                distant_by_loc[lidx] += 1
                continue
            flags = base_flags | 8 | (16 if is_self else 0) | ((hop & 7) << 5)
            packed_nodes.append([pid, full_name, lidx, deg, cidx, flags])
        else:
            flags = base_flags | 8
            packed_nodes.append([pid, full_name, lidx, deg, cidx, flags])

    if is_masked_mode and distant_by_loc:
        # bit 8 (256) = is_cluster, hop = 4 -> (4 << 5) = 128
        cluster_flags = (4 << 5) | 256
        for lidx, cnt in distant_by_loc.items():
            packed_nodes.append([f"cluster_{lidx}", "", lidx, cnt, 0, cluster_flags])

    own_loc_pairs: set[tuple[int, int]] = set()
    if is_masked_mode:
        for nid, h in hop_dist.items():
            if h > 2:
                continue
            la = node_loc.get(nid)
            if la is None:
                continue
            for nb in neighbors_map.get(nid, ()):
                if hop_dist.get(nb, 4) <= 3:
                    lb = node_loc.get(nb)
                    if lb is not None and la != lb:
                        own_loc_pairs.add((la, lb) if la < lb else (lb, la))

    location_arcs = []
    for la, lb, cnt, cidx in base["location_arc_tuples"]:
        if owner_id and (la not in visible_locs or lb not in visible_locs):
            continue
        is_own_arc = 1 if (not is_masked_mode or (la, lb) in own_loc_pairs) else 0
        location_arcs.append([la, lb, cnt, cidx, is_own_arc])

    payload = {
        "compact": True,
        "degree_mode": is_masked_mode,
        "total_profiles": total_profiles_count,
        "total_connections": base["total_connections"],
        "total_clusters": base["total_clusters"],
        "colors": CLUSTER_COLORS,
        "locations": base["locations"],
        "packed_nodes": packed_nodes,
        "location_arcs": location_arcs,
    }
    return json.dumps(payload, separators=(",", ":"))


def build_global_map_snapshot(
    db: Session,
    viewer: Optional[Profile] = None,
    owner_id: str = "",
    mask_non_direct: bool = False,
) -> dict[str, Any]:
    """
    Küçük/orta ölçekli yanıtlar ve standart REST uyumluluğu için tam node/edge sözlüğü üretir.
    """
    rows = (
        db.query(
            Profile.id,
            Profile.full_name,
            Profile.avatar_url,
            Profile.profile_type,
            Profile.job_title,
            Profile.company,
            Profile.city,
            Profile.country,
            Profile.languages,
            Profile.sector,
            Profile.is_notable,
            Profile.is_verified,
            Profile.created_by_id,
            Profile.allow_path_visibility,
            Profile.blocked_user_ids,
        )
        .filter(Profile.is_hidden == False)
        .all()
    )

    viewer_id = viewer.id if viewer else None
    is_masked_mode = bool(mask_non_direct and viewer_id and not (viewer and viewer.is_admin))

    prof_map: dict[str, tuple] = {}
    for r in rows:
        pid = r[0]
        prof_map[pid] = r

    conn_rows = db.query(
        Connection.source_id,
        Connection.target_id,
        Connection.relationship_type,
        Connection.platforms,
        Connection.base_strength,
    ).all()

    neighbors_map: dict[str, list[str]] = {}
    for src, tgt, _, _, _ in conn_rows:
        if src in prof_map and tgt in prof_map:
            neighbors_map.setdefault(src, []).append(tgt)
            neighbors_map.setdefault(tgt, []).append(src)

    if owner_id:
        owner_neighbor_ids = set(neighbors_map.get(owner_id, []))
        filtered_ids = {
            pid
            for pid, r in prof_map.items()
            if pid == owner_id or pid in owner_neighbor_ids or r[12] == owner_id
        }
    else:
        filtered_ids = set(prof_map.keys())

    hop_dist: dict[str, int] = (
        _compute_hop_distances(neighbors_map, viewer_id, max_depth=3) if (is_masked_mode and viewer_id) else {}
    )

    parent: dict[str, str] = {nid: nid for nid in filtered_ids}

    def find_root(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    deg: Counter[str] = Counter()
    raw_edges: list[tuple] = []
    for src, tgt, rel_type, plats, strength in conn_rows:
        if src in filtered_ids and tgt in filtered_ids:
            deg[src] += 1
            deg[tgt] += 1
            ra, rb = find_root(src), find_root(tgt)
            if ra != rb:
                parent[rb] = ra
            raw_edges.append((src, tgt, rel_type, plats, strength))

    comp_sizes: Counter[str] = Counter()
    for nid in filtered_ids:
        comp_sizes[find_root(nid)] += 1
    root_to_cid: dict[str, int] = {
        root: idx for idx, (root, _) in enumerate(comp_sizes.most_common())
    }

    edges = []
    for src, tgt, rel_type, plats, strength in raw_edges:
        cid = root_to_cid[find_root(src)]
        if is_masked_mode:
            edge_deg = max(hop_dist.get(src, 4), hop_dist.get(tgt, 4))
            is_own_edge = edge_deg <= 3
        else:
            edge_deg = 0
            is_own_edge = True
        edges.append(
            {
                "source": src,
                "target": tgt,
                "relationship_type": rel_type.value if hasattr(rel_type, "value") else str(rel_type),
                "platforms": plats or ["manual"],
                "warmth_score": float(strength or 40),
                "mutual_friends_count": 0,
                "cluster_id": cid,
                "cluster_color": CLUSTER_COLORS[cid % len(CLUSTER_COLORS)],
                "is_own_network": is_own_edge,
                "connection_degree": edge_deg if is_masked_mode else None,
            }
        )

    nodes = []
    for pid in filtered_ids:
        r = prof_map[pid]
        (
            _,
            full_name,
            avatar_url,
            profile_type,
            job_title,
            company,
            city,
            country,
            languages,
            sector,
            is_notable,
            is_verified,
            created_by_id,
            _,
            _,
        ) = r

        map_city = city
        map_country = country
        location_source = "explicit"

        if not (map_city or "").strip() and not (map_country or "").strip():
            owner = prof_map.get(created_by_id) if created_by_id else None
            if owner and ((owner[6] or "").strip() or (owner[7] or "").strip()):
                map_city = owner[6]
                map_country = owner[7]
                location_source = "network"
            else:
                found_nb = None
                for nid in neighbors_map.get(pid, []):
                    nb = prof_map.get(nid)
                    if nb and ((nb[6] or "").strip() or (nb[7] or "").strip()):
                        found_nb = nb
                        break
                if found_nb:
                    map_city = found_nb[6]
                    map_country = found_nb[7]
                    location_source = "network"
                else:
                    inferred_country = None
                    for lang in (languages or []):
                        lk = (lang or "").strip().lower()
                        if lk in LANGUAGE_COUNTRY_FALLBACK:
                            inferred_country = LANGUAGE_COUNTRY_FALLBACK[lk]
                            break
                    if inferred_country:
                        map_city = None
                        map_country = inferred_country
                        location_source = "language"
                    else:
                        map_city = None
                        map_country = None
                        location_source = "unlocated"

        cid = root_to_cid[find_root(pid)]
        is_self = bool(viewer_id and pid == viewer_id)
        blocked = r[14] or []
        if is_masked_mode:
            if is_self:
                hop = 0
            elif viewer_id and viewer_id in blocked:
                hop = 4
            else:
                hop = hop_dist.get(pid, 4)
            is_own = hop <= 3
            is_masked = not is_own
        else:
            hop = 0
            is_own = True
            is_masked = False

        nodes.append(
            {
                "id": pid,
                "full_name": "" if is_masked else full_name,
                "avatar_url": None if is_masked else avatar_url,
                "profile_type": profile_type.value if hasattr(profile_type, "value") else str(profile_type),
                "job_title": None if is_masked else job_title,
                "company": None if is_masked else company,
                "city": city,
                "country": country,
                "map_city": map_city,
                "map_country": map_country,
                "location_source": location_source,
                "languages": languages or [],
                "sector": sector,
                "is_notable": bool(is_notable),
                "is_verified": bool(is_verified),
                "degree": deg.get(pid, 0),
                "cluster_id": cid,
                "cluster_color": CLUSTER_COLORS[cid % len(CLUSTER_COLORS)],
                "is_self": is_self,
                "is_own_network": is_own,
                "is_masked": is_masked,
                "connection_degree": hop if is_masked_mode else None,
            }
        )

    return {
        "degree_mode": is_masked_mode,
        "nodes": nodes,
        "edges": edges,
        "total_profiles": len(nodes),
        "total_connections": len(edges),
        "total_clusters": len(root_to_cid),
    }
