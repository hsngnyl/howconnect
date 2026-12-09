# HowConnect — Ücretsiz (Kartsız) & Canlı Kurulum Rehberi

Bu proje iki şekilde yayınlanabilir:
1. **Kredi Kartsız, Ücretsiz & Reklamsız Bulut Kurulumu (Neon + Render + Vercel)**
2. **Kendi VPS / Docker Sunucunuzda Tek Komutla Kurulum**

---

## Yöntem 1: Kartsız, Ücretsiz & Reklamsız Yayın (Neon + Render + Vercel)

### Adım 1 — Projeyi GitHub'a Yükleyin
Proje klasörünü kendi GitHub hesabınızda (public veya private) bir repoya gönderin.

### Adım 2 — Kalıcı Ücretsiz Veritabanı (Neon PostgreSQL)
1. [neon.tech](https://neon.tech) adresinden GitHub ile ücretsiz giriş yapın (**kart gerekmez**).
2. Yeni bir proje oluşturun ve **Connection String** (`postgresql://...`) adresini kopyalayın.

### Adım 3 — Backend Yayını (Render Free)
1. [render.com](https://render.com) adresinden GitHub ile ücretsiz giriş yapın (**kart gerekmez**).
2. **New + → Blueprint** (veya **Web Service**) seçip GitHub reponuzu bağlayın; kök dizindeki `render.yaml` otomatik algılanır.
3. Ortam değişkeni olarak `DATABASE_URL` alanına Neon'dan aldığınız `postgresql://...` adresini yapıştırın ve **Deploy** deyin.
4. Kurulum bitince Render size `https://<servis-adiniz>.onrender.com` adresini verir. `/health` adresinden çalıştığını doğrulayabilirsiniz.

> **Uyanık Tutma İpucu (Opsiyonel):** Render ücretsiz planda 15 dakika istek gelmezse uykuya geçer. Geliştirme sürecinde uyanık kalması için ücretsiz **cron-job.org** üzerinden 10 dakikada bir `https://<servis-adiniz>.onrender.com/health` adresine GET isteği tanımlayabilirsiniz.

### Adım 4 — Frontend Yayını (Vercel Free)
1. [vercel.com](https://vercel.com) adresinden GitHub ile ücretsiz giriş yapın (**kart gerekmez**).
2. **Add New → Project** seçip aynı GitHub reposunu seçin:
   - **Root Directory:** `frontend`
   - **Framework Preset:** `Vite`
   - **Environment Variables:** `VITE_API_BASE_URL` = `https://<servis-adiniz>.onrender.com` (sonda `/` olmadan)
3. **Deploy** butonuna basın. Vercel size reklamsız ve otomatik HTTPS'li `https://<proje-adiniz>.vercel.app` linkini verir.

---

## Yöntem 2: Kendi Sunucunuzda Docker ile Kurulum (VPS)
1. `.env.example` dosyasını `.env` olarak kopyalayıp düzenleyin:
   ```bash
   cp .env.example .env
   ```
2. Uygulamayı başlatın:
   ```bash
   docker compose up -d --build
   ```
   Uygulama `80` portundan yayın yapar. Önüne Caddy veya Nginx + Certbot koyarak ücretsiz SSL (`https://`) aktif edebilirsiniz.
