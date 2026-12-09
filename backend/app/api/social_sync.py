from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.entities import Profile, SyncJob
from app.models.schemas import (
    DirectSocialSyncRequest,
    SocialSyncIngestRequest,
    SyncJobOut,
)
from app.services.auto_browser_sync import (
    auto_sync_manager,
    delete_saved_session,
    list_saved_session_platforms,
)
from app.services.social_sync import (
    build_extension_zip,
    create_sync_token,
    fetch_bluesky_connections,
    fetch_github_connections,
    fetch_mastodon_connections,
    ingest_social_contacts,
)

router = APIRouter(prefix="/social-sync", tags=["Otomatik Sosyal Senkronizasyon"])


@router.get("/token")
def get_sync_token(current_user: Profile = Depends(get_current_user)):
    """Tarayıcı senkronizasyon eklentisi için kişisel eşleştirme anahtarı üretir."""
    token = create_sync_token(current_user.id, expires_days=30)
    return {
        "sync_token": token,
        "user_name": current_user.full_name,
        "expires_in_days": 30,
    }


@router.get("/extension.zip")
def download_preconfigured_extension(
    request: Request,
    server_url: str | None = Query(default=None),
    current_user: Profile = Depends(get_current_user),
):
    """
    Kullanıcının mevcut sunucu URL'si ve kişisel Sync Token'ı ile ön-yapılandırılmış
    Chrome/Edge/Brave otomatik senkronizasyon eklentisini ZIP olarak indirir.
    """
    resolved_url = (server_url or "").strip()
    if not resolved_url:
        origin = request.headers.get("origin") or request.headers.get("referer")
        if origin:
            # Sadece scheme://host[:port] kısmını al
            parts = origin.split("/")
            resolved_url = "/".join(parts[:3]) if len(parts) >= 3 else origin
        else:
            resolved_url = str(request.base_url).rstrip("/")

    sync_token = create_sync_token(current_user.id, expires_days=30)
    zip_bytes = build_extension_zip(
        server_url=resolved_url,
        sync_token=sync_token,
        user_name=current_user.full_name,
    )
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": "attachment; filename=howconnect-social-sync-extension.zip"
        },
    )


@router.post("/direct")
async def direct_social_sync(
    payload: DirectSocialSyncRequest,
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    """
    Açık API'ye sahip sosyal medya ağlarından (Bluesky, GitHub, Mastodon)
    yalnızca kullanıcı adı girilerek tek tıkla otomatik bağlantı indeksler.
    """
    if not payload.consent_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Otomatik bağlantı indeksleme için açık rıza onayı gereklidir.",
        )

    try:
        if payload.platform == "bluesky":
            contacts = await fetch_bluesky_connections(payload.handle, payload.max_connections)
        elif payload.platform == "github":
            contacts = await fetch_github_connections(payload.handle, payload.max_connections)
        elif payload.platform == "mastodon":
            contacts = await fetch_mastodon_connections(payload.handle, payload.max_connections)
        else:
            raise HTTPException(status_code=400, detail="Desteklenmeyen doğrudan senkronizasyon platformu.")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"{payload.platform.capitalize()} servisine erişilirken hata oluştu: {exc}",
        ) from exc

    return ingest_social_contacts(
        db=db,
        user=current_user,
        platform=payload.platform,
        contacts=contacts,
        method="direct_api",
        account_handle=payload.handle,
        default_relationship=payload.default_relationship,
        is_final_batch=True,
    )


@router.post("/ingest")
def ingest_from_extension(
    payload: SocialSyncIngestRequest,
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    """
    HowConnect Otomatik Senkronizasyon Eklentisi'nin kullanıcının açık rızasıyla
    tarayıcı oturumundan çektiği bağlantıları toplu (batch) olarak alıp grafa işler.
    """
    if not payload.consent_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Bağlantı aktarımı için kullanıcı açık rızası gereklidir.",
        )

    contacts_dicts = [c.model_dump() for c in payload.contacts]
    return ingest_social_contacts(
        db=db,
        user=current_user,
        platform=payload.platform,
        contacts=contacts_dicts,
        method="browser_extension",
        account_handle=payload.account_handle,
        default_relationship=payload.default_relationship,
        job_id=payload.job_id,
        is_final_batch=payload.is_final_batch,
    )


