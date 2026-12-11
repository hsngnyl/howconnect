from __future__ import annotations

import asyncio
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.database import SessionLocal
from app.core.security import create_access_token
from app.models.entities import Profile, ProfileType, RelationshipType
from app.models.schemas import ProfileOut
from app.repositories.graph_repository import graph_repo
from app.services.analytics import record_event
from app.services.entity_resolution import (
    _normalize_handle,
    claim_shadow_profile,
    find_registered_merge_candidates,
    find_shadow_candidates_for_registration,
)
from app.services.social_sync import ingest_social_contacts

SESSIONS_DIR = Path.home() / ".howconnect_sessions"
SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
try:
    os.chmod(SESSIONS_DIR, 0o700)
except OSError:
    pass

VIEWPORT = {"width": 920, "height": 680}
MOBILE_VIEWPORT = {"width": 412, "height": 700}
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
MOBILE_USER_AGENT = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/17.5 Mobile/15E148 Safari/604.1"
)

PLATFORM_CONFIG: dict[str, dict[str, Any]] = {
    "linkedin": {
        "login_url": "https://www.linkedin.com/login",
        "home_url": "https://www.linkedin.com/mynetwork/invite-connect/connections/",
        "cookie_domain": "https://www.linkedin.com",
        "auth_cookie": "li_at",
        "default_rel": RelationshipType.COLLEAGUE,
        "login_block_paths": ["/login", "/uas/login", "/checkpoint", "/challenge", "/authwall"],
    },
    "instagram": {
        "login_url": "https://www.instagram.com/accounts/login/",
        "home_url": "https://www.instagram.com/",
        "cookie_domain": "https://www.instagram.com",
        "auth_cookie": "sessionid",
        "default_rel": RelationshipType.FRIEND,
        "login_block_paths": ["/accounts/login", "/challenge", "/two_factor"],
    },
    "x": {
        "login_url": "https://x.com/i/flow/login",
        "home_url": "https://x.com/home",
        "cookie_domain": "https://x.com",
        "auth_cookie": "auth_token",
        "default_rel": RelationshipType.FOLLOWER,
        "login_block_paths": [
            "/i/flow/login",
            "/login",
            "/account/access",
            "/account/login_challenge",
            "/i/flow/consent_flow",
        ],
    },
    "facebook": {
        "login_url": "https://www.facebook.com/login",
        "home_url": "https://www.facebook.com/me/friends",
        "cookie_domain": "https://www.facebook.com",
        "auth_cookie": "c_user",
        "default_rel": RelationshipType.FRIEND,
        "login_block_paths": ["/login", "/checkpoint", "/two_step_verification"],
    },
}


def _session_state_path(user_id: str, platform: str) -> Path:
    safe_uid = re.sub(r"[^a-zA-Z0-9_-]", "", user_id)
    safe_plat = re.sub(r"[^a-zA-Z0-9_-]", "", platform)
    return SESSIONS_DIR / f"{safe_uid}_{safe_plat}.json"


def has_saved_session(user_id: str, platform: str) -> bool:
    return _session_state_path(user_id, platform).exists()


def delete_saved_session(user_id: str, platform: str) -> bool:
    p = _session_state_path(user_id, platform)
    if p.exists():
        p.unlink()
        return True
    return False


def list_saved_session_platforms(user_id: str) -> dict[str, bool]:
    return {plat: has_saved_session(user_id, plat) for plat in PLATFORM_CONFIG}


def _parse_location_string(raw: str | None) -> tuple[str | None, str | None]:
    """'İstanbul, Türkiye' veya 'San Francisco, CA, USA' gibi konum metnini (city, country) olarak ayrıştırır."""
    if not raw:
        return None, None
    clean = re.sub(r"^(lives in|from|yaşadığı yer:?|memleketi:?)\s+", "", raw.strip(), flags=re.I).strip()
    if not clean:
        return None, None
    parts = [p.strip() for p in re.split(r"[,/|·•]", clean) if p.strip()]
    if len(parts) >= 2:
        return parts[0][:100], parts[-1][:100]
    known_countries = {
        "türkiye", "turkey", "abd", "usa", "united states", "almanya", "germany",
        "isviçre", "switzerland", "ingiltere", "united kingdom", "uk", "fransa",
        "france", "italya", "italy", "ispanya", "spain", "hollanda", "netherlands",
        "kanada", "canada", "japonya", "japan", "avustralya", "australia",
    }
    if parts[0].lower() in known_countries:
        return None, parts[0][:100]
    return parts[0][:100], None


def _extract_location_from_bio(bio: str | None) -> tuple[str | None, str | None]:
    """Biyografi metnindeki 📍 veya bilinen şehir adlarından konum çıkarır."""
    if not bio:
        return None, None
    pin_match = re.search(r"📍\s*([^\n|•]{2,45})", bio)
    if pin_match:
        return _parse_location_string(pin_match.group(1))
    known_cities = [
        ("istanbul", "İstanbul", "Türkiye"), ("ankara", "Ankara", "Türkiye"),
        ("izmir", "İzmir", "Türkiye"), ("bursa", "Bursa", "Türkiye"),
        ("antalya", "Antalya", "Türkiye"), ("zurich", "Zürih", "İsviçre"),
        ("zürich", "Zürih", "İsviçre"), ("zürih", "Zürih", "İsviçre"),
        ("london", "Londra", "İngiltere"), ("londra", "Londra", "İngiltere"),
        ("berlin", "Berlin", "Almanya"), ("munich", "Münih", "Almanya"),
        ("münih", "Münih", "Almanya"), ("paris", "Paris", "Fransa"),
        ("new york", "New York", "ABD"), ("san francisco", "San Francisco", "ABD"),
        ("amsterdam", "Amsterdam", "Hollanda"), ("dubai", "Dubai", "BAE"),
        ("stockholm", "Stockholm", "İsveç"), ("tokyo", "Tokyo", "Japonya"),
    ]
    low = bio.lower()
    for kw, city, country in known_cities:
        if re.search(rf"\b{re.escape(kw)}\b", low):
            return city, country
    return None, None


def _infer_languages(
    text: str | None = None,
    country: str | None = None,
    full_name: str | None = None,
    bio: str | None = None,
) -> list[str]:
    """Biyografi/unvan metni, alfabe ve ülke bilgisinden konuşulan dilleri çıkarır."""
    langs: list[str] = []
    merged_text = " ".join(filter(None, [text, bio]))
    combined = f"{merged_text} {full_name or ''}"
    low = combined.lower()

    # 1) Açık dil ifadeleri
    explicit_map = [
        (r"\b(türkçe|turkish)\b", "Türkçe"),
        (r"\b(english|ingilizce)\b", "İngilizce"),
        (r"\b(deutsch|german|almanca)\b", "Almanca"),
        (r"\b(français|francais|french|fransızca)\b", "Fransızca"),
        (r"\b(español|espanol|spanish|ispanyolca)\b", "İspanyolca"),
        (r"\b(italiano|italian|italyanca)\b", "İtalyanca"),
        (r"\b(kurdî|kurdish|kürtçe)\b", "Kürtçe"),
        (r"\b(arabic|arapça)\b", "Arapça"),
        (r"\b(russian|rusça)\b", "Rusça"),
        (r"\b(dutch|nederlands|hollandaca)\b", "Hollandaca"),
    ]
    for pattern, label in explicit_map:
        if re.search(pattern, low) and label not in langs:
            langs.append(label)

    # 2) Alfabe / karakter ipuçları
    if re.search(r"[ğüşıöçĞÜŞİÖÇ]", combined) and "Türkçe" not in langs:
        langs.append("Türkçe")
    if re.search(r"[\u0600-\u06FF]", combined) and "Arapça" not in langs:
        langs.append("Arapça")
    if re.search(r"[\u0400-\u04FF]", combined) and "Rusça" not in langs:
        langs.append("Rusça")
    if re.search(r"[\u3040-\u30FF\u4E00-\u9FFF]", combined) and "Japonca/Çince" not in langs:
        langs.append("Japonca/Çince")

    # 3) Ülkeye göre ana dil çıkarımı
    c_low = (country or "").strip().lower()
    country_langs = {
        "türkiye": ["Türkçe"], "turkey": ["Türkçe"],
        "isviçre": ["Almanca", "Fransızca"], "switzerland": ["Almanca", "Fransızca"],
        "almanya": ["Almanca"], "germany": ["Almanca"],
        "avusturya": ["Almanca"], "austria": ["Almanca"],
        "abd": ["İngilizce"], "usa": ["İngilizce"], "united states": ["İngilizce"],
        "ingiltere": ["İngilizce"], "uk": ["İngilizce"], "united kingdom": ["İngilizce"],
        "kanada": ["İngilizce", "Fransızca"], "canada": ["İngilizce", "Fransızca"],
        "fransa": ["Fransızca"], "france": ["Fransızca"],
        "italya": ["İtalyanca"], "italy": ["İtalyanca"],
        "ispanya": ["İspanyolca"], "spain": ["İspanyolca"],
        "hollanda": ["Hollandaca"], "netherlands": ["Hollandaca"],
        "isveç": ["İsveççe"], "sweden": ["İsveççe"],
        "japonya": ["Japonca"], "japan": ["Japonca"],
    }
    for lang in country_langs.get(c_low, []):
        if lang not in langs:
            langs.append(lang)

    return langs[:4]


def _extract_x_users_from_json(obj: Any, out: list[dict[str, Any]]) -> None:
    """X GraphQL yanıtlarından kullanıcı nesnelerini özyinelemeli çıkarır."""
    if isinstance(obj, dict):
        legacy = obj.get("legacy")
        if isinstance(legacy, dict) and legacy.get("screen_name"):
            screen_name = str(legacy.get("screen_name") or "").strip()
            name = str(legacy.get("name") or screen_name).strip()
            loc = str(legacy.get("location") or "").strip() or None
            bio = str(legacy.get("description") or "").strip() or None
            city, country = None, None
            if loc:
                parts = [p.strip() for p in loc.split(",") if p.strip()]
                city = parts[0] if parts else None
                country = parts[-1] if len(parts) > 1 else None
            avatar_raw = str(legacy.get("profile_image_url_https") or "").strip() or None
            if avatar_raw:
                avatar_raw = avatar_raw.replace("_normal.", "_200x200.")
            out.append(
                {
                    "full_name": name,
                    "handle": screen_name,
                    "profile_url": f"https://x.com/{screen_name}",
                    "avatar_url": avatar_raw,
                    "job_title": bio[:140] if bio else None,
                    "city": city,
                    "country": country,
                    "relationship_type": RelationshipType.FOLLOWER,
                }
            )
        for v in obj.values():
            if isinstance(v, (dict, list)):
                _extract_x_users_from_json(v, out)
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)):
                _extract_x_users_from_json(item, out)


