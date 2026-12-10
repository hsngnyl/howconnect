from datetime import datetime, timezone
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_email, hash_password
from app.models.entities import (
    Connection,
    IntroRequest,
    IntroStatus,
    Profile,
    ProfileType,
    RELATIONSHIP_BASE_STRENGTH,
    RelationshipType,
)
from app.repositories.graph_repository import graph_repo


def seed_demo_data(db: Session) -> None:
    if db.query(Profile).count() > 0:
        return

    now = datetime.now(timezone.utc)
    demo_pw = hash_password("demo123")

    def make_reg(
        full_name: str,
        email: str,
        city: str,
        country: str,
        sector: str,
        company: str,
        job_title: str,
        university: str,
        handles: dict,
        is_notable: bool = False,
        badges: list[str] | None = None,
    ) -> Profile:
        p = Profile(
            full_name=full_name,
            email=email,
            email_hash=hash_email(email),
            password_hash=demo_pw,
            profile_type=ProfileType.REGISTERED,
            is_verified=True,
            verification_badges=badges or ["email", "linkedin", "real_name_pledge"],
            social_handles=handles,
            city=city,
            country=country,
            sector=sector,
            company=company,
            job_title=job_title,
            university=university,
            is_notable=is_notable,
            consent_graph_processing=True,
            consent_real_name_policy=True,
            consent_timestamp=now,
        )
        db.add(p)
        return p

    def make_shadow(
        full_name: str,
        city: str,
        country: str,
        sector: str,
        company: str,
        job_title: str,
        university: str,
        handles: dict,
        created_by_id: str | None = None,
        is_notable: bool = False,
    ) -> Profile:
        p = Profile(
            full_name=full_name,
            profile_type=ProfileType.SHADOW,
            is_verified=False,
            social_handles=handles,
            city=city,
            country=country,
            sector=sector,
            company=company,
            job_title=job_title,
            university=university,
            created_by_id=created_by_id,
            is_notable=is_notable,
        )
        db.add(p)
        return p

    # Ana demo kullanıcıları
    ahmet = make_reg(
        "Ahmet Yılmaz",
        "ahmet@baglanti.dev",
        "İstanbul",
        "Türkiye",
        "Yazılım & Teknoloji",
        "KuzeyLabs",
        "Kıdemli Yazılım Mimarı",
        "İTÜ",
        {"linkedin": "ahmet-yilmaz-arch", "instagram": "ahmetyilmaz", "x": "ahmety_dev"},
        badges=["email", "phone", "linkedin", "real_name_pledge"],
    )
    elif_k = make_reg(
        "Elif Kaya",
        "elif@baglanti.dev",
        "İstanbul",
        "Türkiye",
        "Yapay Zeka",
        "VeriMind",
        "Kurucu Ortak",
        "ODTÜ",
        {"linkedin": "elifkaya-ai", "instagram": "elif.kaya", "facebook": "elif.kaya.tr"},
    )
    caner = make_reg(
        "Caner Aksoy",
        "caner@baglanti.dev",
        "Ankara",
        "Türkiye",
        "Savunma & Elektronik",
        "Aselsan",
        "Sistem Mühendisi",
        "ODTÜ",
        {"linkedin": "caner-aksoy", "x": "caneraksoy"},
    )
    burak = make_reg(
        "Burak Demir",
        "burak@baglanti.dev",
        "İzmir",
        "Türkiye",
        "Medya & Dijital",
        "EgeMedia",
        "İçerik Üreticisi",
        "Ege Üniversitesi",
        {"x": "burakdemir", "linkedin": "burak-demir"},
    )
    hakan = make_reg(
        "Prof. Dr. Hakan Öztürk",
        "hakan@baglanti.dev",
        "Ankara",
        "Türkiye",
        "Akademi & Enerji",
        "ODTÜ",
        "Elektrik-Elektronik Öğretim Üyesi",
        "ODTÜ",
        {"linkedin": "prof-hakan-ozturk", "facebook": "hakanozturk"},
    )
    selin = make_reg(
        "Dr. Selin Arslan",
        "selin@baglanti.dev",
        "Palo Alto",
        "ABD",
        "Otomotiv & Enerji",
        "Tesla",
        "Kıdemli Elektrik Mühendisi",
        "Stanford University",
        {"linkedin": "selin-arslan-ee", "x": "selinarslan_ee"},
        is_notable=True,
    )
    markus = make_reg(
        "Markus Weber",
        "markus@baglanti.dev",
        "Zürih",
        "İsviçre",
        "Endüstriyel Üretim",
        "ABB Switzerland",
        "Fabrika Genel Müdürü",
        "ETH Zürich",
        {"linkedin": "markus-weber-abb"},
        is_notable=True,
    )
    kemal = make_reg(
        "Prof. Dr. Kemal Aydın",
        "kemal@baglanti.dev",
        "İstanbul",
        "Türkiye",
        "Yükseköğretim",
        "İstanbul Teknik Üniversitesi",
        "Üniversite Rektörü",
        "İTÜ",
        {"linkedin": "prof-kemal-aydin", "x": "rek_kemalaydin"},
        is_notable=True,
    )
    db.flush()

    # Gölge profiller (SHADOW)
    merve_shadow = make_shadow(
        "Merve Demir",
        "İstanbul",
        "Türkiye",
        "Finans",
        "Garanti BBVA",
        "Kurumsal Bankacılık Müdürü",
        "Boğaziçi Üniversitesi",
        {"linkedin": "merve-demir-fin", "instagram": "mervedemir"},
        created_by_id=elif_k.id,
    )
    zeynep_shadow = make_shadow(
        "Zeynep Çelik",
        "Zürih",
        "İsviçre",
        "Endüstriyel Üretim",
        "ABB Switzerland",
        "Tedarik Zinciri Direktörü",
        "ETH Zürich",
        {"linkedin": "zeynep-celik-ch", "instagram": "zeynep.zurich"},
        created_by_id=ahmet.id,
    )
    emre_shadow = make_shadow(
        "Emre Şahin",
        "Londra",
        "İngiltere",
        "Finans & Teknoloji",
        "Revolut",
        "Ürün Müdürü",
        "İTÜ",
        {"linkedin": "emresahin-uk", "x": "emresahin"},
        created_by_id=ahmet.id,
    )
    db.flush()

    def connect(u: Profile, v: Profile, rel: RelationshipType, platforms: list[str], notes: str = "") -> None:
        db.add(
            Connection(
                source_id=u.id,
                target_id=v.id,
                relationship_type=rel,
                base_strength=RELATIONSHIP_BASE_STRENGTH[rel],
                platforms=platforms,
                notes=notes,
            )
        )

    # Ahmet'in doğrudan bağlantıları
    connect(ahmet, elif_k, RelationshipType.CLOSE_FRIEND, ["linkedin", "instagram", "facebook"], "Üniversite ve iş projelerinden yakın arkadaş")
    connect(ahmet, caner, RelationshipType.FRIEND, ["linkedin", "x"])
    connect(ahmet, burak, RelationshipType.FOLLOWER, ["x"])
    connect(ahmet, zeynep_shadow, RelationshipType.SCHOOLMATE, ["linkedin", "instagram"])
    connect(ahmet, emre_shadow, RelationshipType.FRIEND, ["linkedin", "x"])
    connect(ahmet, kemal, RelationshipType.ACQUAINTANCE, ["linkedin"])

    # Köprü bağlantılar (Sıcak vs Soğuk yol ayrımı için)
    connect(elif_k, hakan, RelationshipType.SCHOOLMATE, ["linkedin", "facebook"])
    connect(elif_k, caner, RelationshipType.COLLEAGUE, ["linkedin", "x"])
    connect(elif_k, merve_shadow, RelationshipType.CLOSE_FRIEND, ["instagram", "linkedin"])
    connect(caner, merve_shadow, RelationshipType.FRIEND, ["linkedin"])
    connect(caner, hakan, RelationshipType.SCHOOLMATE, ["linkedin"])
    connect(hakan, selin, RelationshipType.COLLEAGUE, ["linkedin", "facebook"], "Ortak akademik enerji projesi")

    # Soğuk kısa yol (2 adım): Ahmet -> Burak -> Selin
    connect(burak, selin, RelationshipType.FOLLOWER, ["x"])

    # İsviçre köprüsü: Ahmet -> Zeynep (SHADOW) -> Markus Weber
    connect(zeynep_shadow, markus, RelationshipType.COLLEAGUE, ["linkedin"])
    # Alternatif İsviçre köprüsü: Emre -> Markus
    connect(emre_shadow, markus, RelationshipType.ACQUAINTANCE, ["linkedin"])

    # Kemal Aydın'a ek sıcak köprü
    connect(hakan, kemal, RelationshipType.COLLEAGUE, ["linkedin", "x"])

    db.flush()

    # Örnek bekleyen Warm Intro talebi (Elif -> Ahmet -> Zeynep -> Markus için veya Caner -> Ahmet -> Emre)
    db.add(
        IntroRequest(
            requester_id=elif_k.id,
            target_id=kemal.id,
            path_node_ids=[elif_k.id, ahmet.id, kemal.id],
            current_step_index=1,
            current_approver_id=ahmet.id,
            status=IntroStatus.PENDING,
            message="Merhaba Ahmet, İTÜ Rektörü Prof. Dr. Kemal Aydın ile yapay zeka laboratuvarı iş birliği hakkında görüşmek istiyorum. Bizi tanıştırabilir misin?",
            approvals=[],
        )
    )

    db.commit()

    # Graf motorunu belleğe yükle
    all_profiles = db.query(Profile).all()
    all_conns = db.query(Connection).all()
    graph_repo.rebuild_from_db(all_profiles, all_conns)


