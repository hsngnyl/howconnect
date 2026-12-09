from datetime import datetime, timezone
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.entities import (
    ConnectedAccount,
    Connection,
    Profile,
    RELATIONSHIP_BASE_STRENGTH,
    RelationshipType,
)
from app.models.schemas import (
    BulkLabelRequest,
    ConnectionOut,
    ManualConnectionCreate,
    MockOAuthConnectRequest,
    ProfileOut,
)
from app.repositories.graph_repository import graph_repo
from app.services.analytics import record_event
from app.services.entity_resolution import resolve_or_create_profile
from app.services.import_parsers import (
    parse_generic_social_json,
    parse_instagram_json,
    parse_linkedin_csv,
)

router = APIRouter(prefix="/connections", tags=["Bağlantılar & İçe Aktarma"])


def _upsert_db_connection(
    db: Session,
    source_id: str,
    target_id: str,
    platforms: list[str],
    relationship_type: RelationshipType,
    notes: str | None = None,
) -> Connection:
    existing = (
        db.query(Connection)
        .filter(
            ((Connection.source_id == source_id) & (Connection.target_id == target_id))
            | ((Connection.source_id == target_id) & (Connection.target_id == source_id))
        )
        .first()
    )
    strength = RELATIONSHIP_BASE_STRENGTH.get(relationship_type, 40)
    if existing:
        existing.platforms = list(dict.fromkeys((existing.platforms or []) + platforms))
        if strength > existing.base_strength:
            existing.relationship_type = relationship_type
            existing.base_strength = strength
        if notes:
            existing.notes = notes
        db.add(existing)
        db.flush()
        return existing

    conn = Connection(
        source_id=source_id,
        target_id=target_id,
        platforms=list(dict.fromkeys(platforms)),
        relationship_type=relationship_type,
        base_strength=strength,
        notes=notes,
    )
    db.add(conn)
    db.flush()
    return conn


