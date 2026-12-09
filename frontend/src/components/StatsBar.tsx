import React, { useEffect, useState } from 'react';
import { Award, Briefcase, Globe2, Users } from 'lucide-react';
import { api } from '../api/client';
import { useI18n } from '../i18n/I18nContext';
import type { NetworkStats } from '../types';

interface StatsBarProps {
  refreshKey: number;
}

export const StatsBar: React.FC<StatsBarProps> = ({ refreshKey }) => {
  const { t } = useI18n();
  const [stats, setStats] = useState<NetworkStats | null>(null);

  useEffect(() => {
    api.getStats().then(setStats).catch(() => {});
  }, [refreshKey]);

  if (!stats) return null;

  return (
    <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-4">
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
        <div className="flex items-center gap-2 text-xs text-slate-400">
          <Users className="w-4 h-4 text-indigo-400" /> {t('directConnections')}
        </div>
        <div className="text-xl font-bold text-white mt-1">{stats.direct_connections_count}</div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
        <div className="flex items-center gap-2 text-xs text-slate-400">
          <Globe2 className="w-4 h-4 text-cyan-400" /> {t('countryDistribution')}
        </div>
        <div className="text-xl font-bold text-white mt-1">{stats.countries_count}</div>
        <div className="text-[11px] text-slate-400 truncate mt-0.5">
          {stats.top_countries.map((c) => `${c.name} (${c.count})`).join(', ') || '—'}
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
        <div className="flex items-center gap-2 text-xs text-slate-400">
          <Briefcase className="w-4 h-4 text-emerald-400" /> {t('sectorDiversity')}
        </div>
        <div className="text-xl font-bold text-white mt-1">{stats.sectors_count}</div>
        <div className="text-[11px] text-slate-400 truncate mt-0.5">
          {stats.top_sectors.map((s) => `${s.name} (${s.count})`).join(', ') || '—'}
        </div>
      </div>

      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3.5">
        <div className="flex items-center gap-2 text-xs text-slate-400">
          <Award className="w-4 h-4 text-yellow-400" /> {t('notableReach')}
        </div>
        {stats.notable_reach.length > 0 ? (
          <div className="mt-1 space-y-0.5">
            {stats.notable_reach.slice(0, 2).map((n) => (
              <div key={n.id} className="text-[11px] text-slate-200 truncate">
                <span className="text-yellow-300 font-semibold">{n.hop_count} adım</span> • {n.full_name}
              </div>
            ))}
          </div>
        ) : (
          <div className="text-xs text-slate-500 mt-1">Henüz erişilen yok</div>
        )}
      </div>
    </div>
  );
};
