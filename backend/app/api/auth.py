import os
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import create_access_token, hash_email, hash_password, verify_password
from app.models.entities import Connection, IntroRequest, Profile, ProfileType, UserReport
from app.models.schemas import (
    LoginRequest,
    ProfileOut,
    ProfileUpdate,
    RegisterPreviewResponse,
    RegisterRequest,
    TokenResponse,
)
from app.repositories.graph_repository import graph_repo
from app.services.analytics import record_event
from app.services.entity_resolution import (
    claim_shadow_profile,
    find_shadow_candidates_for_registration,
)

router = APIRouter(prefix="/auth", tags=["Kimlik & Rıza"])


def _validate_consents_and_handles(payload: RegisterRequest) -> None:
    if not payload.consent_graph_processing:
        raise HTTPException(
            status_code=400,
            detail="Bağlantı listelerinin graf ağına işlenmesine dair açık rıza kutusu işaretlenmelidir.",
        )
    if not payload.consent_real_name_policy:
        raise HTTPException(
            status_code=400,
            detail="Gerçek ad-soyad politikası ve sorumluluk beyanı onaylanmalıdır.",
        )
    handles = payload.social_handles.model_dump(exclude_none=True)
    if not any(v.strip() for v in handles.values() if isinstance(v, str)):
        raise HTTPException(
            status_code=400,
            detail="Kimlik eşleştirmesi için en az bir sosyal medya hesabı (kullanıcı adı veya profil linki) girilmelidir.",
        )


@router.post("/register/preview", response_model=RegisterPreviewResponse)
def preview_registration(payload: RegisterRequest, db: Session = Depends(get_db)):
    """
    Kayıt öncesi 'Bu Sen Misin?' kontrolü:
    Sistemdeki SHADOW profillerle çoklu sinyalli eşleşme arar.
    """
    _validate_consents_and_handles(payload)
    if db.query(Profile).filter(Profile.email == payload.email.lower()).first():
        raise HTTPException(status_code=400, detail="Bu e-posta adresi ile zaten kayıtlı bir hesap var.")

    candidates = find_shadow_candidates_for_registration(
        db=db,
        full_name=payload.full_name,
        email=payload.email,
        social_handles=payload.social_handles.model_dump(exclude_none=True),
        city=payload.city,
        country=payload.country,
        company=payload.company,
        university=payload.university,
    )
    return RegisterPreviewResponse(
        requires_claim_decision=len(candidates) > 0,
        candidates=candidates,
    )


