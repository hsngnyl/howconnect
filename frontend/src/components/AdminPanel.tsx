import React, { useEffect, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  BadgeCheck,
  Clock,
  Database,
  Download,
  Eye,
  FileWarning,
  Globe2,
  Languages,
  Layers,
  MapPin,
  Merge,
  Network,
  Pause,
  Play,
  Plus,
  Radio,
  RefreshCw,
  Save,
  Search,
  ShieldCheck,
  Square,
  Trash2,
  UserCheck,
  Users,
  X,
} from 'lucide-react';
import { API_BASE, api } from '../api/client';
import type { GraphSnapshot } from '../types';
import { WorldMapCanvas } from './WorldMapCanvas';
import { AdminGlobalNetworkView } from './AdminGlobalNetworkView';

type AdminSubTab = 'overview' | 'discovery' | 'indexed' | 'network' | 'map';

export const AdminPanel: React.FC = () => {
  const [subTab, setSubTab] = useState<AdminSubTab>('overview');
  const [data, setData] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // İndekslenen kişiler & bağlantılar gezgini
  const [indexedSubMode, setIndexedSubMode] = useState<'profiles' | 'connections'>('profiles');
  const [searchQ, setSearchQ] = useState('');
  const [typeFilter, setTypeFilter] = useState<'ALL' | 'REGISTERED' | 'SHADOW'>('ALL');
  const [platformFilter, setPlatformFilter] = useState('');
  const [sortFilter, setSortFilter] = useState<'newest' | 'connections_desc' | 'name_asc'>('newest');
  const [ownerFilter, setOwnerFilter] = useState<string>('');
  const [hasLocationOnly, setHasLocationOnly] = useState(false);
  const [page, setPage] = useState(1);
  const [indexedData, setIndexedData] = useState<any | null>(null);
  const [indexedLoading, setIndexedLoading] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);

  // İndekslenen bağlantılar (köprü kenarları) gezgini
  const [connSearchQ, setConnSearchQ] = useState('');
  const [connPlatformFilter, setConnPlatformFilter] = useState('');
  const [connRelFilter, setConnRelFilter] = useState('');
  const [connPage, setConnPage] = useState(1);
  const [connectionsData, setConnectionsData] = useState<any | null>(null);
  const [connectionsLoading, setConnectionsLoading] = useState(false);

  // İnceleme & Düzenleme modalı
  const [inspectDetail, setInspectDetail] = useState<any | null>(null);
  const [inspectConnSearch, setInspectConnSearch] = useState('');
  const [editForm, setEditForm] = useState<any | null>(null);
  const [savingEdit, setSavingEdit] = useState(false);

  // Global Dünya Haritası & Zamanlayıcı & Otonom Keşif
  const [globalMap, setGlobalMap] = useState<GraphSnapshot | null>(null);
  const [globalMapLoading, setGlobalMapLoading] = useState(false);
  const [schedulerStatus, setSchedulerStatus] = useState<any | null>(null);
  const [runningSweep, setRunningSweep] = useState(false);
  const [discoveryStatus, setDiscoveryStatus] = useState<any | null>(null);
  const [runningDiscovery, setRunningDiscovery] = useState(false);
  const [runningAutoMerge, setRunningAutoMerge] = useState(false);
  const [discoverySeedInput, setDiscoverySeedInput] = useState('');
  const [customQueryInput, setCustomQueryInput] = useState('');
  const wasDiscoveryRunningRef = useRef(false);

  const loadOverview = async () => {
    setLoading(true);
    setError(null);
    try {
      const [res, sched, disc] = await Promise.all([
        api.getAdminOverview(),
        api.getAdminSchedulerStatus().catch(() => null),
        api.getAdminDiscoveryStatus().catch(() => null),
      ]);
      setData(res);
      if (sched) setSchedulerStatus(sched);
      if (disc) setDiscoveryStatus(disc);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleRunDiscoveryNow = async (searchQuery?: string) => {
    setRunningDiscovery(true);
    try {
      const extraSeeds: Record<string, string[]> = {};
      const trimmed = discoverySeedInput.trim();
      if (trimmed) {
        const list = trimmed
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean);
        if (list.length > 0) {
          extraSeeds.bluesky = list.filter((s) => s.includes('.') && !s.includes('@'));
          extraSeeds.mastodon = list.filter((s) => s.includes('@'));
          extraSeeds.github = list.filter((s) => !s.includes('.') && !s.includes('@'));
        }
      }
      const res = await api.runAdminDiscoveryNow({
        seed_handles: Object.keys(extraSeeds).length > 0 ? extraSeeds : undefined,
        max_profiles_per_platform: discoveryStatus?.max_profiles_per_platform || 4,
        search_query: searchQuery?.trim() || undefined,
      });
      setDiscoveryStatus(res);
      setNotice(
        searchQuery
          ? `"${searchQuery}" için girişsiz küresel arama-tarama başlatıldı.`
          : 'Otonom küresel sosyal ağ keşif turu başlatıldı (giriş, şifre ve onay gerektirmeden).'
      );
    } catch (err: any) {
      setError(err.message);
    } finally {
      setRunningDiscovery(false);
    }
  };

  const handleStopDiscovery = async () => {
    try {
      const res = await api.stopAdminDiscovery();
      setDiscoveryStatus(res);
      setNotice('Aktif tarama için durdurma sinyali gönderildi.');
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleAddDiscoveryQueue = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    const raw = customQueryInput.trim();
    if (!raw) return;
    const queries = raw
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    if (queries.length === 0) return;
    try {
      const res = await api.addAdminDiscoveryQueue({ queries });
      setDiscoveryStatus(res);
      setCustomQueryInput('');
      setNotice(`Kuyruğa ${queries.length} küresel arama hedefi eklendi.`);
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleRunAutoMerge = async () => {
    setRunningAutoMerge(true);
    try {
      const res = await api.runAdminAutoMerge();
      if (res.merged_count > 0) {
        setNotice(
          `Otomatik eşleştirme tamamlandı: ${res.merged_count} aynı kişi (isim-soyisim, ülke, şehir, dil eşleşmesi) tek profilde birleştirildi.`
        );
      } else {
        setNotice('Otomatik eşleştirme kontrol edildi: birleştirilecek yeni mükerrer kayıt bulunamadı.');
      }
      await Promise.all([
        loadOverview(),
        subTab === 'indexed' ? loadIndexed() : Promise.resolve(),
        subTab === 'map' ? loadGlobalMap() : Promise.resolve(),
      ]);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setRunningAutoMerge(false);
    }
  };

  const handleToggleDiscoveryEnabled = async () => {
    if (!discoveryStatus) return;
    try {
      const updated = await api.updateAdminDiscoveryConfig({
        enabled: !discoveryStatus.enabled,
      });
      setDiscoveryStatus(updated);
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleToggleDiscoveryPlatform = async (plat: string) => {
    if (!discoveryStatus) return;
    const current: string[] = discoveryStatus.platforms_enabled || [];
    const next = current.includes(plat) ? current.filter((p) => p !== plat) : [...current, plat];
    try {
      const updated = await api.updateAdminDiscoveryConfig({ platforms_enabled: next });
      setDiscoveryStatus(updated);
    } catch (err: any) {
      setError(err.message);
    }
  };

  const handleRunSchedulerNow = async () => {
    setRunningSweep(true);
    try {
      const res = await api.runAdminSchedulerNow();
      setNotice(
        `Otomatik tarama başlatıldı: ${res.checked_sessions} kayıtlı oturum kontrol edildi, ${res.triggered_count} hesap arka planda güncelleniyor.`
      );
      const sched = await api.getAdminSchedulerStatus().catch(() => null);
      if (sched) setSchedulerStatus(sched);
    } finally {
      setRunningSweep(false);
    }
  };

  const loadIndexed = async (
    q = searchQ,
    pType = typeFilter,
    ownerId = ownerFilter,
    locOnly = hasLocationOnly,
    pg = page,
    plat = platformFilter,
    srt = sortFilter
  ) => {
    setIndexedLoading(true);
    try {
      const res = await api.listAdminIndexedProfiles({
        q,
        profile_type: pType,
        platform: plat || undefined,
        owner_id: ownerId || undefined,
        has_location: locOnly,
        sort: srt,
        page: pg,
        limit: 100,
      });
      setIndexedData(res);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setIndexedLoading(false);
    }
  };

  const loadConnections = async (
    q = connSearchQ,
    plat = connPlatformFilter,
    rel = connRelFilter,
    pg = connPage
  ) => {
    setConnectionsLoading(true);
    try {
      const res = await api.listAdminIndexedConnections({
        q,
        platform: plat || undefined,
        relationship_type: rel || undefined,
        page: pg,
        limit: 100,
      });
      setConnectionsData(res);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setConnectionsLoading(false);
    }
  };

  const viewMemberIndexed = (memberId: string) => {
    setOwnerFilter(memberId);
    setPage(1);
    setIndexedSubMode('profiles');
    setSubTab('indexed');
    loadIndexed(searchQ, typeFilter, memberId, hasLocationOnly, 1, platformFilter, sortFilter);
  };

  const loadGlobalMap = async (refresh = false) => {
    setGlobalMapLoading(true);
    try {
      const res = await api.getAdminGlobalMap(refresh);
      setGlobalMap(res);
    } catch (err: any) {
      setError(err?.message || 'Küresel harita yüklenemedi.');
    } finally {
      setGlobalMapLoading(false);
    }
  };

  useEffect(() => {
    loadOverview();
  }, []);

  useEffect(() => {
    if (subTab === 'indexed' && !indexedData) {
      loadIndexed();
    }
    if (subTab === 'map' && !globalMap) {
      loadGlobalMap();
    }
  }, [subTab]);

  // Otonom tarama çalışırken veya Otonom Tarama sekmesindeyken canlı izleme (3 sn)
  useEffect(() => {
    const isRunning = Boolean(discoveryStatus?.running);
    if (wasDiscoveryRunningRef.current && !isRunning) {
      api.getAdminOverview().then((o) => setData(o)).catch(() => {});
      if (subTab === 'indexed') loadIndexed();
      if (subTab === 'map') loadGlobalMap(true);
      else setGlobalMap(null);
    }
    wasDiscoveryRunningRef.current = isRunning;

    if (!isRunning && subTab !== 'discovery') return;
    const timer = window.setInterval(() => {
      api
        .getAdminDiscoveryStatus()
        .then((d) => setDiscoveryStatus(d))
        .catch(() => {});
    }, isRunning ? 2500 : 6000);
    return () => window.clearInterval(timer);
  }, [discoveryStatus?.running, subTab]);

  const handleToggleVerify = async (userId: string) => {
    await api.toggleMemberVerify(userId);
    await loadOverview();
  };

  const openInspect = async (profileId: string) => {
    const res = await api.inspectAdminProfile(profileId);
    setInspectConnSearch('');
    setInspectDetail(res);
    setEditForm({
      full_name: res.profile.full_name || '',
      city: res.profile.city || '',
      country: res.profile.country || '',
      languages_text: (res.profile.languages || []).join(', '),
      company: res.profile.company || '',
      job_title: res.profile.job_title || '',
      sector: res.profile.sector || '',
      university: res.profile.university || '',
      is_hidden: Boolean(res.profile.is_hidden),
      is_verified: Boolean(res.profile.is_verified),
    });
  };

  const handleSaveInspect = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inspectDetail || !editForm) return;
    setSavingEdit(true);
    try {
      const { languages_text, ...rest } = editForm;
      const languages = String(languages_text || '')
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
      await api.updateAdminProfile(inspectDetail.profile.id, { ...rest, languages });
      setNotice(`"${editForm.full_name}" profili güncellendi.`);
      await openInspect(inspectDetail.profile.id);
      await Promise.all([loadOverview(), loadIndexed(), loadGlobalMap()]);
    } finally {
      setSavingEdit(false);
    }
  };

  const handleMergePair = async (primaryId: string, secondaryId: string) => {
    const res = await api.mergeAdminProfiles(primaryId, secondaryId);
    setNotice(
      `"${res.merged_secondary_name}" kaydı "${res.primary_name}" hesabıyla veri kaybı olmadan birleştirildi.`
    );
    setSelectedIds([]);
    await Promise.all([loadOverview(), loadIndexed(), loadGlobalMap()]);
  };

  const handleDeleteProfile = async (profileId: string, name: string) => {
    if (!window.confirm(`"${name}" kaydını kalıcı olarak silmek istediğinize emin misiniz?`)) return;
    await api.deleteAdminProfile(profileId);
    setNotice(`"${name}" kaydı silindi.`);
    setInspectDetail(null);
    await Promise.all([loadOverview(), loadIndexed(), loadGlobalMap()]);
  };

  if (loading && !data) {
    return <div className="text-sm text-slate-400 p-6">Yönetim verileri yükleniyor...</div>;
  }

  if (error) {
    return (
      <div className="rounded-xl border border-red-500/40 bg-red-950/30 p-4 text-sm text-red-200">
        {error}
      </div>
    );
  }

  const s = data.summary;

  return (
    <div className="space-y-6">
      {/* Üst Başlık & Alt Sekmeler */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-white flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-indigo-400" /> HowConnect Yönetim Paneli
          </h2>
          <p className="text-xs text-slate-400">
            Üyeler, indekslenen tüm profiller, mükerrer birleştirme ve küresel dünya haritası
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex bg-slate-950 p-1 rounded-lg border border-slate-800">
            <button
              type="button"
              onClick={() => setSubTab('overview')}
              className={`px-3 py-1.5 rounded-md text-xs font-medium transition ${
                subTab === 'overview' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-white'
              }`}
            >
              Genel Bakış &amp; Üyeler
            </button>
            <button
              type="button"
              onClick={() => setSubTab('discovery')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition ${
                subTab === 'discovery' ? 'bg-cyan-600 text-white' : 'text-slate-400 hover:text-white'
              }`}
            >
              <Radio
                className={`w-3.5 h-3.5 ${
                  discoveryStatus?.running ? 'text-emerald-300 animate-pulse' : ''
                }`}
              />
              Otonom Tarama &amp; Kontrol
            </button>
            <button
              type="button"
              onClick={() => setSubTab('indexed')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition ${
                subTab === 'indexed' ? 'bg-amber-600 text-white' : 'text-slate-400 hover:text-white'
              }`}
            >
              <Database className="w-3.5 h-3.5" /> İndekslenenler &amp; Birleştir ({s.total_indexed_profiles})
            </button>
            <button
              type="button"
              onClick={() => setSubTab('network')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition ${
                subTab === 'network' ? 'bg-violet-600 text-white' : 'text-slate-400 hover:text-white'
              }`}
            >
              <Network className="w-3.5 h-3.5" /> Sinir Hücresi Ağı
            </button>
            <button
              type="button"
              onClick={() => setSubTab('map')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition ${
                subTab === 'map' ? 'bg-emerald-600 text-white' : 'text-slate-400 hover:text-white'
              }`}
            >
              <Globe2 className="w-3.5 h-3.5" /> Dünya Haritası
            </button>
          </div>
          <button
            type="button"
            onClick={async () => {
              const token = localStorage.getItem('baglanti_token');
              const resp = await fetch(`${API_BASE}/admin/export-profiles`, {
                headers: token ? { Authorization: `Bearer ${token}` } : {},
              });
              if (!resp.ok) return;
              const blob = await resp.blob();
              const url = URL.createObjectURL(blob);
              const a = document.createElement('a');
              a.href = url;
              a.download = 'howconnect_indexed_profiles.csv';
              a.click();
              URL.revokeObjectURL(url);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-950/50 hover:bg-indigo-900/60 px-3 py-1.5 text-xs text-indigo-200"
            title="Tüm indekslenen profilleri CSV olarak indir"
          >
            <Download className="w-3.5 h-3.5" /> CSV Dışa Aktar
          </button>
          <button
            onClick={() => {
              loadOverview();
              if (subTab === 'indexed') loadIndexed();
              if (subTab === 'map') loadGlobalMap();
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 px-3 py-1.5 text-xs text-slate-200"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Yenile
          </button>
        </div>
      </div>

      {notice && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/40 px-4 py-2.5 text-xs text-emerald-200 flex items-center justify-between">
          <span>{notice}</span>
          <button onClick={() => setNotice(null)} className="text-emerald-300 hover:text-white">
            ✕
          </button>
        </div>
      )}

      {/* ==================== 1. GENEL BAKIŞ & ÜYELER ==================== */}
      {subTab === 'overview' && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="text-xs text-slate-400 flex items-center gap-1.5">
                <Database className="w-4 h-4 text-cyan-400" /> Toplam İndekslenen
              </div>
              <div className="text-2xl font-bold text-white mt-1">{s.total_indexed_profiles}</div>
              <div className="text-[11px] text-slate-500">Üye + Gölge Profil</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="text-xs text-slate-400 flex items-center gap-1.5">
                <Users className="w-4 h-4 text-indigo-400" /> Kayıtlı Üye
              </div>
              <div className="text-2xl font-bold text-white mt-1">{s.registered_count}</div>
              <div className="text-[11px] text-slate-500">Rızalı aktif hesap</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="text-xs text-slate-400 flex items-center gap-1.5">
                <UserCheck className="w-4 h-4 text-emerald-400" /> Doğrulanmış Kişi
              </div>
              <div className="text-2xl font-bold text-emerald-300 mt-1">{s.verified_count}</div>
              <div className="text-[11px] text-slate-500">Kimliği onaylı profil</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="text-xs text-slate-400 flex items-center gap-1.5">
                <Layers className="w-4 h-4 text-amber-400" /> Gölge Profil
              </div>
              <div className="text-2xl font-bold text-amber-300 mt-1">{s.shadow_count}</div>
              <div className="text-[11px] text-slate-500">Listelerden indekslenen</div>
            </div>
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
              <div className="text-xs text-slate-400">Toplam Bağlantı (Kenar)</div>
              <div className="text-2xl font-bold text-white mt-1">{s.total_connections}</div>
              <div className="text-[11px] text-slate-500">
                {s.approved_intros}/{s.total_intros} onaylı tanıştırma
              </div>
            </div>
          </div>

          {/* Otomatik Periyodik Senkronizasyon Zamanlayıcısı */}
          {schedulerStatus && (
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-950/20 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="space-y-0.5">
                  <div className="text-sm font-semibold text-emerald-200 flex items-center gap-2 flex-wrap">
                    <Clock className="w-4 h-4 text-emerald-400" />
                    Otomatik Yeni Bağlantı Senkronizasyonu:{' '}
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] ${
                        schedulerStatus.enabled
                          ? 'bg-emerald-500/20 text-emerald-300'
                          : 'bg-slate-800 text-slate-400'
                      }`}
                    >
                      {schedulerStatus.enabled ? 'Aktif' : 'Duraklatıldı'}
                    </span>
                  </div>
                  <div className="text-xs text-slate-300">
                    Her <strong>{schedulerStatus.interval_minutes || 180} dakikada</strong> bir{' '}
                    <strong>{schedulerStatus.saved_sessions_count}</strong> kayıtlı sosyal medya hesabındaki yeni bağlantılar kullanıcı müdahalesi olmadan arka planda otomatik çekilir.
                    {schedulerStatus.last_sweep_at && (
                      <span className="text-slate-400 ml-2">
                        (Son kontrol: {new Date(schedulerStatus.last_sweep_at).toLocaleTimeString('tr-TR')})
                      </span>
                    )}
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    value={schedulerStatus.interval_minutes || 180}
                    onChange={async (e) => {
                      const updated = await api.updateAdminSchedulerConfig({
                        interval_minutes: Number(e.target.value),
                      });
                      setSchedulerStatus(updated);
                    }}
                    className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200"
                    title="Tarama aralığı"
                  >
                    <option value={60}>60 dk</option>
                    <option value={180}>180 dk (3 saat)</option>
                    <option value={360}>360 dk (6 saat)</option>
                  </select>
                  <button
                    type="button"
                    onClick={async () => {
                      const updated = await api.updateAdminSchedulerConfig({
                        enabled: !schedulerStatus.enabled,
                      });
                      setSchedulerStatus(updated);
                    }}
                    className="rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 transition"
                  >
                    {schedulerStatus.enabled ? 'Duraklat' : 'Aktifleştir'}
                  </button>
                  <button
                    type="button"
                    disabled={runningSweep}
                    onClick={handleRunSchedulerNow}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 px-3.5 py-2 text-xs font-semibold text-white transition"
                  >
                    <Play className="w-3.5 h-3.5" />
                    {runningSweep ? 'Taranıyor...' : 'Yeni Bağlantıları Şimdi Tara'}
                  </button>
                </div>
              </div>

              {schedulerStatus.sessions && schedulerStatus.sessions.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1 border-t border-emerald-500/20">
                  {schedulerStatus.sessions.map((sess: any, idx: number) => (
                    <span
                      key={`${sess.user_id}_${sess.platform}_${idx}`}
                      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] ${
                        sess.state === 'EXPIRED' || sess.state === 'ERROR'
                          ? 'border-amber-500/40 bg-amber-950/40 text-amber-200'
                          : 'border-emerald-500/30 bg-slate-950/80 text-slate-200'
                      }`}
                    >
                      <span className="font-semibold">{sess.user_name}</span>
                      <span className="uppercase text-[10px] text-indigo-300">{sess.platform}</span>
                      {sess.handle && <span className="text-slate-400">({sess.handle})</span>}
                      <span
                        className={`text-[10px] px-1.5 py-0.2 rounded ${
                          sess.state === 'EXPIRED'
                            ? 'bg-amber-500/20 text-amber-300'
                            : sess.state === 'ERROR'
                            ? 'bg-rose-500/20 text-rose-300'
                            : 'bg-emerald-500/20 text-emerald-300'
                        }`}
                      >
                        {sess.state === 'EXPIRED'
                          ? 'Süresi Doldu'
                          : sess.state === 'ERROR'
                          ? 'Hata'
                          : 'Aktif'}
                      </span>
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Otonom Küresel Sosyal Ağ Keşif & Zenginleştirme Motoru (Girişsiz / Şifresiz / Onaysız) */}
          {discoveryStatus && (
            <div className="rounded-xl border border-cyan-500/30 bg-cyan-950/20 p-4 space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="text-sm font-semibold text-cyan-200 flex items-center gap-2 flex-wrap">
                    <Globe2 className="w-4 h-4 text-cyan-400" />
                    Küresel Otonom Arama &amp; İndeksleme (Girişsiz • Şifresiz • Onaysız)
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] ${
                        discoveryStatus.running
                          ? 'bg-emerald-500/20 text-emerald-300'
                          : discoveryStatus.enabled
                          ? 'bg-cyan-500/20 text-cyan-300'
                          : 'bg-slate-800 text-slate-400'
                      }`}
                    >
                      {discoveryStatus.running
                        ? 'Canlı Taranıyor...'
                        : discoveryStatus.enabled
                        ? `Aktif (Her ${discoveryStatus.interval_minutes} dk)`
                        : 'Duraklatıldı'}
                    </span>
                  </div>
                  <p className="text-xs text-slate-300">
                    Şu anki durum: <strong className="text-cyan-200">{discoveryStatus.current_task || 'Beklemede'}</strong>
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => setSubTab('discovery')}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-950/60 hover:bg-cyan-900/60 px-3 py-2 text-xs font-medium text-cyan-100 transition"
                  >
                    <Activity className="w-3.5 h-3.5" /> Canlı İzle &amp; Kontrol Et →
                  </button>
                  <button
                    type="button"
                    onClick={handleToggleDiscoveryEnabled}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 px-3 py-2 text-xs font-medium text-slate-200 transition"
                  >
                    {discoveryStatus.enabled ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                    {discoveryStatus.enabled ? 'Duraklat' : 'Başlat'}
                  </button>
                  {discoveryStatus.running ? (
                    <button
                      type="button"
                      onClick={handleStopDiscovery}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 px-3.5 py-2 text-xs font-semibold text-white transition"
                    >
                      <Square className="w-3.5 h-3.5" /> Durdur
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={runningDiscovery}
                      onClick={() => handleRunDiscoveryNow()}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 px-3.5 py-2 text-xs font-semibold text-white transition"
                    >
                      <Play className="w-3.5 h-3.5" /> Şimdi Tara
                    </button>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 text-xs">
                <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
                  <div className="text-[10px] text-slate-400">Keşfedilen Yeni Profil</div>
                  <div className="text-base font-bold text-white">{discoveryStatus.total_profiles_discovered}</div>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
                  <div className="text-[10px] text-slate-400">Keşfedilen Bağlantı</div>
                  <div className="text-base font-bold text-cyan-300">{discoveryStatus.total_connections_discovered}</div>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
                  <div className="text-[10px] text-slate-400">Oto-Birleştirilen Kişi</div>
                  <div className="text-base font-bold text-amber-300">{discoveryStatus.total_auto_merged || 0}</div>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
                  <div className="text-[10px] text-slate-400">Fotoğraf İndekslenen</div>
                  <div className="text-base font-bold text-emerald-300">{discoveryStatus.total_avatars_enriched}</div>
                </div>
                <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
                  <div className="text-[10px] text-slate-400">Tamamlanan Tur</div>
                  <div className="text-base font-bold text-indigo-300">{discoveryStatus.total_runs}</div>
                </div>
              </div>
            </div>
          )}

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
            <div className="text-sm font-semibold text-white">
              Sosyal Medya Platformlarına Göre İndekslenen Bağlantılar
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
              {data.platform_breakdown.map((item: any) => (
                <div
                  key={item.platform}
                  className="rounded-lg border border-slate-800 bg-slate-950 p-3 text-center"
                >
                  <div className="text-xs font-bold uppercase text-indigo-300">{item.platform}</div>
                  <div className="text-xl font-bold text-white mt-1">{item.indexed_count}</div>
                  <div className="text-[10px] text-slate-500">indekslenen bağlantı</div>
                </div>
              ))}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3 overflow-x-auto">
            <div className="text-sm font-semibold text-white">
              Üye Listesi & Bağlı Sosyal Medya Hesapları ({data.members.length})
            </div>
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-slate-800 text-slate-400">
                  <th className="py-2 pr-3">Ad Soyad</th>
                  <th className="py-2 pr-3">E-posta</th>
                  <th className="py-2 pr-3">Bağlı Platformlar</th>
                  <th className="py-2 pr-3">İndekslediği Kişi</th>
                  <th className="py-2 pr-3">Doğrulama</th>
                  <th className="py-2">İşlem</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {data.members.map((m: any) => (
                  <tr key={m.id} className="text-slate-200">
                    <td className="py-2.5 pr-3">
                      <div className="font-semibold text-white">
                        {m.full_name}
                        {m.is_admin && (
                          <span className="ml-1.5 text-[10px] rounded bg-indigo-500/20 text-indigo-300 px-1.5 py-0.5">
                            Admin
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-slate-400">
                        {[m.job_title, m.company, m.city, m.country].filter(Boolean).join(' • ')}
                      </div>
                    </td>
                    <td className="py-2.5 pr-3 text-slate-300">{m.email || '—'}</td>
                    <td className="py-2.5 pr-3">
                      <div className="flex flex-wrap gap-1">
                        {m.connected_platforms.map((p: string) => (
                          <span
                            key={p}
                            className="rounded bg-slate-800 border border-slate-700 px-2 py-0.5 text-[10px] uppercase text-cyan-300"
                          >
                            {p}: {m.social_handles?.[p] || 'bağlı'}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-2.5 pr-3">
                      <button
                        type="button"
                        onClick={() => viewMemberIndexed(m.id)}
                        className="text-left group"
                        title="Bu üyenin indekslediği tüm kişileri listele"
                      >
                        <span className="font-semibold text-indigo-300 group-hover:underline">
                          {m.indexed_connections_count} kişi →
                        </span>{' '}
                        <span className="text-[11px] text-slate-400">
                          ({m.created_shadows_count} yeni gölge)
                        </span>
                      </button>
                    </td>
                    <td className="py-2.5 pr-3">
                      {m.is_verified ? (
                        <span className="inline-flex items-center gap-1 text-emerald-300">
                          <BadgeCheck className="w-3.5 h-3.5" /> Doğrulanmış
                        </span>
                      ) : (
                        <span className="text-slate-500">Doğrulanmamış</span>
                      )}
                    </td>
                    <td className="py-2.5">
                      <div className="flex items-center gap-1.5">
                        <button
                          onClick={() => openInspect(m.id)}
                          className="rounded border border-slate-700 hover:border-cyan-500 px-2 py-1 text-[11px] text-cyan-300"
                        >
                          İncele
                        </button>
                        <button
                          onClick={() => handleToggleVerify(m.id)}
                          className="rounded border border-slate-700 hover:border-indigo-500 px-2 py-1 text-[11px] text-slate-200"
                        >
                          {m.is_verified ? 'Onayı Kaldır' : 'Doğrula'}
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {data.reports.length > 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2">
              <div className="text-sm font-semibold text-white flex items-center gap-2">
                <FileWarning className="w-4 h-4 text-amber-400" /> Son Şikâyet Kayıtları
              </div>
              <div className="space-y-2">
                {data.reports.map((r: any) => (
                  <div
                    key={r.id}
                    className="rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs flex justify-between"
                  >
                    <div>
                      <strong className="text-white">{r.reporter_name}</strong> →{' '}
                      <strong className="text-amber-300">{r.reported_name}</strong>: "{r.reason}"
                    </div>
                    <span className="text-slate-500">
                      {new Date(r.created_at).toLocaleString('tr-TR')}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      )}

      {/* ==================== 2. OTONOM TARAMA & KONTROL MERKEZİ ==================== */}
      {subTab === 'discovery' && (
        <div className="space-y-4">
          <div className="rounded-xl border border-cyan-500/40 bg-gradient-to-br from-slate-900 via-slate-900 to-cyan-950/30 p-5 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="space-y-1">
                <div className="text-base font-bold text-white flex items-center gap-2 flex-wrap">
                  <Radio
                    className={`w-5 h-5 ${
                      discoveryStatus?.running ? 'text-emerald-400 animate-pulse' : 'text-cyan-400'
                    }`}
                  />
                  Küresel Otonom Arama &amp; İndeksleme Kontrol Merkezi
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                      discoveryStatus?.running
                        ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/40'
                        : discoveryStatus?.enabled
                        ? 'bg-cyan-500/20 text-cyan-200 border border-cyan-500/40'
                        : 'bg-slate-800 text-slate-400 border border-slate-700'
                    }`}
                  >
                    {discoveryStatus?.running
                      ? 'CANLI TARANIYOR'
                      : discoveryStatus?.enabled
                      ? 'OTOMATİK AKTİF'
                      : 'DURAKLATILDI'}
                  </span>
                </div>
                <p className="text-xs text-slate-300">
                  Hiçbir onay, giriş veya şifre girme zorunluluğu olmadan dünya genelindeki açık sosyal ağları otomatik arar, tarar, profil/konum/dil çıkarır ve aynı kişileri tek profilde birleştirir.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={handleToggleDiscoveryEnabled}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-950 hover:bg-slate-800 px-3 py-2 text-xs font-medium text-slate-200"
                >
                  {discoveryStatus?.enabled ? (
                    <>
                      <Pause className="w-3.5 h-3.5 text-amber-400" /> Otomasyonu Duraklat
                    </>
                  ) : (
                    <>
                      <Play className="w-3.5 h-3.5 text-emerald-400" /> Otomasyonu Başlat
                    </>
                  )}
                </button>
                {discoveryStatus?.running ? (
                  <button
                    type="button"
                    onClick={handleStopDiscovery}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 px-3.5 py-2 text-xs font-semibold text-white"
                  >
                    <Square className="w-3.5 h-3.5" /> Aktif Taramayı Durdur
                  </button>
                ) : (
                  <button
                    type="button"
                    disabled={runningDiscovery}
                    onClick={() => handleRunDiscoveryNow()}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 px-3.5 py-2 text-xs font-semibold text-white"
                  >
                    <Play className="w-3.5 h-3.5" /> Şimdi Küresel Tara
                  </button>
                )}
                <button
                  type="button"
                  disabled={runningAutoMerge}
                  onClick={handleRunAutoMerge}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 px-3.5 py-2 text-xs font-semibold text-white"
                >
                  <Merge className="w-3.5 h-3.5" />
                  {runningAutoMerge ? 'Eşleştiriliyor...' : 'Aynı Kişileri Şimdi Eşleştir'}
                </button>
              </div>
            </div>

            {/* Canlı Anlık Görev Göstergesi */}
            <div className="rounded-xl border border-slate-800 bg-slate-950/80 p-3 flex flex-wrap items-center justify-between gap-3 text-xs">
              <div className="flex items-center gap-2.5">
                <Activity
                  className={`w-4 h-4 shrink-0 ${
                    discoveryStatus?.running ? 'text-emerald-400 animate-pulse' : 'text-slate-400'
                  }`}
                />
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-slate-400">Anlık İşlem</div>
                  <div className="font-semibold text-white">
                    {discoveryStatus?.current_task || 'Beklemede'}
                  </div>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-4 text-[11px] text-slate-300">
                <span>
                  Kuyruk: <strong className="text-cyan-300">{discoveryStatus?.queue_size ?? 0}</strong> hedef
                </span>
                <span>
                  Genişletilen Hesap:{' '}
                  <strong className="text-indigo-300">{discoveryStatus?.expanded_accounts_count ?? 0}</strong>
                </span>
                {discoveryStatus?.last_run_at && (
                  <span>
                    Son Tur:{' '}
                    <strong className="text-slate-200">
                      {new Date(discoveryStatus.last_run_at).toLocaleTimeString('tr-TR')}
                    </strong>
                  </span>
                )}
              </div>
            </div>

            {/* KPI Kartları */}
            <div className="grid grid-cols-2 sm:grid-cols-6 gap-2.5 text-xs">
              <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                <div className="text-[10px] text-slate-400">Keşfedilen Profil</div>
                <div className="text-xl font-bold text-white mt-0.5">
                  {discoveryStatus?.total_profiles_discovered ?? 0}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                <div className="text-[10px] text-slate-400">Keşfedilen Bağlantı</div>
                <div className="text-xl font-bold text-cyan-300 mt-0.5">
                  {discoveryStatus?.total_connections_discovered ?? 0}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                <div className="text-[10px] text-slate-400">Oto-Birleştirilen</div>
                <div className="text-xl font-bold text-amber-300 mt-0.5">
                  {discoveryStatus?.total_auto_merged ?? 0}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                <div className="text-[10px] text-slate-400">Fotoğraf Zenginleşen</div>
                <div className="text-xl font-bold text-emerald-300 mt-0.5">
                  {discoveryStatus?.total_avatars_enriched ?? 0}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                <div className="text-[10px] text-slate-400">Tamamlanan Tur</div>
                <div className="text-xl font-bold text-indigo-300 mt-0.5">
                  {discoveryStatus?.total_runs ?? 0}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3">
                <div className="text-[10px] text-slate-400">Keşfedilen Ülke</div>
                <div className="text-xl font-bold text-pink-300 mt-0.5">
                  {discoveryStatus?.countries_discovered?.length ?? 0}
                </div>
              </div>
            </div>

            {/* Zamanlama, Derinlik, Otomatik Eşleştirme ve Platform Kontrolleri */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 space-y-3">
                <div className="text-xs font-semibold text-white">Tarama Politikası &amp; Eşleştirme Kuralları</div>
                <div className="flex flex-wrap items-center gap-3 text-xs">
                  <label className="flex items-center gap-2 text-slate-300">
                    <span>Döngü Aralığı:</span>
                    <select
                      value={discoveryStatus?.interval_minutes || 5}
                      onChange={async (e) => {
                        const updated = await api.updateAdminDiscoveryConfig({
                          interval_minutes: Number(e.target.value),
                        });
                        setDiscoveryStatus(updated);
                      }}
                      className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-white"
                    >
                      <option value={1}>1 dk (Sürekli)</option>
                      <option value={5}>5 dk</option>
                      <option value={15}>15 dk</option>
                      <option value={30}>30 dk</option>
                      <option value={60}>60 dk</option>
                      <option value={180}>180 dk</option>
                    </select>
                  </label>
                  <label className="flex items-center gap-2 text-slate-300">
                    <span>Tur Derinliği:</span>
                    <select
                      value={discoveryStatus?.max_profiles_per_platform || 4}
                      onChange={async (e) => {
                        const updated = await api.updateAdminDiscoveryConfig({
                          max_profiles_per_platform: Number(e.target.value),
                        });
                        setDiscoveryStatus(updated);
                      }}
                      className="rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-white"
                    >
                      <option value={3}>3 hesap / ağ</option>
                      <option value={5}>5 hesap / ağ</option>
                      <option value={8}>8 hesap / ağ</option>
                      <option value={12}>12 hesap / ağ</option>
                    </select>
                  </label>
                </div>

                <label className="flex items-start gap-2 text-xs text-slate-200 cursor-pointer pt-1">
                  <input
                    type="checkbox"
                    checked={Boolean(discoveryStatus?.auto_merge_enabled ?? true)}
                    onChange={async (e) => {
                      const updated = await api.updateAdminDiscoveryConfig({
                        auto_merge_enabled: e.target.checked,
                      });
                      setDiscoveryStatus(updated);
                    }}
                    className="mt-0.5"
                  />
                  <span>
                    <strong>Otomatik Kişi Eşleştirme:</strong> Farklı hesaplardan indekslenen kişilerde{' '}
                    <span className="text-emerald-300">isim-soyisim + ülke + şehir + konuşulan dil</span> aynıysa otomatik olarak tek kişide birleştir.
                  </span>
                </label>

                <div className="pt-1 space-y-1.5">
                  <div className="text-[11px] text-slate-400">Girişsiz &amp; Şifresiz Açık Sosyal Ağlar:</div>
                  <div className="flex flex-wrap gap-1.5">
                    {[
                      { id: 'bluesky', label: 'Bluesky (Küresel Arama + Graf)' },
                      { id: 'mastodon', label: 'Mastodon / Fediverse (Çoklu Ülke)' },
                      { id: 'github', label: 'GitHub (Şehir/Ülke Arama)' },
                      { id: 'devto', label: 'DEV.to (Açık Topluluk)' },
                      { id: 'x_saved', label: 'X (Kayıtlı Oturum)' },
                      { id: 'instagram_saved', label: 'Instagram (Kayıtlı Oturum)' },
                      { id: 'linkedin_saved', label: 'LinkedIn (Kayıtlı Oturum)' },
                    ].map((pl) => {
                      const active = (discoveryStatus?.platforms_enabled || []).includes(pl.id);
                      const stat = discoveryStatus?.platform_stats?.[pl.id];
                      return (
                        <button
                          key={pl.id}
                          type="button"
                          onClick={() => handleToggleDiscoveryPlatform(pl.id)}
                          className={`rounded-full border px-2.5 py-1 text-[11px] transition ${
                            active
                              ? 'border-cyan-400/60 bg-cyan-500/20 text-cyan-100'
                              : 'border-slate-700 bg-slate-900 text-slate-400 hover:text-slate-200'
                          }`}
                        >
                          {active ? '✓ ' : '+ '}
                          {pl.label}
                          {stat ? ` (${stat.profiles}p / ${stat.connections}b)` : ''}
                        </button>
                      );
                    })}
                  </div>
                </div>
              </div>

              {/* Küresel Arama & Hedef Kuyruğu Kontrolü */}
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 space-y-3">
                <div className="text-xs font-semibold text-white">Küresel Arama &amp; Hedef Kuyruğu</div>
                <form onSubmit={handleAddDiscoveryQueue} className="flex flex-wrap gap-2">
                  <input
                    type="text"
                    value={customQueryInput}
                    onChange={(e) => setCustomQueryInput(e.target.value)}
                    placeholder="Şehir, ülke veya konu ekle (ör: Berlin, Tokyo, fintech)"
                    className="flex-1 min-w-[200px] rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white placeholder-slate-500"
                  />
                  <button
                    type="submit"
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 hover:bg-slate-700 px-3 py-1.5 text-xs text-white"
                  >
                    <Plus className="w-3.5 h-3.5" /> Kuyruğa Ekle
                  </button>
                  <button
                    type="button"
                    disabled={!customQueryInput.trim() || discoveryStatus?.running}
                    onClick={() => handleRunDiscoveryNow(customQueryInput)}
                    className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 px-3 py-1.5 text-xs font-semibold text-white"
                  >
                    <Search className="w-3.5 h-3.5" /> Hemen Tara
                  </button>
                </form>

                <input
                  type="text"
                  value={discoverySeedInput}
                  onChange={(e) => setDiscoverySeedInput(e.target.value)}
                  placeholder="Opsiyonel başlangıç hesabı (ör: bsky.app, tiangolo, @user@mastodon.social)"
                  className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 placeholder-slate-500"
                />

                {discoveryStatus?.next_queries?.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] text-slate-400">Sıradaki Küresel Hedefler:</span>
                    {discoveryStatus.next_queries.map((q: string) => (
                      <span
                        key={q}
                        className="rounded-full border border-slate-700 bg-slate-900 px-2 py-0.5 text-[10px] text-cyan-200"
                      >
                        {q}
                      </span>
                    ))}
                  </div>
                )}

                {discoveryStatus?.countries_discovered?.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] text-slate-400">İndekslenen Ülkeler:</span>
                    {discoveryStatus.countries_discovered.map((ctry: string) => (
                      <span
                        key={ctry}
                        className="rounded-full border border-emerald-500/30 bg-emerald-950/50 px-2 py-0.5 text-[10px] text-emerald-200"
                      >
                        {ctry}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* Canlı Keşif Akışı & Tarama Günlüğü */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2.5">
              <div className="text-xs font-semibold text-white flex items-center justify-between">
                <span>Son Keşfedilen &amp; Otomatik Birleştirilen Kişiler</span>
                <span className="text-[10px] text-slate-400">Canlı akış</span>
              </div>
              <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                {(discoveryStatus?.recent_discoveries || []).map((item: any, idx: number) => (
                  <div
                    key={`${item.full_name}_${idx}`}
                    className="rounded-lg border border-slate-800 bg-slate-950/75 px-3 py-2 flex items-center justify-between gap-2 text-xs"
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      {item.avatar_url ? (
                        <img
                          src={item.avatar_url}
                          alt={item.full_name}
                          className="h-7 w-7 rounded-full object-cover border border-slate-700 shrink-0"
                          onError={(e) => {
                            (e.currentTarget as HTMLImageElement).style.display = 'none';
                          }}
                        />
                      ) : (
                        <div className="h-7 w-7 rounded-full bg-slate-800 flex items-center justify-center text-[10px] font-bold text-slate-300 shrink-0">
                          {(item.full_name || '?').slice(0, 2).toUpperCase()}
                        </div>
                      )}
                      <div className="min-w-0">
                        <div className="font-semibold text-white truncate">{item.full_name}</div>
                        <div className="text-[10px] text-slate-400 truncate">
                          {[item.city, item.country].filter(Boolean).join(', ') || 'Konum çıkarılıyor'}
                          {item.languages?.length > 0 ? ` • ${item.languages.join(', ')}` : ''}
                          {item.reason ? ` • ${item.reason}` : ''}
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase text-cyan-300">
                        {item.platform}
                      </span>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                          item.is_merged
                            ? 'bg-amber-500/20 text-amber-300'
                            : 'bg-emerald-500/20 text-emerald-300'
                        }`}
                      >
                        {item.is_merged ? 'Birleştirildi' : 'Yeni'}
                      </span>
                    </div>
                  </div>
                ))}
                {(!discoveryStatus?.recent_discoveries || discoveryStatus.recent_discoveries.length === 0) && (
                  <div className="text-xs text-slate-500 py-6 text-center">
                    Henüz keşif akışı kaydı yok. Tarama başladığında yeni profiller ve birleştirmeler burada görünecek.
                  </div>
                )}
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2.5">
              <div className="text-xs font-semibold text-white flex items-center justify-between">
                <span>Canlı Tarama Günlüğü</span>
                <span className="text-[10px] text-slate-400">Son 30 olay</span>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950/90 p-3 max-h-72 overflow-y-auto space-y-1.5">
                {(discoveryStatus?.recent_logs || []).map((lg: any, idx: number) => (
                  <div key={idx} className="text-[11px] text-slate-300 flex items-start gap-2">
                    <span className="text-[10px] text-slate-500 shrink-0 mt-0.5">
                      {new Date(lg.timestamp).toLocaleTimeString('tr-TR')}
                    </span>
                    <span
                      className={
                        lg.level === 'error'
                          ? 'text-rose-300'
                          : lg.level === 'warn'
                          ? 'text-amber-300'
                          : 'text-slate-200'
                      }
                    >
                      {lg.message}
                    </span>
                  </div>
                ))}
                {(!discoveryStatus?.recent_logs || discoveryStatus.recent_logs.length === 0) && (
                  <div className="text-xs text-slate-500 py-6 text-center">Henüz günlük kaydı yok.</div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ==================== 3. İNDEKSLENEN KİŞİLER GEZGİNİ & BİRLEŞTİRME ==================== */}
      {subTab === 'indexed' && (
        <div className="space-y-4">
          {/* Olası Mükerrer Kişiler (Aynı İsimli Kayıtlar) */}
          {indexedData?.duplicate_groups?.length > 0 && (
            <div className="rounded-xl border border-amber-500/40 bg-amber-950/20 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-sm font-semibold text-amber-300">
                  <AlertTriangle className="w-4 h-4" />
                  Olası Aynı Kişiler Tespit Edildi ({indexedData.duplicate_groups.length} grup)
                </div>
                <button
                  type="button"
                  disabled={runningAutoMerge}
                  onClick={handleRunAutoMerge}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 px-3 py-1.5 text-xs font-semibold text-white"
                >
                  <Merge className="w-3.5 h-3.5" />
                  {runningAutoMerge ? 'Eşleştiriliyor...' : 'Otomatik Eşleştir (İsim + Ülke + Şehir + Dil)'}
                </button>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {indexedData.duplicate_groups.map((grp: any) => {
                  const first = grp.profiles[0];
                  const second = grp.profiles[1];
                  return (
                    <div
                      key={grp.normalized_name}
                      className="rounded-lg border border-slate-800 bg-slate-950 p-3 flex items-center justify-between gap-3 text-xs"
                    >
                      <div>
                        <div className="font-bold text-white">
                          {grp.display_name} ({grp.count} kayıt)
                        </div>
                        <div className="text-[11px] text-slate-400 mt-0.5">
                          {grp.profiles
                            .map(
                              (p: any) =>
                                `${p.profile_type} (${[p.city, p.country].filter(Boolean).join(', ') || 'konumsuz'} • ${p.connections_count} bağ)`
                            )
                            .join(' • ')}
                        </div>
                      </div>
                      {first && second && (
                        <button
                          type="button"
                          onClick={() => handleMergePair(first.id, second.id)}
                          className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 hover:bg-emerald-500 px-3 py-1.5 text-[11px] font-semibold text-white shrink-0"
                        >
                          <Merge className="w-3.5 h-3.5" /> Birleştir
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Arama, Filtre ve Seçili 2 Kişiyi Birleştir Çubuğu */}
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
              <div className="flex items-center gap-1 rounded-lg border border-slate-800 bg-slate-950 p-1">
                <button
                  type="button"
                  onClick={() => {
                    setIndexedSubMode('profiles');
                    if (!indexedData) loadIndexed();
                  }}
                  className={`px-3 py-1 rounded-md text-xs font-medium transition ${
                    indexedSubMode === 'profiles'
                      ? 'bg-amber-600 text-white'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  Kişiler / Profiller ({s.total_indexed_profiles?.toLocaleString('tr-TR')})
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setIndexedSubMode('connections');
                    if (!connectionsData) loadConnections();
                  }}
                  className={`px-3 py-1 rounded-md text-xs font-medium transition ${
                    indexedSubMode === 'connections'
                      ? 'bg-cyan-600 text-white'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  Bağlantılar / Köprüler ({s.total_connections?.toLocaleString('tr-TR')})
                </button>
              </div>
              <div className="text-[11px] text-slate-400">
                İndekslenen tüm kişi ve köprü kenarlarının ayrıntılarını buradan inceleyebilirsiniz.
              </div>
            </div>

            {indexedSubMode === 'profiles' && (
            <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  setPage(1);
                  loadIndexed(searchQ, typeFilter, ownerFilter, hasLocationOnly, 1, platformFilter, sortFilter);
                }}
                className="flex flex-wrap items-center gap-2 flex-1"
              >
                <div className="relative flex-1 min-w-[200px]">
                  <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
                  <input
                    value={searchQ}
                    onChange={(e) => setSearchQ(e.target.value)}
                    placeholder="Ad soyad, şehir, ülke, şirket veya sosyal hesap ara..."
                    className="w-full rounded-lg border border-slate-700 bg-slate-950 pl-8 pr-3 py-1.5 text-xs text-white"
                  />
                </div>
                <select
                  value={ownerFilter}
                  onChange={(e) => {
                    const next = e.target.value;
                    setOwnerFilter(next);
                    setPage(1);
                    loadIndexed(searchQ, typeFilter, next, hasLocationOnly, 1, platformFilter, sortFilter);
                  }}
                  className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                >
                  <option value="">Tüm Üyelerin İndeksledikleri</option>
                  {(data?.members || []).map((m: any) => (
                    <option key={m.id} value={m.id}>
                      {m.full_name} ({m.indexed_connections_count})
                    </option>
                  ))}
                </select>
                <select
                  value={typeFilter}
                  onChange={(e) => {
                    const next = e.target.value as 'ALL' | 'REGISTERED' | 'SHADOW';
                    setTypeFilter(next);
                    setPage(1);
                    loadIndexed(searchQ, next, ownerFilter, hasLocationOnly, 1, platformFilter, sortFilter);
                  }}
                  className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                >
                  <option value="ALL">Tüm Profiller</option>
                  <option value="REGISTERED">Yalnızca Kayıtlı Üyeler</option>
                  <option value="SHADOW">Yalnızca Gölge Profiller</option>
                </select>
                <select
                  value={platformFilter}
                  onChange={(e) => {
                    const next = e.target.value;
                    setPlatformFilter(next);
                    setPage(1);
                    loadIndexed(searchQ, typeFilter, ownerFilter, hasLocationOnly, 1, next, sortFilter);
                  }}
                  className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                >
                  <option value="">Tüm Platformlar</option>
                  <option value="linkedin">LinkedIn</option>
                  <option value="instagram">Instagram</option>
                  <option value="x">X / Twitter</option>
                  <option value="facebook">Facebook</option>
                  <option value="bluesky">Bluesky</option>
                  <option value="github">GitHub</option>
                  <option value="mastodon">Mastodon</option>
                  <option value="manual">Manuel</option>
                </select>
                <select
                  value={sortFilter}
                  onChange={(e) => {
                    const next = e.target.value as 'newest' | 'connections_desc' | 'name_asc';
                    setSortFilter(next);
                    setPage(1);
                    loadIndexed(searchQ, typeFilter, ownerFilter, hasLocationOnly, 1, platformFilter, next);
                  }}
                  className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                >
                  <option value="newest">En Yeni</option>
                  <option value="connections_desc">En Çok Bağlantılı</option>
                  <option value="name_asc">Ada Göre (A-Z)</option>
                </select>
                <label className="flex items-center gap-1.5 text-xs text-slate-300 cursor-pointer px-2">
                  <input
                    type="checkbox"
                    checked={hasLocationOnly}
                    onChange={(e) => {
                      const next = e.target.checked;
                      setHasLocationOnly(next);
                      setPage(1);
                      loadIndexed(searchQ, typeFilter, ownerFilter, next, 1, platformFilter, sortFilter);
                    }}
                  />
                  Konumu Olanlar
                </label>
                <button
                  type="submit"
                  className="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3.5 py-1.5 text-xs font-semibold text-white"
                >
                  Ara
                </button>
              </form>

              {selectedIds.length === 2 && (
                <button
                  type="button"
                  onClick={() => handleMergePair(selectedIds[0], selectedIds[1])}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 px-3.5 py-1.5 text-xs font-semibold text-white"
                >
                  <Merge className="w-3.5 h-3.5" /> Seçili 2 Kişiyi Birleştir
                </button>
              )}
            </div>

            {indexedLoading ? (
              <div className="text-xs text-slate-400 py-4">İndekslenen profiller yükleniyor...</div>
            ) : (
              <div className="overflow-x-auto max-h-[540px] overflow-y-auto">
                <table className="w-full text-left text-xs">
                  <thead className="sticky top-0 bg-slate-900">
                    <tr className="border-b border-slate-800 text-slate-400">
                      <th className="py-2 pr-2 w-8">Seç</th>
                      <th className="py-2 pr-3">Ad Soyad & Tür</th>
                      <th className="py-2 pr-3">Yaşadığı Yer</th>
                      <th className="py-2 pr-3">İş / Şirket</th>
                      <th className="py-2 pr-3">Sosyal Hesaplar</th>
                      <th className="py-2 pr-3">Bağlantı</th>
                      <th className="py-2">İşlemler</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {(indexedData?.items || []).map((p: any) => {
                      const checked = selectedIds.includes(p.id);
                      const handles = Object.entries(p.social_handles || {}).filter(([, v]) => Boolean(v));
                      return (
                        <tr key={p.id} className="hover:bg-slate-950/60">
                          <td className="py-2 pr-2">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={(e) => {
                                if (e.target.checked) {
                                  setSelectedIds((prev) => [...prev.slice(-1), p.id]);
                                } else {
                                  setSelectedIds((prev) => prev.filter((id) => id !== p.id));
                                }
                              }}
                            />
                          </td>
                          <td className="py-2 pr-3">
                            <div className="flex items-center gap-2">
                              {p.avatar_url ? (
                                <img
                                  src={p.avatar_url}
                                  alt={p.full_name}
                                  className="h-7 w-7 rounded-full object-cover border border-slate-700 shrink-0"
                                  onError={(e) => {
                                    (e.currentTarget as HTMLImageElement).style.display = 'none';
                                  }}
                                />
                              ) : (
                                <div className="h-7 w-7 rounded-full bg-slate-800 border border-slate-700 flex items-center justify-center text-[10px] font-bold text-slate-300 shrink-0">
                                  {(p.full_name || '?').slice(0, 2).toUpperCase()}
                                </div>
                              )}
                              <div>
                                <div className="font-semibold text-white flex items-center gap-1.5">
                                  {p.full_name}
                                  <span
                                    className={`text-[10px] px-1.5 py-0.5 rounded ${
                                      p.profile_type === 'REGISTERED'
                                        ? 'bg-indigo-500/20 text-indigo-300'
                                        : 'bg-amber-500/20 text-amber-300'
                                    }`}
                                  >
                                    {p.profile_type === 'REGISTERED' ? 'Üye' : 'Gölge'}
                                  </span>
                                </div>
                                {p.created_by_name && (
                                  <div className="text-[10px] text-slate-500">
                                    Ekleyen: {p.created_by_name}
                                  </div>
                                )}
                              </div>
                            </div>
                          </td>
                          <td className="py-2 pr-3 text-slate-300">
                            {p.city || p.country ? (
                              <span className="inline-flex items-center gap-1">
                                <MapPin className="w-3 h-3 text-emerald-400" />
                                {[p.city, p.country].filter(Boolean).join(', ')}
                              </span>
                            ) : (
                              <span className="text-slate-500">Belirtilmemiş</span>
                            )}
                            {p.languages && p.languages.length > 0 && (
                              <div className="text-[10px] text-indigo-300 flex items-center gap-1 mt-0.5">
                                <Languages className="w-2.5 h-2.5" /> {p.languages.join(', ')}
                              </div>
                            )}
                          </td>
                          <td className="py-2 pr-3 text-slate-300">
                            {[p.job_title, p.company].filter(Boolean).join(' • ') || '—'}
                          </td>
                          <td className="py-2 pr-3">
                            <div className="flex flex-wrap gap-1">
                              {handles.map(([plat, val]) => (
                                <span
                                  key={plat}
                                  className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-cyan-300"
                                >
                                  {plat}: {String(val).slice(0, 22)}
                                </span>
                              ))}
                            </div>
                          </td>
                          <td className="py-2 pr-3 font-semibold text-white">{p.connections_count}</td>
                          <td className="py-2">
                            <div className="flex items-center gap-1.5">
                              <button
                                type="button"
                                onClick={() => openInspect(p.id)}
                                className="inline-flex items-center gap-1 rounded border border-slate-700 hover:border-indigo-500 px-2 py-1 text-[11px] text-slate-200"
                              >
                                <Eye className="w-3 h-3" /> İncele
                              </button>
                              {!p.is_admin && (
                                <button
                                  type="button"
                                  onClick={() => handleDeleteProfile(p.id, p.full_name)}
                                  className="rounded border border-slate-800 hover:border-rose-500/60 p-1 text-slate-400 hover:text-rose-300"
                                  title="Kaydı Sil"
                                >
                                  <Trash2 className="w-3.5 h-3.5" />
                                </button>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}

            {indexedData && indexedData.total > 0 && (
              <div className="flex items-center justify-between pt-2 border-t border-slate-800 text-xs text-slate-400">
                <span>
                  Toplam <strong className="text-white">{indexedData.total.toLocaleString('tr-TR')}</strong> kişi (Sayfa {page} /{' '}
                  {Math.max(1, Math.ceil(indexedData.total / 100))})
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={page <= 1}
                    onClick={() => {
                      const prev = Math.max(1, page - 1);
                      setPage(prev);
                      loadIndexed(searchQ, typeFilter, ownerFilter, hasLocationOnly, prev, platformFilter, sortFilter);
                    }}
                    className="rounded border border-slate-700 px-2.5 py-1 text-slate-200 disabled:opacity-40"
                  >
                    ← Önceki
                  </button>
                  <button
                    type="button"
                    disabled={page * 100 >= indexedData.total}
                    onClick={() => {
                      const next = page + 1;
                      setPage(next);
                      loadIndexed(searchQ, typeFilter, ownerFilter, hasLocationOnly, next, platformFilter, sortFilter);
                    }}
                    className="rounded border border-slate-700 px-2.5 py-1 text-slate-200 disabled:opacity-40"
                  >
                    Sonraki →
                  </button>
                </div>
              </div>
            )}
            </>
            )}

            {indexedSubMode === 'connections' && (
              <div className="space-y-3">
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    setConnPage(1);
                    loadConnections(connSearchQ, connPlatformFilter, connRelFilter, 1);
                  }}
                  className="flex flex-wrap items-center gap-2"
                >
                  <div className="relative flex-1 min-w-[220px]">
                    <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
                    <input
                      value={connSearchQ}
                      onChange={(e) => setConnSearchQ(e.target.value)}
                      placeholder="Kaynak/hedef kişi adı, şehir, şirket veya not ara..."
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 pl-8 pr-3 py-1.5 text-xs text-white"
                    />
                  </div>
                  <select
                    value={connPlatformFilter}
                    onChange={(e) => {
                      const next = e.target.value;
                      setConnPlatformFilter(next);
                      setConnPage(1);
                      loadConnections(connSearchQ, next, connRelFilter, 1);
                    }}
                    className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                  >
                    <option value="">Tüm Platformlar</option>
                    <option value="linkedin">LinkedIn</option>
                    <option value="instagram">Instagram</option>
                    <option value="x">X / Twitter</option>
                    <option value="facebook">Facebook</option>
                    <option value="bluesky">Bluesky</option>
                    <option value="github">GitHub</option>
                    <option value="mastodon">Mastodon</option>
                    <option value="manual">Manuel</option>
                  </select>
                  <select
                    value={connRelFilter}
                    onChange={(e) => {
                      const next = e.target.value;
                      setConnRelFilter(next);
                      setConnPage(1);
                      loadConnections(connSearchQ, connPlatformFilter, next, 1);
                    }}
                    className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                  >
                    <option value="">Tüm İlişki Türleri</option>
                    <option value="FAMILY">Aile (FAMILY)</option>
                    <option value="CLOSE_FRIEND">Yakın Arkadaş (CLOSE_FRIEND)</option>
                    <option value="FRIEND">Arkadaş (FRIEND)</option>
                    <option value="COLLEAGUE">İş Arkadaşı (COLLEAGUE)</option>
                    <option value="SCHOOLMATE">Okul Arkadaşı (SCHOOLMATE)</option>
                    <option value="ACQUAINTANCE">Tanıdık (ACQUAINTANCE)</option>
                    <option value="FOLLOWER">Takipçi (FOLLOWER)</option>
                  </select>
                  <button
                    type="submit"
                    className="rounded-lg bg-cyan-600 hover:bg-cyan-500 px-3.5 py-1.5 text-xs font-semibold text-white"
                  >
                    Ara
                  </button>
                </form>

                {connectionsLoading ? (
                  <div className="text-xs text-slate-400 py-4">İndekslenen bağlantılar yükleniyor...</div>
                ) : (
                  <div className="overflow-x-auto max-h-[540px] overflow-y-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="sticky top-0 bg-slate-900">
                        <tr className="border-b border-slate-800 text-slate-400">
                          <th className="py-2 pr-3">Kaynak Kişi</th>
                          <th className="py-2 pr-3">Hedef Kişi</th>
                          <th className="py-2 pr-3">Platformlar</th>
                          <th className="py-2 pr-3">İlişki &amp; Güç</th>
                          <th className="py-2 pr-3">Not / Kaynak</th>
                          <th className="py-2">Tarih</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/70">
                        {(connectionsData?.items || []).map((c: any) => (
                          <tr key={c.id} className="hover:bg-slate-950/60">
                            <td className="py-2 pr-3">
                              <button
                                type="button"
                                onClick={() => openInspect(c.source.id)}
                                className="font-semibold text-indigo-300 hover:underline text-left"
                              >
                                {c.source.full_name}
                              </button>
                              <div className="text-[10px] text-slate-500">
                                {[c.source.city, c.source.country, c.source.company].filter(Boolean).join(' • ') || '—'}
                              </div>
                            </td>
                            <td className="py-2 pr-3">
                              <button
                                type="button"
                                onClick={() => openInspect(c.target.id)}
                                className="font-semibold text-emerald-300 hover:underline text-left"
                              >
                                {c.target.full_name}
                              </button>
                              <div className="text-[10px] text-slate-500">
                                {[c.target.city, c.target.country, c.target.company].filter(Boolean).join(' • ') || '—'}
                              </div>
                            </td>
                            <td className="py-2 pr-3">
                              <div className="flex flex-wrap gap-1">
                                {(c.platforms || []).map((pl: string) => (
                                  <span key={pl} className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-cyan-300">
                                    {pl}
                                  </span>
                                ))}
                              </div>
                            </td>
                            <td className="py-2 pr-3">
                              <div className="text-slate-200">{c.relationship_type}</div>
                              <div className="text-[10px] text-emerald-400">Güç: {c.base_strength}</div>
                            </td>
                            <td className="py-2 pr-3 text-slate-400 max-w-[220px] truncate" title={c.notes || ''}>
                              {c.notes || '—'}
                            </td>
                            <td className="py-2 text-[11px] text-slate-400 whitespace-nowrap">
                              {c.created_at ? new Date(c.created_at).toLocaleString('tr-TR') : '—'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {connectionsData && connectionsData.total > 0 && (
                  <div className="flex items-center justify-between pt-2 border-t border-slate-800 text-xs text-slate-400">
                    <span>
                      Toplam <strong className="text-white">{connectionsData.total.toLocaleString('tr-TR')}</strong> bağlantı (Sayfa {connPage} /{' '}
                      {Math.max(1, Math.ceil(connectionsData.total / 100))})
                    </span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={connPage <= 1}
                        onClick={() => {
                          const prev = Math.max(1, connPage - 1);
                          setConnPage(prev);
                          loadConnections(connSearchQ, connPlatformFilter, connRelFilter, prev);
                        }}
                        className="rounded border border-slate-700 px-2.5 py-1 text-slate-200 disabled:opacity-40"
                      >
                        ← Önceki
                      </button>
                      <button
                        type="button"
                        disabled={connPage * 100 >= connectionsData.total}
                        onClick={() => {
                          const next = connPage + 1;
                          setConnPage(next);
                          loadConnections(connSearchQ, connPlatformFilter, connRelFilter, next);
                        }}
                        className="rounded border border-slate-700 px-2.5 py-1 text-slate-200 disabled:opacity-40"
                      >
                        Sonraki →
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* ==================== 4. TÜM AĞ (SİNİR HÜCRESİ AĞI) ==================== */}
      {subTab === 'network' && (
        <AdminGlobalNetworkView onSelectNode={(nodeId) => openInspect(nodeId)} />
      )}

      {/* ==================== 4. TÜM İNDEKSLENENLER DÜNYA HARİTASI ==================== */}
      {subTab === 'map' && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-sm font-semibold text-white flex items-center gap-2">
                <Globe2 className="w-4 h-4 text-emerald-400" /> İndekslenen Tüm Kişilerin Küresel Haritası
              </div>
              <p className="text-xs text-slate-400">
                Sistemde indekslenen tüm kayıtlı üyeler ve gölge profiller (100.000+ ölçek, limitsiz) yaşadıkları ülke ve şehre göre haritada gösterilir. Bir kişiye tıklayarak detaylarını inceleyebilirsiniz.
              </p>
            </div>
            <button
              type="button"
              onClick={() => loadGlobalMap(true)}
              disabled={globalMapLoading}
              className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-950/50 hover:bg-emerald-900/60 px-3 py-1.5 text-xs text-emerald-200 disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${globalMapLoading ? 'animate-spin' : ''}`} />
              {globalMapLoading ? 'Yükleniyor...' : 'Haritayı Yenile'}
            </button>
          </div>
          <div className="relative h-[640px] rounded-xl overflow-hidden border border-slate-800">
            {globalMapLoading && (
              <div className="absolute inset-0 z-30 flex items-center justify-center bg-slate-950/80 text-xs text-slate-300">
                Tüm indekslenen kişiler ve bağlantılar haritaya yükleniyor...
              </div>
            )}
            <WorldMapCanvas
              snapshot={globalMap}
              highlightedPath={null}
              onSelectNode={(nodeId) => openInspect(nodeId)}
            />
          </div>
        </div>
      )}

      {/* ==================== KİŞİ İNCELEME & DÜZENLEME MODALI ==================== */}
      {inspectDetail && editForm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
          <div className="w-full max-w-3xl rounded-2xl border border-slate-700 bg-slate-900 shadow-2xl overflow-hidden flex flex-col max-h-[92vh]">
            <div className="flex items-center justify-between px-5 py-3.5 border-b border-slate-800 bg-slate-950/80">
              <div className="flex items-center gap-3">
                {inspectDetail.profile.avatar_url ? (
                  <img
                    src={inspectDetail.profile.avatar_url}
                    alt={inspectDetail.profile.full_name}
                    className="h-10 w-10 rounded-full object-cover border border-indigo-400/50 shrink-0"
                    onError={(e) => {
                      (e.currentTarget as HTMLImageElement).style.display = 'none';
                    }}
                  />
                ) : (
                  <div className="h-10 w-10 rounded-full bg-indigo-950 border border-indigo-500/40 flex items-center justify-center text-xs font-bold text-indigo-200 shrink-0">
                    {(inspectDetail.profile.full_name || '?').slice(0, 2).toUpperCase()}
                  </div>
                )}
                <div>
                  <div className="text-sm font-bold text-white flex items-center gap-2">
                    {inspectDetail.profile.full_name}
                    <span className="text-[10px] rounded bg-indigo-500/20 text-indigo-300 px-2 py-0.5">
                      {inspectDetail.profile.profile_type}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-400">
                    ID: {inspectDetail.profile.id} • {inspectDetail.connections.length} bağlantı
                  </div>
                </div>
              </div>
              <button
                onClick={() => setInspectDetail(null)}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-5 overflow-y-auto space-y-5">
              <form onSubmit={handleSaveInspect} className="space-y-3">
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  <div>
                    <label className="block text-[11px] text-slate-400 mb-1">Ad Soyad</label>
                    <input
                      value={editForm.full_name}
                      onChange={(e) => setEditForm({ ...editForm, full_name: e.target.value })}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] text-slate-400 mb-1">Şehir</label>
                    <input
                      value={editForm.city}
                      onChange={(e) => setEditForm({ ...editForm, city: e.target.value })}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] text-slate-400 mb-1">Ülke</label>
                    <input
                      value={editForm.country}
                      onChange={(e) => setEditForm({ ...editForm, country: e.target.value })}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] text-slate-400 mb-1">Şirket</label>
                    <input
                      value={editForm.company}
                      onChange={(e) => setEditForm({ ...editForm, company: e.target.value })}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] text-slate-400 mb-1">Unvan</label>
                    <input
                      value={editForm.job_title}
                      onChange={(e) => setEditForm({ ...editForm, job_title: e.target.value })}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] text-slate-400 mb-1">Sektör</label>
                    <input
                      value={editForm.sector}
                      onChange={(e) => setEditForm({ ...editForm, sector: e.target.value })}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                    />
                  </div>
                  <div className="sm:col-span-3">
                    <label className="block text-[11px] text-slate-400 mb-1">
                      Konuştuğu Diller (virgülle ayırın, ör. Türkçe, İngilizce, Almanca)
                    </label>
                    <input
                      value={editForm.languages_text || ''}
                      onChange={(e) => setEditForm({ ...editForm, languages_text: e.target.value })}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
                    />
                  </div>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <div className="flex items-center gap-4 text-xs text-slate-300">
                    <label className="flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={editForm.is_verified}
                        onChange={(e) => setEditForm({ ...editForm, is_verified: e.target.checked })}
                      />
                      Doğrulanmış
                    </label>
                    <label className="flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={editForm.is_hidden}
                        onChange={(e) => setEditForm({ ...editForm, is_hidden: e.target.checked })}
                      />
                      Haritadan Gizli
                    </label>
                  </div>
                  <button
                    type="submit"
                    disabled={savingEdit}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-1.5 text-xs font-semibold text-white"
                  >
                    <Save className="w-3.5 h-3.5" /> {savingEdit ? 'Kaydediliyor...' : 'Değişiklikleri Kaydet'}
                  </button>
                </div>
              </form>

              {/* Tüm Profil Meta Verileri & Sosyal Hesaplar */}
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5 grid grid-cols-1 sm:grid-cols-2 gap-3 text-[11px]">
                <div className="space-y-1">
                  <div className="text-slate-400 font-semibold">Kimlik &amp; Sistem Bilgileri</div>
                  <div className="text-slate-300">
                    Kullanıcı Adı: <span className="text-white">{inspectDetail.profile.username || '—'}</span>
                  </div>
                  <div className="text-slate-300">
                    E-posta: <span className="text-white">{inspectDetail.profile.email || '—'}</span>
                  </div>
                  <div className="text-slate-300">
                    Üniversite: <span className="text-white">{inspectDetail.profile.university || '—'}</span>
                  </div>
                  <div className="text-slate-300">
                    Ekleyen: <span className="text-white">{inspectDetail.profile.created_by_name || '—'}</span>
                  </div>
                  <div className="text-slate-300">
                    Oluşturulma:{' '}
                    <span className="text-white">
                      {inspectDetail.profile.created_at
                        ? new Date(inspectDetail.profile.created_at).toLocaleString('tr-TR')
                        : '—'}
                    </span>
                  </div>
                  {inspectDetail.profile.updated_at && (
                    <div className="text-slate-300">
                      Güncelleme:{' '}
                      <span className="text-white">
                        {new Date(inspectDetail.profile.updated_at).toLocaleString('tr-TR')}
                      </span>
                    </div>
                  )}
                </div>
                <div className="space-y-1.5">
                  <div className="text-slate-400 font-semibold">Sosyal Hesaplar &amp; Gizlilik</div>
                  <div className="flex flex-wrap gap-1">
                    {Object.entries(inspectDetail.profile.social_handles || {})
                      .filter(([, v]) => Boolean(v))
                      .map(([plat, val]) => (
                        <span
                          key={plat}
                          className="rounded bg-slate-800 px-2 py-0.5 text-[10px] text-cyan-300"
                        >
                          {plat}: {String(val)}
                        </span>
                      ))}
                    {Object.entries(inspectDetail.profile.social_handles || {}).filter(([, v]) => Boolean(v)).length ===
                      0 && <span className="text-slate-500">Sosyal hesap kaydı yok</span>}
                  </div>
                  <div className="text-slate-300 pt-1">
                    Yol Görünürlüğü:{' '}
                    <span className="text-white">
                      {inspectDetail.profile.allow_path_visibility ? 'Açık' : 'Kapalı'}
                    </span>{' '}
                    • Tanıştırma İzni:{' '}
                    <span className="text-white">
                      {inspectDetail.profile.allow_intro_requests ? 'Açık' : 'Kapalı'}
                    </span>
                  </div>
                  <div className="text-slate-300">
                    Açık Rıza:{' '}
                    <span className="text-white">
                      {inspectDetail.profile.consent_graph_processing ? 'Onaylı' : 'Yok / Gölge'}
                    </span>
                  </div>
                </div>
              </div>

              {/* Bağlantı Listesi */}
              <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs font-semibold text-white">
                    Bu Kişinin Bağlantıları ({inspectDetail.connections.length})
                  </div>
                  {inspectDetail.connections.length > 5 && (
                    <input
                      type="text"
                      value={inspectConnSearch}
                      onChange={(e) => setInspectConnSearch(e.target.value)}
                      placeholder="Bağlantılarda ara..."
                      className="rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1 text-[11px] text-white w-48"
                    />
                  )}
                </div>
                <div className="divide-y divide-slate-800 max-h-64 overflow-y-auto">
                  {inspectDetail.connections
                    .filter((c: any) => {
                      const q = inspectConnSearch.trim().toLowerCase();
                      if (!q) return true;
                      return `${c.full_name} ${c.company || ''} ${c.city || ''} ${c.country || ''} ${c.notes || ''} ${(c.platforms || []).join(' ')}`
                        .toLowerCase()
                        .includes(q);
                    })
                    .map((c: any) => (
                      <div key={c.connection_id} className="py-2 flex items-center justify-between gap-2 text-xs">
                        <div className="min-w-0">
                          <button
                            type="button"
                            onClick={() => openInspect(c.other_id)}
                            className="font-semibold text-indigo-300 hover:underline"
                          >
                            {c.full_name}
                          </button>
                          <div className="text-[11px] text-slate-400">
                            {[c.job_title, c.company, c.city, c.country].filter(Boolean).join(' • ')} • Platformlar:{' '}
                            {(c.platforms || []).join(', ')}
                          </div>
                          {c.notes && (
                            <div className="text-[10px] text-slate-500 truncate max-w-md" title={c.notes}>
                              Not: {c.notes}
                            </div>
                          )}
                        </div>
                        <div className="text-right text-[11px] shrink-0">
                          <div className="text-emerald-300 font-semibold">
                            Sıcaklık: {c.warmth_score} (Güç: {c.base_strength ?? '—'})
                          </div>
                          <div className="text-slate-500">{c.relationship_type}</div>
                          {c.created_at && (
                            <div className="text-[10px] text-slate-600">
                              {new Date(c.created_at).toLocaleDateString('tr-TR')}
                            </div>
                          )}
                        </div>
                      </div>
                    ))}
                  {inspectDetail.connections.length === 0 && (
                    <div className="text-xs text-slate-500 py-2">Henüz bağlantı kaydı yok.</div>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
