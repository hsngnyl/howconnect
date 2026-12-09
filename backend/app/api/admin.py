from collections import Counter
import csv
from datetime import datetime, timedelta, timezone
import io
import time
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.entities import (
    AnalyticsEvent,
    ConnectedAccount,
    Connection,
    IntroRequest,
    IntroStatus,
    Profile,
    ProfileType,
    UserReport,
)
from app.repositories.graph_repository import graph_repo
from app.services.analytics import record_event
from app.services.entity_resolution import (
    _normalize_text,
    auto_merge_matching_profiles,
    merge_profiles_lossless,
)

router = APIRouter(prefix="/admin", tags=["Yönetim Paneli"])


def require_admin(current_user: Profile = Depends(get_current_user)) -> Profile:
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Bu işlem için yönetici (Admin) yetkisi gereklidir.",
        )
    return current_user


@router.get("/overview")
def get_admin_overview(
    db: Session = Depends(get_db),
    _: Profile = Depends(require_admin),
):
    from sqlalchemy import func

    # Milyon ölçeğinde bellek dostu SQL toplulaştırmaları (tam tablo yüklemeden)
    total_profiles = db.query(func.count(Profile.id)).scalar() or 0
    registered_count = (
        db.query(func.count(Profile.id)).filter(Profile.profile_type == ProfileType.REGISTERED).scalar() or 0
    )
    shadow_count = total_profiles - registered_count
    verified_count = db.query(func.count(Profile.id)).filter(Profile.is_verified == True).scalar() or 0
    total_connections = db.query(func.count(Connection.id)).scalar() or 0
    total_intros = db.query(func.count(IntroRequest.id)).scalar() or 0
    approved_intros = (
        db.query(func.count(IntroRequest.id)).filter(IntroRequest.status == IntroStatus.APPROVED).scalar() or 0
    )

    registered = (
        db.query(Profile)
        .filter(Profile.profile_type == ProfileType.REGISTERED)
        .order_by(Profile.created_at.desc())
        .limit(500)
        .all()
    )
    reg_ids = [m.id for m in registered]
    connected_accounts = (
        db.query(ConnectedAccount).filter(ConnectedAccount.user_id.in_(reg_ids)).all()
        if reg_ids
        else []
    )
    reports = db.query(UserReport).order_by(UserReport.created_at.desc()).limit(25).all()

    # Platform bazlı bağlantı sayımı (bellek içi graf kenarlarından O(E) hızlı sayım)
    platform_counts: Counter[str] = Counter()
    for _, _, attrs in graph_repo.graph.edges(data=True):
        for plat in attrs.get("platforms") or ["manual"]:
            platform_counts[plat] += 1

    # Kayıtlı üyelerin bağlantı ve gölge profil sayıları SQL GROUP BY ile
    conn_count_by_user: Counter[str] = Counter()
    if reg_ids:
        for uid, cnt in (
            db.query(Connection.source_id, func.count(Connection.id))
            .filter(Connection.source_id.in_(reg_ids))
            .group_by(Connection.source_id)
            .all()
        ):
            conn_count_by_user[uid] += cnt
        for uid, cnt in (
            db.query(Connection.target_id, func.count(Connection.id))
            .filter(Connection.target_id.in_(reg_ids))
            .group_by(Connection.target_id)
            .all()
        ):
            conn_count_by_user[uid] += cnt

    shadow_created_by: Counter[str] = Counter()
    if reg_ids:
        for uid, cnt in (
            db.query(Profile.created_by_id, func.count(Profile.id))
            .filter(Profile.profile_type == ProfileType.SHADOW, Profile.created_by_id.in_(reg_ids))
            .group_by(Profile.created_by_id)
            .all()
        ):
            if uid:
                shadow_created_by[uid] = cnt

    # Sosyal hesap bağlayanlar
    connected_by_user: dict[str, list[dict]] = {}
    for ca in connected_accounts:
        if ca.is_connected:
            connected_by_user.setdefault(ca.user_id, []).append(
                {
                    "platform": ca.platform,
                    "handle": ca.handle,
                    "last_synced_at": ca.last_synced_at.isoformat() if ca.last_synced_at else None,
                }
            )

    members_out = []
    for m in registered:
        handles = dict(m.social_handles or {})
        oauth_list = connected_by_user.get(m.id, [])
        connected_platforms = list(
            dict.fromkeys([o["platform"] for o in oauth_list] + [k for k, v in handles.items() if v])
        )
        members_out.append(
            {
                "id": m.id,
                "full_name": m.full_name,
                "avatar_url": getattr(m, "avatar_url", None),
                "email": m.email,
                "city": m.city,
                "country": m.country,
                "company": m.company,
                "job_title": m.job_title,
                "is_verified": m.is_verified,
                "is_admin": m.is_admin,
                "verification_badges": m.verification_badges or [],
                "social_handles": handles,
                "connected_platforms": connected_platforms,
                "indexed_connections_count": conn_count_by_user.get(m.id, 0),
                "created_shadows_count": shadow_created_by.get(m.id, 0),
                "created_at": m.created_at.isoformat(),
            }
        )

    rep_ids = list({rid for r in reports for rid in (r.reporter_id, r.reported_user_id) if rid})
    rep_profiles = (
        {p.id: p for p in db.query(Profile).filter(Profile.id.in_(rep_ids)).all()}
        if rep_ids
        else {}
    )
    reports_out = []
    for r in reports:
        rep = rep_profiles.get(r.reporter_id)
        tgt = rep_profiles.get(r.reported_user_id)
        reports_out.append(
            {
                "id": r.id,
                "reporter_name": rep.full_name if rep else r.reporter_id,
                "reported_name": tgt.full_name if tgt else r.reported_user_id,
                "reason": r.reason,
                "created_at": r.created_at.isoformat(),
            }
        )

    return {
        "summary": {
            "total_indexed_profiles": total_profiles,
            "registered_count": registered_count,
            "shadow_count": shadow_count,
            "verified_count": verified_count,
            "total_connections": total_connections,
            "total_intros": total_intros,
            "approved_intros": approved_intros,
        },
        "platform_breakdown": [
            {"platform": k, "indexed_count": v}
            for k, v in platform_counts.most_common()
        ],
        "members": members_out,
        "reports": reports_out,
    }