def _extract_linkedin_profiles_from_json(obj: Any, out: list[dict[str, Any]]) -> None:
    """LinkedIn Voyager / GraphQL yanıtlarından kişi kayıtlarını çıkarır."""
    if isinstance(obj, dict):
        first = obj.get("firstName")
        last = obj.get("lastName")
        if isinstance(first, str) or isinstance(last, str):
            full_name = f"{first or ''} {last or ''}".strip()
            pub_id = str(obj.get("publicIdentifier") or "").strip()
            headline = str(obj.get("headline") or obj.get("occupation") or "").strip()
            if full_name and len(full_name) >= 2:
                job_title = headline or None
                company = None
                for sep in [" at ", " @ ", " | "]:
                    if sep in headline:
                        parts = headline.split(sep, 1)
                        job_title = parts[0].strip() or None
                        company = parts[1].strip() or None
                        break
                loc_raw = str(
                    obj.get("locationName")
                    or obj.get("geoLocationName")
                    or obj.get("location")
                    or ""
                ).strip()
                city, country = _parse_location_string(loc_raw)
                avatar_url = None
                pic = obj.get("picture") or obj.get("profilePicture")
                if isinstance(pic, dict):
                    vec = pic.get("com.linkedin.common.VectorImage") or pic.get("displayImageReference", {}).get("vectorImage") or pic
                    if isinstance(vec, dict) and vec.get("rootUrl"):
                        arts = vec.get("artifacts") or []
                        if arts and isinstance(arts[-1], dict) and arts[-1].get("fileIdentifyingUrlPathSegment"):
                            avatar_url = f"{vec['rootUrl']}{arts[-1]['fileIdentifyingUrlPathSegment']}"
                out.append(
                    {
                        "full_name": full_name,
                        "handle": pub_id or None,
                        "profile_url": f"https://www.linkedin.com/in/{pub_id}" if pub_id else None,
                        "avatar_url": avatar_url,
                        "job_title": job_title[:150] if job_title else None,
                        "company": company[:150] if company else None,
                        "city": city,
                        "country": country,
                        "relationship_type": RelationshipType.COLLEAGUE,
                    }
                )
        for v in obj.values():
            if isinstance(v, (dict, list)):
                _extract_linkedin_profiles_from_json(v, out)
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)):
                _extract_linkedin_profiles_from_json(item, out)