@router.get("/jobs", response_model=list[SyncJobOut])
def list_sync_jobs(
    db: Session = Depends(get_db),
    current_user: Profile = Depends(get_current_user),
):
    """Kullanıcının son otomatik senkronizasyon işlerini ve durumlarını listeler."""
    return (
        db.query(SyncJob)
        .filter(SyncJob.user_id == current_user.id)
        .order_by(SyncJob.started_at.desc())
        .limit(20)
        .all()
    )


_BRIDGE_HTML = """<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>HowConnect Otomatik Bağlantı Köprüsü</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #0f172a;
      color: #f8fafc;
      padding: 20px;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
    }
    .card {
      background: #1e293b;
      border: 1px solid #334155;
      border-radius: 14px;
      padding: 18px;
      margin-bottom: 14px;
    }
    h1 { font-size: 16px; font-weight: 700; margin-bottom: 6px; }
    .sub { font-size: 12px; color: #94a3b8; line-height: 1.45; }
    .status {
      margin-top: 14px;
      padding: 12px;
      border-radius: 10px;
      background: #020617;
      border: 1px solid #334155;
      font-size: 12px;
      color: #cbd5e1;
      line-height: 1.5;
    }
    .preview {
      margin-top: 12px;
      font-size: 11px;
      color: #94a3b8;
      max-height: 130px;
      overflow-y: auto;
      background: #020617;
      border: 1px solid #1e293b;
      border-radius: 8px;
      padding: 8px 10px;
      display: none;
    }
    .preview div { padding: 3px 0; border-bottom: 1px solid #1e293b; }
    .preview div:last-child { border-bottom: none; }
    .consent {
      display: none;
      align-items: flex-start;
      gap: 8px;
      margin-top: 14px;
      font-size: 12px;
      color: #e2e8f0;
      cursor: pointer;
      line-height: 1.4;
    }
    .btn {
      width: 100%;
      margin-top: 14px;
      background: #4f46e5;
      color: #fff;
      border: none;
      border-radius: 10px;
      padding: 11px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
      display: none;
    }
    .btn:hover { background: #6366f1; }
    .btn:disabled { opacity: 0.45; cursor: not-allowed; }
    .btn-ok { background: #059669; }
    .btn-ok:hover { background: #10b981; }
    .badge {
      display: inline-block;
      font-size: 10px;
      font-weight: 700;
      text-transform: uppercase;
      padding: 2px 8px;
      border-radius: 999px;
      background: rgba(99, 102, 241, 0.2);
      color: #a5b4fc;
      margin-bottom: 8px;
    }
  </style>
</head>
<body>
  <div>
    <div class="card">
      <span id="platBadge" class="badge">HAZIRLANIYOR</span>
      <h1>HowConnect Otomatik İndeksleme</h1>
      <p class="sub">
        Tarayıcınızdaki açık sosyal medya sayfasından bağlantılarınız güvenli şekilde okunuyor. Şifreniz hiçbir zaman paylaşılmaz.
      </p>
      <div id="statusBox" class="status">Sosyal medya sekmesiyle bağlantı kuruluyor...</div>
      <div id="previewBox" class="preview"></div>
      <label id="consentRow" class="consent">
        <input type="checkbox" id="consentCheck" checked />
        <span>Açık rızamla bu bağlantıların HowConnect graf ağıma indekslenmesini onaylıyorum.</span>
      </label>
      <button id="uploadBtn" class="btn btn-ok">Onayla ve Graf Ağına İndeksle</button>
      <button id="closeBtn" class="btn" onclick="window.close()">Pencereyi Kapat</button>
    </div>
  </div>
  <div class="sub" style="text-align:center; font-size:11px;">
    HowConnect • Tüm tarayıcılar için dosyasız otomatik senkronizasyon
  </div>

  <script>
    const params = new URLSearchParams(window.location.search);
    const syncToken = params.get("token") || "";
    let platform = params.get("platform") || "linkedin";
    let receivedContacts = [];
    let hasReceivedData = false;

    const platBadge = document.getElementById("platBadge");
    const statusBox = document.getElementById("statusBox");
    const previewBox = document.getElementById("previewBox");
    const consentRow = document.getElementById("consentRow");
    const consentCheck = document.getElementById("consentCheck");
    const uploadBtn = document.getElementById("uploadBtn");
    const closeBtn = document.getElementById("closeBtn");

    platBadge.textContent = platform.toUpperCase();

    function notifyReady() {
      if (window.opener && !hasReceivedData) {
        try {
          window.opener.postMessage({ type: "HOWCONNECT_BRIDGE_READY" }, "*");
        } catch (e) {}
      }
    }

    const readyTimer = setInterval(notifyReady, 350);
    notifyReady();

    window.addEventListener("message", (event) => {
      const data = event.data;
      if (!data || typeof data !== "object") return;

      if (data.type === "HOWCONNECT_PROGRESS") {
        if (data.platform) {
          platform = data.platform;
          platBadge.textContent = platform.toUpperCase();
        }
        statusBox.textContent = data.message || "Bağlantılar okunuyor...";
      }

      if (data.type === "HOWCONNECT_CONTACTS") {
        hasReceivedData = true;
        clearInterval(readyTimer);
        if (window.opener) {
          try { window.opener.postMessage({ type: "HOWCONNECT_ACK" }, "*"); } catch (e) {}
        }
        platform = data.platform || platform;
        platBadge.textContent = platform.toUpperCase();
        receivedContacts = Array.isArray(data.contacts) ? data.contacts : [];

        if (receivedContacts.length === 0) {
          statusBox.textContent =
            "Bu sayfada okunabilir bağlantı bulunamadı. Lütfen ilgili platformun bağlantılar / takip edilenler sayfasını açıp tekrar tıklayın.";
          closeBtn.style.display = "block";
          return;
        }

        statusBox.textContent =
          platform.toUpperCase() + " üzerinden " + receivedContacts.length + " bağlantı bulundu. Onayladığınızda graf ağınıza aktarılacak.";

        previewBox.innerHTML = "";
        receivedContacts.slice(0, 8).forEach((c) => {
          const row = document.createElement("div");
          row.textContent = "• " + (c.full_name || c.handle || "İsimsiz") + (c.company ? " (" + c.company + ")" : "");
          previewBox.appendChild(row);
        });
        if (receivedContacts.length > 8) {
          const more = document.createElement("div");
          more.textContent = "... ve " + (receivedContacts.length - 8) + " kişi daha";
          previewBox.appendChild(more);
        }
        previewBox.style.display = "block";
        consentRow.style.display = "flex";
        uploadBtn.style.display = "block";
      }
    });

    consentCheck.addEventListener("change", () => {
      uploadBtn.disabled = !consentCheck.checked;
    });

    uploadBtn.addEventListener("click", async () => {
      if (!syncToken) {
        statusBox.textContent = "Hata: Eşleştirme anahtarı eksik. Lütfen HowConnect sayfasından tekrar deneyin.";
        return;
      }
      uploadBtn.disabled = true;
      uploadBtn.textContent = "İndeksleniyor...";

      const batchSize = 50;
      let jobId = null;
      let lastRes = null;

      try {
        for (let i = 0; i < receivedContacts.length; i += batchSize) {
          const chunk = receivedContacts.slice(i, i + batchSize);
          const isFinal = i + batchSize >= receivedContacts.length;
          statusBox.textContent =
            "Aktarılıyor: " + Math.min(i + batchSize, receivedContacts.length) + " / " + receivedContacts.length + "...";

          const resp = await fetch("/api/v1/social-sync/ingest", {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              Authorization: "Bearer " + syncToken,
            },
            body: JSON.stringify({
              platform,
              job_id: jobId,
              is_final_batch: isFinal,
              default_relationship: platform === "linkedin" ? "COLLEAGUE" : "FRIEND",
              consent_confirmed: true,
              contacts: chunk,
            }),
          });
          if (!resp.ok) {
            const txt = await resp.text();
            throw new Error("Sunucu hatası (" + resp.status + "): " + txt.slice(0, 120));
          }
          lastRes = await resp.json();
          jobId = lastRes.job_id;
        }

        statusBox.style.borderColor = "#10b981";
        statusBox.style.color = "#a7f3d0";
        statusBox.textContent =
          "Tamamlandı! " +
          (lastRes ? lastRes.total_fetched : receivedContacts.length) +
          " bağlantı graf ağınıza indekslendi (" +
          (lastRes ? lastRes.created_shadow_profiles : 0) +
          " yeni profil, " +
          (lastRes ? lastRes.matched_existing_profiles : 0) +
          " mevcut eşleşme).";
        uploadBtn.style.display = "none";
        consentRow.style.display = "none";
        closeBtn.style.display = "block";
      } catch (err) {
        statusBox.style.borderColor = "#f43f5e";
        statusBox.style.color = "#fecdd3";
        statusBox.textContent = "Aktarım hatası: " + (err.message || err);
        uploadBtn.disabled = false;
        uploadBtn.textContent = "Tekrar Dene";
      }
    });
  </script>
</body>
</html>
"""


