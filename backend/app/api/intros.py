from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.entities import IntroRequest, IntroStatus, Profile
from app.models.schemas import (
    IntroDecisionRequest,
    IntroRequestCreate,
    IntroRequestOut,
    ProfileOut,
)
from app.services.analytics import record_event

router = APIRouter(prefix="/intros", tags=["Onaylı Tanıştırma (Warm Intro)"])


def _serialize_intro(db: Session, req: IntroRequest) -> IntroRequestOut:
    ids = list(set([req.requester_id, req.target_id] + (req.path_node_ids or [])))
    profiles = {p.id: p for p in db.query(Profile).filter(Profile.id.in_(ids)).all()}
    return IntroRequestOut(
        id=req.id,
        requester=ProfileOut.model_validate(profiles[req.requester_id]),
        target=ProfileOut.model_validate(profiles[req.target_id]),
        path_nodes=[ProfileOut.model_validate(profiles[nid]) for nid in req.path_node_ids if nid in profiles],
        current_step_index=req.current_step_index,
        current_approver_id=req.current_approver_id,
        status=req.status,
        message=req.message,
        approvals=req.approvals or [],
        created_at=req.created_at,
        updated_at=req.updated_at,
    )


@router.post("", response_model=IntroRequestOut)
def create_intro_request(
    payload: IntroRequestCreate,
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    if len(payload.path_node_ids) < 2 or payload.path_node_ids[0] != current_user.id:
        raise HTTPException(status_code=400, detail="Geçersiz tanıştırma yolu.")

    target = db.query(Profile).filter(Profile.id == payload.target_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="Hedef kişi bulunamadı.")
    if not target.allow_intro_requests or target.is_hidden:
        raise HTTPException(status_code=403, detail="Hedef kişi tanıştırma taleplerini kabul etmiyor.")
    if current_user.id in (target.blocked_user_ids or []):
        raise HTTPException(status_code=403, detail="Bu kişiye tanıştırma talebi gönderemezsiniz.")

    first_approver_id = payload.path_node_ids[1]
    intro = IntroRequest(
        requester_id=current_user.id,
        target_id=target.id,
        path_node_ids=payload.path_node_ids,
        current_step_index=1,
        current_approver_id=first_approver_id,
        status=IntroStatus.PENDING,
        message=payload.message,
        approvals=[],
    )
    db.add(intro)
    db.commit()
    db.refresh(intro)
    record_event(db, "INTRO_CREATE", user=current_user, metadata={"target": target.full_name})
    return _serialize_intro(db, intro)


@router.get("/sent", response_model=list[IntroRequestOut])
def list_sent_intros(
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    rows = (
        db.query(IntroRequest)
        .filter(IntroRequest.requester_id == current_user.id)
        .order_by(IntroRequest.created_at.desc())
        .all()
    )
    return [_serialize_intro(db, r) for r in rows]


@router.get("/inbox", response_model=list[IntroRequestOut])
def list_inbox_intros(
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    rows = db.query(IntroRequest).order_by(IntroRequest.updated_at.desc()).all()
    relevant = [
        r
        for r in rows
        if r.current_approver_id == current_user.id
        or (r.target_id == current_user.id)
        or (current_user.id in (r.path_node_ids or []) and r.requester_id != current_user.id)
    ]
    return [_serialize_intro(db, r) for r in relevant]


@router.post("/{intro_id}/decide", response_model=IntroRequestOut)
def decide_intro_request(
    intro_id: str,
    payload: IntroDecisionRequest,
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    intro = db.query(IntroRequest).filter(IntroRequest.id == intro_id).first()
    if not intro:
        raise HTTPException(status_code=404, detail="Tanıştırma talebi bulunamadı.")

    if intro.current_approver_id != current_user.id:
        raise HTTPException(status_code=403, detail="Bu aşamada onay yetkisi sizde değil.")

    if intro.status in {IntroStatus.APPROVED, IntroStatus.REJECTED, IntroStatus.CANCELLED}:
        raise HTTPException(status_code=400, detail="Bu talep zaten sonuçlanmış.")

    approvals = list(intro.approvals or [])
    approvals.append(
        {
            "approver_id": current_user.id,
            "approver_name": current_user.full_name,
            "decision": payload.decision,
            "note": payload.note,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
    )
    intro.approvals = approvals

    if payload.decision == "REJECTED":
        intro.status = IntroStatus.REJECTED
        intro.current_approver_id = None
    else:
        next_index = intro.current_step_index + 1
        if next_index >= len(intro.path_node_ids):
            intro.status = IntroStatus.APPROVED
            intro.current_approver_id = None
        else:
            intro.status = IntroStatus.IN_PROGRESS
            intro.current_step_index = next_index
            intro.current_approver_id = intro.path_node_ids[next_index]

    db.add(intro)
    db.commit()
    db.refresh(intro)
    record_event(db, "INTRO_DECIDE", user=current_user, metadata={"decision": payload.decision})
    return _serialize_intro(db, intro)