@dataclass
class AutoSyncSession:
    session_id: str
    user_id: str
    platform: str
    remember_session: bool = True
    max_connections: int = 3000
    auth_mode: bool = False
    mobile: bool = False
    silent_background: bool = False
    account_handle: str | None = None

    status: str = "STARTING"  # STARTING | WAITING_LOGIN | SYNCING | COMPLETED | FAILED | CANCELLED
    status_message: str = "Güvenli tarayıcı oturumu başlatılıyor..."
    current_url: str = ""
    saved_session_used: bool = False

    collected_count: int = 0
    indexed_count: int = 0
    created_shadows: int = 0
    matched_existing: int = 0
    job_id: str | None = None
    error: str | None = None
    auth_token: str | None = None
    auth_user: dict[str, Any] | None = None
    auth_is_new_user: bool = False
    merge_candidates: list[dict[str, Any]] = field(default_factory=list)
    pending_social_profile: dict[str, Any] | None = None

    created_at: float = field(default_factory=time.time)
    last_activity_at: float = field(default_factory=time.time)

    # Playwright nesneleri
    _pw: Any = None
    _browser: Any = None
    _context: Any = None
    _page: Any = None
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _task: asyncio.Task | None = None
    _manual_login_confirmed: bool = False
    _merge_decision: str | None = None
    _login_identifier_hint: str | None = None
    _cancelled: bool = False
    _last_frame: bytes | None = None
    _last_frame_ts: float = 0.0

    # Toplanan tekil bağlantılar
    _seen_keys: set[str] = field(default_factory=set)
    _pending_batch: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        if self.status in {"STARTING", "WAITING_LOGIN", "SYNCING"}:
            self.last_activity_at = time.time()
        return {
            "session_id": self.session_id,
            "platform": self.platform,
            "status": self.status,
            "status_message": self.status_message,
            "current_url": self.current_url,
            "saved_session_used": self.saved_session_used,
            "collected_count": self.collected_count,
            "indexed_count": self.indexed_count,
            "created_shadows": self.created_shadows,
            "matched_existing": self.matched_existing,
            "job_id": self.job_id,
            "error": self.error,
            "auth_mode": self.auth_mode,
            "auth_token": self.auth_token,
            "auth_user": self.auth_user,
            "auth_is_new_user": self.auth_is_new_user,
            "merge_candidates": self.merge_candidates,
            "pending_social_profile": self.pending_social_profile,
            "mobile": self.mobile,
            "viewport": MOBILE_VIEWPORT if self.mobile else VIEWPORT,
        }

    def _add_contact(self, item: dict[str, Any]) -> bool:
        full_name = (item.get("full_name") or "").strip()
        handle = (item.get("handle") or "").strip()
        url = (item.get("profile_url") or "").strip()
        if not full_name or len(full_name) < 2:
            return False
        key = (handle or url or full_name).lower().rstrip("/")
        if not key or key in self._seen_keys:
            return False
        if not item.get("languages"):
            inferred = _infer_languages(
                text=item.get("job_title"),
                country=item.get("country"),
                full_name=full_name,
            )
            if inferred:
                item["languages"] = inferred
        self._seen_keys.add(key)
        self._pending_batch.append(item)
        self.collected_count = len(self._seen_keys)
        return True

    def _flush_batch_to_db(
        self,
        *,
        is_final: bool = False,
        final_status: str = "COMPLETED",
        error_message: str | None = None,
    ) -> None:
        if not self._pending_batch and not is_final:
            return
        batch = list(self._pending_batch)
        self._pending_batch.clear()
        cfg = PLATFORM_CONFIG[self.platform]

        db = SessionLocal()
        try:
            user = db.query(Profile).filter(Profile.id == self.user_id).first()
            if not user:
                return
            res = ingest_social_contacts(
                db=db,
                user=user,
                platform=self.platform,
                contacts=batch,
                method="scheduled_auto" if self.silent_background else "auto_browser",
                default_relationship=cfg["default_rel"],
                job_id=self.job_id,
                is_final_batch=is_final,
                account_handle=self.account_handle,
                final_status=final_status,
                error_message=error_message,
            )
            self.job_id = res["job_id"]
            self.indexed_count = res["total_fetched"]
            self.created_shadows = res["created_shadow_profiles"]
            self.matched_existing = res["matched_existing_profiles"]
        finally:
            db.close()

    async def get_frame_jpeg(self) -> bytes | None:
        self.last_activity_at = time.time()
        if not self._page or self._cancelled:
            return self._last_frame
        now = time.time()
        if self._last_frame and (now - self._last_frame_ts) < 0.25:
            return self._last_frame
        if self._lock.locked():
            return self._last_frame
        async with self._lock:
            try:
                frame = await self._page.screenshot(
                    type="jpeg",
                    quality=58,
                    animations="disabled",
                    timeout=3500,
                )
                self._last_frame = frame
                self._last_frame_ts = time.time()
                self.current_url = self._page.url or self.current_url
                return frame
            except Exception:
                return self._last_frame

    async def _find_first_visible(self, page: Any, selectors: list[str]) -> Any | None:
        """Verilen seçiciler arasında sayfada gerçekten görünür olan ilk elemanı döndürür."""
        for sel in selectors:
            try:
                loc = page.locator(sel)
                cnt = await loc.count()
                for i in range(min(cnt, 8)):
                    cand = loc.nth(i)
                    if await cand.is_visible():
                        return cand
            except Exception:
                continue
        return None

    async def fast_fill_login(self, identifier: str, password: str) -> dict[str, Any]:
        """
        Kullanıcının modaldaki hızlı giriş formuna yazdığı bilgileri Playwright
        sayfasındaki ilgili alanlara anında doldurup giriş butonuna basar.
        Şifre yalnızca bu işlem için bellekte kullanılır ve asla kaydedilmez.
        """
        self.last_activity_at = time.time()
        if not self._page or self.status != "WAITING_LOGIN":
            return {"ok": False, "message": "Oturum giriş bekleme aşamasında değil."}

        page = self._page
        if identifier and identifier.strip():
            self._login_identifier_hint = identifier.strip().lstrip("@")
        async with self._lock:
            try:
                await page.bring_to_front()
                # Çerez onay pencereleri varsa kapat
                await page.evaluate(
                    """() => {
                        const btns = Array.from(document.querySelectorAll('button, div[role="button"]'));
                        const accept = btns.find(b => /tüm çerezlere izin ver|allow all cookies|accept all|tümüne izin|kabul et|only allow essential/i.test(b.innerText || ''));
                        if (accept) accept.click();
                    }"""
                )
                await asyncio.sleep(0.35)

                if self.platform == "linkedin":
                    u = await self._find_first_visible(
                        page,
                        [
                            "#username",
                            'input[name="session_key"]',
                            'input[autocomplete="username"]',
                            'input[type="email"]',
                            'input[type="text"]',
                        ],
                    )
                    p = await self._find_first_visible(
                        page,
                        [
                            "#password",
                            'input[name="session_password"]',
                            'input[type="password"]',
                        ],
                    )
                    if u is not None:
                        await u.fill(identifier, timeout=6000)
                    if p is not None:
                        await p.fill(password, timeout=6000)
                    elif u is None:
                        raise RuntimeError("Görünür kullanıcı adı veya şifre alanı bulunamadı.")

                    submit_btn = await self._find_first_visible(
                        page,
                        [
                            'button[type="submit"]',
                            'button[data-litms-control-urn*="login"]',
                            'input[type="submit"]',
                        ],
                    )
                    if submit_btn is not None:
                        await submit_btn.click(timeout=6000)
                    elif p is not None:
                        await p.press("Enter")
                elif self.platform == "instagram":
                    u = await self._find_first_visible(
                        page,
                        ['input[name="email"]', 'input[name="username"]', 'input[type="text"]'],
                    )
                    p = await self._find_first_visible(
                        page,
                        ['input[name="pass"]', 'input[name="password"]', 'input[type="password"]'],
                    )
                    if u is not None:
                        await u.fill(identifier, timeout=6000)
                    if p is not None:
                        await p.fill(password, timeout=6000)
                        await asyncio.sleep(0.2)
                    elif u is None:
                        raise RuntimeError("Görünür kullanıcı adı veya şifre alanı bulunamadı.")
                    submit_btn = await self._find_first_visible(
                        page,
                        ['button[type="submit"]', 'div[role="button"]:has-text("Giriş")', 'div[role="button"]:has-text("Log in")'],
                    )
                    if submit_btn is not None:
                        await submit_btn.click(timeout=6000)
                    elif p is not None:
                        await p.press("Enter")
                elif self.platform == "facebook":
                    u = await self._find_first_visible(
                        page,
                        ["#email", 'input[name="email"]', 'input[type="text"]'],
                    )
                    p = await self._find_first_visible(
                        page,
                        ["#pass", 'input[name="pass"]', 'input[type="password"]'],
                    )
                    if u is not None:
                        await u.fill(identifier, timeout=6000)
                    if p is not None:
                        await p.fill(password, timeout=6000)
                    elif u is None:
                        raise RuntimeError("Görünür kullanıcı adı veya şifre alanı bulunamadı.")
                    submit_btn = await self._find_first_visible(
                        page,
                        ['button[name="login"]', 'button[type="submit"]'],
                    )
                    if submit_btn is not None:
                        await submit_btn.click(timeout=6000)
                    elif p is not None:
                        await p.press("Enter")
                elif self.platform == "x":
                    u = await self._find_first_visible(
                        page,
                        ['input[autocomplete="username"]', 'input[name="text"]'],
                    )
                    if u is not None:
                        await u.fill(identifier, timeout=6000)
                        await u.press("Enter")
                        await asyncio.sleep(1.5)
                    p = await self._find_first_visible(
                        page,
                        ['input[name="password"]', 'input[type="password"]'],
                    )
                    if p is not None:
                        await p.fill(password, timeout=6000)
                        await p.press("Enter")
                    elif u is None:
                        raise RuntimeError("Görünür kullanıcı adı veya şifre alanı bulunamadı.")

                self._last_frame_ts = 0.0
                self.status_message = (
                    f"{self.platform.capitalize()} giriş bilgileri gönderildi, doğrulama bekleniyor..."
                )
                return {"ok": True, "message": self.status_message}
            except Exception as exc:
                self._last_frame_ts = 0.0
                return {
                    "ok": False,
                    "message": f"Otomatik doldurma tamamlanamadı; lütfen aşağıdaki canlı ekrandan devam edin ({exc}).",
                }

    async def send_input(self, payload: dict[str, Any]) -> None:
        self.last_activity_at = time.time()
        if not self._page or self.status != "WAITING_LOGIN":
            return
        async with self._lock:
            action = payload.get("type")
            try:
                if action == "click":
                    x = float(payload.get("x", 0))
                    y = float(payload.get("y", 0))
                    await self._page.bring_to_front()
                    await self._page.mouse.click(x, y)
                elif action == "type":
                    text = str(payload.get("text") or "")
                    if text:
                        await self._page.keyboard.insert_text(text)
                elif action == "key":
                    key = str(payload.get("key") or "")
                    if key:
                        await self._page.keyboard.press(key)
                elif action == "scroll":
                    delta_y = float(payload.get("deltaY", 0))
                    await self._page.mouse.wheel(0, delta_y)
                # Giriş sonrası anında yeni kare üretilebilmesi için önbelleği sıfırla
                self._last_frame_ts = 0.0
                self.current_url = self._page.url or self.current_url
            except Exception:
                pass

    def confirm_logged_in(self) -> None:
        self.last_activity_at = time.time()
        self._manual_login_confirmed = True

    async def _is_authenticated(self) -> bool:
        if not self._context or not self._page:
            return False
        cfg = PLATFORM_CONFIG[self.platform]
        try:
            # Alt/alternatif domainler (m.facebook.com, twitter.com vb.) dahil tüm context çerezlerini kontrol et
            cookies = await self._context.cookies()
            has_cookie = any(c.get("name") == cfg["auth_cookie"] and c.get("value") for c in cookies)
            if not has_cookie:
                return False
            url = (self._page.url or "").lower()
            for blocked in cfg["login_block_paths"]:
                if blocked in url:
                    return False
            return True
        except Exception:
            return False

    async def _ensure_account_handle(self) -> None:
        """Gerçek hesap kullanıcı adını belirler; yer tutucu (@kullanici_*, @facebook_user vb.) ise çıkarıp kaydeder."""
        if not self.user_id:
            return
        from app.models.entities import ConnectedAccount
        from app.services.social_sync import is_placeholder_handle

        db = SessionLocal()
        try:
            user = db.query(Profile).filter(Profile.id == self.user_id).first()
            if not user:
                return
            ca = (
                db.query(ConnectedAccount)
                .filter(ConnectedAccount.user_id == self.user_id, ConnectedAccount.platform == self.platform)
                .first()
            )
            cand = (ca.handle if ca else None) or (user.social_handles or {}).get(self.platform)
            if cand and not is_placeholder_handle(str(cand)):
                self.account_handle = str(cand)
                return
        finally:
            db.close()

        try:
            info = await self._extract_own_profile()
        except Exception:
            return
        handle = (info.get("handle") or "").strip()
        if not handle:
            return
        self.account_handle = handle
        db = SessionLocal()
        try:
            user = db.query(Profile).filter(Profile.id == self.user_id).first()
            if not user:
                return
            handles = dict(user.social_handles or {})
            handles[self.platform] = handle
            user.social_handles = handles
            if info.get("city") and not user.city:
                user.city = info["city"]
            if info.get("country") and not user.country:
                user.country = info["country"]
            db.add(user)
            db.commit()
        finally:
            db.close()

    async def run(self) -> None:
        # Arka plan taramalarında eş zamanlı Chromium bağlamı sayısını sınırla
        if self.silent_background:
            async with auto_sync_manager._bg_semaphore:
                await self._run_inner()
        else:
            await self._run_inner()

    async def _run_inner(self) -> None:
        cfg = PLATFORM_CONFIG[self.platform]
        state_path = _session_state_path(self.user_id, self.platform)

        try:
            # Paylaşımlı sıcak tarayıcı havuzundan anında izole context oluştur (~50ms)
            browser = await auto_sync_manager._ensure_browser()
            active_viewport = MOBILE_VIEWPORT if self.mobile else VIEWPORT
            ctx_kwargs: dict[str, Any] = {
                "viewport": active_viewport,
                "user_agent": MOBILE_USER_AGENT if self.mobile else USER_AGENT,
                "locale": "tr-TR",
                "is_mobile": self.mobile,
                "has_touch": self.mobile,
            }
            if state_path.exists():
                ctx_kwargs["storage_state"] = str(state_path)
                self.saved_session_used = True

            self._context = await browser.new_context(**ctx_kwargs)
            self._page = await self._context.new_page()
            self._page.set_default_timeout(30000)
            # Gereksiz medya/font yüklemelerini engelleyerek giriş ekranını hızlandır
            try:
                await self._page.route(
                    "**/*",
                    lambda route: route.abort()
                    if route.request.resource_type in {"media", "font"}
                    else route.continue_(),
                )
            except Exception:
                pass

            # Kayıtlı oturum varsa doğrudan kontrol et (yalnızca giriş yapmış kullanıcı modunda)
            already_logged_in = False
            if self.saved_session_used and not self.auth_mode:
                self.status_message = f"{self.platform.capitalize()} kayıtlı oturumu kontrol ediliyor..."
                try:
                    await self._page.goto(cfg["home_url"], wait_until="domcontentloaded", timeout=35000)
                    await asyncio.sleep(1.5)
                    already_logged_in = await self._is_authenticated()
                except Exception:
                    already_logged_in = False

            if not already_logged_in:
                if self.silent_background:
                    auto_sync_manager.record_session_health(
                        self.user_id,
                        self.platform,
                        "EXPIRED",
                        message="Kayıtlı oturum süresi doldu, yeniden giriş gerekli.",
                    )
                    self.status = "CANCELLED"
                    self.status_message = "Kayıtlı oturum süresi dolduğu için arka plan güncellemesi atlandı."
                    return
                self.saved_session_used = False
                try:
                    await self._context.clear_cookies()
                except Exception:
                    pass
                self.status = "WAITING_LOGIN"
                self.status_message = (
                    f"{self.platform.capitalize()} hesabınıza giriş yapın. "
                    + (
                        "Giriş tamamlandığında hesabınız oluşturulup tüm bağlantılarınız otomatik indekslenecek."
                        if self.auth_mode
                        else "Giriş tamamlandığında tüm bağlantılarınız otomatik indekslenecek."
                    )
                )
                try:
                    await self._page.goto(cfg["login_url"], wait_until="domcontentloaded", timeout=40000)
                except Exception:
                    pass
                self.current_url = self._page.url

                # Kullanıcının giriş yapmasını bekle (en fazla 10 dakika)
                deadline = time.time() + 600
                while not self._cancelled and time.time() < deadline:
                    if self._manual_login_confirmed:
                        await asyncio.sleep(0.8)
                        break
                    if await self._is_authenticated():
                        await asyncio.sleep(1.0)
                        break
                    await asyncio.sleep(0.9)

                if self._cancelled:
                    self.status = "CANCELLED"
                    self.status_message = "İşlem kullanıcı tarafından iptal edildi."
                    return

                if not self._manual_login_confirmed and not await self._is_authenticated():
                    self.status = "FAILED"
                    self.error = "Giriş süresi doldu. Lütfen tekrar deneyin."
                    self.status_message = self.error
                    return

            # Sosyal medya ile giriş/kayıt modundaysak profili çıkar ve mevcut hesap kontrolü yap
            if self.auth_mode and not self.user_id:
                self.status_message = f"{self.platform.capitalize()} profil bilgileriniz alınıyor..."
                profile_info = await self._extract_own_profile()
                self._prepare_or_finalize_social_auth(profile_info)

                if self.status == "WAITING_MERGE_DECISION":
                    deadline = time.time() + 600
                    while not self._cancelled and self._merge_decision is None and time.time() < deadline:
                        await asyncio.sleep(0.5)
                    if self._cancelled:
                        self.status = "CANCELLED"
                        self.status_message = "İşlem kullanıcı tarafından iptal edildi."
                        return
                    if not self.user_id:
                        self.status = "FAILED"
                        self.error = "Hesap birleştirme onay süresi doldu."
                        self.status_message = self.error
                        return

                state_path = _session_state_path(self.user_id, self.platform)

            # Başarılı giriş sonrası oturumu güvenli sakla (yalnızca gerçek auth çerezi mevcutsa)
            if self.remember_session and self._context and self.user_id:
                try:
                    cookies_now = await self._context.cookies(cfg["cookie_domain"])
                    has_auth_cookie = any(
                        c.get("name") == cfg["auth_cookie"] and c.get("value") for c in cookies_now
                    )
                    if has_auth_cookie:
                        await self._context.storage_state(path=str(state_path))
                        os.chmod(state_path, 0o600)
                except Exception:
                    pass

            # İNDEKSLEME AŞAMASI
            await self._ensure_account_handle()
            self.status = "SYNCING"
            self.status_message = f"Giriş doğrulandı! {self.platform.capitalize()} üzerindeki tüm bağlantılarınız otomatik taranıyor..."

            if self.platform == "linkedin":
                await self._sync_linkedin()
            elif self.platform == "instagram":
                await self._sync_instagram()
            elif self.platform == "x":
                await self._sync_x()
            elif self.platform == "facebook":
                await self._sync_facebook()

            if self._cancelled:
                self._flush_batch_to_db(is_final=True)
                self.status = "CANCELLED"
                self.status_message = f"İptal edildi ({self.indexed_count} bağlantı kaydedildi)."
                return

            # Dönen çerezleri tazele (oturum ömür uzatımı)
            if self.remember_session and self._context and self.user_id:
                try:
                    await self._context.storage_state(path=str(state_path))
                    os.chmod(state_path, 0o600)
                except Exception:
                    pass
            auto_sync_manager.record_session_health(
                self.user_id,
                self.platform,
                "VALID",
                fetched=self.indexed_count,
                handle=self.account_handle,
            )

            self._flush_batch_to_db(is_final=True)
            self.status = "COMPLETED"
            self.status_message = (
                f"Tamamlandı! {self.indexed_count} bağlantı otomatik olarak graf ağınıza indekslendi "
                f"({self.created_shadows} yeni profil, {self.matched_existing} mevcut eşleşme)."
            )
        except Exception as exc:
            self.error = str(exc)
            self.status = "FAILED"
            self.status_message = f"Senkronizasyon sırasında hata oluştu: {exc}"
            if self._pending_batch or self.job_id:
                try:
                    self._flush_batch_to_db(is_final=True, final_status="FAILED", error_message=str(exc))
                except Exception:
                    pass
            auto_sync_manager.record_session_health(
                self.user_id, self.platform, "ERROR", message=str(exc)[:200]
            )
        finally:
            await self.close_browser()

    async def close_browser(self) -> None:
        # Paylaşımlı tarayıcı sıcak kalır; yalnızca bu oturumun izole context'i kapatılır
        if self._context:
            try:
                await self._context.close()
            except Exception:
                pass
        self._page = None
        self._context = None

    async def cancel(self) -> None:
        self._cancelled = True
        if self._task and not self._task.done():
            await asyncio.sleep(0.2)
        await self.close_browser()

    async def _extract_own_profile(self) -> dict[str, Any]:
        """Oturum açılmış sosyal medya hesabının kendi ad, handle ve konum bilgisini okur."""
        page = self._page
        info: dict[str, Any] = {
            "full_name": "",
            "handle": "",
            "city": None,
            "country": None,
            "company": None,
            "job_title": None,
        }
        if not page:
            return info

        try:
            if self.platform == "linkedin":
                cookies = await self._context.cookies("https://www.linkedin.com")
                csrf = next((c["value"] for c in cookies if c["name"] == "JSESSIONID"), "").strip('"')
                if csrf:
                    me = await page.evaluate(
                        """async (csrf) => {
                            try {
                                const r = await fetch('/voyager/api/me', {
                                    credentials: 'include',
                                    headers: {
                                        'csrf-token': csrf,
                                        'x-restli-protocol-version': '2.0.0',
                                        'Accept': 'application/vnd.linkedin.normalized+json+2.1'
                                    }
                                });
                                if (!r.ok) return null;
                                return await r.json();
                            } catch { return null; }
                        }""",
                        csrf,
                    )
                    if isinstance(me, dict):
                        for inc in me.get("included") or []:
                            if inc.get("firstName") or inc.get("lastName"):
                                info["full_name"] = f"{inc.get('firstName', '')} {inc.get('lastName', '')}".strip()
                                info["handle"] = (inc.get("publicIdentifier") or "").strip()
                                occ = (inc.get("occupation") or "").strip()
                                if occ:
                                    info["job_title"] = occ[:150]
                                break
            elif self.platform == "instagram":
                if "instagram.com" not in (page.url or "") or "/accounts/login" in (page.url or ""):
                    await page.goto("https://www.instagram.com/", wait_until="domcontentloaded", timeout=25000)
                    await asyncio.sleep(2.0)

                cookies = await self._context.cookies("https://www.instagram.com")
                csrf = next((c["value"] for c in cookies if c["name"] == "csrftoken"), "")
                ds_user_id = next((c["value"] for c in cookies if c["name"] == "ds_user_id"), "")

                # 1) Öncelik: ds_user_id üzerinden resmi Web User Info API
                if ds_user_id and csrf:
                    u_info = await page.evaluate(
                        """async ([uid, csrf]) => {
                            const headers = {
                                'x-ig-app-id': '936619743392459',
                                'x-csrftoken': csrf,
                                'x-requested-with': 'XMLHttpRequest',
                                'Accept': '*/*'
                            };
                            for (const url of [
                                `/api/v1/users/${uid}/info/`,
                                '/api/v1/accounts/current_user/?edit=true',
                                '/api/v1/accounts/edit/web_form_data/'
                            ]) {
                                try {
                                    const r = await fetch(url, { credentials: 'include', headers });
                                    if (!r.ok) continue;
                                    const d = await r.json();
                                    const u = d.user || d.form_data || d;
                                    const uname = (u.username || '').trim();
                                    const fname = (u.full_name || u.first_name || '').trim();
                                    if (uname || fname) return { username: uname, full_name: fname };
                                } catch {}
                            }
                            return null;
                        }""",
                        [ds_user_id, csrf],
                    )
                    if isinstance(u_info, dict):
                        info["handle"] = (u_info.get("username") or "").strip()
                        info["full_name"] = (u_info.get("full_name") or "").strip()

                # 2) Yedek: Instagram profil düzenleme veya ana sayfa DOM üzerinden oku
                if not info.get("full_name") or not info.get("handle"):
                    try:
                        await page.goto("https://www.instagram.com/accounts/edit/", wait_until="domcontentloaded", timeout=20000)
                        await asyncio.sleep(2.0)
                        edit_dom = await page.evaluate(
                            """() => {
                                const nameEl = document.querySelector('input[name="firstName"], input[id="pepName"]');
                                const userEl = document.querySelector('input[name="username"], input[id="pepUsername"]');
                                const profLink = document.querySelector('a[href^="/"][role="link"] img[alt]');
                                let altName = '';
                                if (profLink) {
                                    const alt = profLink.getAttribute('alt') || '';
                                    altName = alt.replace(/'s profile picture|profil resmi/gi, '').trim();
                                }
                                return {
                                    full_name: (nameEl && nameEl.value ? nameEl.value : altName).trim(),
                                    handle: (userEl && userEl.value ? userEl.value : '').trim()
                                };
                            }"""
                        )
                        if isinstance(edit_dom, dict):
                            if not info.get("handle") and edit_dom.get("handle"):
                                info["handle"] = edit_dom["handle"].strip()
                            if not info.get("full_name") and edit_dom.get("full_name"):
                                info["full_name"] = edit_dom["full_name"].strip()
                    except Exception:
                        pass

                # 3) Hâlâ tam ad yoksa ve kullanıcı adı (veya giriş ipucu) biliniyorsa profil sayfasına git
                if not info.get("handle") and self._login_identifier_hint and "@" not in self._login_identifier_hint:
                    info["handle"] = self._login_identifier_hint
                if info.get("handle") and not info.get("full_name"):
                    try:
                        await page.goto(f"https://www.instagram.com/{info['handle']}/", wait_until="domcontentloaded", timeout=20000)
                        await asyncio.sleep(2.0)
                        prof_dom = await page.evaluate(
                            """() => {
                                const title = document.title || '';
                                // Örn: "Hasan Güneyli (@hasanguneyli) • Instagram..."
                                const m = title.match(/^(.+?)\\s*\\(@[^)]+\\)/);
                                if (m && m[1]) return m[1].trim();
                                const h = document.querySelector('header section span[dir="auto"], header h2');
                                return h ? (h.textContent || '').trim() : '';
                            }"""
                        )
                        if prof_dom:
                            info["full_name"] = prof_dom.strip()
                    except Exception:
                        pass
            elif self.platform == "x":
                await page.goto("https://x.com/home", wait_until="domcontentloaded", timeout=25000)
                try:
                    await page.wait_for_selector(
                        'a[data-testid="AppTabBar_Profile_Link"], [data-testid="SideNav_AccountSwitcher_Button"]',
                        timeout=6000,
                    )
                except Exception:
                    await asyncio.sleep(2.0)
                dom_me = await page.evaluate(
                    """() => {
                        const profLink = document.querySelector('a[data-testid="AppTabBar_Profile_Link"], a[aria-label="Profile"], a[aria-label="Profil"]');
                        const href = profLink ? (profLink.getAttribute('href') || '') : '';
                        let handle = href.replace(/^\\//, '').trim();
                        const acctBtn = document.querySelector('[data-testid="SideNav_AccountSwitcher_Button"]');
                        const lines = acctBtn ? (acctBtn.innerText || '').split('\\n').map(s => s.trim()).filter(Boolean) : [];
                        let full_name = lines[0] || '';
                        if (!handle) {
                            const atLine = lines.find(l => l.startsWith('@'));
                            if (atLine) handle = atLine.slice(1).trim();
                        }
                        return { handle, full_name: full_name || handle };
                    }"""
                )
                if isinstance(dom_me, dict):
                    info["handle"] = (dom_me.get("handle") or "").strip()
                    info["full_name"] = (dom_me.get("full_name") or info["handle"]).strip()
                if not info.get("handle"):
                    try:
                        html = await page.content()
                        m_sn = re.search(r'"screen_name"\s*:\s*"([A-Za-z0-9_]{1,30})"', html)
                        if m_sn:
                            info["handle"] = m_sn.group(1)
                            info["full_name"] = info["full_name"] or m_sn.group(1)
                    except Exception:
                        pass
                if not info.get("handle") and self._login_identifier_hint and "@" not in self._login_identifier_hint:
                    info["handle"] = self._login_identifier_hint
                    info["full_name"] = info["full_name"] or self._login_identifier_hint
            elif self.platform == "facebook":
                await page.goto("https://www.facebook.com/me", wait_until="domcontentloaded", timeout=25000)
                await asyncio.sleep(2.5)
                dom_me = await page.evaluate(
                    """() => {
                        const h1 = document.querySelector('div[role="main"] h1, h1');
                        let full_name = h1 ? (h1.innerText || '').trim() : '';
                        if (!full_name || /facebook/i.test(full_name)) {
                            full_name = (document.title || '').replace(/\\s*[|\\-]\\s*Facebook.*$/i, '').trim();
                        }
                        const url = location.href.split('?')[0];
                        const handle = (url.split('facebook.com/')[1] || '').replace(/\\/$/, '');
                        return { full_name, handle };
                    }"""
                )
                if isinstance(dom_me, dict):
                    info["full_name"] = (dom_me.get("full_name") or "").strip()
                    info["handle"] = (dom_me.get("handle") or "").strip()
        except Exception:
            pass

        if not info.get("handle"):
            info["handle"] = f"{self.platform}_{uuid.uuid4().hex[:8]}"
        if not info.get("full_name"):
            info["full_name"] = info["handle"].replace("-", " ").replace("_", " ").title()
        return info

    def _prepare_or_finalize_social_auth(self, profile_info: dict[str, Any]) -> None:
        """
        1) Aynı (platform, handle) ile eşleşen REGISTERED hesap varsa doğrudan giriş yapar.
        2) Yoksa aynı isim/sinyallere sahip REGISTERED hesapları arar; bulursa
           WAITING_MERGE_DECISION durumuna geçip kullanıcıya sorar.
        3) Hiç eşleşme yoksa yeni hesap açar (varsa SHADOW profili devralır).
        """
        db = SessionLocal()
        try:
            handle = profile_info.get("handle") or ""
            full_name = profile_info.get("full_name") or ""
            norm_handle = _normalize_handle(handle)

            if norm_handle:
                registered_users = (
                    db.query(Profile).filter(Profile.profile_type == ProfileType.REGISTERED).all()
                )
                for u in registered_users:
                    h_val = (u.social_handles or {}).get(self.platform)
                    if h_val and _normalize_handle(h_val) == norm_handle:
                        res = resolve_or_register_social_user(
                            db=db,
                            platform=self.platform,
                            handle=handle,
                            full_name=full_name,
                            city=profile_info.get("city"),
                            country=profile_info.get("country"),
                            company=profile_info.get("company"),
                            job_title=profile_info.get("job_title"),
                        )
                        self.user_id = res["profile"].id
                        self.auth_is_new_user = False
                        self.auth_token = create_access_token(self.user_id)
                        self.auth_user = ProfileOut.model_validate(res["profile"]).model_dump(mode="json")
                        return

            candidates = find_registered_merge_candidates(
                db=db,
                full_name=full_name,
                social_handles={self.platform: handle} if handle else {},
                city=profile_info.get("city"),
                country=profile_info.get("country"),
                company=profile_info.get("company"),
            )
            if candidates:
                self.pending_social_profile = {
                    "platform": self.platform,
                    "handle": handle,
                    "full_name": full_name,
                    "city": profile_info.get("city"),
                    "country": profile_info.get("country"),
                    "company": profile_info.get("company"),
                    "job_title": profile_info.get("job_title"),
                }
                self.merge_candidates = candidates
                self.status = "WAITING_MERGE_DECISION"
                self.status_message = (
                    f"Sistemde '{full_name}' adına sahip kayıtlı bir hesap bulundu. "
                    "Aynı kişi misiniz? Onaylarsanız hesaplarınız veri kaybı olmadan birleştirilecektir."
                )
                return

            self._finalize_social_auth_user(profile_info)
        finally:
            db.close()

    def submit_merge_decision(self, action: str, target_user_id: str | None = None) -> dict[str, Any]:
        """Kullanıcının hesap birleştirme veya yeni hesap açma kararını uygular."""
        self.last_activity_at = time.time()
        if self.status != "WAITING_MERGE_DECISION":
            raise ValueError("Bu oturum birleştirme kararı beklemiyor.")

        info = self.pending_social_profile or {}
        db = SessionLocal()
        try:
            if action == "merge":
                if not target_user_id:
                    raise ValueError("Birleştirilecek hedef hesap seçilmelidir.")
                user = merge_social_into_existing_user(
                    db=db,
                    target_user_id=target_user_id,
                    platform=self.platform,
                    handle=info.get("handle") or "",
                    city=info.get("city"),
                    country=info.get("country"),
                    company=info.get("company"),
                    job_title=info.get("job_title"),
                )
                self.user_id = user.id
                self.auth_is_new_user = False
                self.auth_token = create_access_token(user.id)
                self.auth_user = ProfileOut.model_validate(user).model_dump(mode="json")
                self.status = "SYNCING"
                self.status_message = (
                    f"Hesaplar birleştirildi! {self.platform.capitalize()} bağlantılarınız "
                    f"mevcut hesabınıza ekleniyor..."
                )
                self._merge_decision = "merge"
                return self.to_dict()

            res = resolve_or_register_social_user(
                db=db,
                platform=self.platform,
                handle=info.get("handle") or "",
                full_name=info.get("full_name") or "",
                city=info.get("city"),
                country=info.get("country"),
                company=info.get("company"),
                job_title=info.get("job_title"),
                force_new=True,
            )
            self.user_id = res["profile"].id
            self.auth_is_new_user = res["is_new"]
            self.auth_token = create_access_token(self.user_id)
            self.auth_user = ProfileOut.model_validate(res["profile"]).model_dump(mode="json")
            self.status = "SYNCING"
            self.status_message = f"Yeni hesap oluşturuldu! {self.platform.capitalize()} bağlantılarınız indeksleniyor..."
            self._merge_decision = "create_new"
            return self.to_dict()
        finally:
            db.close()

    def _finalize_social_auth_user(self, profile_info: dict[str, Any]) -> None:
        """
        Sosyal medya profil bilgisiyle mevcut REGISTERED kullanıcıyı bulur veya
        SHADOW eşleşmesini sahiplenip yeni REGISTERED kullanıcı oluşturur.
        """
        db = SessionLocal()
        try:
            user = resolve_or_register_social_user(
                db=db,
                platform=self.platform,
                handle=profile_info.get("handle") or "",
                full_name=profile_info.get("full_name") or "",
                city=profile_info.get("city"),
                country=profile_info.get("country"),
                company=profile_info.get("company"),
                job_title=profile_info.get("job_title"),
            )
            self.user_id = user["profile"].id
            self.auth_is_new_user = user["is_new"]
            self.auth_token = create_access_token(self.user_id)
            self.auth_user = ProfileOut.model_validate(user["profile"]).model_dump(mode="json")
        finally:
            db.close()

    # ------------------------------------------------------------------
    # PLATFORM TAM İNDEKSLEYİCİLERİ (API + Ağ Yakalama + Tam Otomatik Kaydırma)
    # ------------------------------------------------------------------

    async def _sync_linkedin(self) -> None:
        page = self._page

        async def _on_response(resp):
            try:
                url = resp.url
                if ("/voyager/api/relationships/" in url or "/voyager/api/graphql" in url) and resp.status == 200:
                    ct = resp.headers.get("content-type", "")
                    if "json" in ct:
                        data = await resp.json()
                        found: list[dict[str, Any]] = []
                        _extract_linkedin_profiles_from_json(data, found)
                        for item in found:
                            self._add_contact(item)
            except Exception:
                pass

        page.on("response", _on_response)

        self.status_message = "LinkedIn bağlantılar sayfası açılıyor..."
        await page.goto(
            "https://www.linkedin.com/mynetwork/invite-connect/connections/",
            wait_until="domcontentloaded",
            timeout=25000,
        )
        await asyncio.sleep(3.0)

        # 1) Voyager API ile tam sayfalı tarama
        cookies = await self._context.cookies("https://www.linkedin.com")
        jsession = next((c["value"] for c in cookies if c["name"] == "JSESSIONID"), "")
        csrf = jsession.strip('"')

        if csrf:
            self.status_message = "LinkedIn bağlantıları sayfalar halinde otomatik çekiliyor..."
            endpoints = [
                "/voyager/api/relationships/dash/connections?decorationId=com.linkedin.voyager.dash.deco.web.mynetwork.ConnectionListWithProfile-16&count=40&q=search&sortType=RECENTLY_ADDED&start={start}",
                "/voyager/api/relationships/dash/connections?q=search&count=40&sortType=RECENTLY_ADDED&start={start}",
                "/voyager/api/relationships/connections?count=50&start={start}",
            ]
            for tmpl in endpoints:
                if self._cancelled or self.collected_count >= self.max_connections:
                    break
                start = 0
                step = 50 if "count=50" in tmpl else 40
                got_any_on_endpoint = False
                while not self._cancelled and self.collected_count < self.max_connections:
                    api_url = tmpl.format(start=start)
                    data = await page.evaluate(
                        """async ([url, csrf]) => {
                            try {
                                const r = await fetch(url, {
                                    credentials: 'include',
                                    headers: {
                                        'csrf-token': csrf,
                                        'x-restli-protocol-version': '2.0.0',
                                        'Accept': 'application/vnd.linkedin.normalized+json+2.1'
                                    }
                                });
                                if (!r.ok) return null;
                                return await r.json();
                            } catch { return null; }
                        }""",
                        [api_url, csrf],
                    )
                    if not data:
                        break
                    found: list[dict[str, Any]] = []
                    _extract_linkedin_profiles_from_json(data, found)
                    added = 0
                    for item in found:
                        if self._add_contact(item):
                            added += 1
                    if added == 0:
                        break
                    got_any_on_endpoint = True
                    start += step
                    self.status_message = f"LinkedIn: {self.collected_count} bağlantı bulundu ve indeksleniyor..."
                    if len(self._pending_batch) >= 50:
                        self._flush_batch_to_db(is_final=False)
                    await asyncio.sleep(0.55)
                if got_any_on_endpoint:
                    break

        # 2) Tam DOM Otomatik Kaydırma & "Daha fazla göster" tıklama (hiçbir bağlantı kaçmasın)
        self.status_message = f"LinkedIn tüm liste taranıyor ({self.collected_count} bulundu)..."
        stale_rounds = 0
        for _ in range(120):
            if self._cancelled or self.collected_count >= self.max_connections:
                break
            before = self.collected_count

            dom_items = await page.evaluate(
                """() => {
                    const out = [];
                    const cards = document.querySelectorAll('li.mn-connection-card, div[data-view-name="connections-list"] > div, main a[href*="/in/"]');
                    const seen = new Set();
                    document.querySelectorAll('main a[href*="/in/"]').forEach(a => {
                        const href = (a.href || '').split('?')[0];
                        if (!href || seen.has(href)) return;
                        const textLines = (a.innerText || '').split('\\n').map(s => s.trim()).filter(Boolean);
                        const name = textLines[0] || '';
                        if (!name || name.length < 2 || name.toLowerCase().includes('message') || name.toLowerCase().includes('mesaj')) return;
                        seen.add(href);
                        const card = a.closest('li, div.mn-connection-card, section, article');
                        let occ = textLines[1] || '';
                        if (!occ && card) {
                            const occEl = card.querySelector('.mn-connection-card__occupation, p, span[aria-hidden="true"]');
                            if (occEl && occEl.innerText && occEl.innerText.trim() !== name) occ = occEl.innerText.trim();
                        }
                        const pubId = (href.split('/in/')[1] || '').replace(/\\/$/, '');
                        const imgEl = card ? card.querySelector('img[src*="licdn.com"], img.presence-entity__image, img') : a.querySelector('img');
                        const avatarUrl = imgEl && imgEl.src && imgEl.src.startsWith('http') ? imgEl.src : null;
                        out.push({ full_name: name, handle: pubId || null, profile_url: href, avatar_url: avatarUrl, job_title: occ || null });
                    });
                    return out;
                }"""
            )
            for item in dom_items:
                item["relationship_type"] = RelationshipType.COLLEAGUE
                self._add_contact(item)

            if len(self._pending_batch) >= 50:
                self._flush_batch_to_db(is_final=False)

            # "Show more results" / "Daha fazla sonuç göster" butonu varsa tıkla
            clicked_more = await page.evaluate(
                """() => {
                    const btns = Array.from(document.querySelectorAll('button'));
                    const more = btns.find(b => /show more|daha fazla|load more/i.test(b.innerText || ''));
                    if (more && !more.disabled) { more.click(); return true; }
                    return false;
                }"""
            )
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(1.3 if clicked_more else 1.0)

            self.status_message = f"LinkedIn: {self.collected_count} bağlantı bulundu ({self.indexed_count} indekslendi)..."
            if self.collected_count == before and not clicked_more:
                stale_rounds += 1
                if stale_rounds >= 4:
                    break
            else:
                stale_rounds = 0

    async def _sync_instagram(self) -> None:
        page = self._page
        cookies = await self._context.cookies("https://www.instagram.com")
        ds_user_id = next((c["value"] for c in cookies if c["name"] == "ds_user_id"), "")
        csrf = next((c["value"] for c in cookies if c["name"] == "csrftoken"), "")

        if "instagram.com" not in (page.url or ""):
            await page.goto("https://www.instagram.com/", wait_until="domcontentloaded", timeout=25000)
            await asyncio.sleep(2.0)

        if not ds_user_id:
            try:
                html_ig = await page.content()
                m_ig = re.search(r'"(?:viewerId|ds_user_id)"\s*:\s*"(\d+)"', html_ig)
                if m_ig:
                    ds_user_id = m_ig.group(1)
            except Exception:
                pass

        if ds_user_id and csrf:
            for list_type, rel_type in [
                ("following", RelationshipType.FRIEND),
                ("followers", RelationshipType.FOLLOWER),
            ]:
                if self._cancelled or self.collected_count >= self.max_connections:
                    break
                next_max_id = ""
                label = "Takip Edilenler" if list_type == "following" else "Takipçiler"
                self.status_message = f"Instagram {label} tam listesi çekiliyor..."

                for _ in range(100):
                    if self._cancelled or self.collected_count >= self.max_connections:
                        break
                    qs = f"?count=50&max_id={next_max_id}" if next_max_id else "?count=50"
                    api_url = f"/api/v1/friendships/{ds_user_id}/{list_type}/{qs}"
                    res = await page.evaluate(
                        """async ([url, csrf]) => {
                            try {
                                const r = await fetch(url, {
                                    credentials: 'include',
                                    headers: {
                                        'x-ig-app-id': '936619743392459',
                                        'x-csrftoken': csrf,
                                        'X-Requested-With': 'XMLHttpRequest',
                                        'X-ASBD-ID': '129477',
                                        'Accept': '*/*'
                                    }
                                });
                                if (r.status === 429) return { rate_limited: true };
                                if (!r.ok) return null;
                                return await r.json();
                            } catch { return null; }
                        }""",
                        [api_url, csrf],
                    )
                    if not res:
                        break
                    if res.get("rate_limited"):
                        self.status_message = f"Instagram hız sınırı — kısa bekleme ({self.collected_count} bulundu)..."
                        await asyncio.sleep(3.5)
                        continue
                    users = res.get("users") or []
                    if not users:
                        break
                    enriched_this_page = 0
                    for u in users:
                        uname = str(u.get("username") or "").strip()
                        if not uname:
                            continue
                        city, country = None, None
                        pk = u.get("pk") or u.get("id")
                        # İlk 20 kişi için biyografi/şehir bilgisini hız sınırını zorlamadan zenginleştir
                        if pk and self.collected_count < 20 and enriched_this_page < 10:
                            enriched_this_page += 1
                            detail = await page.evaluate(
                                """async ([pk, csrf]) => {
                                    try {
                                        const r = await fetch(`/api/v1/users/${pk}/info/`, {
                                            credentials: 'include',
                                            headers: { 'x-ig-app-id': '936619743392459', 'x-csrftoken': csrf }
                                        });
                                        if (!r.ok) return null;
                                        const d = await r.json();
                                        const usr = d.user || {};
                                        return { bio: usr.biography || '', city: usr.city_name || '' };
                                    } catch { return null; }
                                }""",
                                [str(pk), csrf],
                            )
                            if isinstance(detail, dict):
                                if detail.get("city"):
                                    city, country = _parse_location_string(detail["city"])
                                if not city and detail.get("bio"):
                                    city, country = _extract_location_from_bio(detail["bio"])

                        self._add_contact(
                            {
                                "full_name": str(u.get("full_name") or uname).strip(),
                                "handle": uname,
                                "profile_url": f"https://www.instagram.com/{uname}/",
                                "avatar_url": str(u.get("profile_pic_url") or "").strip() or None,
                                "city": city,
                                "country": country,
                                "relationship_type": rel_type,
                            }
                        )
                    if len(self._pending_batch) >= 50:
                        self._flush_batch_to_db(is_final=False)
                    self.status_message = f"Instagram ({label}): {self.collected_count} kişi bulundu ({self.indexed_count} indekslendi)..."
                    next_max_id = str(res.get("next_max_id") or "")
                    if not next_max_id:
                        break
                    await asyncio.sleep(0.95)

        if self.collected_count == 0 and not self._cancelled:
            await self._sync_instagram_dom_fallback()

    async def _sync_instagram_dom_fallback(self) -> None:
        """API yanıt vermezse profil sayfasındaki Takipçi/Takip penceresini kaydırarak okur."""
        page = self._page
        ig_handle = _normalize_handle(self.account_handle)
        if not ig_handle or ig_handle.startswith("instagram_"):
            try:
                own = await self._extract_own_profile()
                ig_handle = _normalize_handle(own.get("handle"))
            except Exception:
                ig_handle = ""
        if not ig_handle or ig_handle.startswith("instagram_"):
            return
        self.account_handle = ig_handle

        for suffix, rel_type in [("following", RelationshipType.FRIEND), ("followers", RelationshipType.FOLLOWER)]:
            if self._cancelled or self.collected_count >= self.max_connections:
                break
            self.status_message = f"Instagram {suffix} penceresi taranıyor (yedek yöntem)..."
            try:
                await page.goto(f"https://www.instagram.com/{ig_handle}/", wait_until="domcontentloaded", timeout=25000)
                await asyncio.sleep(2.0)
                link = page.locator(f'a[href$="/{suffix}/"]').first
                if await link.count() == 0:
                    continue
                await link.click(timeout=6000)
                await asyncio.sleep(2.0)
            except Exception:
                continue

            stale = 0
            for _ in range(60):
                if self._cancelled or self.collected_count >= self.max_connections:
                    break
                before = self.collected_count
                items = await page.evaluate(
                    """(self) => {
                        const out = [];
                        const dlg = document.querySelector('div[role="dialog"]');
                        if (!dlg) return out;
                        dlg.querySelectorAll('a[href^="/"]').forEach(a => {
                            const href = a.getAttribute('href') || '';
                            const m = href.match(/^\\/([A-Za-z0-9._]+)\\/$/);
                            if (!m || m[1] === self) return;
                            const handle = m[1];
                            const lines = (a.innerText || '').split('\\n').map(s => s.trim()).filter(Boolean);
                            const row = a.closest('div');
                            const img = row ? row.querySelector('img') : null;
                            out.push({
                                full_name: lines[1] || lines[0] || handle,
                                handle,
                                profile_url: 'https://www.instagram.com/' + handle + '/',
                                avatar_url: img && img.src && img.src.startsWith('http') ? img.src : null
                            });
                        });
                        return out;
                    }""",
                    ig_handle,
                )
                for it in items:
                    it["relationship_type"] = rel_type
                    self._add_contact(it)
                if len(self._pending_batch) >= 50:
                    self._flush_batch_to_db(is_final=False)
                await page.evaluate(
                    """() => {
                        const dlg = document.querySelector('div[role="dialog"]');
                        if (!dlg) return;
                        const scrollables = Array.from(dlg.querySelectorAll('div')).filter(d => d.scrollHeight > d.clientHeight + 40);
                        const el = scrollables[scrollables.length - 1];
                        if (el) el.scrollTop = el.scrollHeight;
                    }"""
                )
                await asyncio.sleep(1.1)
                self.status_message = f"Instagram ({suffix}): {self.collected_count} kişi bulundu..."
                if self.collected_count == before:
                    stale += 1
                    if stale >= 4:
                        break
                else:
                    stale = 0

    async def _sync_x(self) -> None:
        page = self._page

        async def _on_response(resp):
            try:
                url = resp.url
                if ("/Following" in url or "/Followers" in url) and resp.status == 200:
                    ct = resp.headers.get("content-type", "")
                    if "json" in ct:
                        data = await resp.json()
                        found: list[dict[str, Any]] = []
                        _extract_x_users_from_json(data, found)
                        for item in found:
                            self._add_contact(item)
            except Exception:
                pass

        page.on("response", _on_response)

        clean_handle = _normalize_handle(self.account_handle)
        if not clean_handle or clean_handle.startswith("x_"):
            try:
                own = await self._extract_own_profile()
                clean_handle = _normalize_handle(own.get("handle")) or clean_handle
            except Exception:
                pass
        if not clean_handle or clean_handle.startswith("x_"):
            try:
                await page.goto("https://x.com/home", wait_until="domcontentloaded", timeout=25000)
                await asyncio.sleep(2.0)
                link = page.locator('a[data-testid="AppTabBar_Profile_Link"]').first
                if await link.count() > 0:
                    href = (await link.get_attribute("href")) or ""
                    clean_handle = href.strip("/") or clean_handle
            except Exception:
                pass
        if not clean_handle or clean_handle.startswith("x_"):
            raise RuntimeError("X kullanıcı adı belirlenemedi; oturumun yeniden açılması gerekiyor.")
        self.account_handle = clean_handle

        for target_url, label in [
            (f"https://x.com/{clean_handle}/following", "Takip Edilenler"),
            (f"https://x.com/{clean_handle}/followers", "Takipçiler"),
        ]:
            if self._cancelled or self.collected_count >= self.max_connections:
                break
            self.status_message = f"X ({label}) sayfası açılıyor..."
            await page.goto(target_url, wait_until="domcontentloaded", timeout=25000)
            await asyncio.sleep(3.0)

            stale_rounds = 0
            for _ in range(120):
                if self._cancelled or self.collected_count >= self.max_connections:
                    break
                before = self.collected_count
                dom_users = await page.evaluate(
                    """() => {
                        const out = [];
                        document.querySelectorAll('[data-testid="UserCell"]').forEach(cell => {
                            const links = Array.from(cell.querySelectorAll('a[href^="/"]'));
                            const pl = links.find(a => /^\\/[A-Za-z0-9_]+$/.test(a.getAttribute('href') || ''));
                            if (!pl) return;
                            const handle = (pl.getAttribute('href') || '').slice(1);
                            const nameSpan = cell.querySelector('a[href="/' + handle + '"] span');
                            const fullName = (nameSpan && nameSpan.textContent ? nameSpan.textContent : handle).trim();
                            const imgEl = cell.querySelector('img[src*="pbs.twimg.com/profile_images"]');
                            const avatarUrl = imgEl && imgEl.src ? imgEl.src.replace('_normal.', '_200x200.') : null;
                            out.push({ full_name: fullName, handle, profile_url: 'https://x.com/' + handle, avatar_url: avatarUrl });
                        });
                        return out;
                    }"""
                )
                for u in dom_users:
                    u["relationship_type"] = RelationshipType.FOLLOWER
                    self._add_contact(u)

                if len(self._pending_batch) >= 50:
                    self._flush_batch_to_db(is_final=False)

                await page.evaluate("window.scrollBy(0, 1100)")
                await asyncio.sleep(1.0)
                self.status_message = f"X ({label}): {self.collected_count} kişi bulundu ({self.indexed_count} indekslendi)..."

                if self.collected_count == before:
                    stale_rounds += 1
                    if stale_rounds >= 5:
                        break
                else:
                    stale_rounds = 0

    async def _sync_facebook(self) -> None:
        page = self._page
        self.status_message = "Facebook arkadaş listeniz açılıyor..."
        cookies = await self._context.cookies()
        c_user = next((c.get("value") for c in cookies if c.get("name") == "c_user" and c.get("value")), "")
        friends_url = (
            f"https://www.facebook.com/profile.php?id={c_user}&sk=friends"
            if c_user
            else "https://www.facebook.com/me/friends"
        )
        await page.goto(friends_url, wait_until="domcontentloaded", timeout=25000)
        await asyncio.sleep(3.5)

        stale_rounds = 0
        for _ in range(120):
            if self._cancelled or self.collected_count >= self.max_connections:
                break
            before = self.collected_count
            dom_friends = await page.evaluate(
                """() => {
                    const out = [];
                    const root = document.querySelector('[role="main"]') || document.body;
                    const skipRe = /\\/(friends|groups|watch|marketplace|notifications|messages|events|pages|gaming|bookmarks|settings|stories|reel|photo|videos|help|policies)/i;
                    const badNames = /^(arkadaş|friends|mutual|ortak|tüm|all|doğum|birthday|çalıştığı|mesaj|message|ekle|add|kaldır|remove|diğer|more|takip|follow|onayla|confirm|sil|delete)/i;
                    root.querySelectorAll('a[role="link"], a[href*="facebook.com/"]').forEach(a => {
                        const rawHref = a.href || '';
                        const text = (a.innerText || '').trim();
                        if (!text || text.length < 3 || text.length > 80 || text.includes('\\n')) return;
                        if (badNames.test(text)) return;
                        if (!rawHref.includes('facebook.com/')) return;

                        let cleanUrl = '';
                        let handle = '';
                        try {
                            const u = new URL(rawHref);
                            if (u.pathname === '/profile.php') {
                                const pid = u.searchParams.get('id');
                                if (!pid) return;
                                cleanUrl = 'https://www.facebook.com/profile.php?id=' + pid;
                                handle = 'fb_' + pid;
                            } else {
                                cleanUrl = u.origin + u.pathname;
                                if (skipRe.test(u.pathname)) return;
                                handle = u.pathname.replace(/^\\/+|\\/+$/g, '');
                                if (!handle || handle.includes('/')) return;
                            }
                        } catch {
                            return;
                        }

                        let locText = '';
                        const card = a.closest('div[data-visualcompletion], div.x1iyjqo2, li, div');
                        if (card) {
                            const spans = Array.from(card.querySelectorAll('span')).map(s => (s.innerText || '').trim());
                            const locSpan = spans.find(s => /lives in|yaşadığı yer|from /i.test(s));
                            if (locSpan) locText = locSpan;
                        }
                        const imgEl = card ? card.querySelector('img[src*="fbcdn.net"], img') : a.querySelector('img');
                        const avatarUrl = imgEl && imgEl.src && imgEl.src.startsWith('http') ? imgEl.src : null;
                        out.push({ full_name: text, handle, profile_url: cleanUrl, avatar_url: avatarUrl, location_raw: locText });
                    });
                    return out;
                }"""
            )
            for f in dom_friends:
                city, country = _parse_location_string(f.pop("location_raw", None))
                f["city"] = city
                f["country"] = country
                f["relationship_type"] = RelationshipType.FRIEND
                self._add_contact(f)

            if len(self._pending_batch) >= 50:
                self._flush_batch_to_db(is_final=False)

            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(1.2)
            self.status_message = f"Facebook: {self.collected_count} arkadaş bulundu ({self.indexed_count} indekslendi)..."

            if self.collected_count == before:
                stale_rounds += 1
                if stale_rounds >= 5:
                    break
            else:
                stale_rounds = 0


