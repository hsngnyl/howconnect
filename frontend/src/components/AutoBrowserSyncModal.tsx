import React, { useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  CornerDownLeft,
  Delete,
  Loader2,
  Play,
  ShieldCheck,
  X,
  XCircle,
} from 'lucide-react';
import { api } from '../api/client';

interface MergeCandidate {
  user_id: string;
  full_name: string;
  city?: string | null;
  country?: string | null;
  company?: string | null;
  job_title?: string | null;
  social_handles: Record<string, string>;
  connections_count: number;
  match_score: number;
  match_reasons: string[];
}

interface AutoSyncStatus {
  session_id: string;
  platform: string;
  status:
    | 'STARTING'
    | 'WAITING_LOGIN'
    | 'WAITING_MERGE_DECISION'
    | 'SYNCING'
    | 'COMPLETED'
    | 'FAILED'
    | 'CANCELLED';
  status_message: string;
  current_url?: string;
  saved_session_used?: boolean;
  collected_count: number;
  indexed_count: number;
  created_shadows: number;
  matched_existing: number;
  error?: string | null;
  auth_mode?: boolean;
  auth_token?: string | null;
  auth_user?: any | null;
  auth_is_new_user?: boolean;
  merge_candidates?: MergeCandidate[];
  pending_social_profile?: {
    platform: string;
    handle: string;
    full_name: string;
  } | null;
  mobile?: boolean;
  viewport?: { width: number; height: number };
}

interface AutoBrowserSyncModalProps {
  session: AutoSyncStatus;
  mode?: 'sync' | 'auth';
  onClose: (completed: boolean) => void;
  onAuthReady?: (token: string, user: any) => void;
}

const PLATFORM_NAMES: Record<string, string> = {
  linkedin: 'LinkedIn',
  instagram: 'Instagram',
  x: 'X (Twitter)',
  facebook: 'Facebook',
};

