import os
import sys
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite:////tmp/test_connection_map.db"
os.environ.setdefault("AUTO_DISCOVERY_INITIAL_DELAY_SECONDS", "3600")

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import app


@pytest.fixture(scope="module")
def client():
    db_file = Path("/tmp/test_connection_map.db")
    if db_file.exists():
        db_file.unlink()

    with TestClient(app) as c:
        yield c

    if db_file.exists():
        db_file.unlink()


def _login(client: TestClient, email: str = "ahmet@baglanti.dev", password: str = "demo123") -> dict:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_warmest_vs_shortest_path(client: TestClient):
    headers = _login(client)
    profiles = client.get("/api/v1/graph/profiles?q=Selin", headers=headers).json()
    assert len(profiles) >= 1
    selin_id = profiles[0]["id"]

    res = client.get(f"/api/v1/graph/paths/{selin_id}", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert data["reachable"] is True
    paths = data["paths"]
    assert len(paths) >= 2

    # İlk önerilen yol En Sıcak Yol olmalı (3 adım: Ahmet -> Elif -> Hakan -> Selin)
    warmest = paths[0]
    assert warmest["is_recommended_warmest"] is True
    assert warmest["hop_count"] == 3
    assert warmest["avg_warmth"] > 70

    # Kısa yol 2 adımlı soğuk yol olmalı (Ahmet -> Burak -> Selin)
    shortest = next((p for p in paths if p["hop_count"] == 2), None)
    assert shortest is not None
    assert shortest["avg_warmth"] < warmest["avg_warmth"]


def test_goal_based_search(client: TestClient):
    headers = _login(client)

    res_us = client.get("/api/v1/graph/goal-search?q=ABD elektrik mühendisi", headers=headers)
    assert res_us.status_code == 200
    items_us = res_us.json()
    assert any(i["target"]["full_name"] == "Dr. Selin Arslan" for i in items_us)

    res_ch = client.get("/api/v1/graph/goal-search?q=İsviçre fabrika genel müdürü", headers=headers)
    assert res_ch.status_code == 200
    items_ch = res_ch.json()
    assert any(i["target"]["full_name"] == "Markus Weber" and i["best_path"] is not None for i in items_ch)


def test_shadow_claim_entity_resolution(client: TestClient):
    payload = {
        "full_name": "Merve Demir",
        "email": "merve.yeni@baglanti.dev",
        "password": "password123",
        "city": "İstanbul",
        "country": "Türkiye",
        "company": "Garanti BBVA",
        "social_handles": {"instagram": "mervedemir"},
        "consent_graph_processing": True,
        "consent_real_name_policy": True,
    }
    prev = client.post("/api/v1/auth/register/preview", json=payload)
    assert prev.status_code == 200
    prev_data = prev.json()
    assert prev_data["requires_claim_decision"] is True
    cand = prev_data["candidates"][0]
    assert cand["full_name"] == "Merve Demir"
    assert len(cand["listed_by"]) >= 1

    # Gölge profili sahiplenerek kayıt ol
    payload["claim_shadow_id"] = cand["shadow_id"]
    reg = client.post("/api/v1/auth/register", json=payload)
    assert reg.status_code == 200
    token = reg.json()["access_token"]

    # Gölge profildeki bağlantılar yeni hesaba aktarılmış olmalı
    conns = client.get("/api/v1/connections", headers={"Authorization": f"Bearer {token}"}).json()
    assert len(conns) >= 2


def test_warm_intro_workflow(client: TestClient):
    ahmet_headers = _login(client, "ahmet@baglanti.dev")
    inbox = client.get("/api/v1/intros/inbox", headers=ahmet_headers).json()
    pending = [i for i in inbox if i["status"] == "PENDING" and i["current_approver_id"]]
    assert len(pending) >= 1

    intro_id = pending[0]["id"]
    decide = client.post(
        f"/api/v1/intros/{intro_id}/decide",
        headers=ahmet_headers,
        json={"decision": "APPROVED", "note": "Elbette, Kemal Bey'e iletiyorum."},
    )
    assert decide.status_code == 200
    assert decide.json()["status"] == "IN_PROGRESS"


def test_import_linkedin_csv(client: TestClient):
    headers = _login(client)
    csv_content = (
        "First Name,Last Name,URL,Email Address,Company,Position,City,Country\n"
        "Deniz,Yıldız,https://www.linkedin.com/in/deniz-yildiz,,Siemens,Proje Yöneticisi,Münih,Almanya\n"
    )
    res = client.post(
        "/api/v1/connections/import",
        headers=headers,
        data={"platform": "linkedin", "default_relationship": "COLLEAGUE"},
        files={"file": ("Connections.csv", csv_content.encode("utf-8"), "text/csv")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["total_parsed"] == 1
    assert body["created_shadow_profiles"] == 1


def test_masked_shadow_bridge_and_stats(client: TestClient):
    headers = _login(client)

    # İstatistik paneli kontrolü
    stats = client.get("/api/v1/graph/stats", headers=headers)
    assert stats.status_code == 200
    sdata = stats.json()
    assert sdata["direct_connections_count"] >= 5
    assert sdata["countries_count"] >= 2
    assert len(sdata["notable_reach"]) >= 1

    # Caner üzerinden Merve (SHADOW) ya da Elif üzerinden Merve maskeleme testi:
    # Ahmet, Merve'nin doğrudan arkadaşı değil; Elif ve Caner üzerinden 2. derece SHADOW profil.
    merve_list = client.get("/api/v1/graph/profiles?q=Merve", headers=headers).json()
    if merve_list:
        merve_id = merve_list[0]["id"]
        # Ahmet -> Elif -> Merve yolunda Merve hedeftir;
        # Ara düğüm SHADOW olan senaryo: Caner ile Markus arası (Caner -> Ahmet -> Zeynep(SHADOW) -> Markus)
        caner_headers = _login(client, "caner@baglanti.dev")
        markus_list = client.get("/api/v1/graph/profiles?q=Markus", headers=caner_headers).json()
        assert len(markus_list) >= 1
        paths_res = client.get(f"/api/v1/graph/paths/{markus_list[0]['id']}", headers=caner_headers).json()
        assert paths_res["reachable"] is True
        # 2. ve 3. derece ara düğümler (örn. Zeynep) ismiyle görünür; yalnızca 4+ derece ara düğümler maskelenir
        for p in paths_res["paths"]:
            for idx, node in enumerate(p["nodes"]):
                if idx <= 3:
                    assert node.get("is_masked") is False
                    assert "Gizli Ara Kişi" not in node["full_name"]


def test_block_report_and_public_opt_out(client: TestClient):
    headers = _login(client)
    profiles = client.get("/api/v1/graph/profiles?q=Burak", headers=headers).json()
    assert len(profiles) >= 1
    burak_id = profiles[0]["id"]

    rep = client.post(
        f"/api/v1/auth/report/{burak_id}",
        headers=headers,
        json={"reason": "İstenmeyen mesaj testi"},
    )
    assert rep.status_code == 200

    blk = client.post(f"/api/v1/auth/block/{burak_id}", headers=headers)
    assert blk.status_code == 200

    # Public opt-out testi (Zeynep Çelik SHADOW profilini gizle)
    opt = client.post(
        "/api/v1/auth/public-opt-out",
        json={"full_name": "Zeynep Çelik", "social_handle": "zeynep.zurich"},
    )
    assert opt.status_code == 200
    assert opt.json()["hidden_count"] >= 1


def test_admin_overview_and_email_report(client: TestClient):
    # Admin olmayan kullanıcılar (caner ve normal üye ahmet) yönetim paneline erişememeli
    caner_headers = _login(client, "caner@baglanti.dev")
    forbidden = client.get("/api/v1/admin/overview", headers=caner_headers)
    assert forbidden.status_code == 403

    ahmet_headers = _login(client, "ahmet@baglanti.dev")
    ahmet_forbidden = client.get("/api/v1/admin/overview", headers=ahmet_headers)
    assert ahmet_forbidden.status_code == 403

    # Yönetici (kontrol1 / Semah?098) yönetim paneline erişebilmeli
    admin_headers = _login(client, "kontrol1", "Semah?098")
    overview = client.get("/api/v1/admin/overview", headers=admin_headers)
    assert overview.status_code == 200
    odata = overview.json()
    assert odata["summary"]["total_indexed_profiles"] >= 10
    assert odata["summary"]["registered_count"] >= 7
    assert odata["summary"]["verified_count"] >= 7
    assert len(odata["platform_breakdown"]) >= 1
    assert len(odata["members"]) >= 7

    # E-posta raporu oluşturma (info@howconnect.com)
    selin_list = client.get("/api/v1/graph/profiles?q=Selin", headers=ahmet_headers).json()
    rep = client.post(
        "/api/v1/reports/search-email",
        headers=ahmet_headers,
        json={"target_id": selin_list[0]["id"]},
    )
    assert rep.status_code == 200
    rdata = rep.json()
    assert rdata["mail_from"] == "info@howconnect.com"
    assert "HowConnect" in rdata["html_body"]
    assert "Dr. Selin Arslan" in rdata["html_body"]


def test_site_analytics_granularities(client: TestClient):
    admin_headers = _login(client, "kontrol1", "Semah?098")
    for gran in ["hourly", "daily", "weekly", "monthly", "yearly"]:
        res = client.get(f"/api/v1/admin/analytics?granularity={gran}", headers=admin_headers)
        assert res.status_code == 200
        body = res.json()
        assert body["granularity"] == gran
        assert body["kpi"]["total_events"] > 0
        assert body["kpi"]["total_searches"] > 0
        assert len(body["timeseries"]) >= 1
        assert len(body["by_country"]) >= 1
        assert len(body["by_city"]) >= 1
        assert len(body["action_breakdown"]) >= 1


def test_i18n_languages_and_country_detection(client: TestClient):
    langs = client.get("/api/v1/i18n/languages")
    assert langs.status_code == 200
    assert len(langs.json()) == 21
    assert any(l["code"] == "fa" and l["dir"] == "rtl" for l in langs.json())

    tr = client.get("/api/v1/i18n/detect?country=TR").json()
    assert tr["default_language"] == "tr"
    assert tr["has_multiple_official_languages"] is False

    ir = client.get("/api/v1/i18n/detect?country=IR").json()
    assert ir["default_language"] == "fa"
    assert ir["has_multiple_official_languages"] is False

    ch = client.get("/api/v1/i18n/detect?country=CH").json()
    assert ch["has_multiple_official_languages"] is True
    assert set(ch["official_languages"]) == {"de", "fr", "it"}

    ca = client.get("/api/v1/i18n/detect?country=CA").json()
    assert ca["has_multiple_official_languages"] is True
    assert set(ca["official_languages"]) == {"en", "fr"}


def test_mock_oauth_auto_sync_connections(client: TestClient):
    headers = _login(client, "caner@baglanti.dev")
    res = client.post(
        "/api/v1/connections/connectors/mock-oauth",
        headers=headers,
        json={
            "platform": "linkedin",
            "handle": "caner-aksoy",
            "shared_scopes": ["connections", "basic_profile"],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "connected"
    assert body["synced_count"] >= 4


def test_social_sync_extension_and_ingest(client: TestClient):
    import io
    import zipfile

    headers = _login(client, "ahmet@baglanti.dev")

    # 1) Kişisel Sync Token üretimi
    tok_res = client.get("/api/v1/social-sync/token", headers=headers)
    assert tok_res.status_code == 200
    sync_token = tok_res.json()["sync_token"]
    assert len(sync_token) > 20

    # 2) Ön-yapılandırılmış tarayıcı eklentisi ZIP indirme
    zip_res = client.get(
        "/api/v1/social-sync/extension.zip?server_url=https://demo.trycloudflare.com",
        headers=headers,
    )
    assert zip_res.status_code == 200
    assert zip_res.headers["content-type"] == "application/zip"
    zf = zipfile.ZipFile(io.BytesIO(zip_res.content))
    names = zf.namelist()
    assert "howconnect-social-sync/manifest.json" in names
    assert "howconnect-social-sync/background.js" in names
    assert "howconnect-social-sync/config.js" in names
    cfg_text = zf.read("howconnect-social-sync/config.js").decode("utf-8")
    assert "https://demo.trycloudflare.com" in cfg_text
    assert "HOWCONNECT_PRECONFIG" in cfg_text

    # 3) Eklenti üzerinden toplu (batch) otomatik bağlantı aktarımı
    sync_headers = {"Authorization": f"Bearer {sync_token}"}
    ingest_res = client.post(
        "/api/v1/social-sync/ingest",
        headers=sync_headers,
        json={
            "platform": "linkedin",
            "account_handle": "ahmet-yilmaz",
            "is_final_batch": True,
            "default_relationship": "COLLEAGUE",
            "consent_confirmed": True,
            "contacts": [
                {
                    "full_name": "Bora Karahan",
                    "handle": "bora-karahan",
                    "profile_url": "https://www.linkedin.com/in/bora-karahan",
                    "company": "Baykar",
                    "job_title": "Yazılım Lideri",
                    "city": "İstanbul",
                    "country": "Türkiye",
                },
                {
                    "full_name": "Clara Lindqvist",
                    "handle": "clara-lindqvist",
                    "company": "Spotify",
                    "job_title": "Engineering Manager",
                    "city": "Stockholm",
                    "country": "İsveç",
                },
            ],
        },
    )
    assert ingest_res.status_code == 200, ingest_res.text
    ibody = ingest_res.json()
    assert ibody["status"] == "COMPLETED"
    assert ibody["total_fetched"] == 2
    assert ibody["created_shadow_profiles"] == 2

    # 4) Senkronizasyon iş geçmişi kontrolü
    jobs_res = client.get("/api/v1/social-sync/jobs", headers=headers)
    assert jobs_res.status_code == 200
    jobs = jobs_res.json()
    assert len(jobs) >= 1
    assert jobs[0]["platform"] == "linkedin"
    assert jobs[0]["total_fetched"] == 2

    # 5) Evrensel tarayıcı köprü sayfası (Safari/Chrome/Firefox/Edge)
    bridge_res = client.get("/api/v1/social-sync/bridge")
    assert bridge_res.status_code == 200
    assert "HOWCONNECT_CONTACTS" in bridge_res.text

    # 6) Tek tıkla canlı otomatik senkronizasyon kayıtlı oturum kontrolü
    saved_res = client.get("/api/v1/social-sync/auto/saved-sessions", headers=headers)
    assert saved_res.status_code == 200
    saved_map = saved_res.json()
    assert set(saved_map.keys()) == {"linkedin", "instagram", "x", "facebook"}


def test_social_register_and_login_flow(client: TestClient):
    from app.core.database import SessionLocal
    from app.services.auto_browser_sync import resolve_or_register_social_user
    from app.services.social_sync import ingest_social_contacts

    db = SessionLocal()
    try:
        # 1) Yeni sosyal medya hesabıyla ilk kayıt
        res1 = resolve_or_register_social_user(
            db=db,
            platform="linkedin",
            handle="selma-kaya-dev",
            full_name="Selma Kaya",
            city="Berlin",
            country="Almanya",
            company="SAP",
            job_title="Product Lead",
        )
        assert res1["is_new"] is True
        user_id = res1["profile"].id

        # 2) Aynı sosyal medya hesabıyla tekrar girişte aynı kullanıcıya girilmeli
        res2 = resolve_or_register_social_user(
            db=db,
            platform="linkedin",
            handle="https://www.linkedin.com/in/selma-kaya-dev/",
            full_name="Selma Kaya",
        )
        assert res2["is_new"] is False
        assert res2["profile"].id == user_id

        # 3) Giriş yapan kullanıcının bağlantıları otomatik indekslenebilmeli
        ingest = ingest_social_contacts(
            db=db,
            user=res2["profile"],
            platform="linkedin",
            contacts=[
                {
                    "full_name": "Lukas Schmidt",
                    "handle": "lukas-schmidt",
                    "city": "Münih",
                    "country": "Almanya",
                }
            ],
            method="auto_browser",
            is_final_batch=True,
        )
        assert ingest["total_fetched"] == 1
        assert ingest["status"] == "COMPLETED"

        # 4) Aynı isimle farklı bir sosyal medya hesabından (Instagram) giriş yapıldığında
        #    sistem aynı kişi olup olmadığını sormalı (WAITING_MERGE_DECISION)
        from app.services.auto_browser_sync import AutoSyncSession
        from app.models.entities import Connection

        sess = AutoSyncSession(session_id="test-merge-1", user_id="", platform="instagram", auth_mode=True)
        sess._prepare_or_finalize_social_auth(
            {
                "full_name": "Selma Kaya",
                "handle": "selmakaya.ig",
                "city": "Berlin",
                "country": "Almanya",
            }
        )
        assert sess.status == "WAITING_MERGE_DECISION"
        assert any(c["user_id"] == user_id for c in sess.merge_candidates)

        # 5) Kullanıcı "Evet, Bu Benim — Birleştir" dediğinde veri kaybı olmadan tek hesapta birleşmeli
        merged_state = sess.submit_merge_decision("merge", target_user_id=user_id)
        assert merged_state["status"] == "SYNCING"
        assert merged_state["auth_user"]["id"] == user_id
        assert merged_state["auth_user"]["social_handles"]["linkedin"] == "selma-kaya-dev"
        assert merged_state["auth_user"]["social_handles"]["instagram"] == "selmakaya.ig"

        # Mevcut LinkedIn bağlantısı korunmuş olmalı + yeni Instagram bağlantısı eklenebilmeli
        ingest_ig = ingest_social_contacts(
            db=db,
            user=res2["profile"],
            platform="instagram",
            contacts=[{"full_name": "Deniz Vural", "handle": "deniz.vural", "city": "İstanbul", "country": "Türkiye"}],
            method="auto_browser",
            is_final_batch=True,
        )
        assert ingest_ig["total_fetched"] == 1
        total_conns = (
            db.query(Connection)
            .filter((Connection.source_id == user_id) | (Connection.target_id == user_id))
            .count()
        )
        assert total_conns >= 2
    finally:
        db.close()


def test_admin_indexed_explorer_merge_and_global_map(client: TestClient):
    admin_headers = _login(client, "kontrol1", "Semah?098")

    # 1) İndekslenen profiller listesi
    idx_res = client.get("/api/v1/admin/indexed-profiles?q=Selma", headers=admin_headers)
    assert idx_res.status_code == 200
    items = idx_res.json()["items"]
    assert len(items) >= 1
    selma_id = items[0]["id"]

    # 2) İnceleme ve güncelleme
    insp = client.get(f"/api/v1/admin/indexed-profiles/{selma_id}", headers=admin_headers)
    assert insp.status_code == 200
    assert len(insp.json()["connections"]) >= 1

    upd = client.patch(
        f"/api/v1/admin/indexed-profiles/{selma_id}",
        headers=admin_headers,
        json={"city": "Frankfurt", "country": "Almanya"},
    )
    assert upd.status_code == 200

    # 3) Küresel Dünya Haritası anlık grafı
    gmap = client.get("/api/v1/admin/global-map", headers=admin_headers)
    assert gmap.status_code == 200
    assert len(gmap.json()["nodes"]) >= 10
    assert len(gmap.json()["edges"]) >= 5

    # 4) Küresel Sinir Ağı / Kopuk Kümeler ve Zamanlayıcı Durumu
    gnet = client.get("/api/v1/admin/global-network", headers=admin_headers)
    assert gnet.status_code == 200
    gdata = gnet.json()
    assert gdata["total_clusters"] >= 2
    assert len(gdata["clusters"]) >= 2
    assert len(gdata["nodes"]) >= 10

    sched = client.get("/api/v1/admin/scheduler-status", headers=admin_headers)
    assert sched.status_code == 200
    assert "interval_minutes" in sched.json()


def test_health_security_headers_avatars_discovery_and_csv_export(client: TestClient):
    # 1) Sağlık kontrolü ve güvenlik başlıkları
    health = client.get("/health")
    assert health.status_code == 200
    hdata = health.json()
    assert hdata["status"] == "ok"
    assert hdata["database"] == "connected"
    assert hdata["graph_nodes"] >= 1
    assert health.headers.get("x-content-type-options") == "nosniff"
    assert health.headers.get("x-frame-options") == "DENY"

    # 2) Fotoğraflı (avatar_url) profil indeksleme ve optimize edilmiş eşleştirme
    from app.core.database import SessionLocal
    from app.models.entities import Profile
    from app.services.entity_resolution import resolve_or_create_profile

    db = SessionLocal()
    try:
        admin = db.query(Profile).filter(Profile.is_admin == True).first()
        assert admin is not None
        p1, is_new1 = resolve_or_create_profile(
            db=db,
            creator_id=admin.id,
            full_name="Zeynep Karahan",
            social_handles={"bluesky": "https://bsky.app/profile/zeynep.bsky.social"},
            city="İzmir",
            country="Türkiye",
            avatar_url="https://cdn.example.com/zeynep.jpg",
        )
        db.commit()
        assert is_new1 is True
        assert p1.avatar_url == "https://cdn.example.com/zeynep.jpg"

        # Aynı handle ile tekrar geldiğinde yeni kayıt açmadan mevcut profili bulmalı
        p2, is_new2 = resolve_or_create_profile(
            db=db,
            creator_id=admin.id,
            full_name="Zeynep Karahan",
            social_handles={"bluesky": "zeynep.bsky.social"},
        )
        assert is_new2 is False
        assert p2.id == p1.id
    finally:
        db.close()

    # 3) Global map küme renkleri, avatar_url ve konum tahmini alanları
    admin_headers = _login(client, "kontrol1", "Semah?098")
    gmap = client.get("/api/v1/admin/global-map?refresh=true", headers=admin_headers)
    assert gmap.status_code == 200
    gm = gmap.json()
    assert gm["total_clusters"] >= 1
    zeynep_node = next((n for n in gm["nodes"] if n["full_name"] == "Zeynep Karahan"), None)
    assert zeynep_node is not None
    assert zeynep_node["avatar_url"] == "https://cdn.example.com/zeynep.jpg"
    assert "cluster_color" in zeynep_node

    # 4) Otonom keşif motoru durum & yapılandırma uçları
    d_stat = client.get("/api/v1/admin/discovery-status", headers=admin_headers)
    assert d_stat.status_code == 200
    assert "platforms_enabled" in d_stat.json()

    d_cfg = client.post(
        "/api/v1/admin/discovery-config",
        headers=admin_headers,
        json={"interval_minutes": 45, "platforms_enabled": ["bluesky", "github"]},
    )
    assert d_cfg.status_code == 200
    assert d_cfg.json()["interval_minutes"] == 45
    assert d_cfg.json()["platforms_enabled"] == ["bluesky", "github"]

    # 5) CSV dışa aktarma
    csv_res = client.get("/api/v1/admin/export-profiles", headers=admin_headers)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers.get("content-type", "")
    assert "Zeynep Karahan" in csv_res.text


def test_sync_improvements_endpoints_and_helpers(client: TestClient):
    from app.services.auto_browser_sync import _infer_languages
    from app.services.social_sync import is_placeholder_handle

    # _infer_languages artık bio parametresini destekler (otonom keşif hatası düzeltmesi)
    assert "Türkçe" in _infer_languages(bio="Türkçe konuşurum", full_name="Ali")
    assert is_placeholder_handle("@kullanici_linkedin")
    assert is_placeholder_handle("@facebook_user")
    assert not is_placeholder_handle("hasan.guneyli")

    admin_headers = _login(client, "kontrol1", "Semah?098")

    health = client.get("/api/v1/social-sync/auto/account-health", headers=admin_headers)
    assert health.status_code == 200
    assert set(health.json().keys()) == {"linkedin", "instagram", "x", "facebook"}

    saved = client.get("/api/v1/social-sync/auto/saved-sessions", headers=admin_headers)
    assert set(saved.json().keys()) == {"linkedin", "instagram", "x", "facebook"}

    sweep = client.post("/api/v1/social-sync/auto/sync-all", headers=admin_headers)
    assert sweep.status_code == 200
    assert "orphaned_removed" in sweep.json()

    cfg = client.post(
        "/api/v1/admin/scheduler-config",
        headers=admin_headers,
        json={"interval_minutes": 120, "enabled": True},
    )
    assert cfg.status_code == 200
    assert cfg.json()["interval_minutes"] == 120
    assert "sessions" in cfg.json()


def test_auto_index_unindexed_registered_user(client: TestClient, monkeypatch):
    import asyncio
    from app.core.database import SessionLocal
    from app.core.security import hash_email, hash_password
    from app.models.entities import Connection, Profile, ProfileType
    from app.services import auto_discovery

    async def _fake_bsky(handle: str, max_connections: int = 120):
        return [
            {
                "full_name": "Deniz Akın",
                "handle": "deniz.bsky.social",
                "profile_url": "https://bsky.app/profile/deniz.bsky.social",
                "avatar_url": "https://cdn.example.com/deniz.jpg",
            }
        ]

    monkeypatch.setattr(auto_discovery, "fetch_bluesky_connections", _fake_bsky)

    db = SessionLocal()
    try:
        u = Profile(
            full_name="Yeni Kayıtlı Üye",
            email="yenikayit@example.com",
            email_hash=hash_email("yenikayit@example.com"),
            password_hash=hash_password("Test1234!"),
            profile_type=ProfileType.REGISTERED,
            is_verified=True,
            social_handles={"bluesky": "yenikayit.bsky.social"},
            consent_graph_processing=True,
            consent_real_name_policy=True,
        )
        db.add(u)
        db.commit()
        db.refresh(u)

        before_c = db.query(Connection).filter((Connection.source_id == u.id) | (Connection.target_id == u.id)).count()
        assert before_c == 0

        np, nc, _ = asyncio.run(auto_discovery.discovery_engine.index_unindexed_registered_users(db, max_users=5))
        assert nc >= 1
        assert np >= 1

        after_c = db.query(Connection).filter((Connection.source_id == u.id) | (Connection.target_id == u.id)).count()
        assert after_c == 1
    finally:
        db.close()


def test_auto_match_and_merge_by_name_country_city_language(client: TestClient):
    from app.core.database import SessionLocal
    from app.models.entities import Connection, Profile, ProfileType, RelationshipType
    from app.services.entity_resolution import resolve_or_create_profile

    db = SessionLocal()
    try:
        ahmet = db.query(Profile).filter(Profile.email == "ahmet@baglanti.dev").first()
        elif_u = db.query(Profile).filter(Profile.email == "elif@baglanti.dev").first()
        assert ahmet is not None and elif_u is not None

        # 1) Gerçek zamanlı eşleştirme: Farklı platformlar + kanonik ülke/şehir/dil varyantları
        p1, is_new1 = resolve_or_create_profile(
            db=db,
            creator_id=ahmet.id,
            full_name="Selim Karaca",
            social_handles={"github": "https://github.com/selimkaraca-gh"},
            city="İstanbul",
            country="Türkiye",
            languages=["Türkçe"],
        )
        db.commit()
        assert is_new1 is True

        p2, is_new2 = resolve_or_create_profile(
            db=db,
            creator_id=elif_u.id,
            full_name="Selim Karaca",
            social_handles={"bluesky": "https://bsky.app/profile/selim.bsky.social"},
            city="Istanbul",
            country="Turkey",
            languages=["Turkish"],
        )
        db.commit()
        assert is_new2 is False
        assert p2.id == p1.id
        assert p2.social_handles.get("github")
        assert p2.social_handles.get("bluesky")

        # 2) Konuşulan dil farklıysa aynı isim+şehir+ülkede olsa bile otomatik birleşmemeli
        p_diff_lang, is_new_lang = resolve_or_create_profile(
            db=db,
            creator_id=elif_u.id,
            full_name="Selim Karaca",
            social_handles={"mastodon": "selim@troet.cafe"},
            city="İstanbul",
            country="Türkiye",
            languages=["Almanca"],
        )
        db.commit()
        assert is_new_lang is True
        assert p_diff_lang.id != p1.id

        # 3) Şehir farklıysa otomatik birleşmemeli
        p_diff_city, is_new_city = resolve_or_create_profile(
            db=db,
            creator_id=elif_u.id,
            full_name="Selim Karaca",
            social_handles={"x": "selim_ank"},
            city="Ankara",
            country="Türkiye",
            languages=["Türkçe"],
        )
        db.commit()
        assert is_new_city is True
        assert p_diff_city.id != p1.id

        # 4) Önceden oluşmuş iki ayrı gölge profili /admin/auto-merge ile tek kişide birleştirme
        dup_a = Profile(
            full_name="Kaan Arıcı",
            profile_type=ProfileType.SHADOW,
            city="Münih",
            country="Almanya",
            languages=["Türkçe", "Almanca"],
            social_handles={"github": "https://github.com/kaan-arici"},
            created_by_id=ahmet.id,
        )
        dup_b = Profile(
            full_name="Kaan Arici",
            profile_type=ProfileType.SHADOW,
            city="Munich",
            country="Germany",
            languages=["Turkish"],
            social_handles={"bluesky": "https://bsky.app/profile/kaan.bsky.social"},
            created_by_id=elif_u.id,
        )
        db.add_all([dup_a, dup_b])
        db.flush()
        db.add(
            Connection(
                source_id=ahmet.id,
                target_id=dup_a.id,
                platforms=["github"],
                relationship_type=RelationshipType.COLLEAGUE,
                base_strength=70,
            )
        )
        db.add(
            Connection(
                source_id=elif_u.id,
                target_id=dup_b.id,
                platforms=["bluesky"],
                relationship_type=RelationshipType.FRIEND,
                base_strength=75,
            )
        )
        db.commit()
        dup_a_id, dup_b_id = dup_a.id, dup_b.id
    finally:
        db.close()

    admin_headers = _login(client, "kontrol1", "Semah?098")
    merge_res = client.post("/api/v1/admin/auto-merge", headers=admin_headers)
    assert merge_res.status_code == 200
    mdata = merge_res.json()
    assert mdata["merged_count"] >= 1
    assert any(m["primary_name"].lower().startswith("kaan ar") for m in mdata["merges"])

    db2 = SessionLocal()
    try:
        remaining = [
            p
            for p in db2.query(Profile).filter(Profile.id.in_([dup_a_id, dup_b_id])).all()
        ]
        assert len(remaining) == 1
        unified = remaining[0]
        assert "github" in (unified.social_handles or {})
        assert "bluesky" in (unified.social_handles or {})
    finally:
        db2.close()


def test_zero_auth_autonomous_discovery_controls_and_crawler(client: TestClient, monkeypatch):
    import asyncio
    from app.core.database import SessionLocal
    from app.models.entities import Profile
    from app.services import auto_discovery

    admin_headers = _login(client, "kontrol1", "Semah?098")

    # 1) Durum, kuyruk ve kontrol uç noktaları
    st = client.get("/api/v1/admin/discovery-status", headers=admin_headers)
    assert st.status_code == 200
    sdata = st.json()
    assert sdata["zero_auth_mode"] is True
    assert sdata["auto_merge_enabled"] is True
    assert len(sdata["next_queries"]) >= 3

    q_res = client.post(
        "/api/v1/admin/discovery-queue",
        headers=admin_headers,
        json={"queries": ["Berlin", "Tokyo"]},
    )
    assert q_res.status_code == 200
    assert "Berlin" in q_res.json()["custom_queries"]

    cfg_res = client.post(
        "/api/v1/admin/discovery-config",
        headers=admin_headers,
        json={
            "interval_minutes": 5,
            "max_profiles_per_platform": 2,
            "auto_merge_enabled": True,
            "platforms_enabled": ["bluesky", "devto"],
        },
    )
    assert cfg_res.status_code == 200
    assert cfg_res.json()["interval_minutes"] == 5
    assert cfg_res.json()["platforms_enabled"] == ["bluesky", "devto"]

    stop_res = client.post("/api/v1/admin/discovery-stop", headers=admin_headers)
    assert stop_res.status_code == 200

    # 2) Giriş/şifre/onay olmadan küresel arama + otomatik birleştirme testi (mock HTTP)
    class _FakeResp:
        def __init__(self, status_code: int, payload):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class _FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url: str, params=None):
            if "searchActors" in url:
                return _FakeResp(
                    200,
                    {
                        "actors": [
                            {
                                "handle": "aylin.bsky.social",
                                "displayName": "Aylin Demir",
                                "description": "AI Engineer 📍 Berlin, Germany • Türkçe / English",
                                "avatar": "https://cdn.example.com/aylin.jpg",
                            }
                        ]
                    },
                )
            if "getProfile" in url:
                return _FakeResp(
                    200,
                    {
                        "handle": "aylin.bsky.social",
                        "displayName": "Aylin Demir",
                        "description": "AI Engineer 📍 Berlin, Germany • Türkçe / English",
                        "avatar": "https://cdn.example.com/aylin.jpg",
                    },
                )
            if "dev.to/api/articles" in url:
                return _FakeResp(
                    200,
                    [
                        {"user": {"username": "aylindemir_dev", "name": "Aylin Demir"}},
                        {"user": {"username": "max_berlin", "name": "Max Weber"}},
                    ],
                )
            if "dev.to/api/users/by_username" in url:
                uname = (params or {}).get("url")
                if uname == "aylindemir_dev":
                    return _FakeResp(
                        200,
                        {
                            "name": "Aylin Demir",
                            "location": "Berlin, Almanya",
                            "summary": "Türkçe & English speaker, AI systems",
                            "profile_image": "https://cdn.example.com/aylin_devto.jpg",
                        },
                    )
                return _FakeResp(
                    200,
                    {
                        "name": "Max Weber",
                        "location": "Berlin, Almanya",
                        "summary": "Cloud architect",
                    },
                )
            return _FakeResp(404, {})

    async def _fake_bsky_conns(actor: str, max_connections: int = 30):
        return []

    monkeypatch.setattr(auto_discovery.httpx, "AsyncClient", _FakeAsyncClient)
    monkeypatch.setattr(auto_discovery, "fetch_bluesky_connections", _fake_bsky_conns)

    res = asyncio.run(
        auto_discovery.discovery_engine.run_once(
            platforms=["bluesky", "devto"],
            max_profiles_per_platform=2,
            search_query="Berlin",
        )
    )
    assert res["status"] == "completed"
    assert res["summary"]["new_profiles"] >= 2

    # Aylin Demir hem Bluesky hem DEV.to üzerinden gelmesine rağmen tek profil olarak birleşmiş olmalı
    db = SessionLocal()
    try:
        aylins = db.query(Profile).filter(Profile.full_name == "Aylin Demir").all()
        assert len(aylins) == 1
        assert "bluesky" in (aylins[0].social_handles or {})
        assert "devto" in (aylins[0].social_handles or {})
    finally:
        db.close()


def test_member_global_map_masking_and_admin_indexed_connections(client: TestClient):
    # Normal üye: 1., 2. ve 3. derece bağlantıların isimlerini ve derecelerini görür;
    # 4+ derece / bağlantısız kişiler isimsiz görünür ve toplam kişi/bağlantı sayısı yöneticiyle aynıdır.
    from app.core.database import SessionLocal
    from app.models.entities import Profile, ProfileType
    from app.repositories.graph_repository import graph_repo
    from app.services.map_snapshot import invalidate_map_cache
    from app.api.graph_search import invalidate_member_map_cache

    # 4+ derece (bağlantısız) bir profil ekleyip isimsiz göründüğünü doğrulayalım
    db = SessionLocal()
    try:
        distant = Profile(
            full_name="Uzak Kişi Test",
            profile_type=ProfileType.SHADOW,
            city="Tokyo",
            country="Japonya",
            social_handles={"x": "uzakkisitest"},
        )
        db.add(distant)
        db.commit()
        db.refresh(distant)
        graph_repo.upsert_node(distant)
    finally:
        db.close()
    invalidate_map_cache()
    invalidate_member_map_cache()

    ahmet_headers = _login(client)
    admin_headers = _login(client, "kontrol1", "Semah?098")

    member_map = client.get("/api/v1/graph/global-map", headers=ahmet_headers)
    assert member_map.status_code == 200
    mdata = member_map.json()
    assert mdata["degree_mode"] is True
    assert len(mdata["nodes"]) >= 5
    assert len(mdata["edges"]) >= 4

    named_nodes = [n for n in mdata["nodes"] if n["connection_degree"] <= 3]
    distant_nodes = [n for n in mdata["nodes"] if n["connection_degree"] >= 4]
    assert len(named_nodes) >= 3
    assert len(distant_nodes) >= 1
    named_names = {n["full_name"] for n in named_nodes}
    assert "Ahmet Yılmaz" in named_names
    assert any(n["connection_degree"] == 1 for n in named_nodes)
    assert any(n["connection_degree"] == 2 for n in named_nodes)
    for n in distant_nodes:
        assert n["full_name"] == ""
        assert n["is_masked"] is True
        assert n["avatar_url"] is None
        assert n["company"] is None
        assert n["job_title"] is None

    # Yönetici: indekslenen bağlantılar ve kişi detayları tam görünür
    conns_res = client.get("/api/v1/admin/indexed-connections?limit=50", headers=admin_headers)
    assert conns_res.status_code == 200
    cdata = conns_res.json()
    assert cdata["total"] >= 4
    first_conn = cdata["items"][0]
    assert "source" in first_conn and "target" in first_conn
    assert "platforms" in first_conn and "base_strength" in first_conn

    prof_res = client.get("/api/v1/admin/indexed-profiles?sort=connections_desc&limit=10", headers=admin_headers)
    assert prof_res.status_code == 200
    pdata = prof_res.json()
    assert pdata["total"] >= 5
    first_pid = pdata["items"][0]["id"]
    inspect_res = client.get(f"/api/v1/admin/indexed-profiles/{first_pid}", headers=admin_headers)
    assert inspect_res.status_code == 200
    idata = inspect_res.json()
    assert "allow_path_visibility" in idata["profile"]
    assert "consent_graph_processing" in idata["profile"]

    # Kompakt harita formatı (100k+ ölçek için): yönetici ile normal kullanıcının gördüğü toplam kişi ve bağlantı sayısı AYNI olmalı
    compact_admin = client.get("/api/v1/admin/global-map?compact=true&refresh=true", headers=admin_headers)
    assert compact_admin.status_code == 200
    ca = compact_admin.json()
    assert ca["compact"] is True
    assert ca["total_profiles"] >= 5
    assert len(ca["packed_nodes"]) >= 5
    assert all(row[1] != "" for row in ca["packed_nodes"])

    compact_member = client.get("/api/v1/graph/global-map?compact=true", headers=ahmet_headers)
    assert compact_member.status_code == 200
    cm = compact_member.json()
    assert cm["compact"] is True
    assert cm["degree_mode"] is True
    assert cm["total_profiles"] == ca["total_profiles"]
    assert cm["total_connections"] == ca["total_connections"]
    masked_rows = [row for row in cm["packed_nodes"] if ((row[5] >> 5) & 7) >= 4]
    near_rows = [row for row in cm["packed_nodes"] if ((row[5] >> 5) & 7) <= 3]
    assert len(masked_rows) >= 1
    assert len(near_rows) >= 1
    assert all(row[1] == "" for row in masked_rows)
    assert all(row[1] != "" for row in near_rows)