def merge_social_into_existing_user(
    db: SessionLocal,
    *,
    target_user_id: str,
    platform: str,
    handle: str,
    city: str | None = None,
    country: str | None = None,
    company: str | None = None,
    job_title: str | None = None,
) -> Profile:
    """
    Yeni giriş yapılan sosyal medya hesabını mevcut REGISTERED kullanıcıya
    veri kaybı olmadan bağlar ve profil bilgilerini zenginleştirir.
    """
    user = (
        db.query(Profile)
        .filter(Profile.id == target_user_id, Profile.profile_type == ProfileType.REGISTERED)
        .first()
    )
    if not user:
        raise ValueError("Birleştirilecek kayıtlı kullanıcı bulunamadı.")

    handles = dict(user.social_handles or {})
    if handle and handle.strip():
        handles[platform] = handle.strip()
    user.social_handles = handles

    badges = list(user.verification_badges or [])
    if platform not in badges:
        badges.append(platform)
        user.verification_badges = badges

    if city and not user.city:
        user.city = city
    if country and not user.country:
        user.country = country
    if company and not user.company:
        user.company = company
    if job_title and not user.job_title:
        user.job_title = job_title
    user.is_verified = True

    db.add(user)
    db.commit()
    db.refresh(user)
    graph_repo.upsert_node(user)
    record_event(
        db,
        "SOCIAL_ACCOUNT_MERGED",
        user=user,
        metadata={"platform": platform, "handle": handle},
    )
    return user


