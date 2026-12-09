import csv
import io
import json
from typing import Any

from app.models.entities import RelationshipType


def parse_linkedin_csv(content: str) -> list[dict[str, Any]]:
    """
    LinkedIn Connections.csv dosyasını ayrıştırır.
    Standart LinkedIn formatı: First Name, Last Name, URL, Email Address, Company, Position, Connected On
    (Üstte 2-3 satırlık not bloğu olabilir; başlık satırını otomatik bulur.)
    """
    lines = content.splitlines()
    header_idx = 0
    for idx, line in enumerate(lines[:10]):
        if "First Name" in line and "Last Name" in line:
            header_idx = idx
            break

    reader = csv.DictReader(io.StringIO("\n".join(lines[header_idx:])))
    results = []
    for row in reader:
        first = (row.get("First Name") or "").strip()
        last = (row.get("Last Name") or "").strip()
        full_name = f"{first} {last}".strip() or (row.get("Full Name") or "").strip()
        if not full_name:
            continue
        url = (row.get("URL") or row.get("Profile URL") or "").strip()
        results.append(
            {
                "full_name": full_name,
                "email": (row.get("Email Address") or row.get("Email") or "").strip() or None,
                "company": (row.get("Company") or "").strip() or None,
                "job_title": (row.get("Position") or row.get("Title") or "").strip() or None,
                "city": (row.get("City") or "").strip() or None,
                "country": (row.get("Country") or "").strip() or None,
                "sector": (row.get("Sector") or "").strip() or None,
                "social_handles": {"linkedin": url} if url else {},
                "platform": "linkedin",
                "relationship_type": RelationshipType.COLLEAGUE,
            }
        )
    return results


def parse_instagram_json(content: str) -> list[dict[str, Any]]:
    """
    Instagram followers_and_following.json (veya basitleştirilmiş liste) ayrıştırıcısı.
    """
    data = json.loads(content)
    items = []
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        items = (
            data.get("relationships_following")
            or data.get("relationships_followers")
            or data.get("connections")
            or []
        )

    results = []
    for entry in items:
        if isinstance(entry, dict) and "string_list_data" in entry:
            for s in entry.get("string_list_data", []):
                handle = (s.get("value") or "").strip()
                href = (s.get("href") or "").strip()
                if handle:
                    results.append(
                        {
                            "full_name": entry.get("title") or handle,
                            "social_handles": {"instagram": handle or href},
                            "platform": "instagram",
                            "relationship_type": RelationshipType.FOLLOWER,
                        }
                    )
        elif isinstance(entry, dict):
            handle = (entry.get("username") or entry.get("handle") or "").strip()
            full_name = (entry.get("full_name") or entry.get("name") or handle).strip()
            if full_name:
                results.append(
                    {
                        "full_name": full_name,
                        "city": entry.get("city"),
                        "country": entry.get("country"),
                        "social_handles": {"instagram": handle} if handle else {},
                        "platform": "instagram",
                        "relationship_type": RelationshipType.FRIEND,
                    }
                )
    return results


def parse_generic_social_json(content: str, platform: str) -> list[dict[str, Any]]:
    """
    Facebook veya X dışa aktarma JSON dosyalarını ayrıştırır.
    """
    data = json.loads(content)
    items = data if isinstance(data, list) else data.get("friends_v2") or data.get("following") or data.get("connections") or []
    results = []
    for entry in items:
        if not isinstance(entry, dict):
            continue
        name = (entry.get("name") or entry.get("full_name") or entry.get("username") or "").strip()
        if not name:
            continue
        handle = (entry.get("handle") or entry.get("username") or entry.get("url") or name).strip()
        results.append(
            {
                "full_name": name,
                "city": entry.get("city"),
                "country": entry.get("country"),
                "company": entry.get("company"),
                "job_title": entry.get("job_title"),
                "social_handles": {platform: handle},
                "platform": platform,
                "relationship_type": RelationshipType.FRIEND if platform == "facebook" else RelationshipType.FOLLOWER,
            }
        )
    return results
