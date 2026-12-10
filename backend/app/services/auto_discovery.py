from __future__ import annotations

import asyncio
import html
import os
import re
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.entities import Connection, Profile, ProfileType, RelationshipType
from app.repositories.graph_repository import graph_repo
from app.services.auto_browser_sync import (
    SESSIONS_DIR,
    USER_AGENT,
    _extract_location_from_bio,
    _extract_x_users_from_json,
    _infer_languages,
    _parse_location_string,
    auto_sync_manager,
)
from app.services.entity_resolution import (
    auto_merge_matching_profiles,
    resolve_or_create_profile,
)
from app.services.social_sync import (
    _upsert_connection,
    fetch_bluesky_connections,
    fetch_github_connections,
    fetch_mastodon_connections,
)

DEFAULT_SEEDS: dict[str, list[str]] = {
    "bluesky": ["bsky.app", "jay.bsky.team", "pfrazee.com"],
    "github": ["tiangolo", "gvanrossum", "sindresorhus"],
    "mastodon": ["Gargron@mastodon.social"],
}

GLOBAL_SEARCH_QUERIES: list[str] = [
    "Istanbul",
    "Berlin",
    "London",
    "New York",
    "Tokyo",
    "Zurich",
    "Paris",
    "Ankara",
    "San Francisco",
    "Amsterdam",
    "Seoul",
    "Singapore",
    "Dubai",
    "Toronto",
    "Sao Paulo",
    "Stockholm",
    "Madrid",
    "Rome",
    "Munich",
    "Vienna",
    "Warsaw",
    "Cairo",
    "Bangalore",
    "Sydney",
    "Izmir",
    "AI researcher",
    "software engineer",
    "founder",
    "fintech",
    "biotech",
    "robotics",
    "designer",
    "professor",
]

FEDIVERSE_INSTANCES: list[dict[str, str | None]] = [
    {"host": "mastodon.social", "country": None, "lang": None},
    {"host": "mastodon.world", "country": None, "lang": None},
    {"host": "troet.cafe", "country": "Almanya", "lang": "Almanca"},
    {"host": "piaille.fr", "country": "Fransa", "lang": "Fransızca"},
    {"host": "fedibird.com", "country": "Japonya", "lang": "Japonca"},
    {"host": "mastodon.uno", "country": "İtalya", "lang": "İtalyanca"},
    {"host": "mastodon.nl", "country": "Hollanda", "lang": "Hollandaca"},
    {"host": "fosstodon.org", "country": None, "lang": "İngilizce"},
    {"host": "hachyderm.io", "country": None, "lang": "İngilizce"},
]

DEVTO_TAGS: list[str] = [
    "ai",
    "python",
    "javascript",
    "webdev",
    "devops",
    "opensource",
    "cloud",
    "security",
    "rust",
    "typescript",
    "career",
    "architecture",
]

EXTRA_GLOBAL_CITIES: list[tuple[str, str, str]] = [
    ("seoul", "Seoul", "Güney Kore"),
    ("singapore", "Singapore", "Singapur"),
    ("toronto", "Toronto", "Kanada"),
    ("vancouver", "Vancouver", "Kanada"),
    ("montreal", "Montreal", "Kanada"),
    ("sao paulo", "Sao Paulo", "Brezilya"),
    ("são paulo", "Sao Paulo", "Brezilya"),
    ("madrid", "Madrid", "İspanya"),
    ("barcelona", "Barcelona", "İspanya"),
    ("rome", "Roma", "İtalya"),
    ("roma", "Roma", "İtalya"),
    ("milan", "Milano", "İtalya"),
    ("milano", "Milano", "İtalya"),
    ("vienna", "Viyana", "Avusturya"),
    ("wien", "Viyana", "Avusturya"),
    ("warsaw", "Varşova", "Polonya"),
    ("cairo", "Kahire", "Mısır"),
    ("bangalore", "Bangalore", "Hindistan"),
    ("bengaluru", "Bangalore", "Hindistan"),
    ("sydney", "Sydney", "Avustralya"),
    ("melbourne", "Melbourne", "Avustralya"),
    ("geneva", "Cenevre", "İsviçre"),
    ("basel", "Basel", "İsviçre"),
    ("austin", "Austin", "ABD"),
    ("seattle", "Seattle", "ABD"),
    ("boston", "Boston", "ABD"),
    ("chicago", "Chicago", "ABD"),
    ("los angeles", "Los Angeles", "ABD"),
]


