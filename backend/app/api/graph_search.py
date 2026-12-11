from collections import Counter
from difflib import SequenceMatcher
import gzip
import json
import threading
import time
import unicodedata
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.entities import Connection, Profile, ProfileType
from app.models.schemas import (
    GoalSearchResultItem,
    GraphSnapshot,
    PathDetail,
    PathEdgeDetail,
    PathSearchResponse,
    ProfileOut,
)
from app.repositories.graph_repository import graph_repo
from app.services.analytics import record_event
from app.services.map_snapshot import build_compact_global_map_json, build_global_map_snapshot

router = APIRouter(prefix="/graph", tags=["Graf Arama & Keşif"])


def _get_direct_neighbor_ids(db: Session, user_id: str) -> set[str]:
    conns = (
        db.query(Connection)
        .filter((Connection.source_id == user_id) | (Connection.target_id == user_id))
        .all()
    )
    return {c.target_id if c.source_id == user_id else c.source_id for c in conns}


def _hydrate_path(
    db: Session,
    raw_path: dict,
    viewer_id: str,
    direct_neighbors: set[str],
    viewer_is_admin: bool = False,
) -> PathDetail:
    node_ids = raw_path["node_ids"]
    profiles = {p.id: p for p in db.query(Profile).filter(Profile.id.in_(node_ids)).all()}
    ordered_nodes: list[ProfileOut] = []
    for idx, nid in enumerate(node_ids):
        p = profiles.get(nid)
        if not p:
            continue
        p_out = ProfileOut.model_validate(p)
        is_intermediate = 0 < idx < len(node_ids) - 1
        # 1., 2. ve 3. derece kişiler ismiyle görünür; yalnızca 4. derece ve ötesi ara kişiler normal üyelere maskelenir
        if (
            not viewer_is_admin
            and is_intermediate
            and idx >= 4
            and nid not in direct_neighbors
            and nid != viewer_id
        ):
            p_out.full_name = f"Gizli Ara Kişi #{idx}"
            p_out.email = None
            p_out.social_handles = {}
            p_out.company = None
            p_out.job_title = None
            p_out.is_masked = True
        ordered_nodes.append(p_out)

    edges = [PathEdgeDetail(**e) for e in raw_path["edges"]]
    return PathDetail(
        label=raw_path["label"],
        is_recommended_warmest=raw_path["is_recommended_warmest"],
        hop_count=raw_path["hop_count"],
        total_warmth=raw_path["total_warmth"],
        avg_warmth=raw_path["avg_warmth"],
        bottleneck_warmth=raw_path["bottleneck_warmth"],
        nodes=ordered_nodes,
        edges=edges,
    )


