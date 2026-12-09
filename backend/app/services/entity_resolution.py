import re
import unicodedata
from typing import Any, Optional
from sqlalchemy.orm import Session

from app.core.security import hash_email
from app.models.entities import (
    AnalyticsEvent,
    ConnectedAccount,
    Connection,
    IntroRequest,
    Profile,
    ProfileType,
    SyncJob,
    UserReport,
)
from app.models.schemas import ShadowCandidate


def _normalize_text(val: Optional[str]) -> str:
    if not val:
        return ""
    val = val.strip().replace("İ", "i").replace("I", "i").lower()
    # Türkçe karakter normalizasyonu
    tr_map = str.maketrans("çğıöşüâîû", "cgiosuaiu")
    val = val.translate(tr_map)
    val = unicodedata.normalize("NFKD", val).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"\s+", " ", val).strip()


_COUNTRY_ALIASES: dict[str, str] = {
    "tr": "turkiye",
    "turkey": "turkiye",
    "turkiye": "turkiye",
    "republic of turkey": "turkiye",
    "us": "abd",
    "usa": "abd",
    "u.s.": "abd",
    "u.s.a.": "abd",
    "united states": "abd",
    "united states of america": "abd",
    "america": "abd",
    "abd": "abd",
    "de": "almanya",
    "germany": "almanya",
    "deutschland": "almanya",
    "almanya": "almanya",
    "ch": "isvicre",
    "switzerland": "isvicre",
    "schweiz": "isvicre",
    "suisse": "isvicre",
    "svizzera": "isvicre",
    "isvicre": "isvicre",
    "uk": "ingiltere",
    "u.k.": "ingiltere",
    "united kingdom": "ingiltere",
    "great britain": "ingiltere",
    "england": "ingiltere",
    "ingiltere": "ingiltere",
    "fr": "fransa",
    "france": "fransa",
    "fransa": "fransa",
    "it": "italya",
    "italy": "italya",
    "italia": "italya",
    "italya": "italya",
    "es": "ispanya",
    "spain": "ispanya",
    "espana": "ispanya",
    "ispanya": "ispanya",
    "nl": "hollanda",
    "netherlands": "hollanda",
    "the netherlands": "hollanda",
    "holland": "hollanda",
    "hollanda": "hollanda",
    "ca": "kanada",
    "canada": "kanada",
    "kanada": "kanada",
    "jp": "japonya",
    "japan": "japonya",
    "nihon": "japonya",
    "japonya": "japonya",
    "ae": "bae",
    "uae": "bae",
    "united arab emirates": "bae",
    "bae": "bae",
    "se": "isvec",
    "sweden": "isvec",
    "sverige": "isvec",
    "isvec": "isvec",
    "ru": "rusya",
    "russia": "rusya",
    "russian federation": "rusya",
    "rusya": "rusya",
    "br": "brezilya",
    "brazil": "brezilya",
    "brasil": "brezilya",
    "brezilya": "brezilya",
    "kr": "guney kore",
    "south korea": "guney kore",
    "republic of korea": "guney kore",
    "guney kore": "guney kore",
    "au": "avustralya",
    "australia": "avustralya",
    "avustralya": "avustralya",
    "in": "hindistan",
    "india": "hindistan",
    "hindistan": "hindistan",
    "at": "avusturya",
    "austria": "avusturya",
    "osterreich": "avusturya",
    "avusturya": "avusturya",
    "pl": "polonya",
    "poland": "polonya",
    "polska": "polonya",
    "polonya": "polonya",
    "sg": "singapur",
    "singapore": "singapur",
    "singapur": "singapur",
    "eg": "misir",
    "egypt": "misir",
    "misir": "misir",
}

_CITY_ALIASES: dict[str, str] = {
    "istanbul": "istanbul",
    "constantinople": "istanbul",
    "zurich": "zurih",
    "zurih": "zurih",
    "munich": "munih",
    "munchen": "munih",
    "munih": "munih",
    "london": "londra",
    "londra": "londra",
    "rome": "roma",
    "roma": "roma",
    "vienna": "viyana",
    "wien": "viyana",
    "viyana": "viyana",
    "brussels": "bruksel",
    "bruxelles": "bruksel",
    "bruksel": "bruksel",
    "geneva": "cenevre",
    "geneve": "cenevre",
    "cenevre": "cenevre",
    "moscow": "moskova",
    "moskva": "moskova",
    "moskova": "moskova",
    "cairo": "kahire",
    "kahire": "kahire",
    "athens": "atina",
    "atina": "atina",
    "warsaw": "varsova",
    "warszawa": "varsova",
    "varsova": "varsova",
    "cologne": "koln",
    "koln": "koln",
    "frankfurt am main": "frankfurt",
    "new york city": "new york",
    "nyc": "new york",
    "sf": "san francisco",
    "la": "los angeles",
}

