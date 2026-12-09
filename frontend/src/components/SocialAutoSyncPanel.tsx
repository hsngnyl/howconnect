import React, { useEffect, useState } from 'react';
import {
  CheckCircle2,
  Globe,
  Loader2,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Trash2,
  Zap,
} from 'lucide-react';
import { api } from '../api/client';
import { RELATIONSHIP_LABELS, type RelationshipType } from '../types';
import { AutoBrowserSyncModal } from './AutoBrowserSyncModal';

interface SyncJobItem {
  id: string;
  platform: string;
  method: string;
  handle?: string | null;
  status: string;
  total_fetched: number;
  created_shadows: number;
  matched_existing: number;
  error_message?: string | null;
  started_at: string;
  finished_at?: string | null;
}

interface SocialAutoSyncPanelProps {
  onSynced: () => void;
}

const MAJOR_PLATFORMS: Array<{
  id: 'linkedin' | 'instagram' | 'x' | 'facebook';
  name: string;
  desc: string;
  accent: string;
}> = [
  {
    id: 'linkedin',
    name: 'LinkedIn',
    desc: 'Tüm profesyonel bağlantılarınızı tam liste olarak çeker',
    accent: 'from-sky-600/20 to-blue-900/20 border-sky-500/30',
  },
  {
    id: 'instagram',
    name: 'Instagram',
    desc: 'Tüm takip ettiklerinizi ve takipçilerinizi otomatik indeksler',
    accent: 'from-pink-600/20 to-purple-900/20 border-pink-500/30',
  },
  {
    id: 'x',
    name: 'X (Twitter)',
    desc: 'Takip ettiğiniz tüm hesapları ve takipçileri tam listeler',
    accent: 'from-slate-600/20 to-slate-900/40 border-slate-500/30',
  },
  {
    id: 'facebook',
    name: 'Facebook',
    desc: 'Arkadaş listenizin tamamını otomatik tarayıp ekler',
    accent: 'from-indigo-600/20 to-blue-950/30 border-indigo-500/30',
  },
];

const DIRECT_PLACEHOLDERS: Record<'bluesky' | 'github' | 'mastodon', string> = {
  bluesky: 'ör. kullanici.bsky.social',
  github: 'ör. torvalds',
  mastodon: 'ör. @kullanici@mastodon.social',
};

