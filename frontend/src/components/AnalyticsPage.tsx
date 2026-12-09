import React, { useEffect, useState } from 'react';
import {
  Activity,
  BarChart3,
  Globe2,
  Mail,
  MapPin,
  Network,
  PieChart,
  RefreshCw,
  Search,
  Send,
  Upload,
  UserPlus,
  Users,
} from 'lucide-react';
import { api } from '../api/client';
import { useI18n } from '../i18n/I18nContext';

type Granularity = 'hourly' | 'daily' | 'weekly' | 'monthly' | 'yearly';
type SeriesKey = 'actions' | 'visits' | 'searches' | 'intros' | 'imports' | 'email_reports' | 'auths';

const SERIES_META: Array<{
  key: SeriesKey;
  label: string;
  color: string;
  barClass: string;
}> = [
  { key: 'actions', label: 'Toplam İşlem', color: '#94a3b8', barClass: 'bg-slate-400' },
  { key: 'visits', label: 'Ziyaret', color: '#06b6d4', barClass: 'bg-cyan-500' },
  { key: 'searches', label: 'Arama', color: '#6366f1', barClass: 'bg-indigo-500' },
  { key: 'intros', label: 'Tanıştırma', color: '#f59e0b', barClass: 'bg-amber-500' },
  { key: 'imports', label: 'İçe Aktarma & Sync', color: '#a855f7', barClass: 'bg-purple-500' },
  { key: 'email_reports', label: 'E-posta Raporu', color: '#f43f5e', barClass: 'bg-rose-500' },
  { key: 'auths', label: 'Giriş & Üyelik', color: '#10b981', barClass: 'bg-emerald-500' },
];

const DONUT_COLORS = ['#06b6d4', '#6366f1', '#10b981', '#f59e0b', '#a855f7', '#f43f5e', '#3b82f6', '#ec4899'];