_LANGUAGE_ALIASES: dict[str, str] = {
    "tr": "turkce",
    "tur": "turkce",
    "turkish": "turkce",
    "turkce": "turkce",
    "en": "ingilizce",
    "eng": "ingilizce",
    "english": "ingilizce",
    "ingilizce": "ingilizce",
    "de": "almanca",
    "deu": "almanca",
    "ger": "almanca",
    "german": "almanca",
    "deutsch": "almanca",
    "almanca": "almanca",
    "fr": "fransizca",
    "fra": "fransizca",
    "french": "fransizca",
    "francais": "fransizca",
    "fransizca": "fransizca",
    "es": "ispanyolca",
    "spa": "ispanyolca",
    "spanish": "ispanyolca",
    "espanol": "ispanyolca",
    "ispanyolca": "ispanyolca",
    "it": "italyanca",
    "ita": "italyanca",
    "italian": "italyanca",
    "italiano": "italyanca",
    "italyanca": "italyanca",
    "ar": "arapca",
    "ara": "arapca",
    "arabic": "arapca",
    "arapca": "arapca",
    "ru": "rusca",
    "rus": "rusca",
    "russian": "rusca",
    "rusca": "rusca",
    "ku": "kurtce",
    "kur": "kurtce",
    "kurdish": "kurtce",
    "kurdi": "kurtce",
    "kurtce": "kurtce",
    "nl": "hollandaca",
    "nld": "hollandaca",
    "dutch": "hollandaca",
    "nederlands": "hollandaca",
    "hollandaca": "hollandaca",
    "sv": "isvecce",
    "swe": "isvecce",
    "swedish": "isvecce",
    "svenska": "isvecce",
    "isvecce": "isvecce",
    "ja": "japonca",
    "jpn": "japonca",
    "japanese": "japonca",
    "japonca": "japonca",
    "zh": "cince",
    "zho": "cince",
    "chinese": "cince",
    "cince": "cince",
    "pt": "portekizce",
    "por": "portekizce",
    "portuguese": "portekizce",
    "portekizce": "portekizce",
    "ko": "korece",
    "kor": "korece",
    "korean": "korece",
    "korece": "korece",
    "pl": "lehce",
    "polish": "lehce",
    "lehce": "lehce",
}


def _normalize_country(val: Optional[str]) -> str:
    n = _normalize_text(val)
    if not n:
        return ""
    return _COUNTRY_ALIASES.get(n, n)


def _normalize_city(val: Optional[str]) -> str:
    n = _normalize_text(val)
    if not n:
        return ""
    return _CITY_ALIASES.get(n, n)


def _normalize_languages_set(langs: Optional[list[str]]) -> set[str]:
    out: set[str] = set()
    for item in langs or []:
        for part in str(item or "").split("/"):
            n = _normalize_text(part)
            if not n:
                continue
            out.add(_LANGUAGE_ALIASES.get(n, n))
    return out


def _normalize_handle(val: Optional[str]) -> str:
    if not val:
        return ""
    s = val.strip().lower()
    # URL'den kullanıcı adını çıkar
    s = re.sub(r"^https?://(www\.)?", "", s)
    s = s.rstrip("/")
    for prefix in [
        "linkedin.com/in/",
        "instagram.com/",
        "facebook.com/",
        "x.com/",
        "twitter.com/",
        "bsky.app/profile/",
        "github.com/",
    ]:
        if s.startswith(prefix):
            s = s[len(prefix):]
    return s.lstrip("@").split("?")[0].strip()


