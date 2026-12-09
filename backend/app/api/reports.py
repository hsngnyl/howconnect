from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.graph_search import _get_direct_neighbor_ids, _hydrate_path
from app.core.database import get_db
from app.models.entities import Profile
from app.repositories.graph_repository import graph_repo
from app.services.analytics import record_event
from app.services.email_service import render_search_report_html, send_html_email

router = APIRouter(prefix="/reports", tags=["E-posta Raporları"])


class SearchReportRequest(BaseModel):
    target_id: Optional[str] = None
    search_title: Optional[str] = None
    recipient_email: Optional[EmailStr] = None
    paths: Optional[list[dict[str, Any]]] = None


@router.post("/search-email")
def send_search_report_email(
    payload: SearchReportRequest,
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    to_email = str(payload.recipient_email or current_user.email or "")
    if not to_email:
        raise HTTPException(status_code=400, detail="Alıcı e-posta adresi bulunamadı.")

    paths_data: list[dict[str, Any]] = payload.paths or []
    title = payload.search_title or "Sosyal Bağlantı Köprü Raporu"

    if payload.target_id and not paths_data:
        target = db.query(Profile).filter(Profile.id == payload.target_id).first()
        if not target:
            raise HTTPException(status_code=404, detail="Hedef kişi bulunamadı.")
        title = f"{target.full_name} — Bağlantı ve Köprü Raporu"
        raw = graph_repo.find_paths(viewer_id=current_user.id, target_id=payload.target_id, k_alternatives=4)
        direct_neighbors = _get_direct_neighbor_ids(db, current_user.id)
        hydrated = [_hydrate_path(db, p, current_user.id, direct_neighbors).model_dump() for p in raw.get("paths", [])]
        paths_data = hydrated

    html_body = render_search_report_html(
        recipient_name=current_user.full_name,
        search_title=title,
        paths_data=paths_data,
    )
    record_event(db, "EMAIL_REPORT", user=current_user, metadata={"title": title})
    return send_html_email(
        to_email=to_email,
        subject=f"HowConnect Raporunuz: {title}",
        html_body=html_body,
    )