@router.post("/register", response_model=TokenResponse)
def register(payload: RegisterRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    _validate_consents_and_handles(payload)
    email_lower = payload.email.strip().lower()
    if db.query(Profile).filter(Profile.email == email_lower).first():
        raise HTTPException(status_code=400, detail="Bu e-posta adresi zaten kullanımda.")

    handles = {
        k: v.strip()
        for k, v in payload.social_handles.model_dump(exclude_none=True).items()
        if v and v.strip()
    }
    user = Profile(
        full_name=payload.full_name.strip(),
        email=email_lower,
        email_hash=hash_email(email_lower),
        password_hash=hash_password(payload.password),
        profile_type=ProfileType.REGISTERED,
        is_verified=True,
        verification_badges=["email", "real_name_pledge"],
        social_handles=handles,
        city=payload.city,
        country=payload.country,
        sector=payload.sector,
        company=payload.company,
        job_title=payload.job_title,
        university=payload.university,
        consent_graph_processing=True,
        consent_real_name_policy=True,
        consent_timestamp=datetime.now(timezone.utc),
    )
    db.add(user)
    db.flush()

    if payload.claim_shadow_id:
        claimed = claim_shadow_profile(db, user, payload.claim_shadow_id)
        if claimed:
            graph_repo.remove_node(payload.claim_shadow_id)

    db.commit()
    db.refresh(user)

    # Grafı artımlı (O(derece)) güncelle — milyon ölçeğinde tüm tabloyu yeniden yüklemeden
    from app.models.entities import Connection
    graph_repo.upsert_node(user)
    user_conns = (
        db.query(Connection)
        .filter((Connection.source_id == user.id) | (Connection.target_id == user.id))
        .all()
    )
    for c in user_conns:
        graph_repo.upsert_edge(c)
    record_event(db, "REGISTER", user=user)

    if handles and not os.getenv("PYTEST_CURRENT_TEST"):
        from app.services.auto_discovery import discovery_engine

        background_tasks.add_task(discovery_engine.index_single_registered_user, user.id)

    token = create_access_token(user.id)
    return TokenResponse(access_token=token, user=ProfileOut.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    ident = payload.email.strip().lower()
    # Önce tekil indeksleri kullanan hızlı eşleşme; bulunamazsa büyük/küçük harf duyarsız yedek sorgu
    user = (
        db.query(Profile)
        .filter(
            ((Profile.email == ident) | (Profile.username == ident)),
            Profile.profile_type == ProfileType.REGISTERED,
        )
        .first()
    )
    if not user:
        user = (
            db.query(Profile)
            .filter(
                ((func.lower(Profile.email) == ident) | (func.lower(Profile.username) == ident)),
                Profile.profile_type == ProfileType.REGISTERED,
            )
            .first()
        )
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Kullanıcı adı/e-posta veya şifre hatalı.")
    if not user.password_hash:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bu hesap sosyal medya ile oluşturulmuştur. Lütfen ilgili sosyal medya butonuyla giriş yapın.",
        )
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Kullanıcı adı/e-posta veya şifre hatalı.")

    record_event(db, "LOGIN", user=user)
    token = create_access_token(user.id)
    return TokenResponse(access_token=token, user=ProfileOut.model_validate(user))


@router.get("/me", response_model=ProfileOut)
def get_me(current_user: Profile = Depends(get_current_user)):
    return ProfileOut.model_validate(current_user)


@router.patch("/me", response_model=ProfileOut)
def update_me(
    payload: ProfileUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    data = payload.model_dump(exclude_unset=True)
    if "email" in data:
        new_email = (data["email"] or "").strip().lower()
        if new_email:
            dup = (
                db.query(Profile)
                .filter(Profile.email == new_email, Profile.id != current_user.id)
                .first()
            )
            if dup:
                raise HTTPException(status_code=400, detail="Bu e-posta adresi başka bir hesapta kullanılıyor.")
            current_user.email = new_email
            current_user.email_hash = hash_email(new_email)
        del data["email"]

    handles_updated = False
    if "social_handles" in data and data["social_handles"] is not None:
        merged = dict(current_user.social_handles or {})
        merged.update({k: v.strip() if isinstance(v, str) else v for k, v in data["social_handles"].items() if v is not None})
        current_user.social_handles = merged
        handles_updated = True
        del data["social_handles"]

    for key, val in data.items():
        setattr(current_user, key, val)

    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    graph_repo.upsert_node(current_user)
    if handles_updated and not os.getenv("PYTEST_CURRENT_TEST"):
        from app.services.auto_discovery import discovery_engine

        background_tasks.add_task(discovery_engine.index_single_registered_user, current_user.id)
    return ProfileOut.model_validate(current_user)


@router.post("/me/verify-badge/{badge_type}", response_model=ProfileOut)
def simulate_verify_badge(
    badge_type: str,
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    """Yerel MVP için simüle edilmiş e-posta/telefon/sosyal hesap doğrulama rozeti."""
    if badge_type not in {"email", "phone", "linkedin", "instagram", "x"}:
        raise HTTPException(status_code=400, detail="Geçersiz rozet türü.")
    badges = list(current_user.verification_badges or [])
    if badge_type not in badges:
        badges.append(badge_type)
    current_user.verification_badges = badges
    current_user.is_verified = True
    db.add(current_user)
    db.commit()
    db.refresh(current_user)
    graph_repo.upsert_node(current_user)
    return ProfileOut.model_validate(current_user)


@router.delete("/me")
def delete_my_account(
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    """KVKK/GDPR/FADP kapsamında hesabı ve tüm bağlantı/talep verilerini kalıcı siler."""
    uid = current_user.id
    db.query(IntroRequest).filter(
        (IntroRequest.requester_id == uid) | (IntroRequest.target_id == uid)
    ).delete(synchronize_session=False)
    db.query(Connection).filter(
        (Connection.source_id == uid) | (Connection.target_id == uid)
    ).delete(synchronize_session=False)
    db.delete(current_user)
    db.commit()
    graph_repo.remove_node(uid)
    return {"status": "deleted", "message": "Hesabınız ve tüm verileriniz kalıcı olarak silindi."}


class PublicOptOutRequest(BaseModel):
    full_name: str = Field(..., min_length=2)
    social_handle: Optional[str] = None
    email: Optional[str] = None


@router.post("/public-opt-out")
def public_shadow_opt_out(payload: PublicOptOutRequest, db: Session = Depends(get_db)):
    """Üye olmadan başkasının listesiyle sisteme eklenmiş kişiler için tek tıkla gizleme."""
    from app.services.entity_resolution import compute_entity_match_score

    shadows = db.query(Profile).filter(Profile.profile_type == ProfileType.SHADOW).all()
    hidden_count = 0
    handles = {}
    if payload.social_handle:
        h = payload.social_handle.strip()
        handles = {"linkedin": h, "instagram": h, "facebook": h, "x": h}

    for s in shadows:
        score, _ = compute_entity_match_score(
            s,
            full_name=payload.full_name,
            email=payload.email,
            social_handles=handles,
        )
        if score >= 45.0:
            s.is_hidden = True
            db.add(s)
            graph_repo.upsert_node(s)
            hidden_count += 1

    db.commit()
    return {"hidden_count": hidden_count, "message": f"{hidden_count} kayıt haritadan gizlendi."}


@router.post("/block/{target_id}")
def block_user(
    target_id: str,
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    if target_id == current_user.id:
        raise HTTPException(status_code=400, detail="Kendinizi engelleyemezsiniz.")
    blocked = list(current_user.blocked_user_ids or [])
    if target_id not in blocked:
        blocked.append(target_id)
    current_user.blocked_user_ids = blocked
    db.add(current_user)
    db.commit()
    graph_repo.upsert_node(current_user)
    return {"status": "blocked", "target_id": target_id}


class ReportPayload(BaseModel):
    reason: str = Field(..., min_length=3, max_length=1000)


@router.post("/report/{target_id}")
def report_user(
    target_id: str,
    payload: ReportPayload,
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    target = db.query(Profile).filter(Profile.id == target_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Kullanıcı bulunamadı.")
    report = UserReport(
        reporter_id=current_user.id,
        reported_user_id=target_id,
        reason=payload.reason.strip(),
    )
    db.add(report)
    db.commit()
    return {"status": "reported", "message": "Şikâyetiniz incelenmek üzere kaydedildi."}


# ---------------------------------------------------------------------------
# SOSYAL MEDYA HESABI İLE KAYIT / GİRİŞ + OTOMATİK BAĞLANTI İNDEKSLEME
# ---------------------------------------------------------------------------

class SocialAuthStartRequest(BaseModel):
    platform: str = Field(..., pattern="^(linkedin|instagram|x|facebook)$")
    remember_session: bool = True
    consent_confirmed: bool = True
    mobile: bool = False


class SocialAuthInputRequest(BaseModel):
    type: str = Field(..., pattern="^(click|type|key|scroll)$")
    x: float | None = None
    y: float | None = None
    text: str | None = None
    key: str | None = None
    deltaY: float | None = None


class SocialAuthCredentialsRequest(BaseModel):
    identifier: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=1, max_length=255)


class SocialMergeDecisionRequest(BaseModel):
    action: str = Field(..., pattern="^(merge|create_new)$")
    target_user_id: Optional[str] = None


@router.post("/social/start")
async def start_social_auth(payload: SocialAuthStartRequest):
    """
    Sosyal medya hesabıyla kayıt/giriş oturumu başlatır.
    Kullanıcı giriş yaptığında profili oluşturulur (veya mevcut hesabına girer)
    ve tüm bağlantıları aynı anda otomatik olarak indekslenir.
    """
    if not payload.consent_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Sosyal medya ile devam etmek için açık rıza onayı gereklidir.",
        )
    from app.services.auto_browser_sync import auto_sync_manager

    session = await auto_sync_manager.start_auth_session(
        platform=payload.platform,
        remember_session=payload.remember_session,
        max_connections=3000,
        mobile=payload.mobile,
    )
    return session.to_dict()


@router.get("/social/sessions/{session_id}/status")
def get_social_auth_status(session_id: str):
    from app.services.auto_browser_sync import auto_sync_manager

    s = auto_sync_manager.get_auth_session(session_id)
    if not s:
        raise HTTPException(status_code=404, detail="Sosyal giriş oturumu bulunamadı.")
    return s.to_dict()


@router.get("/social/sessions/{session_id}/frame")
async def get_social_auth_frame(session_id: str):
    from app.services.auto_browser_sync import auto_sync_manager

    s = auto_sync_manager.get_auth_session(session_id)
    if not s:
        raise HTTPException(status_code=404, detail="Sosyal giriş oturumu bulunamadı.")
    frame = await s.get_frame_jpeg()
    if not frame:
        return Response(status_code=204)
    return Response(
        content=frame,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


@router.post("/social/sessions/{session_id}/input")
async def send_social_auth_input(session_id: str, payload: SocialAuthInputRequest):
    from app.services.auto_browser_sync import auto_sync_manager

    s = auto_sync_manager.get_auth_session(session_id)
    if not s:
        raise HTTPException(status_code=404, detail="Sosyal giriş oturumu bulunamadı.")
    await s.send_input(payload.model_dump(exclude_none=True))
    return {"ok": True}


@router.post("/social/sessions/{session_id}/credentials")
async def submit_social_auth_credentials(
    session_id: str,
    payload: SocialAuthCredentialsRequest,
):
    from app.services.auto_browser_sync import auto_sync_manager

    s = auto_sync_manager.get_auth_session(session_id)
    if not s:
        raise HTTPException(status_code=404, detail="Sosyal giriş oturumu bulunamadı.")
    return await s.fast_fill_login(payload.identifier, payload.password)


@router.post("/social/sessions/{session_id}/confirm-login")
def confirm_social_auth_login(session_id: str):
    from app.services.auto_browser_sync import auto_sync_manager

    s = auto_sync_manager.get_auth_session(session_id)
    if not s:
        raise HTTPException(status_code=404, detail="Sosyal giriş oturumu bulunamadı.")
    s.confirm_logged_in()
    return s.to_dict()


@router.post("/social/sessions/{session_id}/merge-decision")
def submit_social_auth_merge_decision(
    session_id: str,
    payload: SocialMergeDecisionRequest,
):
    from app.services.auto_browser_sync import auto_sync_manager

    s = auto_sync_manager.get_auth_session(session_id)
    if not s:
        raise HTTPException(status_code=404, detail="Sosyal giriş oturumu bulunamadı.")
    try:
        return s.submit_merge_decision(
            action=payload.action,
            target_user_id=payload.target_user_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/social/sessions/{session_id}")
async def cancel_social_auth_session(session_id: str):
    from app.services.auto_browser_sync import auto_sync_manager

    ok = await auto_sync_manager.cancel_auth_session(session_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Sosyal giriş oturumu bulunamadı.")
    return {"cancelled": True}