def compute_entity_match_score(
    candidate: Profile,
    full_name: str,
    email: Optional[str] = None,
    social_handles: Optional[dict[str, Any]] = None,
    city: Optional[str] = None,
    country: Optional[str] = None,
    company: Optional[str] = None,
    university: Optional[str] = None,
    languages: Optional[list[str]] = None,
) -> tuple[float, list[str]]:
    score = 0.0
    reasons: list[str] = []

    if email and candidate.email_hash and hash_email(email) == candidate.email_hash:
        score += 60.0
        reasons.append("E-posta eşleşmesi")

    incoming_handles = social_handles or {}
    cand_handles = candidate.social_handles or {}
    for platform in ["linkedin", "instagram", "facebook", "x", "bluesky", "github", "mastodon", "devto"]:
        h1 = _normalize_handle(incoming_handles.get(platform))
        h2 = _normalize_handle(cand_handles.get(platform))
        if h1 and h2 and h1 == h2:
            score += 50.0
            reasons.append(f"{platform.capitalize()} kullanıcı adı eşleşmesi (@{h1})")

    n1 = _normalize_text(full_name)
    n2 = _normalize_text(candidate.full_name)
    exact_full_name = False
    if n1 and n2:
        if n1 == n2:
            score += 30.0
            exact_full_name = len(n1.split()) >= 2 or len(n1) >= 4
            reasons.append("Ad-soyad tam eşleşmesi")
        else:
            t1 = set(n1.split())
            t2 = set(n2.split())
            if t1 and t2 and len(t1 & t2) >= 2:
                score += 18.0
                reasons.append("Ad-soyad kısmi eşleşmesi")

    c1 = _normalize_city(city)
    c2 = _normalize_city(candidate.city)
    city_matched = bool(c1 and c2 and c1 == c2)
    if city_matched:
        score += 12.0
        reasons.append(f"Şehir eşleşmesi ({candidate.city})")

    ctry1 = _normalize_country(country)
    ctry2 = _normalize_country(candidate.country)
    country_matched = bool(ctry1 and ctry2 and ctry1 == ctry2)
    if country_matched:
        score += 8.0
        reasons.append(f"Ülke eşleşmesi ({candidate.country})")

    l1 = _normalize_languages_set(languages)
    l2 = _normalize_languages_set(candidate.languages)
    shared_langs = l1 & l2
    lang_matched = bool(shared_langs)
    if lang_matched:
        score += 12.0
        reasons.append("Ortak konuşulan dil eşleşmesi")

    # İsim-soyisim + ülke + şehir + dil aynıysa farklı hesaplardan gelse bile kesin tek kişi say
    if exact_full_name and len(n1.split()) >= 2 and city_matched and country_matched and lang_matched:
        score = max(score, 75.0)
        reasons.append("Ad-soyad + ülke + şehir + dil tam eşleşmesi")

    if company and candidate.company and _normalize_text(company) == _normalize_text(candidate.company):
        score += 15.0
        reasons.append(f"Şirket eşleşmesi ({candidate.company})")

    if university and candidate.university and _normalize_text(university) == _normalize_text(candidate.university):
        score += 15.0
        reasons.append(f"Üniversite eşleşmesi ({candidate.university})")

    return min(100.0, score), reasons


def find_shadow_candidates_for_registration(
    db: Session,
    full_name: str,
    email: str,
    social_handles: dict[str, Any],
    city: Optional[str] = None,
    country: Optional[str] = None,
    company: Optional[str] = None,
    university: Optional[str] = None,
) -> list[ShadowCandidate]:
    from sqlalchemy import String, cast, or_

    filters = []
    if email:
        filters.append(Profile.email_hash == hash_email(email))
    for _, hval in (social_handles or {}).items():
        nh = _normalize_handle(hval)
        if nh and len(nh) >= 2:
            filters.append(cast(Profile.social_handles, String).ilike(f"%{nh}%"))
    clean_name = (full_name or "").strip()
    if clean_name:
        filters.append(Profile.full_name.ilike(clean_name))
        for tok in [t for t in clean_name.split() if len(t) >= 3][:3]:
            filters.append(Profile.full_name.ilike(f"%{tok}%"))

    if not filters:
        return []

    shadows = (
        db.query(Profile)
        .filter(Profile.profile_type == ProfileType.SHADOW, or_(*filters))
        .limit(200)
        .all()
    )
    candidates: list[ShadowCandidate] = []

    for s in shadows:
        score, reasons = compute_entity_match_score(
            s,
            full_name=full_name,
            email=email,
            social_handles=social_handles,
            city=city,
            country=country,
            company=company,
            university=university,
        )
        # Sadece ad-soyad yetmez; en az 45 puan (ad+şehir/şirket veya sosyal hesap) gerekir
        if score >= 45.0:
            # Bu gölge profili kimler listesinde barındırıyor?
            conns = (
                db.query(Connection)
                .filter((Connection.target_id == s.id) | (Connection.source_id == s.id))
                .all()
            )
            lister_ids = set()
            for c in conns:
                other_id = c.source_id if c.target_id == s.id else c.target_id
                lister_ids.add(other_id)
            listers = db.query(Profile).filter(Profile.id.in_(list(lister_ids))).all() if lister_ids else []
            listed_by = [p.full_name for p in listers[:5]]

            candidates.append(
                ShadowCandidate(
                    shadow_id=s.id,
                    full_name=s.full_name,
                    match_score=score,
                    match_reasons=reasons,
                    listed_by=listed_by,
                    city=s.city,
                    company=s.company,
                    social_handles=s.social_handles or {},
                )
            )

    candidates.sort(key=lambda x: x.match_score, reverse=True)
    return candidates[:5]