export const SocialAutoSyncPanel: React.FC<SocialAutoSyncPanelProps> = ({ onSynced }) => {
  const [consent, setConsent] = useState(true);
  const [rememberSession, setRememberSession] = useState(true);
  const [savedSessions, setSavedSessions] = useState<Record<string, boolean>>({});
  const [startingPlatform, setStartingPlatform] = useState<string | null>(null);
  const [activeSession, setActiveSession] = useState<any | null>(null);

  const [directPlatform, setDirectPlatform] = useState<'bluesky' | 'github' | 'mastodon'>('bluesky');
  const [directHandle, setDirectHandle] = useState('');
  const [directRel, setDirectRel] = useState<RelationshipType>('FRIEND');
  const [directLoading, setDirectLoading] = useState(false);

  const [jobs, setJobs] = useState<SyncJobItem[]>([]);
  const [accountHealth, setAccountHealth] = useState<Record<string, any>>({});
  const [syncingAll, setSyncingAll] = useState(false);
  const [statusMsg, setStatusMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const loadMeta = async () => {
    try {
      const [saved, jobList, health] = await Promise.all([
        api.getSavedAutoSessions(),
        api.listSyncJobs(),
        api.getAutoAccountHealth().catch(() => ({})),
      ]);
      setSavedSessions(saved);
      setJobs(jobList);
      setAccountHealth(health || {});
    } catch {
      // sessizce yoksay
    }
  };

  const handleSyncAll = async () => {
    setSyncingAll(true);
    setStatusMsg(null);
    try {
      const res = await api.syncAllMyAccounts();
      setStatusMsg({
        type: 'ok',
        text:
          res.triggered_count > 0
            ? `${res.triggered_count} hesap arka planda otomatik eşitleniyor (${res.browser_triggered} tarayıcı oturumu, ${res.open_api_triggered} açık ağ). Sonuçlar kısa süre içinde aşağıdaki geçmişte görünür.`
            : 'Eşitlenecek kayıtlı oturum bulunamadı veya tüm oturumlar yeniden giriş gerektiriyor.',
      });
      window.setTimeout(loadMeta, 5000);
    } catch (err: any) {
      setStatusMsg({ type: 'err', text: err?.message || 'Toplu eşitleme başlatılamadı.' });
    } finally {
      setSyncingAll(false);
    }
  };

  useEffect(() => {
    loadMeta();
  }, []);

  const handleOneClickStart = async (platform: 'linkedin' | 'instagram' | 'x' | 'facebook') => {
    if (!consent) {
      setStatusMsg({ type: 'err', text: 'Lütfen önce açık rıza onay kutusunu işaretleyin.' });
      return;
    }
    setStartingPlatform(platform);
    setStatusMsg(null);
    const isMobile =
      typeof window !== 'undefined' &&
      (window.innerWidth < 768 || /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent));
    try {
      const session = await api.startAutoSyncSession({
        platform,
        remember_session: rememberSession,
        max_connections: 3000,
        consent_confirmed: true,
        mobile: isMobile,
      });
      setActiveSession(session);
    } catch (err: any) {
      setStatusMsg({
        type: 'err',
        text: err?.message || 'Otomatik indeksleme oturumu başlatılamadı.',
      });
    } finally {
      setStartingPlatform(null);
    }
  };

  const handleForgetSession = async (platform: string) => {
    await api.deleteSavedAutoSession(platform).catch(() => {});
    await loadMeta();
    setStatusMsg({
      type: 'ok',
      text: `${platform.toUpperCase()} kayıtlı oturumu güvenle silindi.`,
    });
  };

  const handleDirectSync = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!directHandle.trim()) return;
    setDirectLoading(true);
    setStatusMsg(null);
    try {
      const res = await api.directSocialSync({
        platform: directPlatform,
        handle: directHandle.trim(),
        default_relationship: directRel,
        max_connections: 200,
        consent_confirmed: consent,
      });
      setStatusMsg({
        type: 'ok',
        text: `${directPlatform.toUpperCase()} (${directHandle.trim()}) otomatik indekslendi: ${res.total_fetched} bağlantı çekildi (${res.created_shadow_profiles} yeni profil, ${res.matched_existing_profiles} mevcut eşleşme).`,
      });
      setDirectHandle('');
      await loadMeta();
      onSynced();
    } catch (err: any) {
      setStatusMsg({ type: 'err', text: err?.message || 'Doğrudan senkronizasyon başarısız.' });
    } finally {
      setDirectLoading(false);
    }
  };

  return (
    <div className="rounded-2xl border border-indigo-500/30 bg-gradient-to-br from-slate-900 via-slate-900 to-indigo-950/40 p-5 space-y-5">
      {/* Başlık */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 text-base font-bold text-white">
            <Sparkles className="w-5 h-5 text-indigo-400" />
            Tek Tıkla Tam Otomatik Sosyal Bağlantı İndeksleme
          </div>
          <p className="text-xs text-slate-400 mt-1">
            Eklenti yok, yer imi yok, dosya indirme yok. Hangi tarayıcıda olursanız olun (Safari, Chrome, Mobil) tek tıkla hesabınızı bağlayın; sistem tüm bağlantılarınızı uçtan uca otomatik indekslesin.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={handleSyncAll}
            disabled={syncingAll}
            className="inline-flex items-center gap-1.5 rounded-full border border-indigo-400/50 bg-indigo-600/30 hover:bg-indigo-600/50 disabled:opacity-50 px-3.5 py-1.5 text-[11px] font-semibold text-indigo-100 transition"
          >
            {syncingAll ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RefreshCw className="w-3.5 h-3.5" />}
            Kayıtlı Tüm Hesaplarımı Şimdi Otomatik Eşitle
          </button>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-[11px] font-medium text-emerald-300">
            <ShieldCheck className="w-3.5 h-3.5" /> Kurulumsuz • Tüm Tarayıcılar
          </span>
        </div>
      </div>

      {statusMsg && (
        <div
          className={`rounded-lg border px-4 py-2.5 text-xs ${
            statusMsg.type === 'ok'
              ? 'border-emerald-500/40 bg-emerald-950/40 text-emerald-200'
              : 'border-rose-500/40 bg-rose-950/40 text-rose-200'
          }`}
        >
          {statusMsg.text}
        </div>
      )}

      {/* Açık Rıza ve Oturum Hatırlama */}
      <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-start gap-2 text-xs text-slate-200 cursor-pointer">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            className="mt-0.5"
          />
          <span>
            Açık rızamla seçtiğim sosyal medya hesabındaki <strong>tüm bağlantılarımın</strong> otomatik çekilip HowConnect graf ağıma indekslenmesini onaylıyorum.
          </span>
        </label>
        <label className="flex items-center gap-1.5 text-[11px] text-slate-400 cursor-pointer">
          <input
            type="checkbox"
            checked={rememberSession}
            onChange={(e) => setRememberSession(e.target.checked)}
          />
          Oturumu hatırla (sonraki eşitlemeler şifresiz tek tık)
        </label>
      </div>

      {/* 4 Ana Sosyal Medya Platform Kartı — Tek Tıkla Başlat */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        {MAJOR_PLATFORMS.map((p) => {
          const isSaved = Boolean(savedSessions[p.id]);
          const isStarting = startingPlatform === p.id;
          return (
            <div
              key={p.id}
              className={`rounded-xl border bg-gradient-to-br ${p.accent} p-4 flex flex-col justify-between space-y-3`}
            >
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-bold text-white">{p.name}</span>
                  {isSaved ? (
                    accountHealth[p.id]?.state === 'EXPIRED' ? (
                      <span
                        className="inline-flex items-center gap-1 rounded-full bg-amber-500/20 px-2 py-0.5 text-[10px] font-medium text-amber-300"
                        title={accountHealth[p.id]?.message || ''}
                      >
                        Yeniden Giriş Gerekli
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
                        <CheckCircle2 className="w-3 h-3" /> Hazır
                      </span>
                    )
                  ) : (
                    <span className="rounded-full bg-slate-800/90 px-2 py-0.5 text-[10px] text-slate-400">
                      Bağlı Değil
                    </span>
                  )}
                </div>
                <p className="text-[11px] text-slate-300 leading-relaxed">{p.desc}</p>
              </div>

              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  disabled={!consent || isStarting}
                  onClick={() => handleOneClickStart(p.id)}
                  className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-45 px-3 py-2 text-xs font-semibold text-white transition shadow-sm"
                >
                  {isStarting ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Zap className="w-3.5 h-3.5 text-amber-300" />
                  )}
                  {isSaved ? 'Tek Tıkla Güncelle' : 'Bağla & İndeksle'}
                </button>
                {isSaved && (
                  <button
                    type="button"
                    onClick={() => handleForgetSession(p.id)}
                    className="rounded-lg border border-slate-700 bg-slate-900/90 hover:bg-rose-950/60 hover:border-rose-500/40 p-2 text-slate-400 hover:text-rose-300 transition"
                    title="Kayıtlı oturumu unut"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* Açık Ağlar: Bluesky, GitHub, Mastodon — Sadece Kullanıcı Adı */}
      <form
        onSubmit={handleDirectSync}
        className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 flex flex-wrap items-center gap-2.5"
      >
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-200 mr-2">
          <Globe className="w-4 h-4 text-cyan-400" />
          Diğer Açık Ağlar:
        </div>
        <select
          value={directPlatform}
          onChange={(e) => setDirectPlatform(e.target.value as 'bluesky' | 'github' | 'mastodon')}
          className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
        >
          <option value="bluesky">Bluesky</option>
          <option value="github">GitHub</option>
          <option value="mastodon">Mastodon</option>
        </select>
        <input
          value={directHandle}
          onChange={(e) => setDirectHandle(e.target.value)}
          placeholder={DIRECT_PLACEHOLDERS[directPlatform]}
          className="flex-1 min-w-[180px] rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white placeholder-slate-500"
        />
        <select
          value={directRel}
          onChange={(e) => setDirectRel(e.target.value as RelationshipType)}
          className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
        >
          {Object.entries(RELATIONSHIP_LABELS).map(([k, label]) => (
            <option key={k} value={k}>
              {label}
            </option>
          ))}
        </select>
        <button
          type="submit"
          disabled={directLoading || !consent || !directHandle.trim()}
          className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-45 px-3.5 py-1.5 text-xs font-semibold text-white transition"
        >
          {directLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Zap className="w-3.5 h-3.5" />}
          İndeksle
        </button>
      </form>

      {/* Son Senkronizasyon Geçmişi */}
      {jobs.length > 0 && (
        <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3 space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-200">
              Son Otomatik Senkronizasyon İşlemleri
            </span>
            <button
              type="button"
              onClick={loadMeta}
              className="inline-flex items-center gap-1 text-[11px] text-indigo-300 hover:text-indigo-200"
            >
              <RefreshCw className="w-3 h-3" /> Yenile
            </button>
          </div>
          <div className="divide-y divide-slate-800/80 max-h-36 overflow-y-auto">
            {jobs.slice(0, 6).map((job) => (
              <div key={job.id} className="py-1.5 flex items-center justify-between text-[11px]">
                <div className="flex items-center gap-2">
                  <span className="uppercase font-bold text-white">{job.platform}</span>
                  {job.handle && <span className="text-slate-400">({job.handle})</span>}
                  <span className="text-slate-500">
                    •{' '}
                    {job.method === 'auto_browser'
                      ? 'Tam Otomatik Motor'
                      : job.method === 'scheduled_auto'
                      ? 'Periyodik Otomatik Eşitleme'
                      : job.method === 'direct_api'
                      ? 'Doğrudan API'
                      : 'Tarayıcı Köprüsü'}
                  </span>
                </div>
                <div className="flex items-center gap-3">
                  <span className="text-emerald-300 font-medium">
                    {job.total_fetched} bağlantı ({job.created_shadows} yeni, {job.matched_existing} eşleşme)
                  </span>
                  <span
                    title={job.error_message || ''}
                    className={`px-1.5 py-0.5 rounded text-[10px] ${
                      job.status === 'COMPLETED'
                        ? 'bg-emerald-500/20 text-emerald-300'
                        : job.status === 'RUNNING'
                        ? 'bg-amber-500/20 text-amber-300'
                        : 'bg-rose-500/20 text-rose-300'
                    }`}
                  >
                    {job.status === 'COMPLETED' ? 'Tamamlandı' : job.status === 'RUNNING' ? 'Sürüyor' : 'Hata'}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Canlı Tek Tıkla Otomatik İndeksleme Modalı */}
      {activeSession && (
        <AutoBrowserSyncModal
          session={activeSession}
          onClose={async (completed) => {
            setActiveSession(null);
            await loadMeta();
            if (completed) onSynced();
          }}
        />
      )}
    </div>
  );
};
