# Bağlantı Haritası & Onaylı Köprü (Warm Intro) Platformu — Yerel MVP

"Altı Derece Ayrılık" teorisini pratiğe döken; izinli bağlantı verisi, **NetworkX** tabanlı en kısa/en sıcak yol algoritması ve gizlilik odaklı onaylı tanıştırma (Warm Intro) akışını sunan tam yığın yerel MVP.

## Mimari Öne Çıkanlar
- **Backend:** FastAPI + SQLAlchemy (SQLite) + **NetworkX** (`GraphRepository` soyut arayüzü arkasında — canlıda Neo4j'ye tak-çalıştır geçiş için hazır).
- **Frontend:** React + Vite + TypeScript + Tailwind CSS + **Cytoscape.js** interaktif graf görselleştirme.
- **Kimlik & Rıza:** Gerçek ad-soyad politikası, iki aşamalı açık rıza, çoklu sinyalli kimlik eşleştirme (Entity Resolution) ve **"Bu Sen Misin?"** gölge profil sahiplenme akışı.
- **Veri İçe Aktarma:** LinkedIn (`Connections.csv`), Instagram, Facebook, X JSON yükleyicileri, indirilebilir örnek şablonlar, manuel ekleme, toplu etiketleme ve genişletilebilir Mock OAuth bağlayıcısı.

## Kurulum ve Çalıştırma

### 1. Backend (FastAPI)
```bash
cd backend
.venv/bin/uvicorn app.main:app --reload --port 8000
```
API Dokümantasyonu (Swagger): `http://localhost:8000/docs`

### 2. Frontend (React + Vite)
> Not: Frontend için sisteminizde Node.js (v18+) kurulu olmalıdır.
```bash
cd frontend
npm install
npm run dev
```
Uygulama adresi: `http://localhost:5173`

## Hazır Demo Hesapları (Şifre: `demo123`)
- `ahmet@baglanti.dev` (Ahmet Yılmaz — Kıdemli Yazılım Mimarı)
- `elif@baglanti.dev` (Elif Kaya — Kurucu Ortak)
- `caner@baglanti.dev` (Caner Aksoy — Sistem Mühendisi)

### Test Edilebilecek Örnek Senaryolar
1. **En Kısa Yol vs. Önerilen En Sıcak Yol:** `ahmet@baglanti.dev` ile giriş yapıp **Dr. Selin Arslan**'ı arayın. Sistem 2 adımlık soğuk takipçi yolu yerine 3 adımlık sıcak köprü yolunu `"Önerilen En Sıcak Yol"` olarak öne çıkarır.
2. **Hedefe Göre Arama:** `"ABD elektrik mühendisi"`, `"İsviçre fabrika genel müdürü"` veya `"Üniversite rektörü"` sorgularını deneyin.
3. **"Bu Sen Misin?" Gölge Profil Sahiplenme:** Kayıt ekranında ad-soyad `Merve Demir`, Instagram `@mervedemir` ile kayıt olmayı deneyin; sistem Elif ve Caner'in listesinde bulunan gölge profili size önerecektir.
4. **Onaylı Tanıştırma (Warm Intro):** `Tanıştırma Kutusu` sekmesinde Elif Kaya'nın Prof. Dr. Kemal Aydın için gönderdiği bekleyen talebi onaylayın.

## Testler
```bash
cd backend
.venv/bin/pytest -v tests/test_core.py
```