def resolve_or_create_profile(
    db: Session,
    creator_id: str,
    full_name: str,
    email: Optional[str] = None,
    social_handles: Optional[dict[str, Any]] = None,
    city: Optional[str] = None,
    country: Optional[str] = None,
    sector: Optional[str] = None,
    company: Optional[str] = None,
    job_title: Optional[str] = None,
    university: Optional[str] = None,
    languages: Optional[list[str]] = None,
    avatar_url: Optional[str] = None,
) -> tuple[Profile, bool]:
    """
    Çoklu sinyalli kimlik eşleştirme ile mevcut profili bulur veya yeni SHADOW profil oluşturur.
    SQLite/SQL düzeyinde aday daraltma (email_hash / sosyal hesap / ad token) ile O(N) tam tarama yerine
    yalnızca 55+ puan alabilecek adayları puanlar.
    Dönüş: (Profile, is_newly_created)
    """
    from sqlalchemy import String, cast, or_

    filters = []
    if email:
        filters.append(Profile.email_hash == hash_email(email))
        filters.append(Profile.email == email.strip().lower())

    for _, hval in (social_handles or {}).items():
        nh = _normalize_handle(hval)
        if nh and len(nh) >= 2:
            filters.append(cast(Profile.social_handles, String).ilike(f"%{nh}%"))

    clean_name = (full_name or "").strip()
    if clean_name:
        filters.append(Profile.full_name.ilike(clean_name))
        norm_clean = _normalize_text(clean_name)
        if norm_clean and norm_clean != clean_name.lower():
            filters.append(Profile.full_name.ilike(norm_clean))
        name_tokens = [tok for tok in clean_name.split() if len(tok) >= 3]
        for tok in name_tokens[:3]:
            filters.append(Profile.full_name.ilike(f"%{tok}%"))
            ntok = _normalize_text(tok)
            if ntok and ntok != tok.lower():
                filters.append(Profile.full_name.ilike(f"%{ntok}%"))

    if filters:
        candidate_profiles = (
            db.query(Profile)
            .filter(Profile.id != creator_id, or_(*filters))
            .limit(250)
            .all()
        )
    else:
        candidate_profiles = []

    best_match: Optional[Profile] = None
    best_score = 0.0

    for p in candidate_profiles:
        if p.id == creator_id:
            continue
        score, _ = compute_entity_match_score(
            p,
            full_name=full_name,
            email=email,
            social_handles=social_handles,
            city=city,
            country=country,
            company=company,
            university=university,
            languages=languages,
        )
        if score > best_score:
            best_score = score
            best_match = p

    if best_match is not None and best_score >= 55.0:
        # Mevcut profile eksik sinyalleri tamamla
        merged_handles = dict(best_match.social_handles or {})
        for k, v in (social_handles or {}).items():
            if v and not merged_handles.get(k):
                merged_handles[k] = v
        best_match.social_handles = merged_handles
        if not best_match.city and city:
            best_match.city = city
        if not best_match.country and country:
            best_match.country = country
        if not best_match.sector and sector:
            best_match.sector = sector
        if not best_match.company and company:
            best_match.company = company
        if not best_match.job_title and job_title:
            best_match.job_title = job_title
        if not best_match.university and university:
            best_match.university = university
        if languages:
            best_match.languages = list(dict.fromkeys((best_match.languages or []) + [l for l in languages if l]))
        if not best_match.avatar_url and avatar_url:
            best_match.avatar_url = avatar_url[:500]
        db.add(best_match)
        db.flush()
        return best_match, False

    new_profile = Profile(
        full_name=full_name.strip(),
        email=None,
        email_hash=hash_email(email) if email else None,
        profile_type=ProfileType.SHADOW,
        is_verified=False,
        social_handles={k: v for k, v in (social_handles or {}).items() if v},
        languages=list(dict.fromkeys([l for l in (languages or []) if l])),
        city=city,
        country=country,
        sector=sector,
        company=company,
        job_title=job_title,
        university=university,
        avatar_url=avatar_url[:500] if avatar_url else None,
        created_by_id=creator_id,
    )
    db.add(new_profile)
    db.flush()
    return new_profile, True