@router.get("/bridge", response_class=HTMLResponse)
def social_sync_bridge_page():
    """
    Tüm tarayıcılarda (Safari, Chrome, Firefox, Edge) eklenti gerektirmeden çalışan
    evrensel postMessage senkronizasyon köprü sayfası.
    """
    return HTMLResponse(content=_BRIDGE_HTML)


# ---------------------------------------------------------------------------
# TEK TIKLA TAM OTOMATİK CANLI TARAYICI SENKRONİZASYONU (Kurulumsuz / Evrensel)
# ---------------------------------------------------------------------------

class AutoSyncSessionStartRequest(BaseModel):
    platform: str = Field(..., pattern="^(linkedin|instagram|x|facebook)$")
    remember_session: bool = True
    max_connections: int = Field(default=3000, ge=50, le=5000)
    consent_confirmed: bool = True
    mobile: bool = False


class AutoSyncInputRequest(BaseModel):
    type: str = Field(..., pattern="^(click|type|key|scroll)$")
    x: float | None = None
    y: float | None = None
    text: str | None = None
    key: str | None = None
    deltaY: float | None = None


class AutoSyncCredentialsRequest(BaseModel):
    identifier: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=1, max_length=255)


@router.get("/auto/saved-sessions")
def get_saved_auto_sessions(current_user: Profile = Depends(get_current_user)):
    """Kullanıcının daha önce onaylayıp kaydettiği sosyal medya oturum durumlarını döner."""
    return list_saved_session_platforms(current_user.id)