export const AutoBrowserSyncModal: React.FC<AutoBrowserSyncModalProps> = ({
  session: initialSession,
  mode = 'sync',
  onClose,
  onAuthReady,
}) => {
  const [state, setState] = useState<AutoSyncStatus>(initialSession);
  const [frameUrl, setFrameUrl] = useState<string | null>(null);
  const [quickText, setQuickText] = useState('');
  const [isMaskInput, setIsMaskInput] = useState(false);
  const [sending, setSending] = useState(false);
  const [fastIdentifier, setFastIdentifier] = useState('');
  const [fastPassword, setFastPassword] = useState('');
  const [fastSubmitting, setFastSubmitting] = useState(false);
  const [fastNotice, setFastNotice] = useState<string | null>(null);
  const imgRef = useRef<HTMLImageElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mobileInputRef = useRef<HTMLInputElement | null>(null);
  const prevBlobRef = useRef<string | null>(null);
  const [clickMarker, setClickMarker] = useState<{ xPct: number; yPct: number } | null>(null);
  const [mobileBridgeVal, setMobileBridgeVal] = useState('');

  const isMobileDevice =
    Boolean(state.mobile) ||
    (typeof window !== 'undefined' &&
      (window.innerWidth < 768 || /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent)));

  const isAuthMode = mode === 'auth' || Boolean(state.auth_mode);
  const viewportW = state.viewport?.width || 920;
  const viewportH = state.viewport?.height || 680;
  const sessionId = state.session_id;
  const isActive =
    state.status === 'STARTING' ||
    state.status === 'WAITING_LOGIN' ||
    state.status === 'WAITING_MERGE_DECISION' ||
    state.status === 'SYNCING';
  const [mergeSubmitting, setMergeSubmitting] = useState(false);

  // Durum takibi
  useEffect(() => {
    if (!isActive) return;
    let alive = true;
    const poll = async () => {
      try {
        const next = isAuthMode
          ? await api.getSocialAuthStatus(sessionId)
          : await api.getAutoSyncStatus(sessionId);
        if (alive) setState(next);
      } catch {
        // yoksay
      }
    };
    const timer = window.setInterval(poll, 1000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [sessionId, isActive, isAuthMode]);

  const refreshFrameNow = async () => {
    try {
      const url = isAuthMode
        ? await api.fetchSocialAuthFrameBlobUrl(sessionId)
        : await api.fetchAutoSyncFrameBlobUrl(sessionId);
      if (url) {
        if (prevBlobRef.current) URL.revokeObjectURL(prevBlobRef.current);
        prevBlobRef.current = url;
        setFrameUrl(url);
      }
    } catch {
      // yoksay
    }
  };

  // Canlı giriş ekranı karesi (yalnızca giriş beklenirken aktif)
  useEffect(() => {
    if (state.status !== 'WAITING_LOGIN' && state.status !== 'STARTING') return;
    let alive = true;
    let inFlight = false;

    const fetchFrame = async () => {
      if (inFlight) return;
      inFlight = true;
      try {
        const url = isAuthMode
          ? await api.fetchSocialAuthFrameBlobUrl(sessionId)
          : await api.fetchAutoSyncFrameBlobUrl(sessionId);
        if (alive && url) {
          if (prevBlobRef.current) URL.revokeObjectURL(prevBlobRef.current);
          prevBlobRef.current = url;
          setFrameUrl(url);
        }
      } catch {
        // yoksay
      } finally {
        inFlight = false;
      }
    };

    fetchFrame();
    const timer = window.setInterval(fetchFrame, 300);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [sessionId, state.status, isAuthMode]);

  useEffect(() => {
    return () => {
      if (prevBlobRef.current) URL.revokeObjectURL(prevBlobRef.current);
    };
  }, []);

  const sendInput = (payload: {
    type: 'click' | 'type' | 'key' | 'scroll';
    x?: number;
    y?: number;
    text?: string;
    key?: string;
    deltaY?: number;
  }) => {
    return isAuthMode
      ? api.sendSocialAuthInput(sessionId, payload)
      : api.sendAutoSyncInput(sessionId, payload);
  };

  const handleImageClick = async (e: React.MouseEvent<HTMLImageElement>) => {
    if (state.status !== 'WAITING_LOGIN' || !imgRef.current) return;
    const rect = imgRef.current.getBoundingClientRect();
    const xPct = ((e.clientX - rect.left) / rect.width) * 100;
    const yPct = ((e.clientY - rect.top) / rect.height) * 100;
    const x = (xPct / 100) * viewportW;
    const y = (yPct / 100) * viewportH;
    setClickMarker({ xPct, yPct });
    if (isMobileDevice && mobileInputRef.current) {
      mobileInputRef.current.focus();
    } else {
      containerRef.current?.focus();
    }
    await sendInput({ type: 'click', x, y }).catch(() => {});
    await refreshFrameNow();
  };

  const handleMobileBridgeChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const val = e.target.value;
    if (!val) return;
    setMobileBridgeVal('');
    await sendInput({ type: 'type', text: val }).catch(() => {});
    await refreshFrameNow();
  };

  const handleMobileBridgeKeyDown = async (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Backspace' || e.key === 'Enter' || e.key === 'Tab') {
      e.preventDefault();
      await sendInput({ type: 'key', key: e.key }).catch(() => {});
      await refreshFrameNow();
    }
  };

  const handleWheel = async (e: React.WheelEvent<HTMLDivElement>) => {
    if (state.status !== 'WAITING_LOGIN') return;
    await sendInput({ type: 'scroll', deltaY: e.deltaY }).catch(() => {});
  };

  const handleKeyDown = async (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (state.status !== 'WAITING_LOGIN') return;
    if ((e.target as HTMLElement)?.tagName === 'INPUT') return;

    const specialKeys = [
      'Enter',
      'Backspace',
      'Tab',
      'Escape',
      'ArrowUp',
      'ArrowDown',
      'ArrowLeft',
      'ArrowRight',
      'Delete',
    ];
    if (specialKeys.includes(e.key)) {
      e.preventDefault();
      await sendInput({ type: 'key', key: e.key }).catch(() => {});
      await refreshFrameNow();
      return;
    }
    // Option+Q (@), AltGr+Q (@) dahil tek karakterlik tüm tuşları aktar
    const isShortcut = e.metaKey || (e.ctrlKey && !e.altKey);
    if (e.key.length === 1 && !isShortcut) {
      e.preventDefault();
      await sendInput({ type: 'type', text: e.key }).catch(() => {});
      await refreshFrameNow();
    }
  };

  const handleQuickSend = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!quickText) return;
    setSending(true);
    try {
      await sendInput({ type: 'type', text: quickText });
      setQuickText('');
      await refreshFrameNow();
    } finally {
      setSending(false);
    }
  };

  const handleSendSpecialKey = async (key: string) => {
    await sendInput({ type: 'key', key }).catch(() => {});
    await refreshFrameNow();
  };

  const handleConfirmLoggedIn = async () => {
    const updated = isAuthMode
      ? await api.confirmSocialAuthLogin(sessionId).catch(() => null)
      : await api.confirmAutoSyncLogin(sessionId).catch(() => null);
    if (updated) setState(updated);
  };

  const handleFastLoginSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!fastIdentifier.trim() || !fastPassword) return;
    setFastSubmitting(true);
    setFastNotice(null);
    try {
      const res = isAuthMode
        ? await api.sendSocialAuthCredentials(sessionId, fastIdentifier.trim(), fastPassword)
        : await api.sendAutoSyncCredentials(sessionId, fastIdentifier.trim(), fastPassword);
      setFastPassword('');
      setFastNotice(res.message);
      await refreshFrameNow();
    } catch (err: any) {
      setFastNotice(err?.message || 'Bilgiler gönderilemedi; aşağıdaki ekrandan giriş yapabilirsiniz.');
    } finally {
      setFastSubmitting(false);
    }
  };

  const handleMergeDecision = async (action: 'merge' | 'create_new', targetUserId?: string) => {
    setMergeSubmitting(true);
    try {
      const updated = await api.submitSocialMergeDecision(sessionId, {
        action,
        target_user_id: targetUserId,
      });
      setState(updated);
    } catch (err: any) {
      setFastNotice(err?.message || 'Birleştirme kararı uygulanamadı.');
    } finally {
      setMergeSubmitting(false);
    }
  };

  const handleEnterAppNow = () => {
    if (isAuthMode && state.auth_token && state.auth_user && onAuthReady) {
      onAuthReady(state.auth_token, state.auth_user);
    } else {
      onClose(true);
    }
  };

  const handleCancelOrClose = async () => {
    // Sosyal giriş modunda kimlik doğrulandıysa oturumu iptal etmeden panele geçir
    if (isAuthMode && state.auth_token && state.auth_user && onAuthReady) {
      onAuthReady(state.auth_token, state.auth_user);
      return;
    }
    if (isActive) {
      if (isAuthMode) {
        await api.cancelSocialAuthSession(sessionId).catch(() => {});
      } else {
        await api.cancelAutoSyncSession(sessionId).catch(() => {});
      }
    }
    onClose(state.status === 'COMPLETED' || state.indexed_count > 0);
  };

  const platformName = PLATFORM_NAMES[state.platform] || state.platform;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-3 sm:p-6">
      <div className="w-full max-w-4xl rounded-2xl border border-slate-700 bg-slate-900 shadow-2xl overflow-hidden flex flex-col max-h-[94vh]">
        {/* Üst Başlık */}
        <div className="flex items-center justify-between px-5 py-3.5 border-b border-slate-800 bg-slate-950/80">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex items-center justify-center w-8 h-8 rounded-lg bg-indigo-600/20 text-indigo-300 font-bold text-xs uppercase">
              {state.platform.slice(0, 2)}
            </span>
            <div>
              <div className="text-sm font-bold text-white">
                {platformName} — {isAuthMode ? 'Sosyal Giriş & Otomatik İndeksleme' : 'Tek Tıkla Otomatik Bağlantı İndeksleme'}
              </div>
              <div className="text-[11px] text-slate-400 flex items-center gap-1.5">
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
                Şifreniz sistemde saklanmaz; oturum yalnızca sizin onayınızla çalışır.
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={handleCancelOrClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white transition"
            title="Kapat"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* İçerik */}
        <div className="p-4 sm:p-5 overflow-y-auto space-y-4">
          {/* Durum çubuğu */}
          <div className="rounded-xl border border-slate-800 bg-slate-950 px-4 py-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5 text-xs text-slate-200">
              {isActive && <Loader2 className="w-4 h-4 text-indigo-400 animate-spin shrink-0" />}
              {state.status === 'COMPLETED' && (
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              )}
              {(state.status === 'FAILED' || state.status === 'CANCELLED') && (
                <XCircle className="w-4 h-4 text-rose-400 shrink-0" />
              )}
              <span>{state.status_message}</span>
            </div>
            {state.status === 'WAITING_LOGIN' && (
              <button
                type="button"
                onClick={handleConfirmLoggedIn}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-white transition"
              >
                <Play className="w-3.5 h-3.5" /> Giriş Yaptım, Devam Et
              </button>
            )}
          </div>

          {/* Aşama 1: Hızlı Giriş Formu + Canlı Etkileşimli Ekran */}
          {(state.status === 'STARTING' || state.status === 'WAITING_LOGIN') && (
            <div className="space-y-3">
              <form
                onSubmit={handleFastLoginSubmit}
                className="rounded-xl border border-indigo-500/40 bg-indigo-950/25 p-3.5 space-y-2.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-indigo-200">
                    Tek Adımda Hızlı Giriş ({platformName})
                  </span>
                  <span className="text-[10px] text-slate-400">
                    2FA / onay kodu gerekirse aşağıdaki canlı ekranda görünür
                  </span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-12 gap-2">
                  <input
                    type="text"
                    required
                    value={fastIdentifier}
                    onChange={(e) => setFastIdentifier(e.target.value)}
                    placeholder="E-posta, telefon veya kullanıcı adı"
                    className="sm:col-span-5 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
                  />
                  <input
                    type="password"
                    required
                    value={fastPassword}
                    onChange={(e) => setFastPassword(e.target.value)}
                    placeholder="Şifre"
                    className="sm:col-span-4 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white focus:border-indigo-500 focus:outline-none"
                  />
                  <button
                    type="submit"
                    disabled={
                      fastSubmitting ||
                      state.status !== 'WAITING_LOGIN' ||
                      !fastIdentifier.trim() ||
                      !fastPassword
                    }
                    className="sm:col-span-3 inline-flex items-center justify-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-45 px-3 py-2 text-xs font-semibold text-white transition"
                  >
                    {(fastSubmitting || state.status === 'STARTING') && (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    )}
                    {state.status === 'STARTING'
                      ? 'Hazırlanıyor...'
                      : fastSubmitting
                      ? 'Gönderiliyor...'
                      : 'Hızlı Giriş Yap'}
                  </button>
                </div>
                {fastNotice && (
                  <div className="text-[11px] text-emerald-300">{fastNotice}</div>
                )}
              </form>

              <div
                ref={containerRef}
                tabIndex={0}
                onKeyDown={handleKeyDown}
                onWheel={handleWheel}
                className={`relative rounded-xl border border-indigo-500/40 bg-slate-950 overflow-hidden outline-none focus:ring-2 focus:ring-indigo-500/60 ${
                  viewportW < viewportH ? 'max-w-[420px] mx-auto' : ''
                }`}
                style={{ aspectRatio: `${viewportW} / ${viewportH}` }}
              >
                {/* Mobil cihazlarda dokununca sanal klavyenin otomatik açılması için gizli köprü alanı */}
                <input
                  ref={mobileInputRef}
                  type="text"
                  value={mobileBridgeVal}
                  onChange={handleMobileBridgeChange}
                  onKeyDown={handleMobileBridgeKeyDown}
                  autoCapitalize="none"
                  autoCorrect="off"
                  autoComplete="off"
                  aria-label="Mobil klavye girişi"
                  className="sr-only"
                />
                {frameUrl ? (
                  <>
                    <img
                      ref={imgRef}
                      src={frameUrl}
                      onClick={handleImageClick}
                      alt={`${platformName} canlı oturum`}
                      draggable={false}
                      className="w-full h-full object-contain cursor-text select-none"
                    />
                    {clickMarker && (
                      <span
                        className="pointer-events-none absolute w-3 h-3 -ml-1.5 -mt-1.5 rounded-full border-2 border-indigo-400 bg-indigo-400/30 animate-pulse"
                        style={{ left: `${clickMarker.xPct}%`, top: `${clickMarker.yPct}%` }}
                      />
                    )}
                  </>
                ) : (
                  <div className="w-full h-full flex flex-col items-center justify-center gap-3 text-slate-400 text-xs">
                    <Loader2 className="w-7 h-7 text-indigo-400 animate-spin" />
                    <span>{platformName} güvenli giriş ekranı yükleniyor...</span>
                  </div>
                )}
              </div>

              {state.status === 'WAITING_LOGIN' && (
                <div className="rounded-xl border border-slate-800 bg-slate-950/90 p-3 flex flex-wrap items-center gap-2">
                  <form onSubmit={handleQuickSend} className="flex-1 flex items-center gap-2 min-w-[240px]">
                    <input
                      type={isMaskInput ? 'password' : 'text'}
                      value={quickText}
                      onChange={(e) => setQuickText(e.target.value)}
                      placeholder="Yukarıdaki kutuya tıklayın; doğrudan yazabilir veya buradan gönderebilirsiniz..."
                      className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white placeholder-slate-500"
                    />
                    <label className="flex items-center gap-1 text-[11px] text-slate-400 cursor-pointer whitespace-nowrap">
                      <input
                        type="checkbox"
                        checked={isMaskInput}
                        onChange={(e) => setIsMaskInput(e.target.checked)}
                      />
                      Gizle
                    </label>
                    <button
                      type="submit"
                      disabled={sending || !quickText}
                      className="rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 px-3 py-1.5 text-xs font-semibold text-white"
                    >
                      Yaz
                    </button>
                  </form>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => handleSendSpecialKey('Enter')}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 px-2.5 py-1.5 text-xs text-slate-200"
                      title="Enter gönder"
                    >
                      <CornerDownLeft className="w-3.5 h-3.5" /> Enter
                    </button>
                    <button
                      type="button"
                      onClick={() => handleSendSpecialKey('Backspace')}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 px-2.5 py-1.5 text-xs text-slate-200"
                      title="Sil (Backspace)"
                    >
                      <Delete className="w-3.5 h-3.5" /> Sil
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Aşama 1.5: Aynı İsimli Kayıtlı Hesap Bulundu — Birleştirme Kararı */}
          {state.status === 'WAITING_MERGE_DECISION' && (
            <div className="rounded-2xl border border-amber-500/40 bg-amber-950/20 p-5 space-y-4">
              <div className="space-y-1">
                <div className="text-sm font-bold text-amber-300">
                  Bu Hesap Size Mi Ait? (Mevcut Kayıtlı Hesap Bulundu)
                </div>
                <p className="text-xs text-slate-300 leading-relaxed">
                  <strong>{platformName}</strong> üzerinden{' '}
                  <strong>{state.pending_social_profile?.full_name}</strong> adıyla giriş yaptınız.
                  Sistemde aynı isme sahip kayıtlı hesap(lar) bulundu. Hesaplarınızı tek hesapta{' '}
                  <strong>veri kaybı olmadan</strong> birleştirebilirsiniz:
                </p>
              </div>

              <div className="space-y-2.5">
                {(state.merge_candidates || []).map((cand) => {
                  const platforms = Object.entries(cand.social_handles || {})
                    .filter(([, v]) => Boolean(v))
                    .map(([k, v]) => `${k}: ${v}`);
                  return (
                    <div
                      key={cand.user_id}
                      className="rounded-xl border border-slate-700 bg-slate-950 p-4 flex flex-wrap items-center justify-between gap-3"
                    >
                      <div className="space-y-1">
                        <div className="text-sm font-bold text-white flex items-center gap-2">
                          {cand.full_name}
                          <span className="rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
                            {cand.connections_count} mevcut bağlantı
                          </span>
                        </div>
                        <div className="text-xs text-slate-400">
                          {[cand.job_title, cand.company, cand.city, cand.country]
                            .filter(Boolean)
                            .join(' • ') || 'Kayıtlı üye'}
                        </div>
                        {platforms.length > 0 && (
                          <div className="text-[11px] text-indigo-300">
                            Bağlı hesaplar: {platforms.join(' • ')}
                          </div>
                        )}
                      </div>
                      <button
                        type="button"
                        disabled={mergeSubmitting}
                        onClick={() => handleMergeDecision('merge', cand.user_id)}
                        className="rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 px-4 py-2 text-xs font-semibold text-white transition"
                      >
                        {mergeSubmitting ? 'Birleştiriliyor...' : 'Evet, Bu Benim — Birleştir'}
                      </button>
                    </div>
                  );
                })}
              </div>

              <button
                type="button"
                disabled={mergeSubmitting}
                onClick={() => handleMergeDecision('create_new')}
                className="w-full rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 py-2.5 text-xs font-medium text-slate-300 transition"
              >
                Hayır, Farklı Bir Kişiyim — Yeni Hesap Oluştur
              </button>
            </div>
          )}

          {/* Aşama 2 & 3: Tam Otomatik İndeksleme İlerlemesi / Sonuç */}
          {(state.status === 'SYNCING' ||
            state.status === 'COMPLETED' ||
            state.status === 'FAILED' ||
            state.status === 'CANCELLED') && (
            <div className="rounded-2xl border border-slate-800 bg-slate-950 p-6 space-y-5 text-center">
              {isAuthMode && state.auth_user && (
                <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-4 py-1.5 text-xs text-emerald-300">
                  <CheckCircle2 className="w-4 h-4" />
                  <span>
                    Hoş geldiniz, <strong>{state.auth_user.full_name}</strong>!{' '}
                    {state.auth_is_new_user ? 'Hesabınız oluşturuldu.' : 'Hesabınıza giriş yapıldı.'}
                  </span>
                </div>
              )}

              {state.status === 'SYNCING' && (
                <div className="flex flex-col items-center gap-2">
                  <div className="w-12 h-12 rounded-full bg-indigo-600/20 flex items-center justify-center">
                    <Loader2 className="w-6 h-6 text-indigo-400 animate-spin" />
                  </div>
                  <div className="text-base font-bold text-white">
                    Tüm {platformName} Bağlantılarınız Otomatik İndeksleniyor...
                  </div>
                  <p className="text-xs text-slate-400 max-w-md">
                    Sistem tüm listenizi eksiksiz çekip graf ağınıza işliyor.
                  </p>
                </div>
              )}

              {state.status === 'COMPLETED' && (
                <div className="flex flex-col items-center gap-2">
                  <div className="w-12 h-12 rounded-full bg-emerald-500/20 flex items-center justify-center">
                    <CheckCircle2 className="w-7 h-7 text-emerald-400" />
                  </div>
                  <div className="text-base font-bold text-emerald-300">
                    {platformName} Senkronizasyonu Tamamlandı!
                  </div>
                </div>
              )}

              {state.status === 'FAILED' && (
                <div className="flex flex-col items-center gap-2">
                  <div className="w-12 h-12 rounded-full bg-rose-500/20 flex items-center justify-center">
                    <XCircle className="w-7 h-7 text-rose-400" />
                  </div>
                  <div className="text-base font-bold text-rose-300">
                    {platformName} Senkronizasyonu Başarısız Oldu
                  </div>
                </div>
              )}

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 max-w-2xl mx-auto">
                <div className="rounded-xl border border-slate-800 bg-slate-900 p-3">
                  <div className="text-[11px] text-slate-400">Bulunan Bağlantı</div>
                  <div className="text-2xl font-bold text-white mt-0.5">{state.collected_count}</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900 p-3">
                  <div className="text-[11px] text-slate-400">Grafa İndekslenen</div>
                  <div className="text-2xl font-bold text-indigo-300 mt-0.5">{state.indexed_count}</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900 p-3">
                  <div className="text-[11px] text-slate-400">Yeni Profil</div>
                  <div className="text-2xl font-bold text-emerald-300 mt-0.5">{state.created_shadows}</div>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-900 p-3">
                  <div className="text-[11px] text-slate-400">Mevcut Eşleşme</div>
                  <div className="text-2xl font-bold text-amber-300 mt-0.5">{state.matched_existing}</div>
                </div>
              </div>

              <div className="flex flex-wrap justify-center gap-3 pt-2">
                {isAuthMode && state.auth_token && state.auth_user && state.status === 'SYNCING' && (
                  <button
                    type="button"
                    onClick={handleEnterAppNow}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-5 py-2 text-xs font-semibold text-white transition"
                  >
                    Haritaya Geç (Arka Planda Devam Etsin) <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                )}

                {state.status === 'SYNCING' && !isAuthMode ? (
                  <button
                    type="button"
                    onClick={handleCancelOrClose}
                    className="rounded-lg border border-rose-500/40 bg-rose-950/40 hover:bg-rose-900/50 px-5 py-2 text-xs font-semibold text-rose-200 transition"
                  >
                    Durdur ve Şu Ana Kadar Bulunanları Kaydet
                  </button>
                ) : state.status !== 'SYNCING' ? (
                  <button
                    type="button"
                    onClick={handleEnterAppNow}
                    className="rounded-lg bg-emerald-600 hover:bg-emerald-500 px-6 py-2 text-xs font-semibold text-white transition"
                  >
                    {isAuthMode ? 'Haritayı & Bağlantılarımı Aç' : 'Tamam & Grafı Güncelle'}
                  </button>
                ) : null}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