def find_registered_merge_candidates(
    db: Session,
    full_name: str,
    social_handles: Optional[dict[str, Any]] = None,
    city: Optional[str] = None,
    country: Optional[str] = None,
    company: Optional[str] = None,
    exclude_user_id: Optional[str] = None,
) -> list[dict[str, Any]]:
    """
    Farklı bir sosyal medya hesabıyla giriş yapan kişinin adını/sinyallerini
    sistemdeki mevcut REGISTERED kullanıcılarla karşılaştırır.
    """
    n_in = _normalize_text(full_name)
    if not n_in:
        return []

    registered = (
        db.query(Profile)
        .filter(Profile.profile_type == ProfileType.REGISTERED, Profile.is_hidden == False)
        .all()
    )
    candidates: list[dict[str, Any]] = []
    for p in registered:
        if exclude_user_id and p.id == exclude_user_id:
            continue
        score, reasons = compute_entity_match_score(
            p,
            full_name=full_name,
            social_handles=social_handles,
            city=city,
            country=country,
            company=company,
        )
        n_p = _normalize_text(p.full_name)
        t_in = set(n_in.split())
        t_p = set(n_p.split())
        same_name = n_in == n_p or (len(t_in) >= 2 and len(t_in & t_p) >= 2)
        if same_name or score >= 35.0:
            conn_count = (
                db.query(Connection)
                .filter((Connection.source_id == p.id) | (Connection.target_id == p.id))
                .count()
            )
            candidates.append(
                {
                    "user_id": p.id,
                    "full_name": p.full_name,
                    "city": p.city,
                    "country": p.country,
                    "company": p.company,
                    "job_title": p.job_title,
                    "social_handles": p.social_handles or {},
                    "connections_count": conn_count,
                    "match_score": round(score, 1),
                    "match_reasons": reasons or ["Aynı isim eşleşmesi"],
                }
            )

    candidates.sort(key=lambda x: x["match_score"], reverse=True)
    return candidates[:5]