def resolve_or_register_social_user(
    db: SessionLocal,
    *,
    platform: str,
    handle: str,
    full_name: str,
    city: str | None = None,
    country: str | None = None,
    company: str | None = None,
    job_title: str | None = None,
    force_new: bool = False,
) -> dict[str, Any]:
    """
    Sosyal medya hesabıyla giriş/kayıt sırasında:
    1) force_new=False iken aynı platform + handle'a sahip REGISTERED üye varsa onu döndürür.
    2) Yoksa eşleşen SHADOW profili sahiplenir veya yeni REGISTERED üye açar (kayıt).
    """
    norm_handle = _normalize_handle(handle)
    clean_name = (full_name or "").strip() or (handle or "").strip() or f"{platform.capitalize()} Üyesi"

    registered_users = (
        db.query(Profile).filter(Profile.profile_type == ProfileType.REGISTERED).all()
    )
    matched_user: Profile | None = None
    if norm_handle and not force_new:
        for u in registered_users:
            h_val = (u.social_handles or {}).get(platform)
            if h_val and _normalize_handle(h_val) == norm_handle:
                matched_user = u
                break

    if matched_user:
        handles = dict(matched_user.social_handles or {})
        if handle and not handles.get(platform):
            handles[platform] = handle
            matched_user.social_handles = handles
        badges = list(matched_user.verification_badges or [])
        if platform not in badges:
            badges.append(platform)
            matched_user.verification_badges = badges
        if city and not matched_user.city:
            matched_user.city = city
        if country and not matched_user.country:
            matched_user.country = country
        if company and not matched_user.company:
            matched_user.company = company
        if job_title and not matched_user.job_title:
            matched_user.job_title = job_title
        matched_user.is_verified = True
        db.add(matched_user)
        db.commit()
        db.refresh(matched_user)
        graph_repo.upsert_node(matched_user)
        record_event(db, "SOCIAL_LOGIN", user=matched_user, metadata={"platform": platform})
        return {"profile": matched_user, "is_new": False}

    # Yeni kayıt — gölge profil eşleşmesi var mı kontrol et
    now = datetime.now(timezone.utc)
    social_handles = {platform: handle.strip()} if handle.strip() else {}
    user = Profile(
        full_name=clean_name,
        email=None,
        email_hash=None,
        password_hash=None,
        profile_type=ProfileType.REGISTERED,
        is_verified=True,
        verification_badges=[platform, "real_name_pledge"],
        social_handles=social_handles,
        city=city,
        country=country,
        company=company,
        job_title=job_title,
        consent_graph_processing=True,
        consent_real_name_policy=True,
        consent_timestamp=now,
    )
    db.add(user)
    db.flush()

    candidates = find_shadow_candidates_for_registration(
        db=db,
        full_name=clean_name,
        email="",
        social_handles=social_handles,
        city=city,
        country=country,
        company=company,
    )
    if candidates and candidates[0].match_score >= 50.0:
        claimed = claim_shadow_profile(db, user, candidates[0].shadow_id)
        if claimed:
            graph_repo.remove_node(candidates[0].shadow_id)

    db.commit()
    db.refresh(user)
    from app.models.entities import Connection

    graph_repo.rebuild_from_db(db.query(Profile).all(), db.query(Connection).all())
    record_event(db, "SOCIAL_REGISTER", user=user, metadata={"platform": platform})
    return {"profile": user, "is_new": True}