def ensure_admin_account(db: Session) -> Profile:
    """
    Yönetici hesabını (.env ayarlarından) garanti altına alır ve
    'ahmet@baglanti.dev' hesabını yalnızca normal kayıtlı üye olarak korur.
    """
    ahmet = db.query(Profile).filter(Profile.email == "ahmet@baglanti.dev").first()
    if ahmet and ahmet.is_admin:
        ahmet.is_admin = False
        db.add(ahmet)

    admin_username = settings.ADMIN_USERNAME.strip().lower()
    admin_email = settings.ADMIN_EMAIL.strip().lower()
    admin = (
        db.query(Profile)
        .filter((Profile.username == admin_username) | (Profile.email == admin_email))
        .first()
    )
    now = datetime.now(timezone.utc)
    if not admin:
        admin = Profile(
            full_name=f"Sistem Yöneticisi ({admin_username})",
            username=admin_username,
            email=admin_email,
            email_hash=hash_email(admin_email),
            password_hash=hash_password(settings.ADMIN_PASSWORD),
            profile_type=ProfileType.REGISTERED,
            is_verified=True,
            is_admin=True,
            is_hidden=True,
            allow_path_visibility=False,
            verification_badges=["email", "real_name_pledge"],
            social_handles={},
            consent_graph_processing=True,
            consent_real_name_policy=True,
            consent_timestamp=now,
        )
    else:
        admin.username = admin_username
        admin.is_admin = True
        admin.is_verified = True
        admin.profile_type = ProfileType.REGISTERED
        if not admin.password_hash:
            admin.password_hash = hash_password(settings.ADMIN_PASSWORD)

    db.add(admin)
    db.commit()
    db.refresh(admin)
    return admin