def merge_profiles_lossless(db: Session, primary_user: Profile, secondary_id: str) -> bool:
    """
    İkincil bir profili (SHADOW veya REGISTERED) tüm bağlantıları, sosyal hesapları,
    tanıştırma talepleri ve geçmişiyle birlikte veri kaybı olmadan primary_user hesabına birleştirir.
    """
    secondary = db.query(Profile).filter(Profile.id == secondary_id).first()
    if not secondary or secondary.id == primary_user.id:
        return False

    # 1) Sosyal hesaplar ve doğrulama rozetlerini birleştir
    merged_handles = dict(secondary.social_handles or {})
    merged_handles.update({k: v for k, v in (primary_user.social_handles or {}).items() if v})
    primary_user.social_handles = merged_handles

    badges = list(dict.fromkeys((primary_user.verification_badges or []) + (secondary.verification_badges or [])))
    primary_user.verification_badges = badges
    primary_user.languages = list(dict.fromkeys((primary_user.languages or []) + (secondary.languages or [])))

    if not primary_user.email and secondary.email:
        e = secondary.email
        secondary.email = None
        db.flush()
        primary_user.email = e
        primary_user.email_hash = secondary.email_hash
    if not primary_user.city and secondary.city:
        primary_user.city = secondary.city
    if not primary_user.country and secondary.country:
        primary_user.country = secondary.country
    if not primary_user.company and secondary.company:
        primary_user.company = secondary.company
    if not primary_user.job_title and secondary.job_title:
        primary_user.job_title = secondary.job_title
    if not primary_user.university and secondary.university:
        primary_user.university = secondary.university
    if not primary_user.sector and secondary.sector:
        primary_user.sector = secondary.sector

    # 2) Tüm bağlantıları veri kaybı olmadan aktar
    conns = (
        db.query(Connection)
        .filter((Connection.source_id == secondary.id) | (Connection.target_id == secondary.id))
        .all()
    )
    for c in conns:
        other_id = c.target_id if c.source_id == secondary.id else c.source_id
        if other_id == primary_user.id:
            db.delete(c)
            continue
        existing = (
            db.query(Connection)
            .filter(
                ((Connection.source_id == primary_user.id) & (Connection.target_id == other_id))
                | ((Connection.source_id == other_id) & (Connection.target_id == primary_user.id))
            )
            .first()
        )
        if existing:
            existing.platforms = list(dict.fromkeys((existing.platforms or []) + (c.platforms or [])))
            if c.base_strength > existing.base_strength:
                existing.base_strength = c.base_strength
                existing.relationship_type = c.relationship_type
            db.add(existing)
            db.delete(c)
        else:
            if c.source_id == secondary.id:
                c.source_id = primary_user.id
            else:
                c.target_id = primary_user.id
            db.add(c)

    # 3) Bağlı sosyal hesapları (ConnectedAccount) aktar
    sec_accounts = db.query(ConnectedAccount).filter(ConnectedAccount.user_id == secondary.id).all()
    for acc in sec_accounts:
        has_plat = (
            db.query(ConnectedAccount)
            .filter(ConnectedAccount.user_id == primary_user.id, ConnectedAccount.platform == acc.platform)
            .first()
        )
        if has_plat:
            db.delete(acc)
        else:
            acc.user_id = primary_user.id
            db.add(acc)

    # 4) Tanıştırma talepleri, senkronizasyon işleri ve olayları aktar
    db.query(IntroRequest).filter(IntroRequest.requester_id == secondary.id).update(
        {IntroRequest.requester_id: primary_user.id}, synchronize_session=False
    )
    db.query(IntroRequest).filter(IntroRequest.target_id == secondary.id).update(
        {IntroRequest.target_id: primary_user.id}, synchronize_session=False
    )
    db.query(IntroRequest).filter(IntroRequest.current_approver_id == secondary.id).update(
        {IntroRequest.current_approver_id: primary_user.id}, synchronize_session=False
    )
    db.query(SyncJob).filter(SyncJob.user_id == secondary.id).update(
        {SyncJob.user_id: primary_user.id}, synchronize_session=False
    )
    db.query(AnalyticsEvent).filter(AnalyticsEvent.user_id == secondary.id).update(
        {AnalyticsEvent.user_id: primary_user.id}, synchronize_session=False
    )
    db.query(UserReport).filter(UserReport.reporter_id == secondary.id).update(
        {UserReport.reporter_id: primary_user.id}, synchronize_session=False
    )
    db.query(UserReport).filter(UserReport.reported_user_id == secondary.id).update(
        {UserReport.reported_user_id: primary_user.id}, synchronize_session=False
    )

    db.add(primary_user)
    db.flush()
    db.delete(secondary)
    db.flush()
    return True


def claim_shadow_profile(db: Session, registered_user: Profile, shadow_id: str) -> bool:
    shadow = (
        db.query(Profile)
        .filter(Profile.id == shadow_id, Profile.profile_type == ProfileType.SHADOW)
        .first()
    )
    if not shadow:
        return False
    return merge_profiles_lossless(db, registered_user, shadow.id)


def _profiles_should_auto_merge(p1: Profile, p2: Profile) -> tuple[bool, str]:
    """
    Farklı hesaplardan indekslenen iki profilin otomatik olarak tek kişi altında
    birleştirilip birleştirilmeyeceğini belirler:
      1) İsim-soyisim (en az ad+soyad) + yaşadığı ülke + yaşadığı şehir + konuştuğu dil aynıysa -> EŞLEŞTİR
      2) Aynı e-posta hash veya aynı sosyal medya kullanıcı adına sahipse -> EŞLEŞTİR
    """
    if p1.email_hash and p2.email_hash and p1.email_hash == p2.email_hash:
        return True, "Aynı e-posta hash"

    h1 = p1.social_handles or {}
    h2 = p2.social_handles or {}
    for plat in ["linkedin", "instagram", "facebook", "x", "bluesky", "github", "mastodon", "devto"]:
        v1 = _normalize_handle(h1.get(plat))
        v2 = _normalize_handle(h2.get(plat))
        if v1 and v2 and v1 == v2:
            return True, f"Aynı {plat} hesabı (@{v1})"

    n1 = _normalize_text(p1.full_name)
    n2 = _normalize_text(p2.full_name)
    if not n1 or not n2 or n1 != n2 or len(n1.split()) < 2:
        return False, ""

    c1 = _normalize_city(p1.city)
    c2 = _normalize_city(p2.city)
    ctry1 = _normalize_country(p1.country)
    ctry2 = _normalize_country(p2.country)
    if not (c1 and c2 and c1 == c2 and ctry1 and ctry2 and ctry1 == ctry2):
        return False, ""

    langs1 = _normalize_languages_set(p1.languages)
    langs2 = _normalize_languages_set(p2.languages)
    if langs1 and langs2 and (langs1 & langs2):
        return True, f"İsim + Ülke ({p1.country}) + Şehir ({p1.city}) + Ortak Dil"

    return False, ""