@router.get("/auto/account-health")
def get_auto_account_health(current_user: Profile = Depends(get_current_user)):
    """Kayıtlı sosyal hesapların oturum sağlığını (geçerli / süresi dolmuş) platform bazında döner."""
    return auto_sync_manager.get_user_account_health(current_user.id)


@router.post("/auto/sync-all")
async def sync_all_my_accounts(current_user: Profile = Depends(get_current_user)):
    """Kullanıcının kayıtlı tüm sosyal hesaplarını ve açık API hesaplarını arka planda hemen eşitler."""
    return await auto_sync_manager.run_periodic_sweep_now(
        force=True, target_user_id=current_user.id
    )


@router.delete("/auto/saved-sessions/{platform}")
def remove_saved_auto_session(
    platform: str,
    current_user: Profile = Depends(get_current_user),
):
    """Kullanıcının kayıtlı sosyal medya oturumunu siler."""
    deleted = delete_saved_session(current_user.id, platform)
    return {"platform": platform, "deleted": deleted}


@router.post("/auto/sessions")
async def start_auto_sync_session(
    payload: AutoSyncSessionStartRequest,
    current_user: Profile = Depends(get_current_user),
):
    """
    Seçilen sosyal medya platformu için tek tıkla tam otomatik indeksleme oturumu başlatır.
    Kullanıcı tarayıcısından bağımsız (Safari, Chrome, Firefox, mobil) doğrudan web uygulaması
    içinde çalışır.
    """
    if not payload.consent_confirmed:
        raise HTTPException(
            status_code=400,
            detail="Otomatik bağlantı indeksleme için açık rıza onayı gereklidir.",
        )
    try:
        session = await auto_sync_manager.start_session(
            user_id=current_user.id,
            platform=payload.platform,
            remember_session=payload.remember_session,
            max_connections=payload.max_connections,
            mobile=payload.mobile,
        )
        return session.to_dict()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/auto/sessions/{session_id}/status")