@router.get("", response_model=list[ConnectionOut])
def list_my_connections(
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    conns = (
        db.query(Connection)
        .filter((Connection.source_id == current_user.id) | (Connection.target_id == current_user.id))
        .all()
    )
    other_ids = [c.target_id if c.source_id == current_user.id else c.source_id for c in conns]
    profiles = {p.id: p for p in db.query(Profile).filter(Profile.id.in_(other_ids)).all()} if other_ids else {}

    out: list[ConnectionOut] = []
    for c in conns:
        other_id = c.target_id if c.source_id == current_user.id else c.source_id
        other = profiles.get(other_id)
        if not other:
            continue
        mutual = graph_repo.get_mutual_friends_count(current_user.id, other_id)
        warmth = graph_repo.compute_warmth_score(current_user.id, other_id)
        out.append(
            ConnectionOut(
                id=c.id,
                source_id=c.source_id,
                target_id=c.target_id,
                target_profile=ProfileOut.model_validate(other),
                platforms=c.platforms or ["manual"],
                relationship_type=c.relationship_type,
                base_strength=c.base_strength,
                mutual_friends_count=mutual,
                warmth_score=warmth,
                notes=c.notes,
            )
        )
    out.sort(key=lambda x: x.warmth_score, reverse=True)
    return out


@router.post("/manual", response_model=ConnectionOut)
def add_manual_connection(
    payload: ManualConnectionCreate,
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    handles = payload.social_handles.model_dump(exclude_none=True) if payload.social_handles else {}
    target, _ = resolve_or_create_profile(
        db=db,
        creator_id=current_user.id,
        full_name=payload.full_name,
        email=payload.email,
        social_handles=handles,
        city=payload.city,
        country=payload.country,
        sector=payload.sector,
        company=payload.company,
        job_title=payload.job_title,
        university=payload.university,
    )
    conn = _upsert_db_connection(
        db=db,
        source_id=current_user.id,
        target_id=target.id,
        platforms=payload.platforms or ["manual"],
        relationship_type=payload.relationship_type,
        notes=payload.notes,
    )
    db.commit()
    db.refresh(target)
    db.refresh(conn)

    graph_repo.upsert_node(target)
    graph_repo.upsert_edge(conn)
    record_event(db, "MANUAL_CONNECT", user=current_user, metadata={"target": target.full_name})

    return ConnectionOut(
        id=conn.id,
        source_id=conn.source_id,
        target_id=conn.target_id,
        target_profile=ProfileOut.model_validate(target),
        platforms=conn.platforms,
        relationship_type=conn.relationship_type,
        base_strength=conn.base_strength,
        mutual_friends_count=graph_repo.get_mutual_friends_count(current_user.id, target.id),
        warmth_score=graph_repo.compute_warmth_score(current_user.id, target.id),
        notes=conn.notes,
    )


@router.post("/bulk-label")
def bulk_label_connections(
    payload: BulkLabelRequest,
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    conns = (
        db.query(Connection)
        .filter(
            Connection.id.in_(payload.connection_ids),
            (Connection.source_id == current_user.id) | (Connection.target_id == current_user.id),
        )
        .all()
    )
    new_strength = RELATIONSHIP_BASE_STRENGTH[payload.relationship_type]
    for c in conns:
        c.relationship_type = payload.relationship_type
        c.base_strength = new_strength
        db.add(c)
    db.commit()

    for c in conns:
        graph_repo.upsert_edge(c)

    return {"updated_count": len(conns), "relationship_type": payload.relationship_type.value}


@router.post("/import")
async def import_connections_file(
    platform: str = Form(...),
    default_relationship: RelationshipType = Form(RelationshipType.ACQUAINTANCE),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    raw = await file.read()
    content = raw.decode("utf-8-sig", errors="replace")

    if platform == "linkedin":
        parsed = parse_linkedin_csv(content)
    elif platform == "instagram":
        parsed = parse_instagram_json(content)
    elif platform in {"facebook", "x"}:
        parsed = parse_generic_social_json(content, platform)
    else:
        raise HTTPException(status_code=400, detail="Desteklenmeyen platform türü.")

    created_shadows = 0
    matched_existing = 0
    edges_processed = 0

    for item in parsed:
        target, is_new = resolve_or_create_profile(
            db=db,
            creator_id=current_user.id,
            full_name=item["full_name"],
            email=item.get("email"),
            social_handles=item.get("social_handles", {}),
            city=item.get("city"),
            country=item.get("country"),
            sector=item.get("sector"),
            company=item.get("company"),
            job_title=item.get("job_title"),
            university=item.get("university"),
        )
        if is_new:
            created_shadows += 1
        else:
            matched_existing += 1

        conn = _upsert_db_connection(
            db=db,
            source_id=current_user.id,
            target_id=target.id,
            platforms=[item.get("platform", platform)],
            relationship_type=default_relationship,
        )
        edges_processed += 1
        graph_repo.upsert_node(target)
        graph_repo.upsert_edge(conn)

    db.commit()
    record_event(db, "IMPORT_FILE", user=current_user, metadata={"platform": platform, "count": len(parsed)})
    return {
        "platform": platform,
        "total_parsed": len(parsed),
        "created_shadow_profiles": created_shadows,
        "matched_existing_profiles": matched_existing,
        "edges_processed": edges_processed,
    }


@router.get("/templates/{platform}")
def download_sample_template(platform: str):
    if platform == "linkedin":
        csv_text = (
            "First Name,Last Name,URL,Email Address,Company,Position,City,Country\n"
            "Kerem,Demir,https://www.linkedin.com/in/kerem-demir,kerem@ornek.com,Aselsan,Elektrik Mühendisi,Ankara,Türkiye\n"
            "Elena,Weber,https://www.linkedin.com/in/elena-weber,,ABB Switzerland,Fabrika Genel Müdürü,Zürih,İsviçre\n"
        )
        return PlainTextResponse(
            content=csv_text,
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=linkedin_connections_ornek.csv"},
        )
    if platform == "instagram":
        json_text = (
            '[\n'
            '  {"full_name": "Zeynep Kaya", "username": "zeynepkaya.art", "city": "İstanbul", "country": "Türkiye"},\n'
            '  {"full_name": "Murat Aydın", "username": "murat_aydin_eng", "city": "San Francisco", "country": "ABD"}\n'
            ']\n'
        )
        return PlainTextResponse(
            content=json_text,
            media_type="application/json",
            headers={"Content-Disposition": "attachment; filename=instagram_baglantilar_ornek.json"},
        )
    if platform in {"facebook", "x"}:
        json_text = (
            '[\n'
            '  {"name": "Deniz Şahin", "username": "denizsahin", "city": "İzmir", "country": "Türkiye"},\n'
            '  {"name": "Caner Öztürk", "username": "canerozturk", "company": "Trendyol", "city": "İstanbul", "country": "Türkiye"}\n'
            ']\n'
        )
        return PlainTextResponse(
            content=json_text,
            media_type="application/json",
            headers={"Content-Disposition": f"attachment; filename={platform}_baglantilar_ornek.json"},
        )
    raise HTTPException(status_code=404, detail="Şablon bulunamadı.")


@router.get("/connectors")
def list_connectors(
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    connected = db.query(ConnectedAccount).filter(ConnectedAccount.user_id == current_user.id).all()
    by_platform = {c.platform: c for c in connected}
    platforms = ["linkedin", "instagram", "facebook", "x"]
    result = []
    for p in platforms:
        c = by_platform.get(p)
        result.append(
            {
                "platform": p,
                "is_connected": bool(c and c.is_connected),
                "handle": c.handle if c else (current_user.social_handles or {}).get(p),
                "shared_scopes": c.shared_scopes if c else ["connections", "basic_profile"],
                "last_synced_at": c.last_synced_at.isoformat() if c and c.last_synced_at else None,
            }
        )
    return result


_OAUTH_PLATFORM_SAMPLES: dict[str, list[dict]] = {
    "linkedin": [
        {"full_name": "Kaan Yıldırım", "company": "Turkcell", "job_title": "Ürün Müdürü", "city": "İstanbul", "country": "Türkiye", "sector": "Telekomünikasyon", "rel": RelationshipType.COLLEAGUE},
        {"full_name": "Elena Weber", "company": "ABB Switzerland", "job_title": "Operasyon Direktörü", "city": "Zürih", "country": "İsviçre", "sector": "Endüstriyel Üretim", "rel": RelationshipType.COLLEAGUE},
        {"full_name": "Dr. Barış Şen", "company": "Aselsan", "job_title": "Elektrik Mühendisi", "city": "Ankara", "country": "Türkiye", "sector": "Savunma & Elektronik", "rel": RelationshipType.SCHOOLMATE},
        {"full_name": "Sophia Chen", "company": "Google", "job_title": "Kıdemli Yazılım Mühendisi", "city": "San Francisco", "country": "ABD", "sector": "Yazılım & Teknoloji", "rel": RelationshipType.ACQUAINTANCE},
    ],
    "instagram": [
        {"full_name": "Defne Arıkan", "city": "İstanbul", "country": "Türkiye", "sector": "Tasarım", "rel": RelationshipType.CLOSE_FRIEND},
        {"full_name": "Emirhan Koç", "city": "İzmir", "country": "Türkiye", "sector": "Medya & Dijital", "rel": RelationshipType.FRIEND},
        {"full_name": "Lukas Meier", "city": "Zürih", "country": "İsviçre", "sector": "Finans", "rel": RelationshipType.FRIEND},
        {"full_name": "Sinem Aydın", "city": "Ankara", "country": "Türkiye", "sector": "Akademi", "rel": RelationshipType.SCHOOLMATE},
    ],
    "facebook": [
        {"full_name": "Murat Karaca", "city": "Bursa", "country": "Türkiye", "sector": "Otomotiv", "rel": RelationshipType.FAMILY},
        {"full_name": "Ayşe Nur Tekin", "city": "İstanbul", "country": "Türkiye", "sector": "Eğitim", "rel": RelationshipType.FRIEND},
        {"full_name": "Marco Rossi", "city": "Milano", "country": "İtalya", "sector": "Moda & Perakende", "rel": RelationshipType.ACQUAINTANCE},
    ],
    "x": [
        {"full_name": "Tarik Yılmaz", "city": "Londra", "country": "İngiltere", "sector": "Fintech", "rel": RelationshipType.FOLLOWER},
        {"full_name": "Alex Rivera", "city": "New York", "country": "ABD", "sector": "Yatırım & VC", "rel": RelationshipType.FOLLOWER},
        {"full_name": "Nehir Özkan", "city": "İstanbul", "country": "Türkiye", "sector": "Yapay Zeka", "rel": RelationshipType.FRIEND},
    ],
}


@router.post("/connectors/mock-oauth")
def connect_mock_oauth(
    payload: MockOAuthConnectRequest,
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    existing = (
        db.query(ConnectedAccount)
        .filter(ConnectedAccount.user_id == current_user.id, ConnectedAccount.platform == payload.platform)
        .first()
    )
    if existing:
        existing.handle = payload.handle
        existing.shared_scopes = payload.shared_scopes
        existing.is_connected = True
        existing.last_synced_at = datetime.now(timezone.utc)
        db.add(existing)
    else:
        db.add(
            ConnectedAccount(
                user_id=current_user.id,
                platform=payload.platform,
                handle=payload.handle,
                shared_scopes=payload.shared_scopes,
                is_connected=True,
            )
        )

    handles = dict(current_user.social_handles or {})
    handles[payload.platform] = payload.handle
    current_user.social_handles = handles
    db.add(current_user)

    # OAuth API üzerinden otomatik bağlantı çekimi simülasyonu
    created_shadows = 0
    matched_existing = 0
    synced_count = 0

    if "connections" in (payload.shared_scopes or ["connections"]):
        samples = _OAUTH_PLATFORM_SAMPLES.get(payload.platform, [])
        for item in samples:
            handle_slug = item["full_name"].lower().replace(" ", "_").replace(".", "")
            target, is_new = resolve_or_create_profile(
                db=db,
                creator_id=current_user.id,
                full_name=item["full_name"],
                social_handles={payload.platform: handle_slug},
                city=item.get("city"),
                country=item.get("country"),
                sector=item.get("sector"),
                company=item.get("company"),
                job_title=item.get("job_title"),
            )
            if is_new:
                created_shadows += 1
            else:
                matched_existing += 1
            conn = _upsert_db_connection(
                db=db,
                source_id=current_user.id,
                target_id=target.id,
                platforms=[payload.platform],
                relationship_type=item["rel"],
            )
            graph_repo.upsert_node(target)
            graph_repo.upsert_edge(conn)
            synced_count += 1

        # Mevcut ağa köprü kurabilmek için 1 kayıtlı üyeyle ortak bağlantı simülasyonu
        bridge_candidates = (
            db.query(Profile)
            .filter(
                Profile.id != current_user.id,
                Profile.profile_type == "REGISTERED",
                Profile.is_hidden == False,
                Profile.is_notable == False,
            )
            .limit(2)
            .all()
        )
        for bp in bridge_candidates:
            conn = _upsert_db_connection(
                db=db,
                source_id=current_user.id,
                target_id=bp.id,
                platforms=[payload.platform],
                relationship_type=RelationshipType.ACQUAINTANCE,
            )
            graph_repo.upsert_edge(conn)
            matched_existing += 1
            synced_count += 1

    db.commit()
    record_event(
        db,
        "OAUTH_CONNECT",
        user=current_user,
        metadata={"platform": payload.platform, "synced_count": synced_count},
    )
    return {
        "status": "connected",
        "platform": payload.platform,
        "handle": payload.handle,
        "synced_count": synced_count,
        "created_shadow_profiles": created_shadows,
        "matched_existing_profiles": matched_existing,
    }
