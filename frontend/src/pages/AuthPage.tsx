import React, { useState } from 'react';
import { ArrowLeft, ShieldCheck, Network, UserCheck, AlertCircle, Sparkles, Loader2, Zap } from 'lucide-react';
import { api, setToken } from '../api/client';
import { LanguageSwitcher, useI18n } from '../i18n/I18nContext';
import { AutoBrowserSyncModal } from '../components/AutoBrowserSyncModal';
import type { Profile, ShadowCandidate } from '../types';

interface AuthPageProps {
  onAuthenticated: (user: Profile) => void;
  initialMode?: 'login' | 'register';
  onBackToHome?: () => void;
}

export const AuthPage: React.FC<AuthPageProps> = ({
  onAuthenticated,
  initialMode = 'login',
  onBackToHome,
}) => {
  const { t } = useI18n();
  const [mode, setMode] = useState<'login' | 'register'>(initialMode);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  // Login state (boş başlar — demo hesabı görünmez)
  const [loginEmail, setLoginEmail] = useState('');
  const [loginPassword, setLoginPassword] = useState('');
  const [socialStarting, setSocialStarting] = useState<string | null>(null);
  const [socialAuthSession, setSocialAuthSession] = useState<any | null>(null);

  // Register state
  const [form, setForm] = useState({
    full_name: '',
    email: '',
    password: '',
    city: '',
    country: 'Türkiye',
    sector: '',
    company: '',
    job_title: '',
    university: '',
    linkedin: '',
    instagram: '',
    facebook: '',
    x: '',
    consent_graph_processing: false,
    consent_real_name_policy: false,
  });

  // "Bu Sen Misin?" state
  const [shadowCandidates, setShadowCandidates] = useState<ShadowCandidate[] | null>(null);

  // Public Opt-Out ("Kaydımı Sil / Gizle") state
  const [showOptOut, setShowOptOut] = useState(false);
  const [optOutName, setOptOutName] = useState('');
  const [optOutHandle, setOptOutHandle] = useState('');
  const [optOutMsg, setOptOutMsg] = useState<string | null>(null);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.login(loginEmail, loginPassword);
      setToken(res.access_token);
      onAuthenticated(res.user);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const buildRegisterPayload = (claimShadowId?: string) => ({
    full_name: form.full_name,
    email: form.email,
    password: form.password,
    city: form.city || null,
    country: form.country || null,
    sector: form.sector || null,
    company: form.company || null,
    job_title: form.job_title || null,
    university: form.university || null,
    social_handles: {
      linkedin: form.linkedin || null,
      instagram: form.instagram || null,
      facebook: form.facebook || null,
      x: form.x || null,
    },
    consent_graph_processing: form.consent_graph_processing,
    consent_real_name_policy: form.consent_real_name_policy,
    claim_shadow_id: claimShadowId || null,
  });

  const handleRegisterStep1 = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const preview = await api.registerPreview(buildRegisterPayload());
      if (preview.requires_claim_decision && preview.candidates.length > 0) {
        setShadowCandidates(preview.candidates);
      } else {
        const res = await api.register(buildRegisterPayload());
        setToken(res.access_token);
        onAuthenticated(res.user);
      }
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const finalizeRegister = async (claimShadowId?: string) => {
    setError(null);
    setLoading(true);
    try {
      const res = await api.register(buildRegisterPayload(claimShadowId));
      setToken(res.access_token);
      onAuthenticated(res.user);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleSocialAuthStart = async (platform: 'linkedin' | 'instagram' | 'x' | 'facebook') => {
    setError(null);
    setSocialStarting(platform);
    const isMobile =
      typeof window !== 'undefined' &&
      (window.innerWidth < 768 || /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent));
    try {
      const session = await api.startSocialAuth({
        platform,
        remember_session: true,
        consent_confirmed: true,
        mobile: isMobile,
      });
      setSocialAuthSession(session);
    } catch (err: any) {
      setError(err.message || 'Sosyal medya giriş oturumu başlatılamadı.');
    } finally {
      setSocialStarting(null);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-950 p-4">
      <div className="w-full max-w-2xl rounded-2xl border border-slate-800 bg-slate-900/90 p-8 shadow-2xl">
        <div className="flex items-center justify-between gap-3 mb-6">
          <div className="flex items-center gap-3">
            <div className="h-11 w-11 rounded-xl bg-indigo-600/20 border border-indigo-500/40 flex items-center justify-center text-indigo-400">
              <Network className="w-6 h-6" />
            </div>
            <div>
              <h1 className="text-xl font-bold text-white">{t('appName')}</h1>
              <p className="text-sm text-slate-400">{t('appSubtitle')}</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            {onBackToHome && (
              <button
                type="button"
                onClick={onBackToHome}
                className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 hover:bg-slate-800 px-2.5 py-1.5 text-xs text-slate-300 hover:text-white transition"
              >
                <ArrowLeft className="w-3.5 h-3.5" /> Anasayfa
              </button>
            )}
            <LanguageSwitcher />
          </div>
        </div>

        <div className="flex gap-2 mb-6 bg-slate-950 p-1 rounded-lg border border-slate-800">
          <button
            type="button"
            onClick={() => {
              setMode('login');
              setShadowCandidates(null);
              setError(null);
            }}
            className={`flex-1 py-2 rounded-md text-sm font-medium transition ${
              mode === 'login' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            {t('login')}
          </button>
          <button
            type="button"
            onClick={() => {
              setMode('register');
              setShadowCandidates(null);
              setError(null);
            }}
            className={`flex-1 py-2 rounded-md text-sm font-medium transition ${
              mode === 'register' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-white'
            }`}
          >
            {t('registerRealName')}
          </button>
        </div>

        {error && (
          <div className="mb-4 flex items-center gap-2 rounded-lg border border-red-500/40 bg-red-950/40 px-4 py-3 text-sm text-red-200">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* Sosyal Medya Hesabı ile Tek Tıkla Giriş / Kayıt + Otomatik Bağlantı İndeksleme */}
        {!shadowCandidates && (
          <div className="mb-6 rounded-xl border border-indigo-500/30 bg-indigo-950/20 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-indigo-200">
                <Zap className="w-4 h-4 text-amber-300" />
                Sosyal Medya Hesabıyla Hızlı Kayıt / Giriş
              </div>
              <span className="text-[10px] rounded-full bg-emerald-500/15 border border-emerald-500/30 px-2 py-0.5 text-emerald-300">
                Bağlantılar Otomatik İndekslenir
              </span>
            </div>
            <p className="text-[11px] text-slate-400">
              Sosyal medya hesabınızla giriş yaptığınızda profiliniz otomatik açılır ve bağlantılarınız doğrudan haritanıza indekslenir.
            </p>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              {[
                { id: 'linkedin', label: 'LinkedIn', cls: 'border-sky-500/40 bg-sky-950/40 hover:bg-sky-900/50 text-sky-200' },
                { id: 'instagram', label: 'Instagram', cls: 'border-pink-500/40 bg-pink-950/40 hover:bg-pink-900/50 text-pink-200' },
                { id: 'x', label: 'X (Twitter)', cls: 'border-slate-600 bg-slate-900 hover:bg-slate-800 text-slate-200' },
                { id: 'facebook', label: 'Facebook', cls: 'border-blue-500/40 bg-blue-950/40 hover:bg-blue-900/50 text-blue-200' },
              ].map((p) => (
                <button
                  key={p.id}
                  type="button"
                  disabled={Boolean(socialStarting)}
                  onClick={() => handleSocialAuthStart(p.id as 'linkedin' | 'instagram' | 'x' | 'facebook')}
                  className={`inline-flex items-center justify-center gap-1.5 rounded-lg border px-3 py-2 text-xs font-semibold transition disabled:opacity-50 ${p.cls}`}
                >
                  {socialStarting === p.id && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                  {p.label}
                </button>
              ))}
            </div>
          </div>
        )}

        {mode === 'login' ? (
          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">
                E-posta veya Kullanıcı Adı
              </label>
              <input
                type="text"
                required
                value={loginEmail}
                onChange={(e) => setLoginEmail(e.target.value)}
                placeholder="ornek@eposta.com"
                autoComplete="username"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-400 mb-1">{t('password')}</label>
              <input
                type="password"
                required
                value={loginPassword}
                onChange={(e) => setLoginPassword(e.target.value)}
                placeholder="••••••••"
                autoComplete="current-password"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-lg bg-indigo-600 py-2.5 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {loading ? t('signingIn') : t('signIn')}
            </button>
          </form>
        ) : shadowCandidates ? (
          <div className="space-y-4">
            <div className="rounded-xl border border-amber-500/40 bg-amber-950/30 p-4">
              <div className="flex items-center gap-2 text-amber-300 font-semibold mb-1">
                <Sparkles className="w-5 h-5" />
                <span>Bu Sen Misin? (Gölge Profil Eşleşmesi Bulundu)</span>
              </div>
              <p className="text-sm text-slate-300">
                Sistemde seni listeleyen kayıtlar bulduk. Aşağıdaki profillerden biri sana aitse
                seçerek tüm mevcut bağlantılarını hesabına aktarabilirsin.
              </p>
            </div>

            <div className="space-y-3">
              {shadowCandidates.map((cand) => (
                <div
                  key={cand.shadow_id}
                  className="rounded-xl border border-slate-700 bg-slate-950 p-4 flex items-center justify-between gap-4"
                >
                  <div>
                    <div className="font-semibold text-white">
                      {cand.full_name}{' '}
                      <span className="ml-2 text-xs rounded-full bg-emerald-500/20 text-emerald-300 px-2 py-0.5">
                        %{Math.round(cand.match_score)} Eşleşme
                      </span>
                    </div>
                    <div className="text-xs text-slate-400 mt-1">
                      Seni listesinde barındıranlar:{' '}
                      <span className="text-slate-200 font-medium">
                        {cand.listed_by.join(', ') || 'Sistem kaydı'}
                      </span>
                    </div>
                    <div className="text-xs text-indigo-300 mt-1">
                      Sinyaller: {cand.match_reasons.join(' • ')}
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={loading}
                    onClick={() => finalizeRegister(cand.shadow_id)}
                    className="shrink-0 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500"
                  >
                    Evet, Bu Benim
                  </button>
                </div>
              ))}
            </div>

            <button
              type="button"
              disabled={loading}
              onClick={() => finalizeRegister()}
              className="w-full rounded-lg border border-slate-700 py-2.5 text-sm font-medium text-slate-300 hover:bg-slate-800"
            >
              Hayır, Bunlar Ben Değilim — Temiz Yeni Profil Aç
            </button>
          </div>
        ) : (
          <form onSubmit={handleRegisterStep1} className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-slate-400 mb-1">Gerçek Ad Soyad *</label>
                <input
                  required
                  value={form.full_name}
                  onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                  placeholder="Örn: Merve Demir"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">E-posta *</label>
                <input
                  type="email"
                  required
                  value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })}
                  placeholder="merve@ornek.com"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Şifre *</label>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Şehir / Ülke</label>
                <div className="flex gap-2">
                  <input
                    value={form.city}
                    onChange={(e) => setForm({ ...form, city: e.target.value })}
                    placeholder="İstanbul"
                    className="w-1/2 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                  <input
                    value={form.country}
                    onChange={(e) => setForm({ ...form, country: e.target.value })}
                    placeholder="Türkiye"
                    className="w-1/2 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                </div>
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Şirket & Unvan</label>
                <div className="flex gap-2">
                  <input
                    value={form.company}
                    onChange={(e) => setForm({ ...form, company: e.target.value })}
                    placeholder="Şirket"
                    className="w-1/2 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                  <input
                    value={form.job_title}
                    onChange={(e) => setForm({ ...form, job_title: e.target.value })}
                    placeholder="Unvan"
                    className="w-1/2 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                </div>
              </div>
              <div>
                <label className="block text-xs text-slate-400 mb-1">Sektör & Üniversite</label>
                <div className="flex gap-2">
                  <input
                    value={form.sector}
                    onChange={(e) => setForm({ ...form, sector: e.target.value })}
                    placeholder="Sektör"
                    className="w-1/2 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                  <input
                    value={form.university}
                    onChange={(e) => setForm({ ...form, university: e.target.value })}
                    placeholder="Üniversite"
                    className="w-1/2 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
                  />
                </div>
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
              <p className="text-xs font-medium text-slate-300 mb-2">
                Sosyal Medya Hesapları (En az 1 zorunlu — kimlik eşleştirme için)
              </p>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
                <input
                  value={form.linkedin}
                  onChange={(e) => setForm({ ...form, linkedin: e.target.value })}
                  placeholder="LinkedIn handle/URL"
                  className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                />
                <input
                  value={form.instagram}
                  onChange={(e) => setForm({ ...form, instagram: e.target.value })}
                  placeholder="Instagram @handle"
                  className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                />
                <input
                  value={form.facebook}
                  onChange={(e) => setForm({ ...form, facebook: e.target.value })}
                  placeholder="Facebook handle"
                  className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                />
                <input
                  value={form.x}
                  onChange={(e) => setForm({ ...form, x: e.target.value })}
                  placeholder="X @handle"
                  className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                />
              </div>
            </div>

            <div className="space-y-2 text-xs text-slate-300">
              <label className="flex items-start gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.consent_graph_processing}
                  onChange={(e) => setForm({ ...form, consent_graph_processing: e.target.checked })}
                  className="mt-0.5 rounded border-slate-600"
                />
                <span>
                  <ShieldCheck className="w-3.5 h-3.5 inline text-indigo-400 mr-1" />
                  Yüklediğim bağlantı listelerinin gizlilik ayarlarım çerçevesinde graf ağına
                  işlenmesine açık rıza veriyorum (KVKK/GDPR/FADP uyumlu).
                </span>
              </label>
              <label className="flex items-start gap-2 cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.consent_real_name_policy}
                  onChange={(e) => setForm({ ...form, consent_real_name_policy: e.target.checked })}
                  className="mt-0.5 rounded border-slate-600"
                />
                <span>
                  <UserCheck className="w-3.5 h-3.5 inline text-emerald-400 mr-1" />
                  Gerçek ad-soyad kullandığımı; takma ad veya sahte kimlik kullanımından doğacak tüm
                  sorumluluğun tarafıma ait olduğunu beyan ederim.
                </span>
              </label>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-lg bg-indigo-600 py-2.5 text-sm font-semibold text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              {loading ? 'Kontrol ediliyor...' : 'Devam Et & Profil Eşleşmesini Kontrol Et'}
            </button>
          </form>
        )}

        <div className="mt-6 pt-4 border-t border-slate-800">
          <button
            type="button"
            onClick={() => {
              setShowOptOut(!showOptOut);
              setOptOutMsg(null);
            }}
            className="text-xs text-slate-400 hover:text-amber-300 underline"
          >
            {t('optOutLink')}
          </button>

          {showOptOut && (
            <div className="mt-3 rounded-xl border border-slate-800 bg-slate-950 p-4 space-y-2.5">
              <div className="text-xs font-semibold text-white">{t('optOutTitle')}</div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <input
                  value={optOutName}
                  onChange={(e) => setOptOutName(e.target.value)}
                  placeholder={t('fullName')}
                  className="rounded border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
                />
                <input
                  value={optOutHandle}
                  onChange={(e) => setOptOutHandle(e.target.value)}
                  placeholder="@handle"
                  className="rounded border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
                />
              </div>
              <button
                type="button"
                onClick={async () => {
                  const res = await api.publicOptOut({
                    full_name: optOutName,
                    social_handle: optOutHandle || undefined,
                  });
                  setOptOutMsg(res.message);
                }}
                className="rounded-lg bg-amber-600 hover:bg-amber-500 px-3 py-1.5 text-xs font-semibold text-white"
              >
                {t('optOutButton')}
              </button>
              {optOutMsg && <div className="text-xs text-emerald-300">{optOutMsg}</div>}
            </div>
          )}
        </div>
      </div>

      {socialAuthSession && (
        <AutoBrowserSyncModal
          session={socialAuthSession}
          mode="auth"
          onClose={() => setSocialAuthSession(null)}
          onAuthReady={(token, authUser) => {
            setSocialAuthSession(null);
            setToken(token);
            onAuthenticated(authUser);
          }}
        />
      )}
    </div>
  );
};