@router.get("/stats")
def get_my_network_stats(
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    direct_ids = _get_direct_neighbor_ids(db, current_user.id)
    direct_profiles = db.query(Profile).filter(Profile.id.in_(list(direct_ids))).all() if direct_ids else []

    country_counts = Counter(p.country for p in direct_profiles if p.country)
    sector_counts = Counter(p.sector for p in direct_profiles if p.sector)

    notables = (
        db.query(Profile)
        .filter(Profile.is_notable == True, Profile.id != current_user.id, Profile.is_hidden == False)
        .all()
    )
    notable_reach = []
    for n in notables[:10]:
        raw = graph_repo.find_paths(viewer_id=current_user.id, target_id=n.id, k_alternatives=1)
        if raw.get("paths"):
            best = raw["paths"][0]
            notable_reach.append(
                {
                    "id": n.id,
                    "full_name": n.full_name,
                    "job_title": n.job_title,
                    "company": n.company,
                    "hop_count": best["hop_count"],
                    "warmth_score": best["avg_warmth"],
                }
            )
    notable_reach.sort(key=lambda x: (x["hop_count"], -x["warmth_score"]))

    return {
        "direct_connections_count": len(direct_profiles),
        "countries_count": len(country_counts),
        "top_countries": [{"name": k, "count": v} for k, v in country_counts.most_common(5)],
        "sectors_count": len(sector_counts),
        "top_sectors": [{"name": k, "count": v} for k, v in sector_counts.most_common(5)],
        "notable_reach": notable_reach[:5],
    }


@router.get("/ego", response_model=GraphSnapshot)
def get_ego_graph(
    depth: int = Query(2, ge=1, le=4),
    max_nodes: int = Query(180, ge=10, le=350),
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    record_event(db, "PAGE_VISIT", user=current_user)
    data = graph_repo.get_ego_network(current_user.id, depth=depth, max_nodes=max_nodes)
    return GraphSnapshot(**data)


_MEMBER_MAP_CACHE: dict[str, tuple[float, bytes, bytes]] = {}
_MEMBER_MAP_CACHE_TTL_SEC = 300.0
_MEMBER_MAP_LOCK = threading.Lock()


def invalidate_member_map_cache() -> None:
    _MEMBER_MAP_CACHE.clear()


@router.get("/global-map")
def get_member_global_map(
    request: Request,
    compact: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    """
    Normal üyelerin de sistemdeki tüm indekslenen bağlantıları harita üzerinde görmesini sağlar.
    Üyenin doğrudan bağı olmayan kişilerin isim ve kimlik bilgileri gizlenir.
    """
    cache_key = f"{'c' if compact else 'f'}:{current_user.id}:{int(bool(current_user.is_admin))}"
    accepts_gzip = "gzip" in (request.headers.get("accept-encoding") or "").lower()
    now = time.monotonic()
    cached = _MEMBER_MAP_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _MEMBER_MAP_CACHE_TTL_SEC:
        if accepts_gzip:
            return Response(
                content=cached[2],
                media_type="application/json",
                headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"},
            )
        return Response(content=cached[1], media_type="application/json")

    with _MEMBER_MAP_LOCK:
        now = time.monotonic()
        cached = _MEMBER_MAP_CACHE.get(cache_key)
        if cached and (now - cached[0]) < _MEMBER_MAP_CACHE_TTL_SEC:
            if accepts_gzip:
                return Response(
                    content=cached[2],
                    media_type="application/json",
                    headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"},
                )
            return Response(content=cached[1], media_type="application/json")

        if compact:
            payload_str = build_compact_global_map_json(
                db,
                viewer=current_user,
                mask_non_direct=not current_user.is_admin,
            )
            payload = payload_str.encode("utf-8")
        else:
            data = build_global_map_snapshot(
                db,
                viewer=current_user,
                mask_non_direct=not current_user.is_admin,
            )
            payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        gz_payload = gzip.compress(payload, compresslevel=1)
        if len(_MEMBER_MAP_CACHE) > 32:
            _MEMBER_MAP_CACHE.clear()
        _MEMBER_MAP_CACHE[cache_key] = (time.monotonic(), payload, gz_payload)

    if accepts_gzip:
        return Response(
            content=gz_payload,
            media_type="application/json",
            headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"},
        )
    return Response(content=payload, media_type="application/json")


_TR_TRANS = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def _normalize_text(text: str) -> str:
    s = (text or "").translate(_TR_TRANS)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return " ".join(s.lower().split())


def _score_name_similarity(norm_q: str, q_tokens: list[str], candidate_name: str, degree: int = 0) -> float:
    norm_name = _normalize_text(candidate_name)
    if not norm_name or not norm_q:
        return 0.0
    if norm_q == norm_name:
        return 1.0
    if norm_q in norm_name:
        score = 0.90 if norm_name.startswith(norm_q) else 0.85
    else:
        name_tokens = norm_name.split()
        if q_tokens and all(any(nt.startswith(qt) or qt in nt for nt in name_tokens) for qt in q_tokens):
            score = 0.82
        else:
            full_ratio = SequenceMatcher(None, norm_q, norm_name).ratio()
            token_best = 0.0
            if q_tokens and name_tokens:
                per_tok = [max(SequenceMatcher(None, qt, nt).ratio() for nt in name_tokens) for qt in q_tokens]
                token_best = sum(per_tok) / len(per_tok)
            score = max(full_ratio, token_best * 0.95)
    if score < 0.54:
        return 0.0
    if degree > 0:
        score = min(0.99, score + 0.03)
    return round(score, 3)


@router.get("/profiles", response_model=list[ProfileOut])
def search_profiles(
    q: Optional[str] = Query(None, description="Ad-soyad, şirket veya unvan araması"),
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    q_clean = (q or "").strip()
    base_filter = (Profile.id != current_user.id, Profile.is_hidden == False)

    exact_profiles: list[Profile] = []
    if q_clean:
        tokens = [t for t in q_clean.split() if t]
        if len(tokens) > 1:
            name_all_tokens = and_(*(Profile.full_name.ilike(f"%{t}%") for t in tokens))
            like = f"%{q_clean}%"
            exact_profiles = (
                db.query(Profile)
                .filter(*base_filter)
                .filter(
                    name_all_tokens
                    | Profile.company.ilike(like)
                    | Profile.job_title.ilike(like)
                    | Profile.sector.ilike(like)
                    | Profile.username.ilike(like)
                )
                .limit(40)
                .all()
            )
        else:
            like = f"%{q_clean}%"
            exact_profiles = (
                db.query(Profile)
                .filter(*base_filter)
                .filter(
                    Profile.full_name.ilike(like)
                    | Profile.username.ilike(like)
                    | Profile.company.ilike(like)
                    | Profile.job_title.ilike(like)
                    | Profile.sector.ilike(like)
                )
                .limit(40)
                .all()
            )
    else:
        exact_profiles = db.query(Profile).filter(*base_filter).limit(40).all()

    results: list[ProfileOut] = []
    seen_ids: set[str] = set()
    for p in exact_profiles:
        if current_user.id in (p.blocked_user_ids or []):
            continue
        seen_ids.add(p.id)
        results.append(ProfileOut.model_validate(p))

    # Tam/alt-dize eşleşmesi azsa veya yoksa: Türkçe-duyarsız ve benzer-isim (fuzzy) önerileri ekle
    if q_clean and len(results) < 12:
        norm_q = _normalize_text(q_clean)
        q_tokens = [t for t in norm_q.split() if len(t) >= 2]
        q_chars = set(norm_q.replace(" ", ""))
        min_chars = max(2, int(len(q_chars) * 0.65))
        max_len = max(24, len(norm_q) * 3 + 8)
        candidates: list[tuple[float, str, str, int]] = []

        if graph_repo.graph.number_of_nodes() > 0:
            g = graph_repo.graph
            for nid, attrs in g.nodes(data=True):
                if nid == current_user.id or nid in seen_ids or attrs.get("is_hidden"):
                    continue
                fname = attrs.get("full_name") or ""
                if not fname:
                    continue
                norm_name = _normalize_text(fname)
                if norm_q in norm_name:
                    candidates.append((1.0, nid, fname, g.degree(nid)))
                elif len(norm_name) <= max_len and q_chars:
                    overlap = sum(1 for ch in q_chars if ch in norm_name)
                    if overlap >= min_chars:
                        pre = overlap / len(q_chars) - abs(len(norm_name) - len(norm_q)) * 0.01
                        candidates.append((pre, nid, fname, g.degree(nid)))
        else:
            fallback_rows = db.query(Profile.id, Profile.full_name).filter(*base_filter).limit(1000).all()
            for pid, fname in fallback_rows:
                if pid in seen_ids or not fname:
                    continue
                candidates.append((0.5, pid, fname, 0))

        # Yalnızca en güçlü 400 ön-aday üzerinde SequenceMatcher çalıştır (<50 ms)
        candidates.sort(key=lambda x: -x[0])
        scored: list[tuple[float, str]] = []
        for _, nid, fname, deg in candidates[:400]:
            s = _score_name_similarity(norm_q, q_tokens, fname, degree=deg)
            if s > 0:
                scored.append((s, nid))

        if scored:
            scored.sort(key=lambda x: -x[0])
            top_pairs = scored[:20]
            score_map = {nid: sc for sc, nid in top_pairs}
            fuzzy_rows = db.query(Profile).filter(Profile.id.in_(list(score_map.keys())), *base_filter).all()
            fuzzy_by_id = {p.id: p for p in fuzzy_rows}
            for _, nid in top_pairs:
                p = fuzzy_by_id.get(nid)
                if not p or current_user.id in (p.blocked_user_ids or []):
                    continue
                out = ProfileOut.model_validate(p)
                out.is_fuzzy_match = True
                out.match_score = score_map[nid]
                results.append(out)

    if q_clean:
        record_event(db, "PERSON_SEARCH", user=current_user, metadata={"query": q_clean})
    return results


@router.get("/paths/{target_id}", response_model=PathSearchResponse)
def find_paths_to_person(
    target_id: str,
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    target = db.query(Profile).filter(Profile.id == target_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Hedef profil bulunamadı.")

    raw = graph_repo.find_paths(viewer_id=current_user.id, target_id=target_id, k_alternatives=4)
    record_event(db, "PATH_FIND", user=current_user, metadata={"query": target.full_name})
    direct_neighbors = _get_direct_neighbor_ids(db, current_user.id)
    hydrated_paths = [
        _hydrate_path(db, p, current_user.id, direct_neighbors, viewer_is_admin=bool(current_user.is_admin))
        for p in raw.get("paths", [])
    ]
    return PathSearchResponse(
        target=ProfileOut.model_validate(target),
        reachable=raw["reachable"],
        reason=raw.get("reason"),
        paths=hydrated_paths,
    )


@router.get("/goal-search", response_model=list[GoalSearchResultItem])
def goal_based_search(
    q: Optional[str] = Query(None, description="Serbest metin: örn. 'ABD elektrik mühendisi'"),
    sector: Optional[str] = None,
    company: Optional[str] = None,
    job_title: Optional[str] = None,
    university: Optional[str] = None,
    city: Optional[str] = None,
    country: Optional[str] = None,
    is_notable: Optional[bool] = None,
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    """
    İsim bilmeden hedefe göre arama:
    Örn: 'ABD'de elektrik mühendisi', 'İsviçre'de fabrika genel müdürü', 'Üniversite rektörü'
    """
    query = db.query(Profile).filter(
        Profile.id != current_user.id,
        Profile.is_hidden == False,
    )
    if sector:
        query = query.filter(Profile.sector.ilike(f"%{sector.strip()}%"))
    if company:
        query = query.filter(Profile.company.ilike(f"%{company.strip()}%"))
    if job_title:
        query = query.filter(Profile.job_title.ilike(f"%{job_title.strip()}%"))
    if university:
        query = query.filter(Profile.university.ilike(f"%{university.strip()}%"))
    if city:
        query = query.filter(Profile.city.ilike(f"%{city.strip()}%"))
    if country:
        query = query.filter(Profile.country.ilike(f"%{country.strip()}%"))
    if is_notable is not None:
        query = query.filter(Profile.is_notable == is_notable)

    if q and q.strip():
        q_tokens = [t for t in q.strip().split() if len(t) > 1]
        if q_tokens:
            token_clauses = [
                or_(
                    Profile.full_name.ilike(f"%{tok}%"),
                    Profile.job_title.ilike(f"%{tok}%"),
                    Profile.sector.ilike(f"%{tok}%"),
                    Profile.company.ilike(f"%{tok}%"),
                    Profile.university.ilike(f"%{tok}%"),
                    Profile.city.ilike(f"%{tok}%"),
                    Profile.country.ilike(f"%{tok}%"),
                )
                for tok in q_tokens[:5]
            ]
            query = query.filter(or_(*token_clauses))

    candidates = query.limit(200).all()
    if q and q.strip():
        tokens = [t.lower() for t in q.strip().split() if len(t) > 1]
        matched = []
        for p in candidates:
            haystack = " ".join(
                filter(
                    None,
                    [
                        p.full_name,
                        p.job_title,
                        p.sector,
                        p.company,
                        p.university,
                        p.city,
                        p.country,
                    ],
                )
            ).lower()
            if all(tok in haystack for tok in tokens):
                matched.append(p)
        candidates = matched

    if q and q.strip():
        record_event(db, "GOAL_SEARCH", user=current_user, metadata={"query": q.strip()})
    elif country or sector or company or job_title:
        record_event(
            db,
            "GOAL_SEARCH",
            user=current_user,
            metadata={"query": " ".join(filter(None, [country, sector, company, job_title]))},
        )
    results: list[GoalSearchResultItem] = []
    direct_neighbors = _get_direct_neighbor_ids(db, current_user.id)
    for p in candidates[:25]:
        if current_user.id in (p.blocked_user_ids or []):
            continue
        raw = graph_repo.find_paths(viewer_id=current_user.id, target_id=p.id, k_alternatives=1)
        best_path = (
            _hydrate_path(
                db,
                raw["paths"][0],
                current_user.id,
                direct_neighbors,
                viewer_is_admin=bool(current_user.is_admin),
            )
            if raw.get("paths")
            else None
        )
        results.append(
            GoalSearchResultItem(
                target=ProfileOut.model_validate(p),
                best_path=best_path,
                hop_count=best_path.hop_count if best_path else None,
                warmth_score=best_path.avg_warmth if best_path else None,
            )
        )

    # Ulaşılabilen ve en sıcak olanları üstte sırala
    results.sort(
        key=lambda item: (
            0 if item.best_path else 1,
            item.hop_count if item.hop_count is not None else 99,
            -(item.warmth_score or 0.0),
        )
    )
    return results
