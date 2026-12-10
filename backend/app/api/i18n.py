from typing import Optional
from fastapi import APIRouter, Query, Request

router = APIRouter(prefix="/i18n", tags=["Dil & Bölge"])

SUPPORTED_LANGUAGES = [
    {"code": "en", "name": "English", "native_name": "English", "dir": "ltr"},
    {"code": "zh", "name": "Chinese", "native_name": "中文", "dir": "ltr"},
    {"code": "hi", "name": "Hindi", "native_name": "हिन्दी", "dir": "ltr"},
    {"code": "es", "name": "Spanish", "native_name": "Español", "dir": "ltr"},
    {"code": "fr", "name": "French", "native_name": "Français", "dir": "ltr"},
    {"code": "ar", "name": "Arabic", "native_name": "العربية", "dir": "rtl"},
    {"code": "bn", "name": "Bengali", "native_name": "বাংলা", "dir": "ltr"},
    {"code": "pt", "name": "Portuguese", "native_name": "Português", "dir": "ltr"},
    {"code": "ru", "name": "Russian", "native_name": "Русский", "dir": "ltr"},
    {"code": "ur", "name": "Urdu", "native_name": "اردو", "dir": "rtl"},
    {"code": "id", "name": "Indonesian", "native_name": "Bahasa Indonesia", "dir": "ltr"},
    {"code": "de", "name": "German", "native_name": "Deutsch", "dir": "ltr"},
    {"code": "ja", "name": "Japanese", "native_name": "日本語", "dir": "ltr"},
    {"code": "tr", "name": "Turkish", "native_name": "Türkçe", "dir": "ltr"},
    {"code": "ko", "name": "Korean", "native_name": "한국어", "dir": "ltr"},
    {"code": "vi", "name": "Vietnamese", "native_name": "Tiếng Việt", "dir": "ltr"},
    {"code": "it", "name": "Italian", "native_name": "Italiano", "dir": "ltr"},
    {"code": "th", "name": "Thai", "native_name": "ไทย", "dir": "ltr"},
    {"code": "pl", "name": "Polish", "native_name": "Polski", "dir": "ltr"},
    {"code": "nl", "name": "Dutch", "native_name": "Nederlands", "dir": "ltr"},
    {"code": "fa", "name": "Persian", "native_name": "فارسی", "dir": "rtl"},
]

SUPPORTED_CODES = {lang["code"] for lang in SUPPORTED_LANGUAGES}

COUNTRY_OFFICIAL_LANGUAGES: dict[str, list[str]] = {
    "TR": ["tr"],
    "US": ["en"],
    "GB": ["en"],
    "AU": ["en"],
    "NZ": ["en"],
    "IE": ["en"],
    "CA": ["en", "fr"],
    "CH": ["de", "fr", "it"],
    "BE": ["nl", "fr", "de"],
    "IN": ["hi", "en", "bn"],
    "SG": ["en", "zh"],
    "CN": ["zh"],
    "TW": ["zh"],
    "HK": ["zh", "en"],
    "ES": ["es"],
    "MX": ["es"],
    "AR": ["es"],
    "CO": ["es"],
    "FR": ["fr"],
    "DE": ["de"],
    "AT": ["de"],
    "IT": ["it"],
    "PT": ["pt"],
    "BR": ["pt"],
    "RU": ["ru"],
    "SA": ["ar"],
    "AE": ["ar"],
    "EG": ["ar"],
    "BD": ["bn"],
    "PK": ["ur", "en"],
    "ID": ["id"],
    "JP": ["ja"],
    "KR": ["ko"],
    "VN": ["vi"],
    "TH": ["th"],
    "PL": ["pl"],
    "NL": ["nl"],
    "IR": ["fa"],
    "AF": ["fa"],
    "TJ": ["fa"],
}


@router.get("/languages")
def list_supported_languages():
    return SUPPORTED_LANGUAGES


@router.get("/detect")
def detect_country_language(
    request: Request,
    country: Optional[str] = Query(None, description="Opsiyonel ISO ülke kodu (ör: CH, CA, TR, US)"),
):
    raw_country = (
        country
        or request.headers.get("cf-ipcountry")
        or request.headers.get("x-country-code")
        or ""
    ).strip().upper()

    official = COUNTRY_OFFICIAL_LANGUAGES.get(raw_country)
    if not official:
        # Accept-Language başlığından yedek algılama
        accept_lang = (request.headers.get("accept-language") or "").lower()
        detected = "en"
        for part in accept_lang.split(","):
            code = part.split(";")[0].strip().split("-")[0]
            if code in SUPPORTED_CODES:
                detected = code
                break
        official = [detected]

    return {
        "country_code": raw_country or None,
        "official_languages": official,
        "default_language": official[0],
        "has_multiple_official_languages": len(official) > 1,
    }
