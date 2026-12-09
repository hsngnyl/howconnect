from __future__ import annotations

import io
import json
import os
import re
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.entities import (
    ConnectedAccount,
    Connection,
    Profile,
    RELATIONSHIP_BASE_STRENGTH,
    RelationshipType,
    SyncJob,
)
from app.repositories.graph_repository import graph_repo
from app.services.analytics import record_event
from app.services.entity_resolution import (
    _normalize_text,
    auto_merge_matching_profiles,
    resolve_or_create_profile,
)


EXTENSION_DIR = Path(__file__).resolve().parents[3] / "browser-extension"


def create_sync_token(user_id: str, expires_days: int = 30) -> str:
    """Tarayıcı senkronizasyon modülü için uzun ömürlü, yalnızca sync kapsamlı JWT üretir."""
    expire = datetime.now(timezone.utc) + timedelta(days=expires_days)
    payload = {
        "sub": user_id,
        "scope": "social_sync",
        "exp": expire,
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def verify_sync_token(token: str) -> str | None:
    """Sync token'ı veya standart oturum token'ını doğrular, user_id döner."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return payload.get("sub")
    except JWTError:
        return None


def _upsert_connection(
    db: Session,
    source_id: str,
    target_id: str,
    platform: str,
    relationship_type: RelationshipType,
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
        existing.platforms = list(dict.fromkeys((existing.platforms or []) + [platform]))
        if strength > existing.base_strength:
            existing.relationship_type = relationship_type
            existing.base_strength = strength
        db.add(existing)
        db.flush()
        return existing

    conn = Connection(
        source_id=source_id,
        target_id=target_id,
        platforms=[platform],
        relationship_type=relationship_type,
        base_strength=strength,
    )
    db.add(conn)
    db.flush()
    return conn


_PLACEHOLDER_HANDLE_PREFIXES = (
    "@kullanici_",
    "@facebook_user",
    "@linkedin_user",
    "@instagram_user",
    "@x_user",
    "instagram_",
    "x_",
)


def is_placeholder_handle(handle: str | None) -> bool:
    h = (handle or "").strip().lower()
    if not h:
        return True
    return any(h.startswith(p) for p in _PLACEHOLDER_HANDLE_PREFIXES)


def _upsert_connected_account(
    db: Session,
    user: Profile,
    platform: str,
    handle: str | None,
) -> None:
    clean_handle = (handle or "").strip() or (user.social_handles or {}).get(platform) or f"@{platform}_user"
    existing = (
        db.query(ConnectedAccount)
        .filter(ConnectedAccount.user_id == user.id, ConnectedAccount.platform == platform)
        .first()
    )
    if existing:
        # Gerçek bir handle'ı genel/yer tutucu bir değerle ezme
        if is_placeholder_handle(clean_handle) and not is_placeholder_handle(existing.handle):
            clean_handle = existing.handle
        existing.handle = clean_handle
        existing.is_connected = True
        existing.last_synced_at = datetime.now(timezone.utc)
        db.add(existing)
    else:
        db.add(
            ConnectedAccount(
                user_id=user.id,
                platform=platform,
                handle=clean_handle,
                shared_scopes=["connections", "basic_profile", "auto_sync"],
                is_connected=True,
                last_synced_at=datetime.now(timezone.utc),
            )
        )

    handles = dict(user.social_handles or {})
    handles[platform] = clean_handle
    user.social_handles = handles
    db.add(user)


def ingest_social_contacts(
    db: Session,
    user: Profile,
    platform: str,
    contacts: list[dict[str, Any]],
    *,
    method: str = "browser_extension",
    account_handle: str | None = None,
    default_relationship: RelationshipType = RelationshipType.ACQUAINTANCE,
    job_id: str | None = None,
    is_final_batch: bool = True,
    final_status: str = "COMPLETED",
    error_message: str | None = None,
) -> dict[str, Any]:
    """
    Gelen sosyal medya bağlantılarını kimlik eşleştirme (Entity Resolution) ile
    veritabanına ve NetworkX grafına işler, SyncJob kaydını günceller.
    """
    job: SyncJob | None = None
    if job_id:
        job = db.query(SyncJob).filter(SyncJob.id == job_id, SyncJob.user_id == user.id).first()

    if not job:
        job = SyncJob(
            user_id=user.id,
            platform=platform,
            method=method,
            handle=account_handle,
            status="RUNNING",
            total_fetched=0,
            created_shadows=0,
            matched_existing=0,
        )
        db.add(job)
        db.flush()

    created_shadows = 0
    matched_existing = 0
    processed = 0
    touched_names: set[str] = set()

    for item in contacts:
        full_name = (item.get("full_name") or "").strip()
        handle = (item.get("handle") or "").strip() or None
        profile_url = (item.get("profile_url") or "").strip() or None
        if not full_name and handle:
            full_name = handle
        if not full_name:
            continue

        # Kendini eklemeyi önle
        if full_name.lower() == (user.full_name or "").strip().lower():
            user_handle = ((user.social_handles or {}).get(platform) or "").strip().lower()
            if handle and user_handle and handle.lower().lstrip("@") == user_handle.lstrip("@"):
                continue

        social_val = profile_url or handle
        social_handles = {platform: social_val} if social_val else {}

        item_langs = item.get("languages")
        if not item_langs:
            from app.services.auto_browser_sync import _infer_languages

            item_langs = _infer_languages(
                text=item.get("job_title"),
                country=item.get("country"),
                full_name=full_name,
                bio=item.get("notes") or item.get("bio"),
            )

        target, is_new = resolve_or_create_profile(
            db=db,
            creator_id=user.id,
            full_name=full_name,
            email=item.get("email"),
            social_handles=social_handles,
            city=item.get("city"),
            country=item.get("country"),
            sector=item.get("sector"),
            company=item.get("company"),
            job_title=item.get("job_title"),
            languages=item_langs,
            avatar_url=item.get("avatar_url"),
        )
        if target.id == user.id:
            continue

        if is_new:
            created_shadows += 1
        else:
            matched_existing += 1

        rel_type = item.get("relationship_type") or default_relationship
        if isinstance(rel_type, str):
            try:
                rel_type = RelationshipType(rel_type)
            except ValueError:
                rel_type = default_relationship

        conn = _upsert_connection(
            db=db,
            source_id=user.id,
            target_id=target.id,
            platform=platform,
            relationship_type=rel_type,
        )
        graph_repo.upsert_node(target)
        graph_repo.upsert_edge(conn)
        nk = _normalize_text(target.full_name)
        if nk:
            touched_names.add(nk)
        processed += 1

    job.total_fetched += processed
    job.created_shadows += created_shadows
    job.matched_existing += matched_existing
    if account_handle:
        job.handle = account_handle

    if is_final_batch:
        job.status = final_status
        job.finished_at = datetime.now(timezone.utc)
        if error_message:
            job.error_message = error_message[:500]
        if final_status == "COMPLETED" or (job.total_fetched or 0) > 0:
            _upsert_connected_account(db, user, platform, account_handle or job.handle)

    db.add(job)
    db.commit()
    db.refresh(job)

    if is_final_batch:
        auto_merged_count = 0
        if touched_names:
            merge_res = auto_merge_matching_profiles(db, target_names=touched_names)
            auto_merged_count = merge_res.get("merged_count", 0)
            if auto_merged_count > 0:
                for m_item in merge_res.get("merges", []):
                    graph_repo.remove_node(m_item["merged_id"])
                    p_obj = db.query(Profile).filter(Profile.id == m_item["primary_id"]).first()
                    if p_obj:
                        graph_repo.upsert_node(p_obj)
                        for c_obj in (
                            db.query(Connection)
                            .filter((Connection.source_id == p_obj.id) | (Connection.target_id == p_obj.id))
                            .all()
                        ):
                            graph_repo.upsert_edge(c_obj)
        record_event(
            db,
            "AUTO_SOCIAL_SYNC",
            user=user,
            metadata={
                "platform": platform,
                "method": method,
                "total_fetched": job.total_fetched,
                "created_shadows": job.created_shadows,
                "matched_existing": job.matched_existing,
                "auto_merged": auto_merged_count,
            },
        )

    return {
        "job_id": job.id,
        "platform": platform,
        "method": method,
        "status": job.status,
        "batch_processed": processed,
        "total_fetched": job.total_fetched,
        "created_shadow_profiles": job.created_shadows,
        "matched_existing_profiles": job.matched_existing,
    }


# ---------------------------------------------------------------------------
# DOĞRUDAN API SENKRONİZASYON BAĞLAYICILARI (Açık Protokollü Sosyal Ağlar)
# ---------------------------------------------------------------------------

async def fetch_bluesky_connections(handle: str, max_connections: int = 100) -> list[dict[str, Any]]:
    """
    Bluesky (AT Protocol) açık API'si üzerinden kullanıcının takip ettiklerini
    (follows) ve takipçilerini (followers) otomatik çeker. API anahtarı gerektirmez.
    """
    actor = handle.strip().lstrip("@")
    if "bsky.app/profile/" in actor:
        actor = actor.split("bsky.app/profile/")[-1].split("/")[0].strip()
    if "." not in actor:
        actor = f"{actor}.bsky.social"

    contacts: list[dict[str, Any]] = []
    seen: set[str] = set()

    async with httpx.AsyncClient(timeout=15.0) as client:
        for endpoint, key, rel in [
            ("app.bsky.graph.getFollows", "follows", RelationshipType.FRIEND),
            ("app.bsky.graph.getFollowers", "followers", RelationshipType.FOLLOWER),
        ]:
            cursor: str | None = None
            while len(contacts) < max_connections:
                params: dict[str, Any] = {
                    "actor": actor,
                    "limit": min(100, max_connections - len(contacts)),
                }
                if cursor:
                    params["cursor"] = cursor
                resp = await client.get(
                    f"https://public.api.bsky.app/xrpc/{endpoint}",
                    params=params,
                )
                if resp.status_code != 200:
                    if not contacts:
                        raise ValueError(f"Bluesky hesabı bulunamadı veya erişilemedi: @{actor}")
                    break
                data = resp.json()
                items = data.get(key) or []
                if not items:
                    break
                for p in items:
                    h = (p.get("handle") or "").strip()
                    if not h or h in seen:
                        continue
                    seen.add(h)
                    display_name = (p.get("displayName") or "").strip() or h
                    bio = (p.get("description") or "").strip()
                    job_title = bio.splitlines()[0][:120] if bio else None
                    contacts.append(
                        {
                            "full_name": display_name,
                            "handle": h,
                            "profile_url": f"https://bsky.app/profile/{h}",
                            "avatar_url": (p.get("avatar") or "").strip() or None,
                            "job_title": job_title,
                            "relationship_type": rel,
                        }
                    )
                    if len(contacts) >= max_connections:
                        break
                cursor = data.get("cursor")
                if not cursor:
                    break

    return contacts


async def fetch_github_connections(handle: str, max_connections: int = 100) -> list[dict[str, Any]]:
    """
    GitHub açık REST API'si üzerinden kullanıcının takip ettiklerini ve takipçilerini
    otomatik çeker. Opsiyonel GITHUB_TOKEN çevre değişkenini destekler.
    """
    username = handle.strip().lstrip("@")
    if "github.com/" in username:
        username = username.split("github.com/")[-1].split("/")[0].strip()

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "HowConnect-SocialSync/1.0",
    }
    gh_token = os.getenv("GITHUB_TOKEN")
    if gh_token:
        headers["Authorization"] = f"Bearer {gh_token}"

    contacts: list[dict[str, Any]] = []
    seen: set[str] = set()

    async with httpx.AsyncClient(timeout=15.0, headers=headers) as client:
        for endpoint, rel in [
            ("following", RelationshipType.COLLEAGUE),
            ("followers", RelationshipType.FOLLOWER),
        ]:
            if len(contacts) >= max_connections:
                break
            per_page = min(100, max_connections - len(contacts))
            resp = await client.get(
                f"https://api.github.com/users/{username}/{endpoint}",
                params={"per_page": per_page},
            )
            if resp.status_code == 404:
                raise ValueError(f"GitHub kullanıcısı bulunamadı: @{username}")
            if resp.status_code == 403:
                if not contacts:
                    raise ValueError("GitHub API hız sınırına ulaşıldı. Birkaç dakika sonra tekrar deneyin.")
                break
            if resp.status_code != 200:
                if not contacts:
                    raise ValueError(f"GitHub bağlantı listesi alınamadı (HTTP {resp.status_code}).")
                break

            items = resp.json()
            for u in items:
                login = (u.get("login") or "").strip()
                if not login or login in seen:
                    continue
                seen.add(login)
                contacts.append(
                    {
                        "full_name": login,
                        "handle": login,
                        "profile_url": u.get("html_url") or f"https://github.com/{login}",
                        "avatar_url": (u.get("avatar_url") or "").strip() or None,
                        "relationship_type": rel,
                    }
                )
                if len(contacts) >= max_connections:
                    break

        # İlk 15 profilin gerçek ad, şirket ve şehir bilgilerini zenginleştir (rate-limit dostu)
        enrich_limit = 25 if gh_token else 12
        for item in contacts[:enrich_limit]:
            try:
                u_resp = await client.get(f"https://api.github.com/users/{item['handle']}")
                if u_resp.status_code == 200:
                    detail = u_resp.json()
                    if detail.get("name"):
                        item["full_name"] = detail["name"].strip()
                    if detail.get("company"):
                        item["company"] = detail["company"].strip().lstrip("@")
                    if detail.get("location"):
                        loc = detail["location"].strip()
                        parts = [p.strip() for p in loc.split(",")]
                        item["city"] = parts[0]
                        if len(parts) > 1:
                            item["country"] = parts[-1]
                    if detail.get("bio"):
                        item["job_title"] = detail["bio"].strip()[:120]
            except Exception:
                continue

    return contacts


async def fetch_mastodon_connections(handle: str, max_connections: int = 100) -> list[dict[str, Any]]:
    """
    Mastodon / Fediverse açık API'si üzerinden @kullanici@sunucu formatındaki hesabın
    bağlantılarını otomatik çeker.
    """
    raw = handle.strip()
    instance = "mastodon.social"
    acct = raw

    url_match = re.match(r"^https?://([^/]+)/@([^/]+)", raw)
    if url_match:
        instance, acct = url_match.group(1), url_match.group(2)
    else:
        cleaned = raw.lstrip("@")
        if "@" in cleaned:
            acct, instance = cleaned.split("@", 1)
        else:
            acct = cleaned

    contacts: list[dict[str, Any]] = []
    seen: set[str] = set()

    async with httpx.AsyncClient(timeout=15.0) as client:
        lookup = await client.get(
            f"https://{instance}/api/v1/accounts/lookup",
            params={"acct": acct},
        )
        if lookup.status_code != 200:
            raise ValueError(f"Mastodon hesabı bulunamadı: @{acct}@{instance}")
        account_id = lookup.json().get("id")
        if not account_id:
            raise ValueError(f"Mastodon hesap kimliği alınamadı: @{acct}@{instance}")

        for endpoint, rel in [
            ("following", RelationshipType.FRIEND),
            ("followers", RelationshipType.FOLLOWER),
        ]:
            if len(contacts) >= max_connections:
                break
            resp = await client.get(
                f"https://{instance}/api/v1/accounts/{account_id}/{endpoint}",
                params={"limit": min(80, max_connections - len(contacts))},
            )
            if resp.status_code != 200:
                continue
            for p in resp.json():
                p_acct = (p.get("acct") or p.get("username") or "").strip()
                if not p_acct or p_acct in seen:
                    continue
                seen.add(p_acct)
                full_name = (p.get("display_name") or "").strip() or p_acct
                contacts.append(
                    {
                        "full_name": full_name,
                        "handle": p_acct if "@" in p_acct else f"{p_acct}@{instance}",
                        "profile_url": p.get("url"),
                        "avatar_url": (p.get("avatar") or p.get("avatar_static") or "").strip() or None,
                        "relationship_type": rel,
                    }
                )
                if len(contacts) >= max_connections:
                    break

    return contacts


def build_extension_zip(server_url: str, sync_token: str, user_name: str) -> bytes:
    """
    browser-extension/ klasöründeki Chrome/Edge/Brave eklentisini, kullanıcının
    aktif sunucu adresi ve kişisel eşleştirme anahtarıyla (config.js) ön-yapılandırılmış
    ZIP paketi olarak bellekte oluşturur.
    """
    buf = io.BytesIO()
    clean_url = server_url.rstrip("/")

    preconfig_js = (
        "// Otomatik oluşturulan HowConnect Senkronizasyon Yapılandırması\n"
        f"window.HOWCONNECT_PRECONFIG = {json.dumps({'serverUrl': clean_url, 'syncToken': sync_token, 'userName': user_name}, ensure_ascii=False)};\n"
    )

    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if EXTENSION_DIR.exists():
            for path in sorted(EXTENSION_DIR.rglob("*")):
                if path.is_file() and not path.name.startswith("._"):
                    arcname = f"howconnect-social-sync/{path.relative_to(EXTENSION_DIR).as_posix()}"
                    if path.name == "config.js":
                        continue
                    zf.write(path, arcname)
        zf.writestr("howconnect-social-sync/config.js", preconfig_js)

    return buf.getvalue()
