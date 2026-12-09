import React from 'react';
import {
  ArrowRight,
  Compass,
  Globe2,
  Lock,
  Network,
  Route,
  ShieldCheck,
  Sparkles,
  Users,
  Zap,
} from 'lucide-react';
import { LanguageSwitcher, useI18n } from '../i18n/I18nContext';

interface LandingPageProps {
  isAuthenticated?: boolean;
  userName?: string;
  onEnterLogin: () => void;
  onEnterRegister: () => void;
  onReturnToApp?: () => void;
}

export const LandingPage: React.FC<LandingPageProps> = ({
  isAuthenticated = false,
  userName,
  onEnterLogin,
  onEnterRegister,
  onReturnToApp,
}) => {
  const { t } = useI18n();

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col relative overflow-hidden">
      {/* Arka Plan Işık Efektleri */}
      <div className="pointer-events-none absolute -top-40 -left-40 h-[520px] w-[520px] rounded-full bg-indigo-600/15 blur-[130px]" />
      <div className="pointer-events-none absolute top-1/3 -right-40 h-[500px] w-[500px] rounded-full bg-cyan-500/12 blur-[140px]" />
      <div className="pointer-events-none absolute bottom-0 left-1/3 h-[380px] w-[380px] rounded-full bg-emerald-500/10 blur-[120px]" />

      {/* Üst Navigasyon */}
      <header className="relative z-10 border-b border-slate-800/80 bg-slate-950/75 backdrop-blur-md">
        <div className="max-w-7xl mx-auto px-6 py-4 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-xl bg-gradient-to-br from-indigo-500/30 to-cyan-500/20 border border-indigo-400/40 flex items-center justify-center text-cyan-300 shadow-lg shadow-indigo-950/50">
              <Network className="w-5 h-5" />
            </div>
            <div>
              <div className="text-base font-bold tracking-tight text-white">{t('appName')}</div>
              <div className="text-[11px] text-slate-400">{t('appSubtitle')}</div>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <LanguageSwitcher />
            {isAuthenticated && onReturnToApp ? (
              <button
                type="button"
                onClick={onReturnToApp}
                className="inline-flex items-center gap-2 rounded-lg bg-gradient-to-r from-indigo-600 to-cyan-600 hover:from-indigo-500 hover:to-cyan-500 px-4 py-2 text-xs font-semibold text-white shadow-lg shadow-indigo-950/60 transition"
              >
                <Compass className="w-4 h-4" />
                {userName ? `Panele Dön (${userName})` : 'Ağıma Dön'}
              </button>
            ) : (
              <>
                <button
                  type="button"
                  onClick={onEnterLogin}
                  className="rounded-lg border border-slate-700 bg-slate-900/80 hover:bg-slate-800 px-4 py-2 text-xs font-medium text-slate-200 transition"
                >
                  {t('login')}
                </button>
                <button
                  type="button"
                  onClick={onEnterRegister}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-2 text-xs font-semibold text-white shadow-lg shadow-indigo-950/50 transition"
                >
                  Ağa Katıl <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </>
            )}
          </div>
        </div>
      </header>

      {/* Hero Bölümü */}
      <main className="relative z-10 flex-1 max-w-7xl mx-auto w-full px-6 py-12 lg:py-16 space-y-16">
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-10 items-center">
          <div className="lg:col-span-6 space-y-6">
            <div className="inline-flex items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-950/40 px-3.5 py-1.5 text-xs font-medium text-cyan-200">
              <Sparkles className="w-3.5 h-3.5 text-cyan-400" />
              Görünmeyen Sosyal Köprüleri Haritala
            </div>

            <h1 className="text-3xl sm:text-5xl font-extrabold tracking-tight text-white leading-[1.12]">
              Tanıdığın Herkes,{' '}
              <span className="bg-gradient-to-r from-cyan-300 via-indigo-300 to-emerald-300 bg-clip-text text-transparent">
                Dünyadaki Herkese
              </span>{' '}
              Uzanan Gizli Bir Köprüdür.
            </h1>

            <p className="text-sm sm:text-base text-slate-300 leading-relaxed max-w-xl">
              LinkedIn, X, Instagram veya Facebook ağlarının kesişiminde binlerce gizli bağ yatıyor.
              Ulaşmak istediğin bir kurucuya, araştırmacıya veya karar vericiye{' '}
              <strong className="text-white">soğuk mesaj atmadan</strong>, en sıcak aracı zinciri
              üzerinden kaç adımda ulaşabileceğini keşfet.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              {isAuthenticated && onReturnToApp ? (
                <button
                  type="button"
                  onClick={onReturnToApp}
                  className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-cyan-600 hover:from-indigo-500 hover:to-cyan-500 px-6 py-3 text-sm font-semibold text-white shadow-xl shadow-indigo-950/60 transition"
                >
                  Canlı Ağı & Haritayı Aç <ArrowRight className="w-4 h-4" />
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    onClick={onEnterRegister}
                    className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-cyan-600 hover:from-indigo-500 hover:to-cyan-500 px-6 py-3 text-sm font-semibold text-white shadow-xl shadow-indigo-950/60 transition"
                  >
                    Kendi Haritanı Keşfet <ArrowRight className="w-4 h-4" />
                  </button>
                  <button
                    type="button"
                    onClick={onEnterLogin}
                    className="inline-flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-900/70 hover:bg-slate-800 px-5 py-3 text-sm font-medium text-slate-200 transition"
                  >
                    Hesabım Var, Giriş Yap
                  </button>
                </>
              )}
            </div>

            <div className="grid grid-cols-3 gap-4 pt-4 border-t border-slate-800/80 max-w-lg">
              <div>
                <div className="text-lg font-bold text-white">2–6 Adım</div>
                <div className="text-[11px] text-slate-400">Küresel Köprü Mesafesi</div>
              </div>
              <div>
                <div className="text-lg font-bold text-cyan-300">Çoklu Ağ</div>
                <div className="text-[11px] text-slate-400">X • IG • LinkedIn • FB</div>
              </div>
              <div>
                <div className="text-lg font-bold text-emerald-300">Sıcaklık Skoru</div>
                <div className="text-[11px] text-slate-400">En Güvenilir Aracı Yolu</div>
              </div>
            </div>
          </div>

          {/* Merak Uyandıran Etkileşimli Ağ Önizleme Kartı */}
          <div className="lg:col-span-6">
            <div className="relative rounded-2xl border border-slate-800 bg-slate-900/80 p-4 shadow-2xl overflow-hidden">
              <div className="flex items-center justify-between text-xs text-slate-400 mb-3">
                <span className="inline-flex items-center gap-1.5 text-cyan-300 font-medium">
                  <Globe2 className="w-4 h-4" /> Canlı Küresel Ağ Simülasyonu
                </span>
                <span className="rounded-full bg-emerald-500/10 border border-emerald-500/30 px-2.5 py-0.5 text-[10px] text-emerald-300">
                  Şifreli Köprü Analizi
                </span>
              </div>

              <svg viewBox="0 0 560 340" className="w-full h-auto rounded-xl bg-slate-950 border border-slate-800/80">
                <defs>
                  <radialGradient id="heroGlow" cx="50%" cy="50%" r="60%">
                    <stop offset="0%" stopColor="#1e1b4b" stopOpacity="0.55" />
                    <stop offset="100%" stopColor="#020617" stopOpacity="1" />
                  </radialGradient>
                </defs>
                <rect width="560" height="340" fill="url(#heroGlow)" />

                {/* Arka plan enlem/boylam ızgarası */}
                {[68, 136, 204, 272].map((y) => (
                  <line key={y} x1="0" y1={y} x2="560" y2={y} stroke="#1e293b" strokeWidth="0.7" strokeDasharray="3 4" />
                ))}
                {[112, 224, 336, 448].map((x) => (
                  <line key={x} x1={x} y1="0" x2={x} y2="340" stroke="#1e293b" strokeWidth="0.7" strokeDasharray="3 4" />
                ))}

                {/* Küme 1 (Cyan) - Avrupa/Türkiye hattı */}
                <path d="M 110 185 Q 200 110 295 140" fill="none" stroke="#06b6d4" strokeWidth="1.8" strokeOpacity="0.65" />
                <path d="M 295 140 Q 370 105 445 125" fill="none" stroke="#06b6d4" strokeWidth="1.4" strokeOpacity="0.55" />
                <path d="M 295 140 L 265 205 L 330 220 Z" fill="none" stroke="#06b6d4" strokeWidth="1" strokeOpacity="0.4" />

                {/* Küme 2 (Amber) - Amerika/Asya kopuk küme */}
                <path d="M 85 110 Q 250 35 455 95" fill="none" stroke="#f59e0b" strokeWidth="1.6" strokeOpacity="0.6" />
                <path d="M 85 110 L 135 75 L 160 130" fill="none" stroke="#f59e0b" strokeWidth="1.1" strokeOpacity="0.45" />

                {/* Küme 3 (Pembe/Magenta) - Güney Yarımküre bağımsız küme */}
                <path d="M 175 265 Q 290 295 415 245" fill="none" stroke="#ec4899" strokeWidth="1.6" strokeOpacity="0.6" />
                <path d="M 415 245 L 470 275 M 415 245 L 455 205" fill="none" stroke="#ec4899" strokeWidth="1.1" strokeOpacity="0.45" />

                {/* Öne Çıkan Sıcak Köprü Yolu (Emerald) */}
                <path
                  d="M 110 185 Q 190 140 295 140 T 445 125"
                  fill="none"
                  stroke="#10b981"
                  strokeWidth="3"
                  strokeOpacity="0.95"
                />

                {/* Düğümler (Bağlantı sayısına göre farklı boyutlarda) */}
                {[
                  { x: 110, y: 185, r: 9, c: '#06b6d4', label: 'Sen' },
                  { x: 295, y: 140, r: 12, c: '#06b6d4', label: 'Merkez Düğüm (120+ bağ)' },
                  { x: 445, y: 125, r: 8.5, c: '#10b981', label: 'Hedef Kişi' },
                  { x: 265, y: 205, r: 4.5, c: '#06b6d4' },
                  { x: 330, y: 220, r: 5, c: '#06b6d4' },
                  { x: 370, y: 105, r: 4, c: '#06b6d4' },
                  { x: 85, y: 110, r: 9.5, c: '#f59e0b', label: 'Bağımsız Ağ #2' },
                  { x: 135, y: 75, r: 4, c: '#f59e0b' },
                  { x: 160, y: 130, r: 4.5, c: '#f59e0b' },
                  { x: 455, y: 95, r: 6.5, c: '#f59e0b' },
                  { x: 175, y: 265, r: 5.5, c: '#ec4899' },
                  { x: 415, y: 245, r: 10, c: '#ec4899', label: 'Bağımsız Ağ #3' },
                  { x: 470, y: 275, r: 4, c: '#ec4899' },
                  { x: 455, y: 205, r: 4.5, c: '#ec4899' },
                ].map((n, i) => (
                  <g key={i} transform={`translate(${n.x}, ${n.y})`}>
                    {n.r >= 8 && <circle r={n.r + 5} fill={n.c} fillOpacity="0.18" />}
                    <circle r={n.r} fill={n.c} stroke="#f8fafc" strokeWidth={n.r >= 8 ? 1.8 : 1} />
                    {n.label && (
                      <text
                        y={-(n.r + 6)}
                        textAnchor="middle"
                        fill="#e2e8f0"
                        fontSize="9.5"
                        fontWeight="600"
                      >
                        {n.label}
                      </text>
                    )}
                  </g>
                ))}
              </svg>

              <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                <span>Farklı renkler: birbiriyle bağlantısı olmayan bağımsız ağ kümeleri</span>
                <span className="text-emerald-300 font-medium">3 adımda sıcak köprü bulundu</span>
              </div>
            </div>
          </div>
        </section>

        {/* Özellik Kartları */}
        <section className="grid grid-cols-1 md:grid-cols-3 gap-5">
          <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 space-y-3">
            <div className="h-10 w-10 rounded-xl bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center text-indigo-300">
              <Zap className="w-5 h-5" />
            </div>
            <h3 className="text-base font-bold text-white">Tek Tıkla Çoklu Sosyal Eşitleme</h3>
            <p className="text-xs text-slate-400 leading-relaxed">
              X, Instagram, LinkedIn ve Facebook bağlantılarını otomatik indeksle. Senin ağın
              diğer üyelerin ağlarıyla birleştiğinde görünmeyen küresel bağlantılar ortaya çıkar.
            </p>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 space-y-3">
            <div className="h-10 w-10 rounded-xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center text-emerald-300">
              <Route className="w-5 h-5" />
            </div>
            <h3 className="text-base font-bold text-white">Sıcak Tanıştırma (Warm Intro)</h3>
            <p className="text-xs text-slate-400 leading-relaxed">
              Hedeflediğin bir sektöre, ülkeye veya kişiye giden en kısa değil, en yüksek
              güven ve sıcaklık skoruna sahip yolu bul; adım adım aracı onayıyla tanış.
            </p>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 space-y-3">
            <div className="h-10 w-10 rounded-xl bg-cyan-500/15 border border-cyan-500/30 flex items-center justify-center text-cyan-300">
              <Lock className="w-5 h-5" />
            </div>
            <h3 className="text-base font-bold text-white">Maskeli Gizlilik & Rozet Güveni</h3>
            <p className="text-xs text-slate-400 leading-relaxed">
              Henüz üye olmayan gölge profillerin kimlikleri ara katmanlarda maskelenir. Görünürlük,
              tanıştırma izni ve profil doğrulama rozetleri tamamen senin kontrolündedir.
            </p>
          </div>
        </section>

        {/* Alt Çağrı Alanı */}
        <section className="rounded-2xl border border-indigo-500/30 bg-gradient-to-r from-indigo-950/60 via-slate-900/80 to-cyan-950/50 p-8 flex flex-wrap items-center justify-between gap-6">
          <div className="space-y-1.5 max-w-2xl">
            <div className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-300">
              <Users className="w-4 h-4" /> Ağındaki Gizli Potansiyeli Açığa Çıkar
            </div>
            <h2 className="text-xl sm:text-2xl font-bold text-white">
              Senin ağın dünyanın hangi şehirlerine ve kimlere uzanıyor?
            </h2>
            <p className="text-xs sm:text-sm text-slate-300">
              Hemen giriş yap veya kaydol; bağlantılarının dünya haritası üzerindeki gerçek erişimini gör.
            </p>
          </div>
          {isAuthenticated && onReturnToApp ? (
            <button
              type="button"
              onClick={onReturnToApp}
              className="inline-flex items-center gap-2 rounded-xl bg-white text-slate-950 hover:bg-slate-200 px-6 py-3 text-sm font-bold shadow-lg transition"
            >
              Ağıma Dön <ArrowRight className="w-4 h-4" />
            </button>
          ) : (
            <button
              type="button"
              onClick={onEnterRegister}
              className="inline-flex items-center gap-2 rounded-xl bg-white text-slate-950 hover:bg-slate-200 px-6 py-3 text-sm font-bold shadow-lg transition"
            >
              Ücretsiz Başla <ArrowRight className="w-4 h-4" />
            </button>
          )}
        </section>
      </main>

      <footer className="relative z-10 border-t border-slate-800/80 py-5 px-6 text-center text-xs text-slate-500 flex flex-wrap items-center justify-center gap-4">
        <span className="inline-flex items-center gap-1">
          <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" /> Gerçek İsim Politikası & KVKK/GDPR Uyumlu
        </span>
        <span>•</span>
        <span>{t('appName')}</span>
      </footer>
    </div>
  );
};