def auto_merge_matching_profiles(
    db: Session,
    *,
    target_names: Optional[set[str]] = None,
) -> dict[str, Any]:
    """
    Farklı hesaplardan indekslenmiş profiller arasında:
      - isim-soyisim, yaşadığı ülke, yaşadığı şehir ve konuştuğu dili aynı olanları
      - (veya aynı sosyal medya/e-posta kimliğine sahip olanları)
    veri kaybı olmadan otomatik olarak tek kişide birleştirir.
    İki REGISTERED oturum hesabını kullanıcı onayı olmadan birleştirmez;
    SHADOW -> REGISTERED ve SHADOW -> SHADOW birleştirmelerini otomatik yapar.
    """
    from sqlalchemy import func

    q = db.query(Profile).filter(Profile.is_hidden == False, Profile.is_admin == False)
    all_profiles = q.order_by(Profile.created_at.asc()).all()
    if len(all_profiles) < 2:
        return {"merged_count": 0, "merges": []}

    # Bağlantı sayısı (daha zengin profili ana profil seçmek için)
    conn_counts: dict[str, int] = {}
    for uid, cnt in db.query(Connection.source_id, func.count(Connection.id)).group_by(Connection.source_id).all():
        conn_counts[uid] = conn_counts.get(uid, 0) + cnt
    for uid, cnt in db.query(Connection.target_id, func.count(Connection.id)).group_by(Connection.target_id).all():
        conn_counts[uid] = conn_counts.get(uid, 0) + cnt

    groups: dict[str, list[Profile]] = {}
    for p in all_profiles:
        nk = _normalize_text(p.full_name)
        if not nk:
            continue
        if target_names is not None and nk not in target_names:
            continue
        groups.setdefault(nk, []).append(p)

    merged_ids: set[str] = set()
    merges_out: list[dict[str, Any]] = []

    for nk, grp in groups.items():
        if len(grp) < 2:
            continue
        # REGISTERED her zaman önde, sonra bağlantı sayısı çok olan
        grp.sort(
            key=lambda p: (
                1 if p.profile_type == ProfileType.REGISTERED else 0,
                conn_counts.get(p.id, 0),
                len(p.social_handles or {}),
                1 if p.avatar_url else 0,
            ),
            reverse=True,
        )

        for i in range(len(grp)):
            primary = grp[i]
            if primary.id in merged_ids:
                continue
            for j in range(i + 1, len(grp)):
                secondary = grp[j]
                if secondary.id in merged_ids:
                    continue
                # İki ayrı kayıtlı kullanıcı hesabını otomatik silme (yalnızca SHADOW'ları birleştir)
                if primary.profile_type == ProfileType.REGISTERED and secondary.profile_type == ProfileType.REGISTERED:
                    continue
                if secondary.profile_type == ProfileType.REGISTERED and primary.profile_type == ProfileType.SHADOW:
                    primary, secondary = secondary, primary

                should_merge, reason = _profiles_should_auto_merge(primary, secondary)
                if not should_merge:
                    continue

                sec_name = secondary.full_name
                sec_handles = dict(secondary.social_handles or {})
                ok = merge_profiles_lossless(db, primary, secondary.id)
                if ok:
                    merged_ids.add(secondary.id)
                    merges_out.append(
                        {
                            "primary_id": primary.id,
                            "primary_name": primary.full_name,
                            "merged_id": secondary.id,
                            "merged_name": sec_name,
                            "reason": reason,
                            "platforms": sorted(list((primary.social_handles or {}).keys() | sec_handles.keys())),
                        }
                    )

    if merges_out:
        db.commit()

    return {"merged_count": len(merges_out), "merges": merges_out}