def get_auto_sync_status(
    session_id: str,
    current_user: Profile = Depends(get_current_user),
):
    session = auto_sync_manager.get_session(session_id, current_user.id)
    if not session:
        raise HTTPException(status_code=404, detail="Senkronizasyon oturumu bulunamadı.")
    return session.to_dict()


@router.get("/auto/sessions/{session_id}/frame")
async def get_auto_sync_frame(
    session_id: str,
    current_user: Profile = Depends(get_current_user),
):
    session = auto_sync_manager.get_session(session_id, current_user.id)
    if not session:
        raise HTTPException(status_code=404, detail="Senkronizasyon oturumu bulunamadı.")
    frame = await session.get_frame_jpeg()
    if not frame:
        return Response(status_code=204)
    return Response(
        content=frame,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


@router.post("/auto/sessions/{session_id}/input")
async def send_auto_sync_input(
    session_id: str,
    payload: AutoSyncInputRequest,
    current_user: Profile = Depends(get_current_user),
):
    session = auto_sync_manager.get_session(session_id, current_user.id)
    if not session:
        raise HTTPException(status_code=404, detail="Senkronizasyon oturumu bulunamadı.")
    await session.send_input(payload.model_dump(exclude_none=True))
    return {"ok": True}


@router.post("/auto/sessions/{session_id}/credentials")
async def submit_auto_sync_credentials(
    session_id: str,
    payload: AutoSyncCredentialsRequest,
    current_user: Profile = Depends(get_current_user),
):
    session = auto_sync_manager.get_session(session_id, current_user.id)
    if not session:
        raise HTTPException(status_code=404, detail="Senkronizasyon oturumu bulunamadı.")
    return await session.fast_fill_login(payload.identifier, payload.password)


@router.post("/auto/sessions/{session_id}/confirm-login")
def confirm_auto_sync_login(
    session_id: str,
    current_user: Profile = Depends(get_current_user),
):
    session = auto_sync_manager.get_session(session_id, current_user.id)
    if not session:
        raise HTTPException(status_code=404, detail="Senkronizasyon oturumu bulunamadı.")
    session.confirm_logged_in()
    return session.to_dict()


@router.delete("/auto/sessions/{session_id}")
async def cancel_auto_sync_session(
    session_id: str,
    current_user: Profile = Depends(get_current_user),
):
    ok = await auto_sync_manager.cancel_session(session_id, current_user.id)
    if not ok:
        raise HTTPException(status_code=404, detail="Senkronizasyon oturumu bulunamadı.")
    return {"cancelled": True}