export const AnalyticsPage: React.FC = () => {
  const { t } = useI18n();
  const GRANULARITY_LABELS: Record<Granularity, string> = {
    hourly: t('hourly'),
    daily: t('daily'),
    weekly: t('weekly'),
    monthly: t('monthly'),
    yearly: t('yearly'),
  };

  const [granularity, setGranularity] = useState<Granularity>('daily');
  const [data, setData] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const [activeSeries, setActiveSeries] = useState<SeriesKey[]>([
    'actions',
    'visits',
    'searches',
    'intros',
    'imports',
    'email_reports',
  ]);

  const load = async (g: Granularity) => {
    setLoading(true);
    try {
      const res = await api.getSiteAnalytics(g);
      setData(res);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load(granularity);
  }, [granularity]);

  const toggleSeries = (key: SeriesKey) => {
    setActiveSeries((prev) =>
      prev.includes(key) ? (prev.length > 1 ? prev.filter((k) => k !== key) : prev) : [...prev, key]
    );
  };

  if (loading && !data) {
    return <div className="p-6 text-sm text-slate-400">Site istatistikleri yükleniyor...</div>;
  }
  if (!data) return null;

  const {
    kpi,
    timeseries,
    platform_breakdown = [],
    intro_status_breakdown = [],
    by_country,
    by_city,
    action_breakdown,
    top_searches,
    recent_events,
  } = data;

  const maxSeriesVal = Math.max(
    1,
    ...timeseries.flatMap((pt: any) => activeSeries.map((k) => Number(pt[k] || 0)))
  );
  const chartHeight = 200;

  // Donut grafiği hesaplaması
  const donutItems = action_breakdown.slice(0, 7);
  const donutTotal = Math.max(
    1,
    donutItems.reduce((acc: number, item: any) => acc + (item.count || 0), 0)
  );
  let cumulativePct = 0;
  const donutSlices = donutItems.map((item: any, idx: number) => {
    const pct = (item.count / donutTotal) * 100;
    const start = cumulativePct;
    cumulativePct += pct;
    return {
      ...item,
      pct,
      start,
      color: DONUT_COLORS[idx % DONUT_COLORS.length],
    };
  });

  const maxPlatformCount = Math.max(1, ...platform_breakdown.map((p: any) => p.count || 0));
  const maxIntroCount = Math.max(1, ...intro_status_breakdown.map((i: any) => i.count || 0));
  const maxSearchCount = Math.max(1, ...top_searches.map((q: any) => q.count || 0));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold text-white flex items-center gap-2">
            <BarChart3 className="w-5 h-5 text-emerald-400" /> Site Ziyaret & İşlem İstatistikleri
          </h2>
          <p className="text-xs text-slate-400">
            Ziyaret, arama, tanıştırma, içe aktarma, e-posta raporu, ağ büyümesi ve coğrafi dağılım grafikleri
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex bg-slate-950 p-1 rounded-lg border border-slate-800">
            {(Object.keys(GRANULARITY_LABELS) as Granularity[]).map((g) => (
              <button
                key={g}
                onClick={() => setGranularity(g)}
                className={`px-3 py-1.5 rounded-md text-xs font-medium transition ${
                  granularity === g
                    ? 'bg-emerald-600 text-white'
                    : 'text-slate-400 hover:text-white'
                }`}
              >
                {GRANULARITY_LABELS[g]}
              </button>
            ))}
          </div>
          <button
            onClick={() => load(granularity)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 px-3 py-1.5 text-xs text-slate-200"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Yenile
          </button>
        </div>
      </div>

      {/* Üst KPI Kartları (8 Önemli Metrik) */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-3">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] text-slate-400 flex items-center gap-1">
            <Users className="w-3.5 h-3.5 text-cyan-400" /> Toplam Ziyaret
          </div>
          <div className="text-xl font-bold text-white mt-1">{kpi.total_visits}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] text-slate-400 flex items-center gap-1">
            <Search className="w-3.5 h-3.5 text-indigo-400" /> Yapılan Arama
          </div>
          <div className="text-xl font-bold text-indigo-300 mt-1">{kpi.total_searches}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] text-slate-400 flex items-center gap-1">
            <Activity className="w-3.5 h-3.5 text-emerald-400" /> Toplam İşlem
          </div>
          <div className="text-xl font-bold text-emerald-300 mt-1">{kpi.total_events}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] text-slate-400 flex items-center gap-1">
            <Send className="w-3.5 h-3.5 text-amber-400" /> Tanıştırma
          </div>
          <div className="text-xl font-bold text-amber-300 mt-1">{kpi.total_intros}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] text-slate-400 flex items-center gap-1">
            <Upload className="w-3.5 h-3.5 text-purple-400" /> İçe Aktarma
          </div>
          <div className="text-xl font-bold text-purple-300 mt-1">{kpi.total_imports}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] text-slate-400 flex items-center gap-1">
            <Mail className="w-3.5 h-3.5 text-rose-400" /> E-posta Raporu
          </div>
          <div className="text-xl font-bold text-rose-300 mt-1">{kpi.total_email_reports}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] text-slate-400 flex items-center gap-1">
            <UserPlus className="w-3.5 h-3.5 text-emerald-400" /> Giriş & Üyelik
          </div>
          <div className="text-xl font-bold text-white mt-1">{kpi.total_auths ?? 0}</div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
          <div className="text-[11px] text-slate-400 flex items-center gap-1">
            <Network className="w-3.5 h-3.5 text-sky-400" /> Ağ Bağlantısı
          </div>
          <div className="text-xl font-bold text-sky-300 mt-1">{kpi.total_connections ?? 0}</div>
        </div>
      </div>

      {/* Çok Serili Zaman Grafiği */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-sm font-semibold text-white">
            Tüm İşlemler Zaman Serisi Grafiği ({GRANULARITY_LABELS[granularity]})
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {SERIES_META.map((s) => {
              const on = activeSeries.includes(s.key);
              return (
                <button
                  key={s.key}
                  type="button"
                  onClick={() => toggleSeries(s.key)}
                  className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] transition ${
                    on
                      ? 'border-slate-600 bg-slate-800 text-white'
                      : 'border-slate-800 bg-slate-950 text-slate-500 opacity-60'
                  }`}
                >
                  <span className={`w-2.5 h-2.5 rounded-full ${s.barClass}`} />
                  {s.label}
                </button>
              );
            })}
          </div>
        </div>

        <div className="relative overflow-x-auto pb-2">
          <div className="min-w-[680px] flex items-end gap-1.5 h-[225px] pt-8 border-b border-slate-800">
            {timeseries.map((pt: any, idx: number) => (
              <div
                key={pt.label}
                onMouseEnter={() => setHoveredIdx(idx)}
                onMouseLeave={() => setHoveredIdx(null)}
                className="flex-1 flex flex-col items-center justify-end group relative h-full"
              >
                {hoveredIdx === idx && (
                  <div className="absolute -top-2 z-20 whitespace-nowrap rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-[11px] text-white shadow-xl space-y-0.5">
                    <div className="font-bold text-emerald-300 border-b border-slate-800 pb-0.5 mb-1">
                      {pt.label}
                    </div>
                    {SERIES_META.filter((s) => activeSeries.includes(s.key)).map((s) => (
                      <div key={s.key} className="flex items-center justify-between gap-3">
                        <span className="flex items-center gap-1 text-slate-300">
                          <span className={`w-2 h-2 rounded-full ${s.barClass}`} /> {s.label}:
                        </span>
                        <span className="font-semibold">{pt[s.key] ?? 0}</span>
                      </div>
                    ))}
                  </div>
                )}
                <div className="w-full max-w-[34px] flex items-end justify-center gap-[1px]">
                  {SERIES_META.filter((s) => activeSeries.includes(s.key)).map((s) => {
                    const val = Number(pt[s.key] || 0);
                    const h = val > 0 ? Math.max(4, Math.round((val / maxSeriesVal) * chartHeight)) : 2;
                    return (
                      <div
                        key={s.key}
                        style={{ height: `${h}px` }}
                        className={`flex-1 rounded-t ${s.barClass} opacity-85 group-hover:opacity-100 transition-all`}
                      />
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
          <div className="min-w-[680px] flex gap-1.5 mt-1.5">
            {timeseries.map((pt: any, idx: number) => (
              <div
                key={pt.label}
                className="flex-1 text-center text-[10px] text-slate-400 truncate"
              >
                {timeseries.length <= 16 || idx % 2 === 0 ? pt.label : ''}
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* 2. Sıra: Donut İşlem Dağılımı, Ağ & Platform Grafiği, Tanıştırma Durum Grafiği */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* İşlem Dağılımı Donut Grafiği */}
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <div className="text-sm font-semibold text-white flex items-center gap-2">
            <PieChart className="w-4 h-4 text-indigo-400" /> İşlem Türleri Oransal Grafiği
          </div>
          <div className="flex items-center gap-4">
            <svg viewBox="0 0 120 120" className="w-28 h-28 shrink-0 -rotate-90">
              <circle cx="60" cy="60" r="44" fill="none" stroke="#1e293b" strokeWidth="18" />
              {donutSlices.map((sl: any) => {
                const circ = 2 * Math.PI * 44;
                const dash = (sl.pct / 100) * circ;
                const offset = -(sl.start / 100) * circ;
                return (
                  <circle
                    key={sl.action}
                    cx="60"
                    cy="60"
                    r="44"
                    fill="none"
                    stroke={sl.color}
                    strokeWidth="18"
                    strokeDasharray={`${dash} ${circ - dash}`}
                    strokeDashoffset={offset}
                  />
                );
              })}
            </svg>
            <div className="flex-1 space-y-1.5 text-[11px]">
              {donutSlices.map((sl: any) => (
                <div key={sl.action} className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-1.5 text-slate-200 truncate">
                    <span
                      className="w-2.5 h-2.5 rounded-full shrink-0"
                      style={{ backgroundColor: sl.color }}
                    />
                    <span className="truncate">{sl.label}</span>
                  </span>
                  <span className="text-slate-400 font-medium shrink-0">
                    {sl.count} (%{sl.pct.toFixed(0)})
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Platform & Profil Büyüme Grafiği */}
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <div className="text-sm font-semibold text-white flex items-center gap-2">
            <Network className="w-4 h-4 text-sky-400" /> Platform & Profil Dağılımı
          </div>
          <div className="grid grid-cols-3 gap-2 text-center">
            <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
              <div className="text-[10px] text-slate-400">Toplam Profil</div>
              <div className="text-base font-bold text-white">{kpi.total_profiles ?? 0}</div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
              <div className="text-[10px] text-slate-400">Kayıtlı Üye</div>
              <div className="text-base font-bold text-indigo-300">{kpi.registered_profiles ?? 0}</div>
            </div>
            <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
              <div className="text-[10px] text-slate-400">Gölge Profil</div>
              <div className="text-base font-bold text-amber-300">{kpi.shadow_profiles ?? 0}</div>
            </div>
          </div>
          <div className="space-y-2 pt-1">
            {platform_breakdown.map((p: any) => {
              const w = Math.round((p.count / maxPlatformCount) * 100);
              return (
                <div key={p.platform} className="space-y-0.5">
                  <div className="flex justify-between text-xs">
                    <span className="uppercase font-medium text-slate-200">{p.platform}</span>
                    <span className="text-slate-400">{p.count} bağlantı</span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-950 overflow-hidden">
                    <div style={{ width: `${w}%` }} className="h-full bg-sky-500 rounded-full" />
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Tanıştırma Durum Grafiği */}
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <div className="text-sm font-semibold text-white flex items-center gap-2">
            <Send className="w-4 h-4 text-amber-400" /> Onaylı Tanıştırma (Warm Intro) Grafiği
          </div>
          <div className="space-y-2.5">
            {intro_status_breakdown.map((item: any) => {
              const w = Math.round((item.count / maxIntroCount) * 100);
              const color =
                item.status === 'APPROVED'
                  ? 'bg-emerald-500'
                  : item.status === 'PENDING'
                  ? 'bg-amber-500'
                  : item.status === 'IN_PROGRESS'
                  ? 'bg-indigo-500'
                  : 'bg-rose-500';
              return (
                <div key={item.status} className="space-y-1">
                  <div className="flex justify-between text-xs">
                    <span className="text-slate-200">{item.label}</span>
                    <span className="text-slate-400 font-semibold">{item.count}</span>
                  </div>
                  <div className="h-2.5 rounded-full bg-slate-950 overflow-hidden">
                    <div style={{ width: `${Math.max(item.count > 0 ? 6 : 0, w)}%` }} className={`h-full ${color} rounded-full`} />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* 3. Sıra: Ülke, Şehir ve İşlem Çubuk Grafikleri */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <div className="text-sm font-semibold text-white flex items-center gap-2">
            <Globe2 className="w-4 h-4 text-cyan-400" /> Hangi Ülkeden Girildi ({kpi.unique_countries})
          </div>
          <div className="space-y-2.5">
            {by_country.map((c: any) => (
              <div key={c.country} className="space-y-1">
                <div className="flex justify-between text-xs">
                  <span className="text-slate-200">{c.country}</span>
                  <span className="text-slate-400">
                    {c.count} (%{c.pct})
                  </span>
                </div>
                <div className="h-2 rounded-full bg-slate-950 overflow-hidden">
                  <div
                    style={{ width: `${Math.min(100, c.pct)}%` }}
                    className="h-full bg-cyan-500 rounded-full"
                  />
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <div className="text-sm font-semibold text-white flex items-center gap-2">
            <MapPin className="w-4 h-4 text-emerald-400" /> Hangi Şehirden Girildi ({kpi.unique_cities})
          </div>
          <div className="space-y-2">
            {by_city.map((c: any) => {
              const maxCity = Math.max(1, by_city[0]?.count || 1);
              const pct = Math.round((c.count / maxCity) * 100);
              return (
                <div key={`${c.city}_${c.country}`} className="space-y-1">
                  <div className="flex justify-between text-xs">
                    <span className="text-slate-200">
                      {c.city} <span className="text-slate-500">({c.country})</span>
                    </span>
                    <span className="text-slate-400">{c.count}</span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-950 overflow-hidden">
                    <div
                      style={{ width: `${pct}%` }}
                      className="h-full bg-emerald-500 rounded-full"
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <div className="text-sm font-semibold text-white flex items-center gap-2">
            <Activity className="w-4 h-4 text-indigo-400" /> Tüm İşlem Sayıları
          </div>
          <div className="space-y-2">
            {action_breakdown.map((a: any) => (
              <div key={a.action} className="space-y-1">
                <div className="flex justify-between text-xs">
                  <span className="text-slate-200">{a.label}</span>
                  <span className="text-slate-400">
                    {a.count} (%{a.pct})
                  </span>
                </div>
                <div className="h-2 rounded-full bg-slate-950 overflow-hidden">
                  <div
                    style={{ width: `${Math.min(100, a.pct * 2)}%` }}
                    className="h-full bg-indigo-500 rounded-full"
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* En Çok Arananlar Grafiği & Canlı İşlem Akışı */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <div className="text-sm font-semibold text-white flex items-center gap-2">
            <Search className="w-4 h-4 text-indigo-400" /> En Çok Yapılan Aramalar Grafiği
          </div>
          <div className="space-y-2.5">
            {top_searches.map((q: any, i: number) => {
              const w = Math.round((q.count / maxSearchCount) * 100);
              return (
                <div key={q.query} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-slate-200">
                      <span className="text-slate-500 mr-2">#{i + 1}</span>
                      {q.query}
                    </span>
                    <span className="text-indigo-300 font-semibold">{q.count} arama</span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-950 overflow-hidden">
                    <div style={{ width: `${w}%` }} className="h-full bg-indigo-500 rounded-full" />
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
          <div className="text-sm font-semibold text-white">Son Canlı İşlemler</div>
          <div className="divide-y divide-slate-800 max-h-72 overflow-y-auto">
            {recent_events.map((ev: any) => (
              <div key={ev.id} className="py-2 flex items-center justify-between gap-2 text-xs">
                <div>
                  <span className="font-semibold text-white">{ev.user_name}</span>{' '}
                  <span className="text-emerald-300">{ev.label}</span>
                  {ev.query && <span className="text-slate-400"> — "{ev.query}"</span>}
                </div>
                <div className="text-right text-[11px] text-slate-400 shrink-0">
                  <div>
                    {ev.city}, {ev.country}
                  </div>
                  <div className="text-slate-500">
                    {new Date(ev.created_at).toLocaleTimeString('tr-TR', {
                      hour: '2-digit',
                      minute: '2-digit',
                    })}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