class AutoBrowserSyncManager:
    def __init__(self) -> None:
        self._sessions: dict[str, AutoSyncSession] = {}
        self._pw: Any = None
        self._browser: Any = None
        self._browser_lock: asyncio.Lock = asyncio.Lock()
        self._scheduler_task: asyncio.Task | None = None
        self._scheduler_running: bool = False
        self._last_sweep_at: str | None = None
        self._last_sweep_triggered: int = 0
        self._interval_minutes: int = int(os.getenv("AUTO_SYNC_INTERVAL_MINUTES", "180"))
        self._bg_semaphore: asyncio.Semaphore = asyncio.Semaphore(
            max(1, int(os.getenv("AUTO_SYNC_CONCURRENCY", "1")))
        )
        self._scheduler_enabled: bool = True
        self._session_health: dict[str, dict[str, Any]] = {}
        self._open_api_running: set[str] = set()

    async def _ensure_browser(self) -> Any:
        """Paylaşımlı sıcak Chromium tarayıcısını başlatır ve yeniden kullanır."""
        async with self._browser_lock:
            if self._browser and self._browser.is_connected():
                return self._browser
            import shutil
            import sys
            from playwright.async_api import async_playwright

            if not self._pw:
                self._pw = await async_playwright().start()

            launch_args = [
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--disable-extensions",
                "--disable-background-networking",
                "--disable-sync",
                "--metrics-recording-only",
                "--mute-audio",
                "--no-first-run",
            ]

            def _find_system_chromium() -> str | None:
                env_path = os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH")
                if env_path and Path(env_path).exists():
                    return env_path
                for cand in (
                    "chromium",
                    "chromium-browser",
                    "google-chrome",
                    "google-chrome-stable",
                    "/usr/bin/chromium",
                    "/usr/bin/chromium-browser",
                    "/usr/bin/google-chrome",
                ):
                    resolved = shutil.which(cand) if "/" not in cand else (cand if Path(cand).exists() else None)
                    if resolved:
                        return resolved
                return None

            try:
                self._browser = await self._pw.chromium.launch(headless=True, args=launch_args)
                return self._browser
            except Exception as first_exc:
                err_msg = str(first_exc)
                if "Executable doesn't exist" not in err_msg and "playwright install" not in err_msg:
                    raise

                sys_exec = _find_system_chromium()
                if sys_exec:
                    try:
                        self._browser = await self._pw.chromium.launch(
                            headless=True, executable_path=sys_exec, args=launch_args
                        )
                        return self._browser
                    except Exception:
                        pass

                # Eksik Playwright Chromium binary'sini çalışma zamanında kurmayı dene
                proc = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-m",
                    "playwright",
                    "install",
                    "chromium",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                _, stderr_b = await proc.communicate()
                if proc.returncode == 0:
                    try:
                        self._browser = await self._pw.chromium.launch(headless=True, args=launch_args)
                        return self._browser
                    except Exception as retry_exc:
                        raise RuntimeError(
                            "Tarayıcı motoru indirildi ancak sistem kütüphanesi eksikliği nedeniyle başlatılamadı. "
                            "Sunucuyu Docker (runtime: docker) ile dağıtın. Ayrıntı: "
                            f"{retry_exc}"
                        ) from retry_exc

                stderr_txt = stderr_b.decode("utf-8", errors="ignore").strip()[:300]
                raise RuntimeError(
                    "Otomatik tarayıcı motoru (Chromium) kurulu değil ve otomatik indirilemedi. "
                    f"Lütfen sunucuda 'playwright install --with-deps chromium' çalıştırın veya Docker kullanın. ({stderr_txt or err_msg})"
                ) from first_exc

    async def shutdown(self) -> None:
        self._scheduler_running = False
        if self._scheduler_task and not self._scheduler_task.done():
            self._scheduler_task.cancel()
        for s in list(self._sessions.values()):
            await s.cancel()
        if self._browser:
            try:
                await self._browser.close()
            except Exception:
                pass
        if self._pw:
            try:
                await self._pw.stop()
            except Exception:
                pass
        self._browser = None
        self._pw = None

    def record_session_health(
        self,
        user_id: str,
        platform: str,
        state: str,
        *,
        fetched: int = 0,
        handle: str | None = None,
        message: str | None = None,
    ) -> None:
        key = f"{user_id}:{platform}"
        prev = self._session_health.get(key, {})
        self._session_health[key] = {
            "user_id": user_id,
            "platform": platform,
            "state": state,
            "handle": handle or prev.get("handle"),
            "last_fetched": fetched if state == "VALID" else prev.get("last_fetched", 0),
            "last_checked_at": datetime.now(timezone.utc).isoformat(),
            "message": message,
        }

    def update_scheduler_config(
        self,
        *,
        enabled: bool | None = None,
        interval_minutes: int | None = None,
    ) -> dict[str, Any]:
        if enabled is not None:
            self._scheduler_enabled = bool(enabled)
        if interval_minutes is not None:
            self._interval_minutes = max(15, min(1440, int(interval_minutes)))
        return self.get_scheduler_status()

    def get_user_account_health(self, user_id: str) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for plat in PLATFORM_CONFIG:
            h = self._session_health.get(f"{user_id}:{plat}", {})
            out[plat] = {
                "saved": has_saved_session(user_id, plat),
                "state": h.get("state", "UNKNOWN" if has_saved_session(user_id, plat) else "NONE"),
                "handle": h.get("handle"),
                "last_checked_at": h.get("last_checked_at"),
                "message": h.get("message"),
            }
        return out

    def get_scheduler_status(self) -> dict[str, Any]:
        saved_files = list(SESSIONS_DIR.glob("*.json")) if SESSIONS_DIR.exists() else []
        active_bg = sum(
            1
            for s in self._sessions.values()
            if s.silent_background and s.status in {"STARTING", "SYNCING"}
        )
        sessions_out: list[dict[str, Any]] = []
        db = SessionLocal()
        try:
            from app.models.entities import ConnectedAccount

            for fpath in sorted(saved_files):
                if "_" not in fpath.stem:
                    continue
                uid, plat = fpath.stem.rsplit("_", 1)
                if plat not in PLATFORM_CONFIG:
                    continue
                user = db.query(Profile).filter(Profile.id == uid).first()
                ca = (
                    db.query(ConnectedAccount)
                    .filter(ConnectedAccount.user_id == uid, ConnectedAccount.platform == plat)
                    .first()
                )
                h = self._session_health.get(f"{uid}:{plat}", {})
                sessions_out.append(
                    {
                        "user_id": uid,
                        "user_name": user.full_name if user else "(silinmiş hesap)",
                        "platform": plat,
                        "handle": (ca.handle if ca else None) or h.get("handle"),
                        "state": h.get("state", "UNKNOWN"),
                        "last_synced_at": ca.last_synced_at.isoformat() if ca and ca.last_synced_at else None,
                        "last_fetched": h.get("last_fetched", 0),
                    }
                )
        finally:
            db.close()
        return {
            "enabled": self._scheduler_running and self._scheduler_enabled,
            "interval_minutes": self._interval_minutes,
            "saved_sessions_count": len(saved_files),
            "active_background_syncs": active_bg,
            "last_sweep_at": self._last_sweep_at,
            "last_sweep_triggered": self._last_sweep_triggered,
            "sessions": sessions_out,
        }

    def start_periodic_scheduler(self) -> None:
        if self._scheduler_running:
            return
        self._scheduler_running = True
        self._scheduler_task = asyncio.create_task(self._periodic_loop())

    async def _periodic_loop(self) -> None:
        # Sunucu açıldıktan 90 sn sonra ilk kontrolü yap, sonra her 30 dk kontrol et
        try:
            await asyncio.sleep(90)
            while self._scheduler_running:
                if self._scheduler_enabled:
                    try:
                        await self.run_periodic_sweep_now(force=False)
                    except Exception:
                        pass
                await asyncio.sleep(1800)
        except asyncio.CancelledError:
            pass

    async def _sweep_open_api_account(self, user_id: str, plat: str, handle: str) -> None:
        """Açık API'li ağların (Bluesky/GitHub/Mastodon) bağlantılarını giriş gerektirmeden günceller."""
        from app.services.social_sync import (
            fetch_bluesky_connections,
            fetch_github_connections,
            fetch_mastodon_connections,
        )

        key = f"{user_id}:{plat}"
        try:
            async with self._bg_semaphore:
                if plat == "bluesky":
                    contacts = await fetch_bluesky_connections(handle, 150)
                elif plat == "github":
                    contacts = await fetch_github_connections(handle, 150)
                else:
                    contacts = await fetch_mastodon_connections(handle, 150)
                db = SessionLocal()
                try:
                    user = db.query(Profile).filter(Profile.id == user_id).first()
                    if not user:
                        return
                    res = ingest_social_contacts(
                        db=db,
                        user=user,
                        platform=plat,
                        contacts=contacts,
                        method="scheduled_auto",
                        account_handle=handle,
                        default_relationship=RelationshipType.FRIEND,
                        is_final_batch=True,
                    )
                    self.record_session_health(
                        user_id, plat, "VALID", fetched=res["total_fetched"], handle=handle
                    )
                finally:
                    db.close()
        except Exception as exc:
            self.record_session_health(user_id, plat, "ERROR", message=str(exc)[:200])
        finally:
            self._open_api_running.discard(key)

    async def run_periodic_sweep_now(
        self, force: bool = False, target_user_id: str | None = None
    ) -> dict[str, Any]:
        """
        Kayıtlı oturumu olan tüm sosyal medya hesaplarını (ve açık API'li ağları) tarar;
        süresi dolmuşsa (veya force=True ise) arka planda sessizce yeni bağlantıları çeker.
        Sahipsiz oturum dosyalarını temizler, geçersiz oturumları atlar.
        """
        from app.models.entities import ConnectedAccount

        triggered = 0
        orphaned_removed = 0
        open_api_triggered = 0
        now = datetime.now(timezone.utc)
        saved_files = sorted(SESSIONS_DIR.glob("*.json")) if SESSIONS_DIR.exists() else []

        def _is_due(db_, uid_: str, plat_: str) -> bool:
            if force:
                return True
            ca_ = (
                db_.query(ConnectedAccount)
                .filter(ConnectedAccount.user_id == uid_, ConnectedAccount.platform == plat_)
                .first()
            )
            if ca_ and ca_.last_synced_at:
                last_ts = (
                    ca_.last_synced_at.replace(tzinfo=timezone.utc)
                    if ca_.last_synced_at.tzinfo is None
                    else ca_.last_synced_at
                )
                if (now - last_ts).total_seconds() / 60.0 < self._interval_minutes:
                    return False
            return True

        db = SessionLocal()
        try:
            for fpath in saved_files:
                stem = fpath.stem
                if "_" not in stem:
                    continue
                uid, plat = stem.rsplit("_", 1)
                if plat not in PLATFORM_CONFIG:
                    continue
                user = db.query(Profile).filter(Profile.id == uid).first()
                if user is None:
                    # Silinmiş/birleştirilmiş hesabın sahipsiz oturum dosyası (yalnızca tam sistem taramasında temizlenir)
                    if target_user_id is None:
                        try:
                            fpath.unlink()
                        except OSError:
                            pass
                        orphaned_removed += 1
                    continue
                if target_user_id and uid != target_user_id:
                    continue
                if user.is_hidden:
                    continue
                try:
                    raw_state = fpath.read_text(errors="ignore")
                except OSError:
                    raw_state = ""
                if PLATFORM_CONFIG[plat]["auth_cookie"] not in raw_state:
                    self.record_session_health(
                        uid,
                        plat,
                        "EXPIRED",
                        message="Kayıtlı oturum dosyasında kimlik doğrulama çerezi yok.",
                    )
                    continue
                # Halihazırda çalışan oturum varsa atla
                if any(
                    s.user_id == uid and s.platform == plat and s.status in {"STARTING", "WAITING_LOGIN", "SYNCING"}
                    for s in self._sessions.values()
                ):
                    continue
                if not _is_due(db, uid, plat):
                    continue

                session_id = str(uuid.uuid4())
                sess = AutoSyncSession(
                    session_id=session_id,
                    user_id=uid,
                    platform=plat,
                    remember_session=True,
                    max_connections=1500,
                    silent_background=True,
                )
                self._sessions[session_id] = sess
                sess._task = asyncio.create_task(sess.run())
                triggered += 1

            # Açık API'li ağlar: kayıtlı üyelerin Bluesky / GitHub / Mastodon hesapları
            open_q = db.query(Profile).filter(
                Profile.is_hidden == False,
                Profile.profile_type == ProfileType.REGISTERED,
            )
            if target_user_id:
                open_q = open_q.filter(Profile.id == target_user_id)
            for p in open_q.all():
                for plat in ("bluesky", "github", "mastodon"):
                    h = (p.social_handles or {}).get(plat)
                    if not h:
                        continue
                    key = f"{p.id}:{plat}"
                    if key in self._open_api_running:
                        continue
                    if not _is_due(db, p.id, plat):
                        continue
                    self._open_api_running.add(key)
                    asyncio.create_task(self._sweep_open_api_account(p.id, plat, str(h)))
                    open_api_triggered += 1
        finally:
            db.close()

        # 2. derece otonom keşfi veya tek kullanıcının eksik sosyal hesaplarını da tetikle
        try:
            from app.services.auto_discovery import discovery_engine

            if target_user_id is None:
                if discovery_engine.enabled and not discovery_engine.running:
                    asyncio.create_task(discovery_engine.run_once(max_profiles_per_platform=3))
            elif not os.getenv("PYTEST_CURRENT_TEST"):
                asyncio.create_task(discovery_engine.index_single_registered_user(target_user_id))
        except Exception:
            pass

        self._last_sweep_at = now.isoformat()
        self._last_sweep_triggered = triggered + open_api_triggered
        return {
            "triggered_count": triggered + open_api_triggered,
            "browser_triggered": triggered,
            "open_api_triggered": open_api_triggered,
            "orphaned_removed": orphaned_removed,
            "checked_sessions": len(saved_files),
            "timestamp": self._last_sweep_at,
        }

    async def cleanup_stale(self) -> None:
        now = time.time()
        to_remove = []
        for sid, s in list(self._sessions.items()):
            age = now - s.last_activity_at
            if s.status in {"COMPLETED", "FAILED", "CANCELLED"} and age > 600:
                to_remove.append(sid)
            elif age > 900:
                await s.cancel()
                to_remove.append(sid)
        for sid in to_remove:
            self._sessions.pop(sid, None)

    async def start_session(
        self,
        user_id: str,
        platform: str,
        remember_session: bool = True,
        max_connections: int = 3000,
        mobile: bool = False,
    ) -> AutoSyncSession:
        if platform not in PLATFORM_CONFIG:
            raise ValueError(f"Desteklenmeyen platform: {platform}")
        await self.cleanup_stale()

        # Aynı kullanıcı + platform için açık eski oturum varsa kapat
        for sid, existing in list(self._sessions.items()):
            if existing.user_id == user_id and existing.platform == platform and existing.status in {"STARTING", "WAITING_LOGIN", "SYNCING"}:
                await existing.cancel()
                self._sessions.pop(sid, None)

        session_id = str(uuid.uuid4())
        session = AutoSyncSession(
            session_id=session_id,
            user_id=user_id,
            platform=platform,
            remember_session=remember_session,
            max_connections=max_connections,
            mobile=mobile,
        )
        self._sessions[session_id] = session
        session._task = asyncio.create_task(session.run())
        return session

    async def start_auth_session(
        self,
        platform: str,
        remember_session: bool = True,
        max_connections: int = 3000,
        mobile: bool = False,
    ) -> AutoSyncSession:
        if platform not in PLATFORM_CONFIG:
            raise ValueError(f"Desteklenmeyen platform: {platform}")
        await self.cleanup_stale()

        session_id = str(uuid.uuid4())
        session = AutoSyncSession(
            session_id=session_id,
            user_id="",
            platform=platform,
            remember_session=remember_session,
            max_connections=max_connections,
            auth_mode=True,
            mobile=mobile,
        )
        self._sessions[session_id] = session
        session._task = asyncio.create_task(session.run())
        return session

    def get_session(self, session_id: str, user_id: str) -> AutoSyncSession | None:
        s = self._sessions.get(session_id)
        if not s or s.user_id != user_id:
            return None
        return s

    def get_auth_session(self, session_id: str) -> AutoSyncSession | None:
        s = self._sessions.get(session_id)
        if not s or not s.auth_mode:
            return None
        return s

    async def cancel_session(self, session_id: str, user_id: str) -> bool:
        s = self.get_session(session_id, user_id)
        if not s:
            return False
        await s.cancel()
        return True

    async def cancel_auth_session(self, session_id: str) -> bool:
        s = self.get_auth_session(session_id)
        if not s:
            return False
        await s.cancel()
        return True


auto_sync_manager = AutoBrowserSyncManager()