@router.post("/members/{user_id}/toggle-verify")
def toggle_member_verification(
    user_id: str,
    db: Session = Depends(get_db),
    _: Profile = Depends(require_admin),
):
    user = db.query(Profile).filter(Profile.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Üye bulunamadı.")
    user.is_verified = not user.is_verified
    db.add(user)
    db.commit()
    return {"id": user.id, "is_verified": user.is_verified}


ACTION_LABELS_TR = {
    "PAGE_VISIT": "Sayfa Ziyareti",
    "LOGIN": "Oturum Açma",
    "SOCIAL_LOGIN": "Sosyal Medya ile Giriş",
    "REGISTER": "Yeni Üyelik",
    "SOCIAL_REGISTER": "Sosyal Medya ile Kayıt",
    "PERSON_SEARCH": "Kişi Araması",
    "GOAL_SEARCH": "Hedefe Göre Arama",
    "PATH_FIND": "Köprü / Yol Analizi",
    "INTRO_CREATE": "Tanıştırma Talebi",
    "INTRO_DECIDE": "Tanıştırma Onayı/Ret",
    "MANUAL_CONNECT": "Manuel Bağlantı Ekleme",
    "IMPORT_FILE": "Dosya (CSV/JSON) İçe Aktarma",
    "AUTO_SOCIAL_SYNC": "Otomatik Sosyal İndeksleme",
    "OAUTH_CONNECT": "Platform Bağlantısı",
    "EMAIL_REPORT": "E-posta Raporu Gönderimi",
}

INTRO_STATUS_LABELS_TR = {
    IntroStatus.APPROVED: "Onaylanan",
    IntroStatus.IN_PROGRESS: "Süreçte",
    IntroStatus.PENDING: "Bekleyen",
    IntroStatus.REJECTED: "Reddedilen",
    IntroStatus.CANCELLED: "İptal Edilen",
}


def _empty_bucket() -> dict[str, int]:
    return {
        "visits": 0,
        "searches": 0,
        "actions": 0,
        "intros": 0,
        "imports": 0,
        "email_reports": 0,
        "auths": 0,
    }


def _record_bucket_event(bucket: dict[str, int], event_type: str) -> None:
    bucket["actions"] += 1
    if event_type == "PAGE_VISIT":
        bucket["visits"] += 1
    elif event_type in {"PERSON_SEARCH", "GOAL_SEARCH", "PATH_FIND"}:
        bucket["searches"] += 1
    elif event_type in {"INTRO_CREATE", "INTRO_DECIDE"}:
        bucket["intros"] += 1
    elif event_type in {"IMPORT_FILE", "AUTO_SOCIAL_SYNC", "OAUTH_CONNECT", "MANUAL_CONNECT"}:
        bucket["imports"] += 1
    elif event_type == "EMAIL_REPORT":
        bucket["email_reports"] += 1
    elif event_type in {"LOGIN", "REGISTER", "SOCIAL_LOGIN", "SOCIAL_REGISTER"}:
        bucket["auths"] += 1


@router.get("/analytics")
def get_site_analytics(
    granularity: str = Query("daily", pattern="^(hourly|daily|weekly|monthly|yearly)$"),
    db: Session = Depends(get_db),
    _: Profile = Depends(require_admin),
):
    now = datetime.now(timezone.utc)
    events = db.query(AnalyticsEvent).order_by(AnalyticsEvent.created_at.asc()).all()
    all_profiles = db.query(Profile).all()
    profiles = {p.id: p.full_name for p in all_profiles}
    all_conns = db.query(Connection).all()
    all_intros = db.query(IntroRequest).all()

    buckets: dict[str, dict[str, int]] = {}
    if granularity == "hourly":
        cutoff = now - timedelta(hours=23)
        for i in range(23, -1, -1):
            buckets[(now - timedelta(hours=i)).strftime("%H:00")] = _empty_bucket()
        fmt = "%H:00"
    elif granularity == "daily":
        cutoff = now - timedelta(days=29)
        for i in range(29, -1, -1):
            buckets[(now - timedelta(days=i)).strftime("%d.%m")] = _empty_bucket()
        fmt = "%d.%m"
    elif granularity == "weekly":
        cutoff = now - timedelta(weeks=11)
        for i in range(11, -1, -1):
            buckets[f"H{(now - timedelta(weeks=i)).strftime('%W')}"] = _empty_bucket()
        fmt = "H%W"
    elif granularity == "monthly":
        cutoff = now - timedelta(days=365)
        for i in range(11, -1, -1):
            buckets[(now - timedelta(days=i * 30)).strftime("%m/%Y")] = _empty_bucket()
        fmt = "%m/%Y"
    else:
        cutoff = None
        fmt = "%Y"

    for e in events:
        ts = e.created_at.replace(tzinfo=timezone.utc) if e.created_at.tzinfo is None else e.created_at
        if cutoff and ts < cutoff:
            continue
        key = ts.strftime(fmt)
        if key not in buckets:
            if granularity == "yearly":
                buckets[key] = _empty_bucket()
            else:
                continue
        _record_bucket_event(buckets[key], e.event_type)

    timeseries = [{"label": k, **v} for k, v in buckets.items()]

    country_counts: Counter[str] = Counter(e.country or "Bilinmiyor" for e in events)
    city_counts: Counter[tuple[str, str]] = Counter(
        (e.city or "Bilinmiyor", e.country or "Bilinmiyor") for e in events
    )
    action_counts: Counter[str] = Counter(e.event_type for e in events)
    query_counts: Counter[str] = Counter(
        (e.metadata_json or {}).get("query")
        for e in events
        if (e.metadata_json or {}).get("query")
    )

    platform_counts: Counter[str] = Counter()
    for c in all_conns:
        for plat in c.platforms or ["manual"]:
            platform_counts[plat] += 1

    intro_counts: Counter[IntroStatus] = Counter(i.status for i in all_intros)
    registered_count = sum(1 for p in all_profiles if p.profile_type == ProfileType.REGISTERED)
    shadow_count = sum(1 for p in all_profiles if p.profile_type == ProfileType.SHADOW)

    total_events = max(1, len(events))
    return {
        "granularity": granularity,
        "kpi": {
            "total_events": len(events),
            "total_visits": action_counts.get("PAGE_VISIT", 0),
            "total_searches": (
                action_counts.get("PERSON_SEARCH", 0)
                + action_counts.get("GOAL_SEARCH", 0)
                + action_counts.get("PATH_FIND", 0)
            ),
            "total_intros": action_counts.get("INTRO_CREATE", 0) + action_counts.get("INTRO_DECIDE", 0),
            "total_imports": (
                action_counts.get("IMPORT_FILE", 0)
                + action_counts.get("AUTO_SOCIAL_SYNC", 0)
                + action_counts.get("OAUTH_CONNECT", 0)
                + action_counts.get("MANUAL_CONNECT", 0)
            ),
            "total_email_reports": action_counts.get("EMAIL_REPORT", 0),
            "total_auths": (
                action_counts.get("LOGIN", 0)
                + action_counts.get("REGISTER", 0)
                + action_counts.get("SOCIAL_LOGIN", 0)
                + action_counts.get("SOCIAL_REGISTER", 0)
            ),
            "total_registrations": action_counts.get("REGISTER", 0) + action_counts.get("SOCIAL_REGISTER", 0),
            "total_social_syncs": action_counts.get("AUTO_SOCIAL_SYNC", 0) + action_counts.get("OAUTH_CONNECT", 0),
            "total_profiles": len(all_profiles),
            "registered_profiles": registered_count,
            "shadow_profiles": shadow_count,
            "total_connections": len(all_conns),
            "unique_countries": len(country_counts),
            "unique_cities": len(city_counts),
        },
        "timeseries": timeseries,
        "platform_breakdown": [
            {"platform": k, "count": v} for k, v in platform_counts.most_common()
        ],
        "intro_status_breakdown": [
            {"status": st.value, "label": INTRO_STATUS_LABELS_TR[st], "count": intro_counts.get(st, 0)}
            for st in IntroStatus
        ],
        "by_country": [
            {"country": k, "count": v, "pct": round(v * 100.0 / total_events, 1)}
            for k, v in country_counts.most_common(10)
        ],
        "by_city": [
            {"city": city, "country": ctry, "count": v}
            for (city, ctry), v in city_counts.most_common(10)
        ],
        "action_breakdown": [
            {
                "action": k,
                "label": ACTION_LABELS_TR.get(k, k),
                "count": v,
                "pct": round(v * 100.0 / total_events, 1),
            }
            for k, v in action_counts.most_common()
        ],
        "top_searches": [
            {"query": q, "count": c} for q, c in query_counts.most_common(10)
        ],
        "recent_events": [
            {
                "id": e.id,
                "event_type": e.event_type,
                "label": ACTION_LABELS_TR.get(e.event_type, e.event_type),
                "user_name": profiles.get(e.user_id, "Ziyaretçi"),
                "country": e.country,
                "city": e.city,
                "query": (e.metadata_json or {}).get("query"),
                "created_at": e.created_at.isoformat(),
            }
            for e in reversed(events[-15:])
        ],
    }


# ---------------------------------------------------------------------------
# YÖNETİCİ İNDEKSLENEN KİŞİ GEZGİNİ, İNCELEME, BİRLEŞTİRME & DÜNYA HARİTASI
# ---------------------------------------------------------------------------

class AdminProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    languages: Optional[list[str]] = None
    company: Optional[str] = None
    job_title: Optional[str] = None
    sector: Optional[str] = None
    university: Optional[str] = None
    is_hidden: Optional[bool] = None
    is_verified: Optional[bool] = None
    social_handles: Optional[dict[str, Any]] = None


class AdminMergeProfilesRequest(BaseModel):
    primary_id: str
    secondary_id: str


@router.get("/indexed-profiles")
def admin_list_indexed_profiles(
    q: str = Query("", description="Ad, şehir, ülke, şirket veya handle araması"),
    profile_type: str = Query("ALL", pattern="^(ALL|REGISTERED|SHADOW)$"),
    country: str = Query("", description="Ülke filtresi"),
    owner_id: str = Query("", description="Bu üyenin hesabından indekslenen kişiler"),
    has_location: bool = Query(False, description="Yalnızca şehir/ülkesi dolu olanlar"),
    page: int = Query(1, ge=1),
    limit: int = Query(100, ge=1, le=200),
    db: Session = Depends(get_db),
    _: Profile = Depends(require_admin),
):
    """Yöneticinin indekslenen tüm profiller arasında gezinmesini, aramasını ve olası mükerrerleri görmesini sağlar."""
    all_profiles = db.query(Profile).order_by(Profile.created_at.desc()).all()
    all_conns = db.query(Connection).all()

    profile_name_map = {p.id: p.full_name for p in all_profiles}
    conn_counts: Counter[str] = Counter()
    owner_neighbor_ids: set[str] = set()
    for c in all_conns:
        conn_counts[c.source_id] += 1
        conn_counts[c.target_id] += 1
        if owner_id:
            if c.source_id == owner_id:
                owner_neighbor_ids.add(c.target_id)
            elif c.target_id == owner_id:
                owner_neighbor_ids.add(c.source_id)

    # Aynı normalleştirilmiş isme sahip olası mükerrer gruplar
    name_groups: dict[str, list[Profile]] = {}
    for p in all_profiles:
        if p.is_hidden:
            continue
        nk = _normalize_text(p.full_name)
        if nk:
            name_groups.setdefault(nk, []).append(p)

    duplicate_groups = [
        {
            "normalized_name": nk,
            "display_name": grp[0].full_name,
            "count": len(grp),
            "profiles": [
                {
                    "id": gp.id,
                    "full_name": gp.full_name,
                    "profile_type": gp.profile_type.value,
                    "city": gp.city,
                    "country": gp.country,
                    "languages": gp.languages or [],
                    "company": gp.company,
                    "social_handles": gp.social_handles or {},
                    "connections_count": conn_counts.get(gp.id, 0),
                }
                for gp in grp
            ],
        }
        for nk, grp in name_groups.items()
        if len(grp) >= 2
    ]

    q_norm = _normalize_text(q)
    c_norm = _normalize_text(country)

    filtered: list[Profile] = []
    for p in all_profiles:
        if owner_id and p.id not in owner_neighbor_ids and p.created_by_id != owner_id:
            continue
        if has_location and not (p.city or p.country):
            continue
        if profile_type != "ALL" and p.profile_type.value != profile_type:
            continue
        if c_norm and _normalize_text(p.country) != c_norm:
            continue
        if q_norm:
            haystack = " ".join(
                [
                    p.full_name or "",
                    p.email or "",
                    p.city or "",
                    p.country or "",
                    p.company or "",
                    p.job_title or "",
                    " ".join(str(v) for v in (p.social_handles or {}).values() if v),
                ]
            )
            if q_norm not in _normalize_text(haystack):
                continue
        filtered.append(p)

    total = len(filtered)
    start = (page - 1) * limit
    page_items = filtered[start : start + limit]

    return {
        "total": total,
        "page": page,
        "limit": limit,
        "duplicate_groups": duplicate_groups[:20],
        "items": [
            {
                "id": p.id,
                "full_name": p.full_name,
                "avatar_url": getattr(p, "avatar_url", None),
                "email": p.email,
                "profile_type": p.profile_type.value,
                "is_verified": p.is_verified,
                "is_hidden": p.is_hidden,
                "is_admin": p.is_admin,
                "city": p.city,
                "country": p.country,
                "languages": p.languages or [],
                "company": p.company,
                "job_title": p.job_title,
                "sector": p.sector,
                "university": p.university,
                "social_handles": p.social_handles or {},
                "connections_count": conn_counts.get(p.id, 0),
                "created_by_name": profile_name_map.get(p.created_by_id) if p.created_by_id else None,
                "created_at": p.created_at.isoformat(),
            }
            for p in page_items
        ],
    }


@router.get("/indexed-profiles/{profile_id}")
def admin_inspect_profile(
    profile_id: str,
    db: Session = Depends(get_db),
    _: Profile = Depends(require_admin),
):
    """Yöneticinin seçilen kişinin tüm profil detaylarını ve bağlantılarını incelemesini sağlar."""
    p = db.query(Profile).filter(Profile.id == profile_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Profil bulunamadı.")

    conns = (
        db.query(Connection)
        .filter((Connection.source_id == p.id) | (Connection.target_id == p.id))
        .all()
    )
    other_ids = [c.target_id if c.source_id == p.id else c.source_id for c in conns]
    others = {op.id: op for op in db.query(Profile).filter(Profile.id.in_(other_ids)).all()} if other_ids else {}

    conn_list = []
    for c in conns:
        oid = c.target_id if c.source_id == p.id else c.source_id
        op = others.get(oid)
        if not op:
            continue
        conn_list.append(
            {
                "connection_id": c.id,
                "other_id": op.id,
                "full_name": op.full_name,
                "avatar_url": getattr(op, "avatar_url", None),
                "profile_type": op.profile_type.value,
                "city": op.city,
                "country": op.country,
                "company": op.company,
                "platforms": c.platforms or [],
                "relationship_type": c.relationship_type.value,
                "warmth_score": graph_repo.compute_warmth_score(p.id, op.id),
            }
        )

    return {
        "profile": {
            "id": p.id,
            "full_name": p.full_name,
            "avatar_url": getattr(p, "avatar_url", None),
            "email": p.email,
            "profile_type": p.profile_type.value,
            "is_verified": p.is_verified,
            "is_hidden": p.is_hidden,
            "is_admin": p.is_admin,
            "city": p.city,
            "country": p.country,
            "languages": p.languages or [],
            "company": p.company,
            "job_title": p.job_title,
            "sector": p.sector,
            "university": p.university,
            "social_handles": p.social_handles or {},
            "verification_badges": p.verification_badges or [],
            "created_at": p.created_at.isoformat(),
        },
        "connections": conn_list,
    }


@router.patch("/indexed-profiles/{profile_id}")
def admin_update_profile(
    profile_id: str,
    payload: AdminProfileUpdate,
    db: Session = Depends(get_db),
    admin_user: Profile = Depends(require_admin),
):
    p = db.query(Profile).filter(Profile.id == profile_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Profil bulunamadı.")

    data = payload.model_dump(exclude_unset=True)
    if "social_handles" in data and data["social_handles"] is not None:
        merged = dict(p.social_handles or {})
        merged.update({k: v.strip() if isinstance(v, str) else v for k, v in data["social_handles"].items() if v is not None})
        p.social_handles = {k: v for k, v in merged.items() if v}
        del data["social_handles"]

    for k, v in data.items():
        setattr(p, k, v)

    db.add(p)
    db.commit()
    db.refresh(p)
    graph_repo.upsert_node(p)
    record_event(db, "ADMIN_UPDATE_PROFILE", user=admin_user, metadata={"target_id": p.id})
    return {"status": "updated", "id": p.id, "full_name": p.full_name}


@router.post("/merge-profiles")
def admin_merge_profiles(
    payload: AdminMergeProfilesRequest,
    db: Session = Depends(get_db),
    admin_user: Profile = Depends(require_admin),
):
    """Yöneticinin gördüğü aynı kişileri veri kaybı olmadan tek hesapta birleştirmesini sağlar."""
    if payload.primary_id == payload.secondary_id:
        raise HTTPException(status_code=400, detail="Birleştirme için iki farklı profil seçilmelidir.")

    primary = db.query(Profile).filter(Profile.id == payload.primary_id).first()
    secondary = db.query(Profile).filter(Profile.id == payload.secondary_id).first()
    if not primary or not secondary:
        raise HTTPException(status_code=404, detail="Profillerden biri bulunamadı.")

    # Kayıtlı üye (REGISTERED) varsa her zaman ana hesap olarak korunur
    if primary.profile_type == ProfileType.SHADOW and secondary.profile_type == ProfileType.REGISTERED:
        primary, secondary = secondary, primary

    merged_name = secondary.full_name
    ok = merge_profiles_lossless(db, primary, secondary.id)
    if not ok:
        raise HTTPException(status_code=400, detail="Profiller birleştirilemedi.")

    db.commit()
    db.refresh(primary)
    graph_repo.rebuild_from_db(db.query(Profile).all(), db.query(Connection).all())
    record_event(
        db,
        "ADMIN_MERGE_PROFILES",
        user=admin_user,
        metadata={"primary_id": primary.id, "secondary_name": merged_name},
    )
    return {
        "status": "merged",
        "primary_id": primary.id,
        "primary_name": primary.full_name,
        "merged_secondary_name": merged_name,
    }


@router.delete("/indexed-profiles/{profile_id}")
def admin_delete_profile(
    profile_id: str,
    db: Session = Depends(get_db),
    admin_user: Profile = Depends(require_admin),
):
    if profile_id == admin_user.id:
        raise HTTPException(status_code=400, detail="Kendi yönetici hesabınızı silemezsiniz.")
    p = db.query(Profile).filter(Profile.id == profile_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Profil bulunamadı.")

    db.query(IntroRequest).filter(
        (IntroRequest.requester_id == p.id) | (IntroRequest.target_id == p.id)
    ).delete(synchronize_session=False)
    db.query(Connection).filter(
        (Connection.source_id == p.id) | (Connection.target_id == p.id)
    ).delete(synchronize_session=False)
    db.delete(p)
    db.commit()
    graph_repo.remove_node(profile_id)
    return {"status": "deleted", "id": profile_id}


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
}


CLUSTER_COLORS = [
    "#06b6d4", "#f59e0b", "#ec4899", "#10b981", "#a855f7",
    "#3b82f6", "#f97316", "#84cc16", "#14b8a6", "#e11d48",
    "#eab308", "#8b5cf6", "#22d3ee", "#fb7185", "#34d399",
]


_ADMIN_SNAPSHOT_CACHE: dict[str, tuple[float, Any]] = {}
_ADMIN_CACHE_TTL_SEC = 20.0


def _invalidate_admin_cache() -> None:
    _ADMIN_SNAPSHOT_CACHE.clear()


@router.get("/global-map")
def admin_global_map_snapshot(
    owner_id: str = Query("", description="Opsiyonel üye filtresi"),
    refresh: bool = Query(False, description="Önbelleği atlayıp taze veri üret"),
    db: Session = Depends(get_db),
    _: Profile = Depends(require_admin),
):
    """Sistemdeki tüm indekslenen kişileri (konumu bilinenler + ağ/dil tahmini + konumsuz küme) Dünya Haritasında gösterir."""
    cache_key = f"map:{owner_id}"
    if not refresh and cache_key in _ADMIN_SNAPSHOT_CACHE:
        ts, cached_val = _ADMIN_SNAPSHOT_CACHE[cache_key]
        if (time.monotonic() - ts) < _ADMIN_CACHE_TTL_SEC:
            return cached_val
    all_profiles = (
        db.query(Profile)
        .filter(Profile.is_hidden == False)
        .order_by(Profile.created_at.desc())
        .limit(15000)
        .all()
    )
    prof_map = {p.id: p for p in all_profiles}
    conns = db.query(Connection).all()

    neighbors_map: dict[str, list[str]] = {}
    for c in conns:
        neighbors_map.setdefault(c.source_id, []).append(c.target_id)
        neighbors_map.setdefault(c.target_id, []).append(c.source_id)

    if owner_id:
        owner_neighbor_ids = set(neighbors_map.get(owner_id, []))
        profiles = [
            p for p in all_profiles
            if p.id == owner_id or p.id in owner_neighbor_ids or p.created_by_id == owner_id
        ]
    else:
        profiles = all_profiles

    node_ids = {p.id for p in profiles}

    # Birbiriyle bağlantısı olmayan ağ kümelerine farklı renk atamak için Union-Find
    parent: dict[str, str] = {nid: nid for nid in node_ids}

    def find_root(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union_nodes(a: str, b: str) -> None:
        ra, rb = find_root(a), find_root(b)
        if ra != rb:
            parent[rb] = ra

    deg: Counter[str] = Counter()
    raw_edges = []
    for c in conns:
        if c.source_id in node_ids and c.target_id in node_ids:
            deg[c.source_id] += 1
            deg[c.target_id] += 1
            union_nodes(c.source_id, c.target_id)
            raw_edges.append(c)

    # Küme büyüklüğüne göre sırala ki büyük ağlar ana renkleri alsın
    comp_sizes: Counter[str] = Counter()
    for nid in node_ids:
        comp_sizes[find_root(nid)] += 1
    root_to_cid: dict[str, int] = {
        root: idx for idx, (root, _) in enumerate(comp_sizes.most_common())
    }

    edges = [
        {
            "source": c.source_id,
            "target": c.target_id,
            "relationship_type": c.relationship_type.value,
            "platforms": c.platforms or ["manual"],
            "warmth_score": float(c.base_strength),
            "mutual_friends_count": 0,
            "cluster_id": root_to_cid[find_root(c.source_id)],
            "cluster_color": CLUSTER_COLORS[root_to_cid[find_root(c.source_id)] % len(CLUSTER_COLORS)],
        }
        for c in raw_edges
    ]

    nodes = []
    for p in profiles:
        map_city = p.city
        map_country = p.country
        location_source = "explicit"

        if not (map_city or "").strip() and not (map_country or "").strip():
            # 1) Oluşturan üyenin konumu
            owner = prof_map.get(p.created_by_id) if p.created_by_id else None
            if owner and ((owner.city or "").strip() or (owner.country or "").strip()):
                map_city = owner.city
                map_country = owner.country
                location_source = "network"
            else:
                # 2) Doğrudan bağlı komşulardan konumu bilinen ilk kişi
                found_nb = None
                for nid in neighbors_map.get(p.id, []):
                    nb = prof_map.get(nid)
                    if nb and ((nb.city or "").strip() or (nb.country or "").strip()):
                        found_nb = nb
                        break
                if found_nb:
                    map_city = found_nb.city
                    map_country = found_nb.country
                    location_source = "network"
                else:
                    # 3) Dil bilgisi üzerinden ülke tahmini
                    inferred_country = None
                    for lang in (p.languages or []):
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

        cid = root_to_cid[find_root(p.id)]
        nodes.append(
            {
                "id": p.id,
                "full_name": p.full_name,
                "avatar_url": getattr(p, "avatar_url", None),
                "profile_type": p.profile_type.value,
                "job_title": p.job_title,
                "company": p.company,
                "city": p.city,
                "country": p.country,
                "map_city": map_city,
                "map_country": map_country,
                "location_source": location_source,
                "languages": p.languages or [],
                "sector": p.sector,
                "is_notable": p.is_notable,
                "is_verified": p.is_verified,
                "degree": deg.get(p.id, 0),
                "cluster_id": cid,
                "cluster_color": CLUSTER_COLORS[cid % len(CLUSTER_COLORS)],
                "is_self": False,
            }
        )
    result = {"nodes": nodes, "edges": edges, "total_profiles": len(nodes), "total_clusters": len(root_to_cid)}
    _ADMIN_SNAPSHOT_CACHE[cache_key] = (time.monotonic(), result)
    return result


@router.get("/global-network")
def admin_global_network(
    cluster_id: Optional[int] = Query(default=None, ge=0),
    max_nodes: int = Query(default=220, ge=30, le=500),
    db: Session = Depends(get_db),
    _: Profile = Depends(require_admin),
):
    """
    Yöneticinin sistemdeki tüm bağlantıları — birbirinden kopuk gruplar dahil —
    sinir hücresi ağı (nöron-sinaps) şeklinde tek ekranda incelemesini sağlar.
    """
    import networkx as nx

    all_profiles = db.query(Profile).filter(Profile.is_hidden == False).all()
    prof_map = {p.id: p for p in all_profiles}
    all_conns = db.query(Connection).all()

    g = nx.Graph()
    for p in all_profiles:
        g.add_node(p.id)
    for c in all_conns:
        if c.source_id in prof_map and c.target_id in prof_map:
            g.add_edge(
                c.source_id,
                c.target_id,
                relationship_type=c.relationship_type.value,
                platforms=c.platforms or ["manual"],
                warmth_score=float(c.base_strength),
            )

    raw_components = sorted(nx.connected_components(g), key=lambda comp: len(comp), reverse=True)
    clusters_meta = []
    node_to_cluster: dict[str, int] = {}

    for idx, comp in enumerate(raw_components):
        comp_list = list(comp)
        for nid in comp_list:
            node_to_cluster[nid] = idx
        # Küme merkezi (hub): en çok bağlantılı REGISTERED (yoksa en yüksek dereceli) kişi
        hub_id = max(
            comp_list,
            key=lambda nid: (
                1 if prof_map[nid].profile_type == ProfileType.REGISTERED else 0,
                g.degree(nid),
            ),
        )
        reg_cnt = sum(1 for nid in comp_list if prof_map[nid].profile_type == ProfileType.REGISTERED)
        clusters_meta.append(
            {
                "cluster_id": idx,
                "label": prof_map[hub_id].full_name,
                "hub_id": hub_id,
                "size": len(comp_list),
                "registered_count": reg_cnt,
                "shadow_count": len(comp_list) - reg_cnt,
                "color": CLUSTER_COLORS[idx % len(CLUSTER_COLORS)],
            }
        )

    selected_ids: list[str] = []
    selected_set: set[str] = set()

    def _select_balanced_from_component(comp_nodes: list[str], hub_id: str, quota: int) -> list[str]:
        """
        Aynı kümedeki TÜM kayıtlı üyelerin (örn. Hasan Güneyli, Kiralık Makine, Kiralık İş Makinesi)
        kendi ağ yumaklarını eşit ve dengeli şekilde göstermek için çok-merkezli (round-robin)
        seçim yapar; ortak köprü düğümlere öncelik verir.
        """
        regs = sorted(
            [nid for nid in comp_nodes if prof_map[nid].profile_type == ProfileType.REGISTERED],
            key=lambda nid: g.degree(nid),
            reverse=True,
        )
        hubs = [nid for nid in regs if g.degree(nid) > 0]
        if not hubs:
            hubs = [hub_id]

        chosen: list[str] = []
        chosen_set: set[str] = set()

        def _add(nid: str) -> bool:
            if nid not in chosen_set and len(chosen) < quota:
                chosen_set.add(nid)
                chosen.append(nid)
                return True
            return False

        # 1) Önce kümedeki tüm kayıtlı üyeleri ekle
        for nid in regs:
            _add(nid)
        _add(hub_id)

        if len(chosen) >= quota or len(comp_nodes) <= len(chosen):
            return chosen

        # 2) Her hub için komşularını hazırla: birden fazla hub'a bağlı ortak köprüler en önde
        hub_set = set(hubs)
        hub_queues: list[list[str]] = []
        for h in hubs:
            nbs = [
                nb
                for nb in g.neighbors(h)
                if nb not in chosen_set
            ]
            # Ortak bağlantılara (derece > 1) öncelik ver ki ağlar arası köprüler de görünsün
            nbs.sort(key=lambda nb: (1 if g.degree(nb) > 1 else 0, g.degree(nb)), reverse=True)
            hub_queues.append(nbs)

        # 3) Round-robin: her turda her hub'dan 1 komşu al, böylece büyük tek bir hesap diğerlerini boğmaz
        ptrs = [0] * len(hub_queues)
        while len(chosen) < quota:
            progressed = False
            for idx_h, q in enumerate(hub_queues):
                while ptrs[idx_h] < len(q) and q[ptrs[idx_h]] in chosen_set:
                    ptrs[idx_h] += 1
                if ptrs[idx_h] < len(q):
                    _add(q[ptrs[idx_h]])
                    ptrs[idx_h] += 1
                    progressed = True
                    if len(chosen) >= quota:
                        break
            if not progressed:
                break

        # 4) Hâlâ kota kaldıysa BFS sırasıyla geri kalanları tamamla
        if len(chosen) < quota:
            for _, v in nx.bfs_edges(g, hub_id):
                _add(v)
                if len(chosen) >= quota:
                    break

        return chosen

    if cluster_id is not None and 0 <= cluster_id < len(raw_components):
        hub = clusters_meta[cluster_id]["hub_id"]
        comp_nodes = list(raw_components[cluster_id])
        for nid in _select_balanced_from_component(comp_nodes, hub, max_nodes):
            if nid not in selected_set:
                selected_set.add(nid)
                selected_ids.append(nid)
    else:
        # Tüm kopuk grupların genel görünümü: küçük gruplara ihtiyacı kadar, büyük gruplara kalan kotayı dengeli ver
        active_indices = list(range(min(len(raw_components), 15)))
        remaining_budget = max_nodes
        # Önce küçük kümeler (<= 8 kişi) tam alınsın, kalan kota büyük kümelere orantılı dağılsın
        small_indices = [i for i in active_indices if len(raw_components[i]) <= 8]
        large_indices = [i for i in active_indices if len(raw_components[i]) > 8]

        for idx in small_indices:
            hub = clusters_meta[idx]["hub_id"]
            comp_nodes = list(raw_components[idx])
            take = min(len(comp_nodes), remaining_budget)
            for nid in _select_balanced_from_component(comp_nodes, hub, take):
                if nid not in selected_set:
                    selected_set.add(nid)
                    selected_ids.append(nid)
                    remaining_budget -= 1

        if large_indices and remaining_budget > 0:
            total_large = sum(len(raw_components[i]) for i in large_indices)
            for pos, idx in enumerate(large_indices):
                hub = clusters_meta[idx]["hub_id"]
                comp_nodes = list(raw_components[idx])
                if pos == len(large_indices) - 1:
                    quota = remaining_budget
                else:
                    share = max(24, int(remaining_budget * (len(comp_nodes) / max(1, total_large))))
                    quota = min(share, remaining_budget)
                picked = _select_balanced_from_component(comp_nodes, hub, quota)
                for nid in picked:
                    if nid not in selected_set and len(selected_ids) < max_nodes:
                        selected_set.add(nid)
                        selected_ids.append(nid)
                        remaining_budget -= 1

    nodes_out = []
    for nid in selected_ids:
        p = prof_map[nid]
        cid = node_to_cluster.get(nid, 0)
        deg_val = int(g.degree(nid))
        is_major_hub = (
            (cid < len(clusters_meta) and nid == clusters_meta[cid]["hub_id"])
            or (p.profile_type == ProfileType.REGISTERED and deg_val >= 5)
        )
        nodes_out.append(
            {
                "id": p.id,
                "full_name": p.full_name,
                "avatar_url": getattr(p, "avatar_url", None),
                "profile_type": p.profile_type.value,
                "job_title": p.job_title,
                "company": p.company,
                "city": p.city,
                "country": p.country,
                "languages": p.languages or [],
                "degree": deg_val,
                "cluster_id": cid,
                "cluster_color": CLUSTER_COLORS[cid % len(CLUSTER_COLORS)],
                "is_hub": is_major_hub,
            }
        )

    edges_out = []
    for u, v, attrs in g.subgraph(selected_set).edges(data=True):
        cid = node_to_cluster.get(u, 0)
        edges_out.append(
            {
                "source": u,
                "target": v,
                "relationship_type": attrs.get("relationship_type", "ACQUAINTANCE"),
                "platforms": attrs.get("platforms", ["manual"]),
                "warmth_score": attrs.get("warmth_score", 40.0),
                "cluster_color": CLUSTER_COLORS[cid % len(CLUSTER_COLORS)],
            }
        )

    return {
        "total_profiles": len(all_profiles),
        "total_clusters": len(clusters_meta),
        "clusters": clusters_meta[:20],
        "nodes": nodes_out,
        "edges": edges_out,
    }


@router.get("/scheduler-status")
def admin_scheduler_status(_: Profile = Depends(require_admin)):
    """Otomatik periyodik bağlantı senkronizasyon zamanlayıcısının durumunu döner."""
    from app.services.auto_browser_sync import auto_sync_manager

    return auto_sync_manager.get_scheduler_status()


@router.post("/scheduler-run-now")
async def admin_scheduler_run_now(_: Profile = Depends(require_admin)):
    """Kayıtlı tüm sosyal medya oturumları için arka plan yeni bağlantı taramasını hemen başlatır."""
    from app.services.auto_browser_sync import auto_sync_manager

    return await auto_sync_manager.run_periodic_sweep_now(force=True)


class SchedulerConfigPayload(BaseModel):
    enabled: Optional[bool] = None
    interval_minutes: Optional[int] = Field(default=None, ge=15, le=1440)


@router.post("/scheduler-config")
def admin_scheduler_config(
    payload: SchedulerConfigPayload,
    _: Profile = Depends(require_admin),
):
    """Otomatik yeni bağlantı senkronizasyonunun açık/kapalı durumunu ve aralığını günceller."""
    from app.services.auto_browser_sync import auto_sync_manager

    return auto_sync_manager.update_scheduler_config(
        enabled=payload.enabled, interval_minutes=payload.interval_minutes
    )


class DiscoveryConfigPayload(BaseModel):
    enabled: Optional[bool] = None
    interval_minutes: Optional[int] = Field(default=None, ge=1, le=1440)
    max_profiles_per_platform: Optional[int] = Field(default=None, ge=1, le=20)
    auto_merge_enabled: Optional[bool] = None
    platforms_enabled: Optional[list[str]] = None
    seed_handles: Optional[dict[str, list[str]]] = None
    search_queries: Optional[list[str]] = None


class DiscoveryRunPayload(BaseModel):
    platforms: Optional[list[str]] = None
    seed_handles: Optional[dict[str, list[str]]] = None
    max_profiles_per_platform: int = Field(default=4, ge=1, le=20)
    search_query: Optional[str] = None


class DiscoveryQueuePayload(BaseModel):
    queries: Optional[list[str]] = None
    seed_handles: Optional[dict[str, list[str]]] = None


@router.get("/export-profiles")
def admin_export_profiles_csv(
    db: Session = Depends(get_db),
    _: Profile = Depends(require_admin),
):
    """İndekslenen tüm profilleri akışlı (streaming, O(1) bellek) UTF-8 CSV dosyası olarak dışa aktarır."""
    def _row_stream():
        header_buf = io.StringIO()
        csv.writer(header_buf).writerow([
            "id",
            "full_name",
            "profile_type",
            "email",
            "city",
            "country",
            "company",
            "job_title",
            "sector",
            "languages",
            "avatar_url",
            "social_handles",
            "created_at",
        ])
        yield "\ufeff" + header_buf.getvalue()

        query = db.query(Profile).order_by(Profile.created_at.desc()).yield_per(1000)
        for p in query:
            row_buf = io.StringIO()
            csv.writer(row_buf).writerow([
                p.id,
                p.full_name,
                p.profile_type.value,
                p.email or "",
                p.city or "",
                p.country or "",
                p.company or "",
                p.job_title or "",
                p.sector or "",
                ",".join(p.languages or []),
                getattr(p, "avatar_url", None) or "",
                ";".join(f"{k}:{v}" for k, v in (p.social_handles or {}).items() if v),
                p.created_at.isoformat() if p.created_at else "",
            ])
            yield row_buf.getvalue()

    return StreamingResponse(
        _row_stream(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="howconnect_indexed_profiles.csv"'},
    )


@router.get("/discovery-status")
def admin_discovery_status(_: Profile = Depends(require_admin)):
    """Kullanıcı girişi beklemeden çalışan otonom sosyal keşif motorunun durumunu döner."""
    from app.services.auto_discovery import discovery_engine

    return discovery_engine.get_status()


@router.post("/discovery-config")
def admin_discovery_config(
    payload: DiscoveryConfigPayload,
    _: Profile = Depends(require_admin),
):
    """Otonom sosyal keşif motorunun çalışma aralığını, platformlarını, hızını ve otomatik birleştirmeyi günceller."""
    from app.services.auto_discovery import discovery_engine

    return discovery_engine.update_config(
        enabled=payload.enabled,
        interval_minutes=payload.interval_minutes,
        max_profiles_per_platform=payload.max_profiles_per_platform,
        auto_merge_enabled=payload.auto_merge_enabled,
        platforms_enabled=payload.platforms_enabled,
        seed_handles=payload.seed_handles,
        search_queries=payload.search_queries,
    )


@router.post("/discovery-run-now")
async def admin_discovery_run_now(
    payload: Optional[DiscoveryRunPayload] = None,
    _: Profile = Depends(require_admin),
):
    """Otonom sosyal ağ keşfini arka planda hemen tetikler (giriş, şifre veya onay beklemeden)."""
    import asyncio
    from app.services.auto_discovery import discovery_engine

    if discovery_engine.running:
        return {"status": "already_running", **discovery_engine.get_status()}

    p = payload or DiscoveryRunPayload()
    asyncio.create_task(
        discovery_engine.run_once(
            platforms=p.platforms,
            seed_handles=p.seed_handles,
            max_profiles_per_platform=p.max_profiles_per_platform,
            search_query=p.search_query,
        )
    )
    return {"status": "started", **discovery_engine.get_status()}


@router.post("/discovery-stop")
def admin_discovery_stop(_: Profile = Depends(require_admin)):
    """Aktif çalışan otonom keşif turunu güvenli biçimde durdurur."""
    from app.services.auto_discovery import discovery_engine

    return discovery_engine.stop_current_run()


@router.post("/discovery-queue")
def admin_discovery_queue(
    payload: DiscoveryQueuePayload,
    _: Profile = Depends(require_admin),
):
    """Otonom tarama kuyruğuna özel şehir/ülke/konu arama sorguları veya tohum hesaplar ekler."""
    from app.services.auto_discovery import discovery_engine

    return discovery_engine.add_search_queries(
        queries=payload.queries,
        seed_handles=payload.seed_handles,
    )


@router.post("/auto-merge")
def admin_auto_merge_profiles(
    db: Session = Depends(get_db),
    admin_user: Profile = Depends(require_admin),
):
    """
    Farklı hesaplardan indekslenen kişiler arasında isim-soyisim, ülke, şehir ve konuştuğu dili
    aynı olanları (veya aynı sosyal medya kimliğini paylaşanları) otomatik tek kişide birleştirir.
    """
    res = auto_merge_matching_profiles(db)
    if res["merged_count"] > 0:
        graph_repo.rebuild_from_db(db.query(Profile).all(), db.query(Connection).all())
        _invalidate_admin_cache()
        record_event(
            db,
            "ADMIN_AUTO_MERGE",
            user=admin_user,
            metadata={"merged_count": res["merged_count"]},
        )
    return res