def _strip_html(raw: str | None) -> str:
    if not raw:
        return ""
    txt = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    txt = re.sub(r"</p>", "\n", txt, flags=re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html.unescape(txt)
    return re.sub(r"[ \t]+", " ", txt).strip()


def _extract_global_location(
    *,
    location_raw: str | None = None,
    bio: str | None = None,
    default_country: str | None = None,
) -> tuple[str | None, str | None]:
    city: str | None = None
    country: str | None = None
    if location_raw:
        city, country = _parse_location_string(location_raw)
    if not city and not country and bio:
        city, country = _extract_location_from_bio(bio)
    combined = f"{location_raw or ''} {bio or ''}".lower()
    if not city or not country:
        for kw, c_name, ctry_name in EXTRA_GLOBAL_CITIES:
            if re.search(rf"\b{re.escape(kw)}\b", combined):
                if not city:
                    city = c_name
                if not country:
                    country = ctry_name
                break
    if not country and default_country:
        country = default_country
    return city, country


def _extract_cross_platform_handles(text: str | None) -> dict[str, str]:
    """Biyografi veya web sitesi metninden diğer sosyal ağ hesaplarını otomatik çıkarır."""
    if not text:
        return {}
    found: dict[str, str] = {}
    patterns = [
        ("github", r"(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9-]{2,39})"),
        ("bluesky", r"(?:https?://)?bsky\.app/profile/([A-Za-z0-9.-]{3,80})"),
        ("linkedin", r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/in/([A-Za-z0-9_-]{3,80})"),
        ("x", r"(?:https?://)?(?:www\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{2,30})"),
        ("instagram", r"(?:https?://)?(?:www\.)?instagram\.com/([A-Za-z0-9_.]{2,35})"),
    ]
    skip_words = {"intent", "share", "home", "explore", "login", "signup", "features", "about", "p", "reel"}
    for plat, pat in patterns:
        m = re.search(pat, text, flags=re.I)
        if m:
            slug = m.group(1).strip("/")
            if slug.lower() not in skip_words:
                found[plat] = slug
    m_masto = re.search(r"(?<![A-Za-z0-9._%+-])@([A-Za-z0-9_]{2,40}@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", text)
    if m_masto:
        found["mastodon"] = m_masto.group(1)
    return found


def _clean_handle(platform: str, raw: str) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    if platform == "bluesky":
        val = val.lstrip("@")
        if "bsky.app/profile/" in val:
            val = val.split("bsky.app/profile/")[-1].split("/")[0]
        return val.strip()
    if platform == "github":
        val = val.lstrip("@")
        if "github.com/" in val:
            val = val.split("github.com/")[-1].split("/")[0]
        return val.strip()
    if platform == "linkedin":
        val = val.rstrip("/")
        if "linkedin.com/in/" in val:
            val = val.split("linkedin.com/in/")[-1].split("/")[0].split("?")[0]
        return val.lstrip("@").strip()
    if platform == "x":
        val = val.lstrip("@")
        if "x.com/" in val:
            val = val.split("x.com/")[-1].split("/")[0]
        elif "twitter.com/" in val:
            val = val.split("twitter.com/")[-1].split("/")[0]
        return val.strip()
    if platform == "instagram":
        val = val.lstrip("@")
        if "instagram.com/" in val:
            val = val.split("instagram.com/")[-1].split("/")[0]
        return val.strip()
    if platform == "mastodon":
        m = re.match(r"^https?://([^/]+)/@([^/?]+)", val)
        if m:
            return f"{m.group(2)}@{m.group(1)}"
        return val.lstrip("@").strip()
    return val


class AutonomousDiscoveryEngine:
    """
    Hiçbir giriş, şifre veya onay beklemeden dünya genelindeki açık sosyal ağlarda
    kendi kendine arama-tarama yapan, profilleri/bağlantıları indeksleyen ve aynı
    kişileri otomatik birleştiren otonom keşif motoru.
    """

    def __init__(self) -> None:
        self.enabled: bool = settings.AUTO_DISCOVERY_ENABLED
        self.running: bool = False
        self.stop_requested: bool = False
        self.interval_minutes: int = int(os.getenv("AUTO_DISCOVERY_INTERVAL_MINUTES", "5"))
        self.max_profiles_per_platform: int = int(os.getenv("AUTO_DISCOVERY_BATCH_SIZE", "4"))
        self.auto_merge_enabled: bool = True
        self.platforms_enabled: list[str] = [
            "bluesky",
            "mastodon",
            "github",
            "devto",
        ]
        self.seed_handles: dict[str, list[str]] = {
            k: list(v) for k, v in DEFAULT_SEEDS.items()
        }
        self._task: asyncio.Task | None = None
        self._run_lock = asyncio.Lock()
        self._expanded_keys: set[str] = set()
        self._reg_indexed_keys: set[str] = set()

        # Küresel arama-tarama kuyrukları
        self._custom_queries: deque[str] = deque(maxlen=100)
        self._query_cursor: int = 0
        self._instance_cursor: int = 0
        self._devto_tag_cursor: int = 0
        self._handle_queue: dict[str, deque[str]] = {
            "bluesky": deque(maxlen=300),
            "github": deque(maxlen=300),
            "mastodon": deque(maxlen=300),
        }

        self.total_runs: int = 0
        self.last_run_at: str | None = None
        self.next_run_at: str | None = None
        self.last_run_summary: dict[str, Any] | None = None
        self.total_profiles_discovered: int = 0
        self.total_connections_discovered: int = 0
        self.total_avatars_enriched: int = 0
        self.total_auto_merged: int = 0
        self.current_task: str = "Beklemede"
        self.current_platform: str | None = None
        self.current_query: str | None = None
        self.platform_stats: dict[str, dict[str, Any]] = {
            "bluesky": {"profiles": 0, "connections": 0, "status": "ready", "last_error": None},
            "mastodon": {"profiles": 0, "connections": 0, "status": "ready", "last_error": None},
            "github": {"profiles": 0, "connections": 0, "status": "ready", "last_error": None},
            "devto": {"profiles": 0, "connections": 0, "status": "ready", "last_error": None},
        }
        self._discovered_countries: set[str] = set()
        self._recent_discoveries: deque[dict[str, Any]] = deque(maxlen=25)
        self._logs: deque[dict[str, str]] = deque(maxlen=80)

    def _log(self, message: str, level: str = "info") -> None:
        self._logs.appendleft(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "level": level,
                "message": message,
            }
        )

    def _record_discovery_item(
        self,
        *,
        full_name: str,
        platform: str,
        city: str | None = None,
        country: str | None = None,
        languages: list[str] | None = None,
        avatar_url: str | None = None,
        is_new: bool = True,
        is_merged: bool = False,
        reason: str | None = None,
    ) -> None:
        if country:
            self._discovered_countries.add(country)
        self._recent_discoveries.appendleft(
            {
                "full_name": full_name,
                "platform": platform,
                "city": city,
                "country": country,
                "languages": languages or [],
                "avatar_url": avatar_url,
                "is_new": is_new,
                "is_merged": is_merged,
                "reason": reason,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )

    def _enqueue_cross_handles(self, handles: dict[str, str]) -> None:
        for plat, val in handles.items():
            if plat in self._handle_queue and val:
                ch = _clean_handle(plat, val)
                key = f"{plat}:{ch.lower()}"
                if ch and key not in self._expanded_keys and ch not in self._handle_queue[plat]:
                    self._handle_queue[plat].append(ch)

    def _next_search_query(self) -> str:
        if self._custom_queries:
            return self._custom_queries.popleft()
        q = GLOBAL_SEARCH_QUERIES[self._query_cursor % len(GLOBAL_SEARCH_QUERIES)]
        self._query_cursor += 1
        return q

    def _preview_next_queries(self, count: int = 6) -> list[str]:
        out = list(self._custom_queries)[:count]
        idx = self._query_cursor
        while len(out) < count:
            cand = GLOBAL_SEARCH_QUERIES[idx % len(GLOBAL_SEARCH_QUERIES)]
            if cand not in out:
                out.append(cand)
            idx += 1
        return out

    def add_search_queries(
        self,
        queries: list[str] | None = None,
        seed_handles: dict[str, list[str]] | None = None,
    ) -> dict[str, Any]:
        added_q: list[str] = []
        for q in (queries or []):
            clean = (q or "").strip()
            if clean and clean not in self._custom_queries:
                self._custom_queries.append(clean)
                added_q.append(clean)
        added_h = 0
        for plat, handles in (seed_handles or {}).items():
            if plat in self._handle_queue:
                for h in handles:
                    ch = _clean_handle(plat, h)
                    if ch:
                        self._handle_queue[plat].appendleft(ch)
                        added_h += 1
        if added_q or added_h:
            self._log(
                f"Arama kuyruğuna eklendi: {len(added_q)} sorgu ({', '.join(added_q[:4])}), {added_h} hedef hesap."
            )
        return self.get_status()

    def stop_current_run(self) -> dict[str, Any]:
        if self.running:
            self.stop_requested = True
            self.current_task = "Durduruluyor..."
            self._log("Yönetici tarafından aktif tarama durdurma istendi.", level="warn")
        return self.get_status()

    def get_status(self) -> dict[str, Any]:
        state = "RUNNING" if self.running else ("ACTIVE" if self.enabled else "PAUSED")
        queue_size = len(self._custom_queries) + sum(len(q) for q in self._handle_queue.values())
        return {
            "state": state,
            "enabled": self.enabled,
            "running": self.running,
            "stop_requested": self.stop_requested,
            "zero_auth_mode": True,
            "interval_minutes": self.interval_minutes,
            "max_profiles_per_platform": self.max_profiles_per_platform,
            "auto_merge_enabled": self.auto_merge_enabled,
            "platforms_enabled": list(self.platforms_enabled),
            "seed_handles": {k: list(v) for k, v in self.seed_handles.items()},
            "current_task": self.current_task,
            "current_platform": self.current_platform,
            "current_query": self.current_query,
            "queue_size": queue_size,
            "custom_queries": list(self._custom_queries),
            "next_queries": self._preview_next_queries(6),
            "total_runs": self.total_runs,
            "last_run_at": self.last_run_at,
            "next_run_at": self.next_run_at,
            "last_run_summary": self.last_run_summary,
            "total_profiles_discovered": self.total_profiles_discovered,
            "total_connections_discovered": self.total_connections_discovered,
            "total_avatars_enriched": self.total_avatars_enriched,
            "total_auto_merged": self.total_auto_merged,
            "expanded_accounts_count": len(self._expanded_keys),
            "countries_discovered": sorted(self._discovered_countries),
            "platform_stats": {k: dict(v) for k, v in self.platform_stats.items()},
            "recent_discoveries": list(self._recent_discoveries)[:20],
            "recent_logs": list(self._logs)[:30],
        }

    def update_config(
        self,
        *,
        enabled: bool | None = None,
        interval_minutes: int | None = None,
        max_profiles_per_platform: int | None = None,
        auto_merge_enabled: bool | None = None,
        platforms_enabled: list[str] | None = None,
        seed_handles: dict[str, list[str]] | None = None,
        search_queries: list[str] | None = None,
    ) -> dict[str, Any]:
        if enabled is not None:
            self.enabled = bool(enabled)
            if not self.enabled:
                self.current_task = "Yönetici tarafından duraklatıldı"
            elif not self.running:
                self.current_task = "Beklemede (otomatik taramaya hazır)"
        if interval_minutes is not None:
            self.interval_minutes = max(1, min(1440, int(interval_minutes)))
        if max_profiles_per_platform is not None:
            self.max_profiles_per_platform = max(1, min(20, int(max_profiles_per_platform)))
        if auto_merge_enabled is not None:
            self.auto_merge_enabled = bool(auto_merge_enabled)
        if platforms_enabled is not None:
            valid = {
                "bluesky",
                "github",
                "mastodon",
                "devto",
                "x_saved",
                "instagram_saved",
                "linkedin_saved",
            }
            self.platforms_enabled = [p for p in platforms_enabled if p in valid]
        if seed_handles is not None:
            for plat, handles in seed_handles.items():
                if plat in {"bluesky", "github", "mastodon"}:
                    cleaned = [_clean_handle(plat, h) for h in handles if (h or "").strip()]
                    if cleaned:
                        self.seed_handles[plat] = list(dict.fromkeys(cleaned))
        if search_queries is not None:
            for q in search_queries:
                clean = (q or "").strip()
                if clean and clean not in self._custom_queries:
                    self._custom_queries.append(clean)
        self._log(
            f"Otonom keşif ayarları güncellendi (aktif={self.enabled}, aralık={self.interval_minutes}dk, oto-birleştirme={self.auto_merge_enabled}, platformlar={','.join(self.platforms_enabled)})."
        )
        return self.get_status()

    def start_loop(self) -> None:
        if self._task and not self._task.done():
            return
        self._task = asyncio.create_task(self._loop())

    async def stop_loop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def _loop(self) -> None:
        try:
            initial_delay = max(5, int(os.getenv("AUTO_DISCOVERY_INITIAL_DELAY_SECONDS", "15")))
            await asyncio.sleep(initial_delay)
            while True:
                if self.enabled:
                    try:
                        await self.run_once(max_profiles_per_platform=self.max_profiles_per_platform)
                    except Exception as exc:
                        self._log(f"Periyodik keşif hatası: {exc}", level="error")
                wait_sec = max(60, self.interval_minutes * 60)
                self.next_run_at = (
                    datetime.now(timezone.utc) + timedelta(seconds=wait_sec)
                ).isoformat()
                await asyncio.sleep(wait_sec)
        except asyncio.CancelledError:
            pass

    def _get_system_creator_id(self, db: Any) -> str | None:
        admin = db.query(Profile).filter(Profile.is_admin == True).first()
        if admin:
            return admin.id
        first = db.query(Profile).filter(Profile.profile_type == ProfileType.REGISTERED).first()
        return first.id if first else None

    def _pick_candidates(
        self,
        db: Any,
        platform: str,
        limit: int,
        extra_seeds: list[str] | None = None,
    ) -> list[tuple[Profile | None, str]]:
        """Kuyruktaki hedefleri, veritabanındaki henüz genişletilmemiş profilleri veya tohumları seçer."""
        picked: list[tuple[Profile | None, str]] = []
        seen_h: set[str] = set()

        # 1) Admin ekstra tohumları + çapraz keşif kuyruğu
        queued_sources = list(extra_seeds or [])
        if platform in self._handle_queue:
            while self._handle_queue[platform] and len(queued_sources) < limit * 2:
                queued_sources.append(self._handle_queue[platform].popleft())

        for h in queued_sources:
            ch = _clean_handle(platform, h)
            key = f"{platform}:{ch.lower()}"
            if ch and key not in self._expanded_keys and ch.lower() not in seen_h:
                seen_h.add(ch.lower())
                picked.append((None, ch))
                if len(picked) >= limit:
                    return picked

        # 2) Veritabanında bu platformda handle'ı olan ve gizli olmayan profiller
        profiles = (
            db.query(Profile)
            .filter(Profile.is_hidden == False)
            .order_by(Profile.created_at.desc())
            .limit(800)
            .all()
        )
        for p in profiles:
            raw_h = (p.social_handles or {}).get(platform)
            if not raw_h:
                continue
            ch = _clean_handle(platform, str(raw_h))
            key = f"{platform}:{ch.lower()}"
            if not ch or key in self._expanded_keys or ch.lower() in seen_h:
                continue
            seen_h.add(ch.lower())
            picked.append((p, ch))
            if len(picked) >= limit:
                return picked

        # 3) Yeterli aday yoksa varsayılan tohum hesaplar
        for h in self.seed_handles.get(platform, []):
            ch = _clean_handle(platform, h)
            key = f"{platform}:{ch.lower()}"
            if ch and key not in self._expanded_keys and ch.lower() not in seen_h:
                seen_h.add(ch.lower())
                picked.append((None, ch))
                if len(picked) >= limit:
                    return picked

        return picked

    async def _discover_bluesky(
        self,
        db: Any,
        creator_id: str,
        max_profiles: int,
        extra_seeds: list[str] | None = None,
        search_query: str | None = None,
    ) -> tuple[int, int, int]:
        new_profiles = 0
        new_conns = 0
        avatars = 0
        query = search_query or self._next_search_query()
        self.current_platform = "bluesky"
        self.current_query = query
        self.current_task = f"Bluesky küresel arama: '{query}'"

        discovered_actors: list[str] = []

        async with httpx.AsyncClient(timeout=15.0) as client:
            # 1) Giriş/şifre/onay gerektirmeyen küresel aktör araması
            if not self.stop_requested:
                try:
                    s_resp = await client.get(
                        "https://public.api.bsky.app/xrpc/app.bsky.actor.searchActors",
                        params={"q": query, "limit": 15},
                    )
                    if s_resp.status_code == 200:
                        actors = s_resp.json().get("actors") or []
                        for act in actors:
                            if self.stop_requested:
                                break
                            ahandle = (act.get("handle") or "").strip()
                            if not ahandle:
                                continue
                            afull = (act.get("displayName") or "").strip() or ahandle
                            abio = (act.get("description") or "").strip()
                            a_avatar = (act.get("avatar") or "").strip() or None
                            a_city, a_country = _extract_global_location(bio=abio)
                            a_langs = _infer_languages(full_name=afull, bio=abio, country=a_country)
                            cross = _extract_cross_platform_handles(abio)
                            handles_map = {"bluesky": f"https://bsky.app/profile/{ahandle}", **cross}
                            self._enqueue_cross_handles(cross)

                            prof, is_new = resolve_or_create_profile(
                                db=db,
                                creator_id=creator_id,
                                full_name=afull,
                                social_handles=handles_map,
                                city=a_city,
                                country=a_country,
                                job_title=abio.splitlines()[0][:140] if abio else None,
                                languages=a_langs,
                                avatar_url=a_avatar,
                            )
                            if prof.id != creator_id and not prof.is_hidden:
                                graph_repo.upsert_node(prof)
                                if is_new:
                                    new_profiles += 1
                                    self._record_discovery_item(
                                        full_name=prof.full_name,
                                        platform="bluesky",
                                        city=prof.city,
                                        country=prof.country,
                                        languages=prof.languages,
                                        avatar_url=prof.avatar_url,
                                        is_new=True,
                                    )
                                if a_avatar:
                                    avatars += 1
                                discovered_actors.append(ahandle)
                        db.commit()
                        if actors:
                            self._log(f"Bluesky küresel arama '{query}': {len(actors)} profil tarandı.")
                except Exception as exc:
                    db.rollback()
                    self._log(f"Bluesky arama '{query}' hatası: {exc}", level="warn")

            # 2) Bulunan aktörlerin ve mevcut adayların bağlantı grafını (follows + followers) genişlet
            combined_seeds = list(extra_seeds or []) + discovered_actors[:max_profiles]
            candidates = self._pick_candidates(db, "bluesky", max_profiles, combined_seeds)

            for existing_prof, handle in candidates:
                if self.stop_requested:
                    break
                actor = handle if "." in handle else f"{handle}.bsky.social"
                self.current_task = f"Bluesky bağlantı grafı taranıyor: @{actor}"
                try:
                    source_prof = existing_prof
                    p_resp = await client.get(
                        "https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile",
                        params={"actor": actor},
                    )
                    if p_resp.status_code != 200:
                        continue
                    pdata = p_resp.json()
                    full_name = (pdata.get("displayName") or "").strip() or actor
                    bio = (pdata.get("description") or "").strip()
                    avatar_url = (pdata.get("avatar") or "").strip() or None
                    city, country = _extract_global_location(bio=bio)
                    langs = _infer_languages(full_name=full_name, bio=bio, country=country)
                    cross = _extract_cross_platform_handles(bio)
                    self._enqueue_cross_handles(cross)

                    if source_prof is None:
                        source_prof, created = resolve_or_create_profile(
                            db=db,
                            creator_id=creator_id,
                            full_name=full_name,
                            social_handles={"bluesky": f"https://bsky.app/profile/{actor}", **cross},
                            city=city,
                            country=country,
                            job_title=bio.splitlines()[0][:140] if bio else None,
                            languages=langs,
                            avatar_url=avatar_url,
                        )
                        if created:
                            new_profiles += 1
                    else:
                        if avatar_url and not source_prof.avatar_url:
                            source_prof.avatar_url = avatar_url[:500]
                            avatars += 1
                        if city and not source_prof.city:
                            source_prof.city = city
                        if country and not source_prof.country:
                            source_prof.country = country
                        if langs:
                            source_prof.languages = list(dict.fromkeys((source_prof.languages or []) + langs))
                        db.add(source_prof)
                        db.flush()

                    if avatar_url:
                        avatars += 1
                    graph_repo.upsert_node(source_prof)

                    contacts = await fetch_bluesky_connections(actor, max_connections=30)
                    self._expanded_keys.add(f"bluesky:{handle.lower()}")
                    for item in contacts:
                        t_bio = item.get("job_title") or ""
                        t_city, t_country = _extract_global_location(bio=t_bio)
                        t_langs = _infer_languages(
                            full_name=item.get("full_name") or "",
                            bio=t_bio,
                            country=t_country,
                        )
                        t_cross = _extract_cross_platform_handles(t_bio)
                        self._enqueue_cross_handles(t_cross)
                        target, is_new = resolve_or_create_profile(
                            db=db,
                            creator_id=creator_id,
                            full_name=item["full_name"],
                            social_handles={
                                "bluesky": item.get("profile_url") or item.get("handle"),
                                **t_cross,
                            },
                            city=t_city,
                            country=t_country,
                            job_title=item.get("job_title"),
                            languages=t_langs,
                            avatar_url=item.get("avatar_url"),
                        )
                        if target.id == source_prof.id or target.is_hidden:
                            continue
                        if is_new:
                            new_profiles += 1
                            self._record_discovery_item(
                                full_name=target.full_name,
                                platform="bluesky",
                                city=target.city,
                                country=target.country,
                                languages=target.languages,
                                avatar_url=target.avatar_url,
                                is_new=True,
                            )
                        if item.get("avatar_url"):
                            avatars += 1
                        conn = _upsert_connection(
                            db=db,
                            source_id=source_prof.id,
                            target_id=target.id,
                            platform="bluesky",
                            relationship_type=item.get("relationship_type") or RelationshipType.FOLLOWER,
                        )
                        graph_repo.upsert_node(target)
                        graph_repo.upsert_edge(conn)
                        new_conns += 1

                    db.commit()
                    self._log(f"Bluesky @{actor}: {len(contacts)} bağlantı tarandı.")
                    await asyncio.sleep(0.4)
                except Exception as exc:
                    db.rollback()
                    self._log(f"Bluesky @{actor} atlandı: {exc}", level="warn")

        self.platform_stats["bluesky"]["profiles"] += new_profiles
        self.platform_stats["bluesky"]["connections"] += new_conns
        self.platform_stats["bluesky"]["status"] = "ok"
        return new_profiles, new_conns, avatars

    async def _discover_github(
        self,
        db: Any,
        creator_id: str,
        max_profiles: int,
        extra_seeds: list[str] | None = None,
        search_query: str | None = None,
    ) -> tuple[int, int, int]:
        new_profiles = 0
        new_conns = 0
        avatars = 0
        query = search_query or self._next_search_query()
        self.current_platform = "github"
        self.current_query = query
        self.current_task = f"GitHub küresel geliştirici araması: '{query}'"

        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "HowConnect-AutonomousDiscovery/2.0",
        }
        gh_token = os.getenv("GITHUB_TOKEN")
        if gh_token:
            headers["Authorization"] = f"Bearer {gh_token}"

        discovered_logins: list[str] = []

        async with httpx.AsyncClient(timeout=15.0, headers=headers) as client:
            if not self.stop_requested:
                try:
                    # Şehir/ülke araması: location:"Istanbul" veya genel anahtar kelime
                    gh_q = f'location:"{query}"' if len(query.split()) <= 2 else query
                    s_resp = await client.get(
                        "https://api.github.com/search/users",
                        params={"q": gh_q, "per_page": min(10, max(4, max_profiles * 2))},
                    )
                    if s_resp.status_code in (403, 429):
                        self.platform_stats["github"]["status"] = "rate_limited"
                        self.platform_stats["github"]["last_error"] = "API hız sınırı"
                        self._log("GitHub API hız sınırına ulaşıldı, bu tur atlandı.", level="warn")
                        return 0, 0, 0
                    if s_resp.status_code == 200:
                        items = s_resp.json().get("items") or []
                        for item in items:
                            login = (item.get("login") or "").strip()
                            if login:
                                discovered_logins.append(login)
                        if items:
                            self._log(f"GitHub küresel arama '{query}': {len(items)} aday bulundu.")
                except Exception as exc:
                    self._log(f"GitHub arama '{query}' atlandı: {exc}", level="warn")

            combined_seeds = list(extra_seeds or []) + discovered_logins[:max_profiles]
            candidates = self._pick_candidates(db, "github", max_profiles, combined_seeds)

            for existing_prof, username in candidates:
                if self.stop_requested:
                    break
                self.current_task = f"GitHub profil & ağ taraması: @{username}"
                try:
                    source_prof = existing_prof
                    u_resp = await client.get(f"https://api.github.com/users/{username}")
                    if u_resp.status_code in (403, 429):
                        self.platform_stats["github"]["status"] = "rate_limited"
                        self._log("GitHub API hız sınırına ulaşıldı, bu tur atlandı.", level="warn")
                        break
                    if u_resp.status_code != 200:
                        continue
                    ud = u_resp.json()
                    full_name = (ud.get("name") or username).strip()
                    avatar_url = (ud.get("avatar_url") or "").strip() or None
                    city, country = _extract_global_location(
                        location_raw=ud.get("location"),
                        bio=ud.get("bio"),
                    )
                    bio = (ud.get("bio") or "").strip()
                    blog = (ud.get("blog") or "").strip()
                    company = (ud.get("company") or "").strip().lstrip("@") or None
                    langs = _infer_languages(full_name=full_name, bio=bio, country=country)
                    cross = _extract_cross_platform_handles(f"{bio} {blog}")
                    if ud.get("twitter_username") and "x" not in cross:
                        cross["x"] = ud["twitter_username"]
                    self._enqueue_cross_handles(cross)

                    if source_prof is None:
                        source_prof, created = resolve_or_create_profile(
                            db=db,
                            creator_id=creator_id,
                            full_name=full_name,
                            social_handles={"github": ud.get("html_url") or f"https://github.com/{username}", **cross},
                            city=city,
                            country=country,
                            company=company,
                            job_title=bio[:140] if bio else None,
                            languages=langs,
                            avatar_url=avatar_url,
                        )
                        if created:
                            new_profiles += 1
                            self._record_discovery_item(
                                full_name=source_prof.full_name,
                                platform="github",
                                city=source_prof.city,
                                country=source_prof.country,
                                languages=source_prof.languages,
                                avatar_url=source_prof.avatar_url,
                                is_new=True,
                            )
                    else:
                        if avatar_url and not source_prof.avatar_url:
                            source_prof.avatar_url = avatar_url[:500]
                            avatars += 1
                        if city and not source_prof.city:
                            source_prof.city = city
                        if country and not source_prof.country:
                            source_prof.country = country
                        if langs:
                            source_prof.languages = list(dict.fromkeys((source_prof.languages or []) + langs))
                        db.add(source_prof)
                        db.flush()

                    if avatar_url:
                        avatars += 1
                    graph_repo.upsert_node(source_prof)

                    contacts = await fetch_github_connections(username, max_connections=15)
                    self._expanded_keys.add(f"github:{username.lower()}")
                    for item in contacts:
                        t_langs = _infer_languages(
                            full_name=item.get("full_name") or "",
                            bio=item.get("job_title") or "",
                            country=item.get("country"),
                        )
                        target, is_new = resolve_or_create_profile(
                            db=db,
                            creator_id=creator_id,
                            full_name=item["full_name"],
                            social_handles={"github": item.get("profile_url") or item.get("handle")},
                            city=item.get("city"),
                            country=item.get("country"),
                            company=item.get("company"),
                            job_title=item.get("job_title"),
                            languages=t_langs,
                            avatar_url=item.get("avatar_url"),
                        )
                        if target.id == source_prof.id or target.is_hidden:
                            continue
                        if is_new:
                            new_profiles += 1
                            self._record_discovery_item(
                                full_name=target.full_name,
                                platform="github",
                                city=target.city,
                                country=target.country,
                                languages=target.languages,
                                avatar_url=target.avatar_url,
                                is_new=True,
                            )
                        if item.get("avatar_url"):
                            avatars += 1
                        conn = _upsert_connection(
                            db=db,
                            source_id=source_prof.id,
                            target_id=target.id,
                            platform="github",
                            relationship_type=item.get("relationship_type") or RelationshipType.COLLEAGUE,
                        )
                        graph_repo.upsert_node(target)
                        graph_repo.upsert_edge(conn)
                        new_conns += 1

                    db.commit()
                    self._log(f"GitHub @{username}: {len(contacts)} bağlantı tarandı.")
                    await asyncio.sleep(0.5)
                except Exception as exc:
                    db.rollback()
                    self._log(f"GitHub @{username} atlandı: {exc}", level="warn")

        self.platform_stats["github"]["profiles"] += new_profiles
        self.platform_stats["github"]["connections"] += new_conns
        self.platform_stats["github"]["status"] = "ok"
        return new_profiles, new_conns, avatars

    async def _discover_mastodon(
        self,
        db: Any,
        creator_id: str,
        max_profiles: int,
        extra_seeds: list[str] | None = None,
        search_query: str | None = None,
    ) -> tuple[int, int, int]:
        new_profiles = 0
        new_conns = 0
        avatars = 0

        inst_cfg = FEDIVERSE_INSTANCES[self._instance_cursor % len(FEDIVERSE_INSTANCES)]
        self._instance_cursor += 1
        host = str(inst_cfg["host"])
        default_ctry = inst_cfg.get("country")
        default_lang = inst_cfg.get("lang")
        query = search_query or self._next_search_query()

        self.current_platform = "mastodon"
        self.current_query = f"{host} ({query})"
        self.current_task = f"Mastodon / Fediverse ({host}) dizin & küresel arama: '{query}'"

        discovered_accts: list[str] = []

        async with httpx.AsyncClient(timeout=15.0) as client:
            if not self.stop_requested:
                # 1) Açık sunucu dizini + arama API'si (girişsiz/şifresiz)
                raw_accounts: list[dict[str, Any]] = []
                try:
                    d_resp = await client.get(
                        f"https://{host}/api/v1/directory",
                        params={"order": "active", "limit": 15},
                    )
                    if d_resp.status_code == 200 and isinstance(d_resp.json(), list):
                        raw_accounts.extend(d_resp.json())
                except Exception:
                    pass
                try:
                    q_resp = await client.get(
                        f"https://{host}/api/v2/search",
                        params={"q": query, "type": "accounts", "limit": 12},
                    )
                    if q_resp.status_code == 200 and isinstance(q_resp.json(), dict):
                        raw_accounts.extend(q_resp.json().get("accounts") or [])
                except Exception:
                    pass

                seen_raw: set[str] = set()
                for acc in raw_accounts:
                    if self.stop_requested:
                        break
                    acct_raw = (acc.get("acct") or acc.get("username") or "").strip()
                    if not acct_raw:
                        continue
                    full_acct = acct_raw if "@" in acct_raw else f"{acct_raw}@{host}"
                    if full_acct.lower() in seen_raw:
                        continue
                    seen_raw.add(full_acct.lower())

                    display_name = (acc.get("display_name") or "").strip() or acct_raw
                    bio_txt = _strip_html(acc.get("note"))
                    field_texts = []
                    loc_field = None
                    for fld in (acc.get("fields") or []):
                        fname = _strip_html(str(fld.get("name") or ""))
                        fval = _strip_html(str(fld.get("value") or ""))
                        field_texts.append(f"{fname}: {fval}")
                        if any(k in fname.lower() for k in ("location", "city", "country", "konum", "şehir", "ülke", "ort", "ville", "from", "based")):
                            loc_field = fval
                    all_bio = f"{bio_txt}\n" + "\n".join(field_texts)
                    city, country = _extract_global_location(
                        location_raw=loc_field,
                        bio=all_bio,
                        default_country=default_ctry,
                    )
                    langs = _infer_languages(full_name=display_name, bio=all_bio, country=country)
                    if default_lang and default_lang not in langs:
                        langs.append(default_lang)
                    cross = _extract_cross_platform_handles(all_bio)
                    self._enqueue_cross_handles(cross)
                    avatar_url = (acc.get("avatar") or acc.get("avatar_static") or "").strip() or None

                    prof, is_new = resolve_or_create_profile(
                        db=db,
                        creator_id=creator_id,
                        full_name=display_name,
                        social_handles={"mastodon": acc.get("url") or full_acct, **cross},
                        city=city,
                        country=country,
                        job_title=bio_txt.splitlines()[0][:140] if bio_txt else None,
                        languages=langs,
                        avatar_url=avatar_url,
                    )
                    if prof.id != creator_id and not prof.is_hidden:
                        graph_repo.upsert_node(prof)
                        if is_new:
                            new_profiles += 1
                            self._record_discovery_item(
                                full_name=prof.full_name,
                                platform="mastodon",
                                city=prof.city,
                                country=prof.country,
                                languages=prof.languages,
                                avatar_url=prof.avatar_url,
                                is_new=True,
                            )
                        if avatar_url:
                            avatars += 1
                        discovered_accts.append(full_acct)
                db.commit()
                if discovered_accts:
                    self._log(f"Mastodon ({host}): {len(discovered_accts)} profil indekslendi.")

        combined_seeds = list(extra_seeds or []) + discovered_accts[:max_profiles]
        candidates = self._pick_candidates(db, "mastodon", max_profiles, combined_seeds)

        for existing_prof, handle in candidates:
            if self.stop_requested:
                break
            self.current_task = f"Mastodon bağlantı ağı taranıyor: {handle}"
            try:
                source_prof = existing_prof
                if source_prof is None:
                    source_prof, created = resolve_or_create_profile(
                        db=db,
                        creator_id=creator_id,
                        full_name=handle.split("@")[0] or handle,
                        social_handles={"mastodon": handle},
                    )
                    if created:
                        new_profiles += 1
                graph_repo.upsert_node(source_prof)

                contacts = await fetch_mastodon_connections(handle, max_connections=25)
                self._expanded_keys.add(f"mastodon:{handle.lower()}")
                for item in contacts:
                    t_langs = _infer_languages(
                        full_name=item.get("full_name") or "",
                        country=default_ctry,
                    )
                    target, is_new = resolve_or_create_profile(
                        db=db,
                        creator_id=creator_id,
                        full_name=item["full_name"],
                        social_handles={"mastodon": item.get("profile_url") or item.get("handle")},
                        country=default_ctry,
                        languages=t_langs,
                        avatar_url=item.get("avatar_url"),
                    )
                    if target.id == source_prof.id or target.is_hidden:
                        continue
                    if is_new:
                        new_profiles += 1
                    if item.get("avatar_url"):
                        avatars += 1
                    conn = _upsert_connection(
                        db=db,
                        source_id=source_prof.id,
                        target_id=target.id,
                        platform="mastodon",
                        relationship_type=item.get("relationship_type") or RelationshipType.FOLLOWER,
                    )
                    graph_repo.upsert_node(target)
                    graph_repo.upsert_edge(conn)
                    new_conns += 1

                db.commit()
                self._log(f"Mastodon {handle}: {len(contacts)} bağlantı tarandı.")
            except Exception as exc:
                db.rollback()
                self._log(f"Mastodon {handle} atlandı: {exc}", level="warn")

        self.platform_stats["mastodon"]["profiles"] += new_profiles
        self.platform_stats["mastodon"]["connections"] += new_conns
        self.platform_stats["mastodon"]["status"] = "ok"
        return new_profiles, new_conns, avatars

    async def _discover_devto(
        self,
        db: Any,
        creator_id: str,
        max_profiles: int,
    ) -> tuple[int, int, int]:
        """DEV.to / Forem açık API'si üzerinden küresel teknoloji yazarlarını ve çapraz sosyal hesaplarını indeksler."""
        new_profiles = 0
        new_conns = 0
        avatars = 0
        tag = DEVTO_TAGS[self._devto_tag_cursor % len(DEVTO_TAGS)]
        self._devto_tag_cursor += 1

        self.current_platform = "devto"
        self.current_query = f"tag:{tag}"
        self.current_task = f"DEV.to küresel topluluk taraması (#{tag})"

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    "https://dev.to/api/articles",
                    params={"tag": tag, "per_page": min(12, max(5, max_profiles * 3))},
                )
                if resp.status_code != 200:
                    return 0, 0, 0
                articles = resp.json() or []
                seen_users: set[str] = set()
                cohort: list[Profile] = []

                for art in articles:
                    if self.stop_requested:
                        break
                    user_obj = art.get("user") or {}
                    uname = (user_obj.get("username") or "").strip()
                    if not uname or uname in seen_users:
                        continue
                    seen_users.add(uname)

                    u_detail: dict[str, Any] = {}
                    if len(cohort) < max_profiles + 3:
                        try:
                            ur = await client.get(
                                "https://dev.to/api/users/by_username",
                                params={"url": uname},
                            )
                            if ur.status_code == 200:
                                u_detail = ur.json() or {}
                        except Exception:
                            pass

                    full_name = (u_detail.get("name") or user_obj.get("name") or uname).strip()
                    bio = (u_detail.get("summary") or "").strip()
                    loc_raw = (u_detail.get("location") or "").strip() or None
                    city, country = _extract_global_location(location_raw=loc_raw, bio=bio)
                    langs = _infer_languages(full_name=full_name, bio=bio, country=country)
                    avatar_url = (
                        u_detail.get("profile_image") or user_obj.get("profile_image") or ""
                    ).strip() or None

                    handles: dict[str, str] = {"devto": f"https://dev.to/{uname}"}
                    gh_u = (u_detail.get("github_username") or user_obj.get("github_username") or "").strip()
                    tw_u = (u_detail.get("twitter_username") or user_obj.get("twitter_username") or "").strip()
                    if gh_u:
                        handles["github"] = f"https://github.com/{gh_u}"
                    if tw_u:
                        handles["x"] = f"https://x.com/{tw_u}"
                    cross = _extract_cross_platform_handles(f"{bio} {u_detail.get('website_url') or ''}")
                    for k, v in cross.items():
                        handles.setdefault(k, v)
                    self._enqueue_cross_handles(handles)

                    prof, is_new = resolve_or_create_profile(
                        db=db,
                        creator_id=creator_id,
                        full_name=full_name,
                        social_handles=handles,
                        city=city,
                        country=country,
                        job_title=bio[:140] if bio else None,
                        languages=langs,
                        avatar_url=avatar_url,
                    )
                    if prof.id != creator_id and not prof.is_hidden:
                        graph_repo.upsert_node(prof)
                        cohort.append(prof)
                        if is_new:
                            new_profiles += 1
                            self._record_discovery_item(
                                full_name=prof.full_name,
                                platform="devto",
                                city=prof.city,
                                country=prof.country,
                                languages=prof.languages,
                                avatar_url=prof.avatar_url,
                                is_new=True,
                            )
                        if avatar_url:
                            avatars += 1

                # Aynı konu kümesindeki yazarları sinir hücresi ağı olarak birbirine bağla
                if len(cohort) >= 2:
                    anchor = cohort[0]
                    for peer in cohort[1:]:
                        if peer.id == anchor.id:
                            continue
                        conn = _upsert_connection(
                            db=db,
                            source_id=anchor.id,
                            target_id=peer.id,
                            platform="devto",
                            relationship_type=RelationshipType.COLLEAGUE,
                        )
                        graph_repo.upsert_edge(conn)
                        new_conns += 1

                db.commit()
                self._log(f"DEV.to (#{tag}): {len(cohort)} yazar profili ve {new_conns} konu bağlantısı indekslendi.")
        except Exception as exc:
            db.rollback()
            self.platform_stats["devto"]["last_error"] = str(exc)[:120]
            self._log(f"DEV.to (#{tag}) atlandı: {exc}", level="warn")

        self.platform_stats["devto"]["profiles"] += new_profiles
        self.platform_stats["devto"]["connections"] += new_conns
        self.platform_stats["devto"]["status"] = "ok"
        return new_profiles, new_conns, avatars

    async def _discover_x_with_saved_session(
        self,
        db: Any,
        creator_id: str,
        max_profiles: int,
    ) -> tuple[int, int, int]:
        """
        Sistemde daha önce yetkilendirilmiş bir X oturumu varsa, yeni giriş beklemeden
        veritabanındaki indekslenmiş X hesaplarının 2. derece bağlantılarını ve fotoğraflarını tarar.
        Giriş duvarı veya CAPTCHA görürse derhal durur.
        """
        saved_x = [
            f
            for f in (sorted(SESSIONS_DIR.glob("*_x.json")) if SESSIONS_DIR.exists() else [])
            if f.stat().st_size >= 1000 and "auth_token" in f.read_text(errors="ignore")
        ]
        if not saved_x:
            return 0, 0, 0

        candidates = self._pick_candidates(db, "x", min(max_profiles, 2))
        if not candidates:
            return 0, 0, 0

        new_profiles = 0
        new_conns = 0
        avatars = 0

        try:
            browser = await auto_sync_manager._ensure_browser()
            context = await browser.new_context(
                storage_state=str(saved_x[0]),
                viewport={"width": 1280, "height": 800},
            )
            page = await context.new_page()
            try:
                for source_prof, handle in candidates:
                    if source_prof is None:
                        continue
                    self._expanded_keys.add(f"x:{handle.lower()}")
                    captured: list[dict[str, Any]] = []

                    async def _on_resp(resp):
                        try:
                            if ("/Following" in resp.url or "/Followers" in resp.url) and resp.status == 200:
                                if "json" in resp.headers.get("content-type", ""):
                                    data = await resp.json()
                                    _extract_x_users_from_json(data, captured)
                        except Exception:
                            pass

                    page.on("response", _on_resp)
                    await page.goto(f"https://x.com/{handle}/following", wait_until="domcontentloaded", timeout=20000)
                    await asyncio.sleep(3.0)

                    # Giriş duvarı / doğrulama kontrolü — asla aşmaya çalışma, dur
                    if "/i/flow/login" in page.url or "/login" in page.url:
                        self._log("X kayıtlı oturumu yeniden giriş gerektiriyor; 2. derece tarama durduruldu.", level="warn")
                        break

                    await page.evaluate("window.scrollBy(0, 900)")
                    await asyncio.sleep(1.5)

                    # DOM yedek yakalama
                    if len(captured) < 10:
                        dom_users = await page.evaluate(
                            """() => {
                                const out = [];
                                document.querySelectorAll('[data-testid="UserCell"]').forEach(cell => {
                                    const links = Array.from(cell.querySelectorAll('a[href^="/"]'));
                                    const pl = links.find(a => /^\\/[A-Za-z0-9_]+$/.test(a.getAttribute('href') || ''));
                                    if (!pl) return;
                                    const h = (pl.getAttribute('href') || '').slice(1);
                                    const nameSpan = cell.querySelector('a[href="/' + h + '"] span');
                                    const fullName = (nameSpan && nameSpan.textContent ? nameSpan.textContent : h).trim();
                                    const imgEl = cell.querySelector('img[src*="pbs.twimg.com/profile_images"]');
                                    const avatarUrl = imgEl && imgEl.src ? imgEl.src.replace('_normal.', '_200x200.') : null;
                                    out.push({ full_name: fullName, handle: h, profile_url: 'https://x.com/' + h, avatar_url: avatarUrl });
                                });
                                return out;
                            }"""
                        )
                        captured.extend(dom_users)

                    page.remove_listener("response", _on_resp)
                    added_for_user = 0
                    for item in captured[:30]:
                        t_langs = _infer_languages(
                            full_name=item.get("full_name") or "",
                            bio=item.get("job_title") or "",
                            country=item.get("country"),
                        )
                        target, is_new = resolve_or_create_profile(
                            db=db,
                            creator_id=creator_id,
                            full_name=item.get("full_name") or item.get("handle") or "X Kullanıcısı",
                            social_handles={"x": item.get("profile_url") or item.get("handle")},
                            city=item.get("city"),
                            country=item.get("country"),
                            job_title=item.get("job_title"),
                            languages=t_langs,
                            avatar_url=item.get("avatar_url"),
                        )
                        if target.id == source_prof.id or target.is_hidden:
                            continue
                        if is_new:
                            new_profiles += 1
                        if item.get("avatar_url"):
                            avatars += 1
                        conn = _upsert_connection(
                            db=db,
                            source_id=source_prof.id,
                            target_id=target.id,
                            platform="x",
                            relationship_type=RelationshipType.FOLLOWER,
                        )
                        graph_repo.upsert_node(target)
                        graph_repo.upsert_edge(conn)
                        new_conns += 1
                        added_for_user += 1

                    db.commit()
                    self._log(f"X 2. derece @{handle}: {added_for_user} yeni bağlantı işlendi.")
                    await asyncio.sleep(2.0)
            finally:
                await context.close()
        except Exception as exc:
            self._log(f"X kayıtlı oturum keşfi atlandı: {exc}", level="warn")

        return new_profiles, new_conns, avatars

    def _valid_session_file(self, db: Any, platform: str, auth_cookie: str, min_size: int) -> Any:
        """Sahibi hala var olan, kimlik çerezi içeren ilk kayıtlı oturum dosyasını döner."""
        if not SESSIONS_DIR.exists():
            return None
        for f in sorted(SESSIONS_DIR.glob(f"*_{platform}.json")):
            try:
                if f.stat().st_size < min_size:
                    continue
                if auth_cookie not in f.read_text(errors="ignore"):
                    continue
            except OSError:
                continue
            uid = f.stem.rsplit("_", 1)[0]
            if db.query(Profile.id).filter(Profile.id == uid).first():
                return f
        return None

    async def _fetch_instagram_profile_via_page(
        self, page: Any, username: str
    ) -> dict[str, Any] | None:
        """Instagram profil sayfasını açarak GraphQL/DOM üzerinden pk, fotoğraf ve biyografi bilgisini okur."""
        import re

        found_pk: list[str] = []
        found_bio: list[str] = []
        found_private: list[bool] = []

        async def _on_resp(resp):
            try:
                if "graphql" in resp.url and resp.status == 200:
                    txt = await resp.text()
                    if username.lower() in txt.lower():
                        m = re.search(r'"pk"\s*:\s*"(\d+)"', txt)
                        if m and m.group(1) not in found_pk:
                            found_pk.append(m.group(1))
                        mb = re.search(r'"biography"\s*:\s*"((?:[^"\\]|\\.)*)"', txt)
                        if mb and not found_bio:
                            try:
                                import json as _json
                                found_bio.append(_json.loads(f'"{mb.group(1)}"'))
                            except Exception:
                                pass
                        mp = re.search(r'"is_private"\s*:\s*(true|false)', txt)
                        if mp and not found_private:
                            found_private.append(mp.group(1) == "true")
            except Exception:
                pass

        page.on("response", _on_resp)
        try:
            await page.goto(
                f"https://www.instagram.com/{username}/",
                wait_until="domcontentloaded",
                timeout=25000,
            )
            await asyncio.sleep(3.2)
        finally:
            try:
                page.remove_listener("response", _on_resp)
            except Exception:
                pass

        if any(m in (page.url or "") for m in ("/accounts/login", "/challenge")):
            return {"blocked": True}

        if not found_pk:
            try:
                html = await page.content()
                m = re.search(r'"profilePage_(\d+)"', html) or re.search(r'"user_id"\s*:\s*"(\d+)"', html)
                if m:
                    found_pk.append(m.group(1))
            except Exception:
                pass

        dom_info = await page.evaluate(
            """() => {
                const img = document.querySelector('header img');
                const h = document.querySelector('header section');
                const bodyText = (document.body && document.body.innerText) || '';
                const isPriv = /this account is private|bu hesap gizli/i.test(bodyText);
                return {
                    pic: img && img.src && img.src.startsWith('http') ? img.src : '',
                    headerText: h ? (h.innerText || '') : '',
                    isPriv
                };
            }"""
        )

        pk = found_pk[0] if found_pk else ""
        pic = (dom_info.get("pic") or "").strip() if isinstance(dom_info, dict) else ""
        bio = found_bio[0] if found_bio else ""
        is_private = found_private[0] if found_private else bool(dom_info.get("isPriv")) if isinstance(dom_info, dict) else False

        if not pk and not pic:
            return None
        return {
            "pk": pk,
            "pic": pic,
            "bio": bio,
            "is_private": is_private,
            "blocked": False,
        }

    async def _discover_instagram_with_saved_session(
        self, db: Any, creator_id: str, max_profiles: int
    ) -> tuple[int, int, int]:
        """Kayıtlı Instagram oturumuyla, indekslenmiş hesapların fotoğraf/biyografi ve önerilen (ilgili) hesaplarını zenginleştirir."""
        from app.services.social_sync import is_placeholder_handle

        sess_file = self._valid_session_file(db, "instagram", "sessionid", 1500)
        if not sess_file:
            return 0, 0, 0
        limit = min(max_profiles, 2)
        cands = [
            (p, h)
            for p, h in self._pick_candidates(db, "instagram", limit * 3)
            if p is not None and not is_placeholder_handle(h)
        ][:limit]
        if not cands:
            return 0, 0, 0

        new_profiles = new_conns = avatars = 0
        try:
            browser = await auto_sync_manager._ensure_browser()
            context = await browser.new_context(
                storage_state=str(sess_file),
                viewport={"width": 1280, "height": 800},
                user_agent=USER_AGENT,
            )
            page = await context.new_page()
            try:
                await page.goto("https://www.instagram.com/", wait_until="domcontentloaded", timeout=25000)
                await asyncio.sleep(1.5)
                if any(m in (page.url or "") for m in ("/accounts/login", "/challenge")):
                    self._log("Instagram kayıtlı oturumu yeniden giriş gerektiriyor; keşif durduruldu.", level="warn")
                    return 0, 0, 0
                cookies = await context.cookies("https://www.instagram.com")
                csrf = next((c["value"] for c in cookies if c["name"] == "csrftoken"), "")

                for source_prof, handle in cands:
                    data = await self._fetch_instagram_profile_via_page(page, handle)
                    if not data:
                        continue
                    if data.get("blocked"):
                        self._log("Instagram kayıtlı oturumu yeniden giriş gerektiriyor; keşif durduruldu.", level="warn")
                        return new_profiles, new_conns, avatars
                    self._expanded_keys.add(f"instagram:{handle.lower()}")
                    pic = (data.get("pic") or "").strip()
                    bio = (data.get("bio") or "").strip()
                    if pic and not source_prof.avatar_url:
                        source_prof.avatar_url = pic[:500]
                        avatars += 1
                    city, country = _extract_location_from_bio(bio)
                    if city and not source_prof.city:
                        source_prof.city = city
                    if country and not source_prof.country:
                        source_prof.country = country
                    if bio and not source_prof.job_title:
                        source_prof.job_title = bio.splitlines()[0][:140]
                    langs = _infer_languages(full_name=source_prof.full_name, bio=bio, country=source_prof.country)
                    if langs:
                        source_prof.languages = list(dict.fromkeys((source_prof.languages or []) + langs))
                    db.add(source_prof)
                    db.flush()
                    graph_repo.upsert_node(source_prof)

                    related_users: list[dict[str, Any]] = []
                    pk = data.get("pk") or ""
                    if pk and not data.get("is_private"):
                        fr = await page.evaluate(
                            """async ([pk, csrf]) => {
                                try {
                                    const r = await fetch(`/api/v1/friendships/${pk}/following/?count=15`, {
                                        credentials: 'include',
                                        headers: {
                                            'x-ig-app-id': '936619743392459',
                                            'x-csrftoken': csrf,
                                            'X-Requested-With': 'XMLHttpRequest',
                                            'X-ASBD-ID': '129477',
                                            'Accept': '*/*'
                                        }
                                    });
                                    if (!r.ok) return null;
                                    const d = await r.json();
                                    return (d.users || []).map(u => ({
                                        username: u.username,
                                        full_name: u.full_name,
                                        pic: u.profile_pic_url
                                    }));
                                } catch { return null; }
                            }""",
                            [pk, csrf],
                        )
                        if isinstance(fr, list):
                            related_users = fr
                    data["related"] = related_users

                    for rel in (data.get("related") or [])[:15]:
                        uname = (rel.get("username") or "").strip()
                        if not uname:
                            continue
                        target, is_new = resolve_or_create_profile(
                            db=db,
                            creator_id=creator_id,
                            full_name=(rel.get("full_name") or uname).strip(),
                            social_handles={"instagram": f"https://www.instagram.com/{uname}/"},
                            avatar_url=(rel.get("pic") or None),
                        )
                        if target.id == source_prof.id or target.is_hidden:
                            continue
                        if is_new:
                            new_profiles += 1
                        if rel.get("pic"):
                            avatars += 1
                        conn = _upsert_connection(
                            db=db,
                            source_id=source_prof.id,
                            target_id=target.id,
                            platform="instagram",
                            relationship_type=RelationshipType.FOLLOWER,
                        )
                        graph_repo.upsert_node(target)
                        graph_repo.upsert_edge(conn)
                        new_conns += 1
                    db.commit()
                    self._log(f"Instagram @{handle}: profil zenginleştirildi, {len(data.get('related') or [])} ilgili hesap.")
                    await asyncio.sleep(2.0)
            finally:
                await context.close()
        except Exception as exc:
            db.rollback()
            self._log(f"Instagram kayıtlı oturum keşfi atlandı: {exc}", level="warn")
        return new_profiles, new_conns, avatars

    async def _discover_linkedin_with_saved_session(
        self, db: Any, creator_id: str, max_profiles: int
    ) -> tuple[int, int, int]:
        """Kayıtlı LinkedIn oturumuyla, indekslenmiş hesapların fotoğraf/şirket/unvan/konum bilgilerini zenginleştirir."""
        from app.services.auto_browser_sync import _extract_linkedin_profiles_from_json
        from app.services.social_sync import is_placeholder_handle

        sess_file = self._valid_session_file(db, "linkedin", "li_at", 1500)
        if not sess_file:
            return 0, 0, 0
        limit = min(max_profiles, 2)
        cands = [
            (p, h)
            for p, h in self._pick_candidates(db, "linkedin", limit * 3)
            if p is not None and not is_placeholder_handle(h)
        ][:limit]
        if not cands:
            return 0, 0, 0

        avatars = 0
        try:
            browser = await auto_sync_manager._ensure_browser()
            context = await browser.new_context(
                storage_state=str(sess_file),
                viewport={"width": 1280, "height": 800},
                user_agent=USER_AGENT,
            )
            page = await context.new_page()
            try:
                await page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded", timeout=25000)
                await asyncio.sleep(1.5)
                if any(m in (page.url or "") for m in ("/login", "/checkpoint", "/authwall", "/uas/login")):
                    self._log("LinkedIn kayıtlı oturumu yeniden giriş gerektiriyor; keşif durduruldu.", level="warn")
                    return 0, 0, 0
                cookies = await context.cookies("https://www.linkedin.com")
                csrf = next((c["value"] for c in cookies if c["name"] == "JSESSIONID"), "").strip('"')
                if not csrf:
                    return 0, 0, 0

                for source_prof, handle in cands:
                    data = await page.evaluate(
                        """async ([handle, csrf]) => {
                            try {
                                const r = await fetch(`/voyager/api/identity/dash/profiles?q=memberIdentity&memberIdentity=${encodeURIComponent(handle)}`, {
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
                        [handle, csrf],
                    )
                    if not data:
                        continue
                    self._expanded_keys.add(f"linkedin:{handle.lower()}")
                    found: list[dict[str, Any]] = []
                    _extract_linkedin_profiles_from_json(data, found)
                    if not found:
                        continue
                    best = next((f for f in found if (f.get("handle") or "").lower() == handle.lower()), found[0])
                    if best.get("avatar_url") and not source_prof.avatar_url:
                        source_prof.avatar_url = best["avatar_url"][:500]
                        avatars += 1
                    if best.get("company") and not source_prof.company:
                        source_prof.company = best["company"]
                    if best.get("job_title") and not source_prof.job_title:
                        source_prof.job_title = best["job_title"]
                    if best.get("city") and not source_prof.city:
                        source_prof.city = best["city"]
                    if best.get("country") and not source_prof.country:
                        source_prof.country = best["country"]
                    db.add(source_prof)
                    db.commit()
                    graph_repo.upsert_node(source_prof)
                    self._log(f"LinkedIn {handle}: profil bilgileri zenginleştirildi.")
                    await asyncio.sleep(2.0)
            finally:
                await context.close()
        except Exception as exc:
            db.rollback()
            self._log(f"LinkedIn kayıtlı oturum keşfi atlandı: {exc}", level="warn")
        return 0, 0, avatars

    async def index_unindexed_registered_users(
        self,
        db: Any,
        *,
        target_user_id: str | None = None,
        max_users: int = 5,
    ) -> tuple[int, int, int]:
        """
        Kayıt olmuş ancak henüz sosyal medya hesabından hiç bağlantısı indekslenmemiş
        (veya yeni sosyal hesap eklemiş) üyelerin bağlantılarını ve profil fotoğraflarını
        açık API'ler veya sistemdeki geçerli oturumlar üzerinden otomatik indeksler.
        """
        from sqlalchemy import func
        from app.models.entities import Connection
        from app.services.social_sync import ingest_social_contacts, is_placeholder_handle

        q = db.query(Profile).filter(
            Profile.profile_type == ProfileType.REGISTERED,
            Profile.is_hidden == False,
            Profile.is_admin == False,
        )
        if target_user_id:
            q = q.filter(Profile.id == target_user_id)
        candidates = q.order_by(Profile.created_at.desc()).limit(200).all()

        to_process: list[Profile] = []
        for u in candidates:
            # Sentetik @baglanti.dev demo profillerini dış ağa sorma
            if not target_user_id and (u.email or "").endswith("@baglanti.dev"):
                continue
            handles = {
                k: v
                for k, v in (u.social_handles or {}).items()
                if v and not is_placeholder_handle(str(v))
            }
            if not handles:
                continue
            if target_user_id:
                to_process.append(u)
                continue
            conn_cnt = (
                db.query(func.count(Connection.id))
                .filter((Connection.source_id == u.id) | (Connection.target_id == u.id))
                .scalar()
                or 0
            )
            if conn_cnt == 0:
                to_process.append(u)
            if len(to_process) >= max_users:
                break

        if not to_process:
            return 0, 0, 0

        new_profiles = new_conns = avatars = 0

        for user in to_process:
            handles = dict(user.social_handles or {})
            for plat, raw_h in handles.items():
                if not raw_h or is_placeholder_handle(str(raw_h)):
                    continue
                ch = _clean_handle(plat, str(raw_h))
                if not ch:
                    continue
                rkey = f"{user.id}:{plat}:{ch.lower()}"
                if not target_user_id and rkey in self._reg_indexed_keys:
                    continue

                # 1) Açık API platformları (Bluesky / GitHub / Mastodon)
                if plat in ("bluesky", "github", "mastodon"):
                    try:
                        if plat == "bluesky":
                            contacts = await fetch_bluesky_connections(ch, max_connections=120)
                        elif plat == "github":
                            contacts = await fetch_github_connections(ch, max_connections=120)
                        else:
                            contacts = await fetch_mastodon_connections(ch, max_connections=120)
                        self._reg_indexed_keys.add(rkey)
                        if contacts:
                            res = ingest_social_contacts(
                                db=db,
                                user=user,
                                platform=plat,
                                contacts=contacts,
                                method="auto_register_sync",
                                account_handle=ch,
                                default_relationship=RelationshipType.FRIEND,
                                is_final_batch=True,
                            )
                            new_profiles += res.get("created_shadow_profiles", 0)
                            new_conns += res.get("total_fetched", 0)
                            self._log(
                                f"Kayıtlı üye {user.full_name} ({plat}: {ch}) otomatik indekslendi: {res.get('total_fetched', 0)} bağlantı."
                            )
                    except Exception as exc:
                        self._log(f"Üye {user.full_name} ({plat}) otomatik indeksleme atlandı: {exc}", level="warn")
                    continue

                # 2) Instagram hesabı (kendi geçerli oturumu yoksa sistem oturumuyla kamuya açık bağlantıları çek)
                if plat == "instagram":
                    sess_file = self._valid_session_file(db, "instagram", "sessionid", 1500)
                    if not sess_file:
                        continue
                    try:
                        async with auto_sync_manager._bg_semaphore:
                            browser = await auto_sync_manager._ensure_browser()
                            context = await browser.new_context(
                                storage_state=str(sess_file),
                                viewport={"width": 1280, "height": 800},
                                user_agent=USER_AGENT,
                            )
                            page = await context.new_page()
                            try:
                                info_res = await self._fetch_instagram_profile_via_page(page, ch)
                                if not info_res or info_res.get("blocked"):
                                    continue
                                cookies = await context.cookies("https://www.instagram.com")
                                csrf = next((c["value"] for c in cookies if c["name"] == "csrftoken"), "")
                                self._reg_indexed_keys.add(rkey)

                                # Üyenin kendi profil fotoğrafını ve biyografi sinyallerini tamamla
                                pic = (info_res.get("pic") or "").strip()
                                bio = (info_res.get("bio") or "").strip()
                                if pic and not user.avatar_url:
                                    user.avatar_url = pic[:500]
                                    avatars += 1
                                city, country = _extract_location_from_bio(bio)
                                if city and not user.city:
                                    user.city = city
                                if country and not user.country:
                                    user.country = country
                                if bio and not user.job_title:
                                    user.job_title = bio.splitlines()[0][:140]
                                db.add(user)
                                db.commit()
                                graph_repo.upsert_node(user)

                                collected_ig: list[dict[str, Any]] = []
                                seen_ig: set[str] = set()
                                pk = info_res.get("pk") or ""
                                if pk and not info_res.get("is_private"):
                                    for list_type, rel_t in [
                                        ("following", RelationshipType.FRIEND),
                                        ("followers", RelationshipType.FOLLOWER),
                                    ]:
                                        next_max = ""
                                        for _ in range(3):
                                            qs = f"?count=50&max_id={next_max}" if next_max else "?count=50"
                                            fr = await page.evaluate(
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
                                                        if (!r.ok) return null;
                                                        return await r.json();
                                                    } catch { return null; }
                                                }""",
                                                [f"/api/v1/friendships/{pk}/{list_type}/{qs}", csrf],
                                            )
                                            if not fr or not fr.get("users"):
                                                break
                                            for item_u in fr["users"]:
                                                un = (item_u.get("username") or "").strip()
                                                if not un or un in seen_ig or un.lower() == ch.lower():
                                                    continue
                                                seen_ig.add(un)
                                                collected_ig.append(
                                                    {
                                                        "full_name": (item_u.get("full_name") or un).strip(),
                                                        "handle": un,
                                                        "profile_url": f"https://www.instagram.com/{un}/",
                                                        "avatar_url": (item_u.get("profile_pic_url") or "").strip() or None,
                                                        "relationship_type": rel_t,
                                                    }
                                                )
                                            next_max = str(fr.get("next_max_id") or "")
                                            if not next_max:
                                                break
                                            await asyncio.sleep(0.8)

                                if not collected_ig:
                                    for rel_u in (info_res.get("related") or [])[:20]:
                                        un = (rel_u.get("username") or "").strip()
                                        if not un or un in seen_ig or un.lower() == ch.lower():
                                            continue
                                        seen_ig.add(un)
                                        collected_ig.append(
                                            {
                                                "full_name": (rel_u.get("full_name") or un).strip(),
                                                "handle": un,
                                                "profile_url": f"https://www.instagram.com/{un}/",
                                                "avatar_url": (rel_u.get("pic") or "").strip() or None,
                                                "relationship_type": RelationshipType.FOLLOWER,
                                            }
                                        )

                                if collected_ig:
                                    res = ingest_social_contacts(
                                        db=db,
                                        user=user,
                                        platform="instagram",
                                        contacts=collected_ig,
                                        method="auto_discovery",
                                        account_handle=ch,
                                        default_relationship=RelationshipType.FRIEND,
                                        is_final_batch=True,
                                    )
                                    new_profiles += res.get("created_shadow_profiles", 0)
                                    new_conns += res.get("total_fetched", 0)
                                    avatars += sum(1 for c in collected_ig if c.get("avatar_url"))
                                    self._log(
                                        f"Kayıtlı üye {user.full_name} (Instagram @{ch}) otomatik indekslendi: {res.get('total_fetched', 0)} bağlantı."
                                    )
                                elif info_res.get("is_private"):
                                    self._log(
                                        f"Üye {user.full_name} (Instagram @{ch}) gizli hesap olduğu için yalnızca profil fotoğrafı güncellendi."
                                    )
                            finally:
                                await context.close()
                    except Exception as exc:
                        db.rollback()
                        self._log(f"Üye {user.full_name} (Instagram @{ch}) indeksleme atlandı: {exc}", level="warn")
                    continue

                # 3) LinkedIn profil zenginleştirme
                if plat == "linkedin":
                    sess_file = self._valid_session_file(db, "linkedin", "li_at", 1500)
                    if not sess_file:
                        continue
                    try:
                        from app.services.auto_browser_sync import _extract_linkedin_profiles_from_json

                        async with auto_sync_manager._bg_semaphore:
                            browser = await auto_sync_manager._ensure_browser()
                            context = await browser.new_context(
                                storage_state=str(sess_file),
                                viewport={"width": 1280, "height": 800},
                                user_agent=USER_AGENT,
                            )
                            page = await context.new_page()
                            try:
                                await page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded", timeout=25000)
                                await asyncio.sleep(1.2)
                                if any(m in (page.url or "") for m in ("/login", "/checkpoint", "/authwall")):
                                    continue
                                cookies = await context.cookies("https://www.linkedin.com")
                                csrf = next((c["value"] for c in cookies if c["name"] == "JSESSIONID"), "").strip('"')
                                if not csrf:
                                    continue
                                data = await page.evaluate(
                                    """async ([handle, csrf]) => {
                                        try {
                                            const r = await fetch(`/voyager/api/identity/dash/profiles?q=memberIdentity&memberIdentity=${encodeURIComponent(handle)}`, {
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
                                    [ch, csrf],
                                )
                                if data:
                                    self._reg_indexed_keys.add(rkey)
                                    found: list[dict[str, Any]] = []
                                    _extract_linkedin_profiles_from_json(data, found)
                                    if found:
                                        best = next((f for f in found if (f.get("handle") or "").lower() == ch.lower()), found[0])
                                        if best.get("avatar_url") and not user.avatar_url:
                                            user.avatar_url = best["avatar_url"][:500]
                                            avatars += 1
                                        if best.get("company") and not user.company:
                                            user.company = best["company"]
                                        if best.get("job_title") and not user.job_title:
                                            user.job_title = best["job_title"]
                                        if best.get("city") and not user.city:
                                            user.city = best["city"]
                                        if best.get("country") and not user.country:
                                            user.country = best["country"]
                                        db.add(user)
                                        db.commit()
                                        graph_repo.upsert_node(user)
                                        self._log(f"Kayıtlı üye {user.full_name} (LinkedIn {ch}) profili zenginleştirildi.")
                            finally:
                                await context.close()
                    except Exception as exc:
                        db.rollback()
                        self._log(f"Üye {user.full_name} (LinkedIn {ch}) zenginleştirme atlandı: {exc}", level="warn")

        return new_profiles, new_conns, avatars

    async def index_single_registered_user(self, user_id: str) -> None:
        """Yeni kayıt olan veya sosyal hesabını güncelleyen tek bir kullanıcı için arka planda indeksleme başlatır."""
        db = SessionLocal()
        try:
            await self.index_unindexed_registered_users(db, target_user_id=user_id, max_users=1)
        except Exception as exc:
            self._log(f"Yeni üye otomatik indeksleme hatası: {exc}", level="warn")
        finally:
            db.close()

    async def run_once(
        self,
        *,
        platforms: list[str] | None = None,
        seed_handles: dict[str, list[str]] | None = None,
        max_profiles_per_platform: int | None = None,
        search_query: str | None = None,
    ) -> dict[str, Any]:
        if self._run_lock.locked():
            return {"status": "already_running", **self.get_status()}

        async with self._run_lock:
            self.running = True
            self.stop_requested = False
            started_at = datetime.now(timezone.utc)
            active_platforms = platforms if platforms is not None else list(self.platforms_enabled)
            batch_limit = max_profiles_per_platform or self.max_profiles_per_platform
            extra = seed_handles or {}

            run_profiles = 0
            run_conns = 0
            run_avatars = 0
            run_merged = 0

            db = SessionLocal()
            try:
                creator_id = self._get_system_creator_id(db)
                if not creator_id:
                    self._log("Sistem yöneticisi profili bulunamadı; keşif atlandı.", level="warn")
                else:
                    # 0) Henüz bağlantısı indekslenmemiş kayıtlı üyelerin sosyal hesaplarını otomatik indeksle
                    if not self.stop_requested:
                        self.current_task = "Kayıtlı üyelerin eksik sosyal ağları kontrol ediliyor..."
                        up, uc, ua = await self.index_unindexed_registered_users(db, max_users=5)
                        run_profiles += up
                        run_conns += uc
                        run_avatars += ua

                    if not self.stop_requested and "bluesky" in active_platforms:
                        p, c, a = await self._discover_bluesky(
                            db, creator_id, batch_limit, extra.get("bluesky"), search_query=search_query
                        )
                        run_profiles += p
                        run_conns += c
                        run_avatars += a

                    if not self.stop_requested and "mastodon" in active_platforms:
                        p, c, a = await self._discover_mastodon(
                            db, creator_id, batch_limit, extra.get("mastodon"), search_query=search_query
                        )
                        run_profiles += p
                        run_conns += c
                        run_avatars += a

                    if not self.stop_requested and "github" in active_platforms:
                        p, c, a = await self._discover_github(
                            db, creator_id, batch_limit, extra.get("github"), search_query=search_query
                        )
                        run_profiles += p
                        run_conns += c
                        run_avatars += a

                    if not self.stop_requested and "devto" in active_platforms:
                        p, c, a = await self._discover_devto(
                            db, creator_id, batch_limit
                        )
                        run_profiles += p
                        run_conns += c
                        run_avatars += a

                    if not self.stop_requested and "x_saved" in active_platforms:
                        self.current_platform = "x_saved"
                        self.current_task = "X (kayıtlı oturum) 2. derece tarama..."
                        async with auto_sync_manager._bg_semaphore:
                            p, c, a = await self._discover_x_with_saved_session(
                                db, creator_id, batch_limit
                            )
                        run_profiles += p
                        run_conns += c
                        run_avatars += a

                    if not self.stop_requested and "instagram_saved" in active_platforms:
                        self.current_platform = "instagram_saved"
                        self.current_task = "Instagram (kayıtlı oturum) 2. derece tarama..."
                        async with auto_sync_manager._bg_semaphore:
                            p, c, a = await self._discover_instagram_with_saved_session(
                                db, creator_id, batch_limit
                            )
                        run_profiles += p
                        run_conns += c
                        run_avatars += a

                    if not self.stop_requested and "linkedin_saved" in active_platforms:
                        self.current_platform = "linkedin_saved"
                        self.current_task = "LinkedIn (kayıtlı oturum) profil zenginleştirme..."
                        async with auto_sync_manager._bg_semaphore:
                            p, c, a = await self._discover_linkedin_with_saved_session(
                                db, creator_id, batch_limit
                            )
                        run_profiles += p
                        run_conns += c
                        run_avatars += a

                    # 8) Aynı isim-soyisim + ülke + şehir + dil eşleşmelerini otomatik birleştir
                    # Ana asyncio event loop'u dondurmamak için iş parçacığında çalıştırılır
                    if self.auto_merge_enabled and not self.stop_requested:
                        self.current_platform = "entity_resolution"
                        self.current_task = "Aynı kişiler (İsim + Ülke + Şehir + Dil) otomatik eşleştiriliyor..."

                        def _run_merge_and_rebuild() -> dict[str, Any]:
                            merge_db = SessionLocal()
                            try:
                                res = auto_merge_matching_profiles(merge_db)
                                if res.get("merged_count", 0) > 0:
                                    graph_repo.rebuild_from_session(merge_db)
                                return res
                            finally:
                                merge_db.close()

                        merge_res = await asyncio.to_thread(_run_merge_and_rebuild)
                        run_merged = merge_res.get("merged_count", 0)
                        if run_merged > 0:
                            for m_item in merge_res.get("merges", []):
                                self._record_discovery_item(
                                    full_name=m_item["primary_name"],
                                    platform=", ".join(m_item.get("platforms") or []),
                                    is_new=False,
                                    is_merged=True,
                                    reason=m_item.get("reason"),
                                )
                            self._log(
                                f"Otomatik eşleştirme: {run_merged} mükerrer profil tek kişide birleştirildi."
                            )

                try:
                    from app.api.admin import _invalidate_admin_cache
                    _invalidate_admin_cache()
                except Exception:
                    pass
            finally:
                db.close()
                was_stopped = self.stop_requested
                self.running = False
                self.stop_requested = False
                self.current_platform = None
                self.current_query = None
                self.current_task = (
                    "Yönetici tarafından durduruldu"
                    if was_stopped
                    else ("Beklemede (otomatik taramaya hazır)" if self.enabled else "Duraklatıldı")
                )

            self.total_runs += 1
            self.last_run_at = started_at.isoformat()
            self.total_profiles_discovered += run_profiles
            self.total_connections_discovered += run_conns
            self.total_avatars_enriched += run_avatars
            self.total_auto_merged += run_merged
            self.last_run_summary = {
                "timestamp": self.last_run_at,
                "platforms": active_platforms,
                "new_profiles": run_profiles,
                "new_connections": run_conns,
                "avatars_enriched": run_avatars,
                "auto_merged": run_merged,
                "stopped_early": was_stopped,
            }
            self._log(
                f"Keşif turu #{self.total_runs} tamamlandı: +{run_profiles} profil, +{run_conns} bağlantı, {run_avatars} fotoğraf, {run_merged} oto-birleştirme."
            )
            return {"status": "stopped" if was_stopped else "completed", "summary": self.last_run_summary, **self.get_status()}


discovery_engine = AutonomousDiscoveryEngine()
