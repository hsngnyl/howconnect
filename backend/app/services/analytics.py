from datetime import datetime, timedelta, timezone
import random
from typing import Any, Optional
from fastapi import Request
from sqlalchemy.orm import Session

from app.models.entities import AnalyticsEvent, Profile


def record_event(
    db: Session,
    event_type: str,
    user: Optional[Profile] = None,
    request: Optional[Request] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    country = (user.country if user and user.country else None)
    city = (user.city if user and user.city else None)

    if request is not None:
        country = request.headers.get("cf-ipcountry") or request.headers.get("x-country") or country
        city = request.headers.get("x-city") or city

    ev = AnalyticsEvent(
        event_type=event_type,
        user_id=user.id if user else None,
        country=country or "Türkiye",
        city=city or "İstanbul",
        metadata_json=metadata or {},
    )
    db.add(ev)
    try:
        db.commit()
    except Exception:
        db.rollback()


def seed_analytics_if_empty(db: Session) -> None:
    if db.query(AnalyticsEvent).count() > 0:
        return

    now = datetime.now(timezone.utc)
    rng = random.Random(101)
    profiles = db.query(Profile).limit(8).all()
    user_ids = [p.id for p in profiles] if profiles else [None]

    geo_pool = [
        ("Türkiye", "İstanbul", 35),
        ("Türkiye", "Ankara", 18),
        ("Türkiye", "İzmir", 12),
        ("İsviçre", "Zürih", 11),
        ("ABD", "San Francisco", 9),
        ("Almanya", "Münih", 7),
        ("İngiltere", "Londra", 8),
    ]
    weighted_geos = []
    for ctry, cty, w in geo_pool:
        weighted_geos.extend([(ctry, cty)] * w)

    sample_queries = [
        "ABD elektrik mühendisi",
        "İsviçre fabrika genel müdürü",
        "Üniversite rektörü",
        "Dr. Selin Arslan",
        "Markus Weber",
        "Yapay Zeka kurucu",
        "Finans direktörü Londra",
    ]
    action_pool = [
        "PAGE_VISIT",
        "PAGE_VISIT",
        "PAGE_VISIT",
        "PERSON_SEARCH",
        "GOAL_SEARCH",
        "PATH_FIND",
        "LOGIN",
        "MANUAL_CONNECT",
        "INTRO_CREATE",
        "IMPORT_FILE",
        "EMAIL_REPORT",
    ]

    events: list[AnalyticsEvent] = []

    # Son 24 saat (saatlik grafik için yoğunluk)
    for h in range(24):
        ts_base = now - timedelta(hours=h)
        count = rng.randint(4, 12)
        for _ in range(count):
            ctry, cty = rng.choice(weighted_geos)
            ev_type = rng.choice(action_pool)
            meta = {"query": rng.choice(sample_queries)} if "SEARCH" in ev_type else {}
            events.append(
                AnalyticsEvent(
                    event_type=ev_type,
                    user_id=rng.choice(user_ids),
                    country=ctry,
                    city=cty,
                    metadata_json=meta,
                    created_at=ts_base - timedelta(minutes=rng.randint(0, 55)),
                )
            )

    # Son 30 gün (günlük / haftalık grafik için)
    for d in range(1, 31):
        ts_base = now - timedelta(days=d)
        count = rng.randint(8, 22)
        for _ in range(count):
            ctry, cty = rng.choice(weighted_geos)
            ev_type = rng.choice(action_pool)
            meta = {"query": rng.choice(sample_queries)} if "SEARCH" in ev_type else {}
            events.append(
                AnalyticsEvent(
                    event_type=ev_type,
                    user_id=rng.choice(user_ids),
                    country=ctry,
                    city=cty,
                    metadata_json=meta,
                    created_at=ts_base - timedelta(hours=rng.randint(0, 22)),
                )
            )

    # Son 12 ay ve geçmiş yıllar (aylık & yıllık grafik için)
    for m in range(1, 18):
        ts_base = now - timedelta(days=m * 30)
        count = rng.randint(15, 35)
        for _ in range(count):
            ctry, cty = rng.choice(weighted_geos)
            ev_type = rng.choice(action_pool)
            meta = {"query": rng.choice(sample_queries)} if "SEARCH" in ev_type else {}
            events.append(
                AnalyticsEvent(
                    event_type=ev_type,
                    user_id=rng.choice(user_ids),
                    country=ctry,
                    city=cty,
                    metadata_json=meta,
                    created_at=ts_base - timedelta(days=rng.randint(0, 25)),
                )
            )

    db.bulk_save_objects(events)
    db.commit()
