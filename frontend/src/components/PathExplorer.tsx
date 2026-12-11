import React, { useState } from 'react';
import { Ban, Flame, Flag, Lock, Mail, Route, Search, Send, Target, Sparkles } from 'lucide-react';
import { api } from '../api/client';
import { useI18n } from '../i18n/I18nContext';
import { EmailReportModal } from './EmailReportModal';
import type { GoalSearchResult, PathDetail, PathSearchResponse, Profile } from '../types';

const REL_SHORT_TR: Record<string, string> = {
  FAMILY: 'Aile',
  CLOSE_FRIEND: 'Çok Yakın Arkadaş',
  FRIEND: 'Arkadaş',
  COLLEAGUE: 'İş Arkadaşı',
  SCHOOLMATE: 'Okul Arkadaşı',
  ACQUAINTANCE: 'Tanıdık',
  FOLLOWER: 'Takipçi',
};

interface PathExplorerProps {
  onHighlightPath: (path: PathDetail | null) => void;
  onIntroCreated: () => void;
}

export const PathExplorer: React.FC<PathExplorerProps> = ({
  onHighlightPath,
  onIntroCreated,
}) => {
  const { t } = useI18n();
  const [tab, setTab] = useState<'person' | 'goal'>('person');

  // Person search
  const [personQuery, setPersonQuery] = useState('');
  const [personResults, setPersonResults] = useState<Profile[]>([]);
  const [personSearched, setPersonSearched] = useState(false);
  const [pathResponse, setPathResponse] = useState<PathSearchResponse | null>(null);

  // Goal search
  const [goalQuery, setGoalQuery] = useState('');
  const [goalCountry, setGoalCountry] = useState('');
  const [goalSector, setGoalSector] = useState('');
  const [goalResults, setGoalResults] = useState<GoalSearchResult[]>([]);

  // Intro modal state
  const [introPath, setIntroPath] = useState<{ target: Profile; path: PathDetail } | null>(null);
  const [introMessage, setIntroMessage] = useState('');
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [emailReport, setEmailReport] = useState<any | null>(null);
  const [loading, setLoading] = useState(false);

  const handlePersonSearch = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    setLoading(true);
    setStatusMsg(null);
    setPersonSearched(true);
    try {
      const list = await api.searchProfiles(personQuery);
      setPersonResults(list);
    } catch (err: any) {
      setPersonResults([]);
      setStatusMsg(`Arama hatası: ${err?.message || 'Sunucuya ulaşılamadı'}`);
    } finally {
      setLoading(false);
    }
  };

  const handleFindPaths = async (targetId: string) => {
    setLoading(true);
    setStatusMsg(null);
    try {
      const res: PathSearchResponse = await api.findPaths(targetId);
      setPathResponse(res);
      onHighlightPath(res.paths[0] || null);
    } finally {
      setLoading(false);
    }
  };

  const handleGoalSearch = async (presetQ?: string) => {
    const qVal = presetQ !== undefined ? presetQ : goalQuery;
    if (presetQ !== undefined) setGoalQuery(presetQ);
    setLoading(true);
    setStatusMsg(null);
    try {
      const res: GoalSearchResult[] = await api.goalSearch({
        q: qVal,
        country: goalCountry,
        sector: goalSector,
      });
      setGoalResults(res);
      const firstWithPath = res.find((r) => r.best_path);
      onHighlightPath(firstWithPath?.best_path || null);
    } finally {
      setLoading(false);
    }
  };

  const submitIntro = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!introPath) return;
    setLoading(true);
    try {
      await api.createIntro(
        introPath.target.id,
        introPath.path.nodes.map((n) => n.id),
        introMessage
      );
      setStatusMsg(
        `${introPath.target.full_name} için onaylı tanıştırma talebi ilk köprü kişiye gönderildi!`
      );
      setIntroPath(null);
      setIntroMessage('');
      onIntroCreated();
    } catch (err: any) {
      setStatusMsg(`Hata: ${err.message}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex gap-2 bg-slate-950 p-1 rounded-lg border border-slate-800">
        <button
          onClick={() => setTab('person')}
          className={`flex-1 flex items-center justify-center gap-2 py-2 rounded-md text-xs font-semibold transition ${
            tab === 'person' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-white'
          }`}
        >
          <Route className="w-4 h-4" /> {t('findPathByPerson')}
        </button>
        <button
          onClick={() => setTab('goal')}
          className={`flex-1 flex items-center justify-center gap-2 py-2 rounded-md text-xs font-semibold transition ${
            tab === 'goal' ? 'bg-indigo-600 text-white' : 'text-slate-400 hover:text-white'
          }`}
        >
          <Target className="w-4 h-4" /> {t('searchByGoal')}
        </button>
      </div>

      {statusMsg && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/40 px-3 py-2 text-xs text-emerald-200">
          {statusMsg}
        </div>
      )}

      {tab === 'person' ? (
        <div className="space-y-3">
          <form onSubmit={handlePersonSearch} className="flex gap-2">
            <input
              value={personQuery}
              onChange={(e) => setPersonQuery(e.target.value)}
              placeholder={t('searchPlaceholder')}
              className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-indigo-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={loading}
              className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-500 flex items-center gap-1.5"
            >
              <Search className="w-4 h-4" /> {t('searchBtn')}
            </button>
          </form>

          {personResults.length > 0 && (
            <div className="space-y-2">
              {personResults.some((p) => p.is_fuzzy_match) && (
                <div className="rounded-lg border border-amber-500/30 bg-amber-950/30 px-3 py-2 text-xs text-amber-200">
                  {personResults.every((p) => p.is_fuzzy_match)
                    ? 'Tam eşleşme bulunamadı, ancak benzer isimler bulundu. Aradığınız kişi bunlardan biri mi?'
                    : 'Tam eşleşmelerle birlikte benzer isim önerileri de listelendi — aradığınız kişiyi seçin:'}
                </div>
              )}
              <div className="max-h-56 overflow-y-auto space-y-1.5 pr-1">
                {personResults.map((p) => (
                  <button
                    key={p.id}
                    onClick={() => handleFindPaths(p.id)}
                    className="w-full text-left rounded-lg border border-slate-800 bg-slate-950/70 hover:border-indigo-500/60 px-3 py-2 flex items-center justify-between gap-2 transition"
                  >
                    <div className="flex items-center gap-2.5 min-w-0">
                      {p.avatar_url ? (
                        <img
                          src={p.avatar_url}
                          alt={p.full_name}
                          className="h-8 w-8 rounded-full object-cover border border-slate-700 shrink-0"
                          onError={(e) => {
                            (e.currentTarget as HTMLImageElement).style.display = 'none';
                          }}
                        />
                      ) : (
                        <div className="h-8 w-8 rounded-full bg-indigo-950 border border-indigo-500/40 flex items-center justify-center text-[11px] font-bold text-indigo-200 shrink-0">
                          {(p.full_name || '?').slice(0, 2).toUpperCase()}
                        </div>
                      )}
                      <div className="min-w-0">
                        <div className="text-sm font-medium text-white truncate">
                          {p.full_name}
                          {p.is_fuzzy_match && (
                            <span className="ml-2 text-[10px] rounded bg-indigo-500/20 text-indigo-300 px-1.5 py-0.5">
                              Benzer İsim{p.match_score ? ` %${Math.round(p.match_score * 100)}` : ''}
                            </span>
                          )}
                          {p.profile_type === 'SHADOW' && (
                            <span className="ml-2 text-[10px] rounded bg-amber-500/20 text-amber-300 px-1.5 py-0.5">
                              Gölge Profil
                            </span>
                          )}
                        </div>
                        <div className="text-xs text-slate-400 truncate">
                          {[p.job_title, p.company, p.city, p.country].filter(Boolean).join(' • ')}
                        </div>
                      </div>
                    </div>
                    <span className="text-xs text-indigo-400 font-medium shrink-0">Yolları Gör →</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          {personSearched && !loading && personResults.length === 0 && (
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs text-slate-300 space-y-2">
              <div>
                <span className="font-semibold text-white">"{personQuery}"</span> için eşleşen veya benzer bir kişi bulunamadı.
              </div>
              <button
                type="button"
                onClick={() => {
                  setTab('goal');
                  handleGoalSearch(personQuery);
                }}
                className="inline-flex items-center gap-1.5 rounded-md bg-indigo-600/80 hover:bg-indigo-500 px-2.5 py-1.5 text-xs font-medium text-white"
              >
                <Target className="w-3.5 h-3.5" /> Hedefe Göre Ara ile Dene
              </button>
            </div>
          )}

          {pathResponse && (
            <div className="space-y-3 pt-2 border-t border-slate-800">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-semibold text-white">
                    {pathResponse.target.full_name} için Bağlantı Yolları
                  </h3>
                  <span className="text-xs text-slate-400">
                    {pathResponse.reachable
                      ? `${pathResponse.paths.length} rota bulundu`
                      : 'Ulaşılamıyor'}
                  </span>
                </div>
                <div className="flex items-center gap-1.5">
                  {pathResponse.reachable && (
                    <button
                      type="button"
                      onClick={async () => {
                        const rep = await api.sendSearchReportEmail({
                          target_id: pathResponse.target.id,
                          paths: pathResponse.paths,
                        });
                        setEmailReport(rep);
                      }}
                      className="inline-flex items-center gap-1 rounded border border-emerald-500/50 bg-emerald-950/30 hover:bg-emerald-900/40 px-2.5 py-1 text-[11px] font-medium text-emerald-300"
                      title="Arama Raporunu E-posta ile Al"
                    >
                      <Mail className="w-3 h-3" /> E-posta Raporu
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={async () => {
                      await api.blockUser(pathResponse.target.id);
                      setStatusMsg(`${pathResponse.target.full_name} engellendi.`);
                      setPathResponse(null);
                      onHighlightPath(null);
                    }}
                    className="inline-flex items-center gap-1 rounded border border-slate-700 hover:border-red-500/60 px-2 py-1 text-[11px] text-slate-400 hover:text-red-300"
                    title="Kullanıcıyı Engelle"
                  >
                    <Ban className="w-3 h-3" /> Engelle
                  </button>
                  <button
                    type="button"
                    onClick={async () => {
                      const reason = window.prompt('Şikâyet nedeninizi kısaca yazın:');
                      if (!reason || reason.trim().length < 3) return;
                      await api.reportUser(pathResponse.target.id, reason);
                      setStatusMsg('Şikâyetiniz incelenmek üzere kaydedildi.');
                    }}
                    className="inline-flex items-center gap-1 rounded border border-slate-700 hover:border-amber-500/60 px-2 py-1 text-[11px] text-slate-400 hover:text-amber-300"
                    title="Şikâyet Et"
                  >
                    <Flag className="w-3 h-3" /> Şikâyet
                  </button>
                </div>
              </div>

              {!pathResponse.reachable ? (
                <p className="text-xs text-amber-300 bg-amber-950/30 border border-amber-500/30 rounded-lg p-3">
                  {pathResponse.reason}
                </p>
              ) : (
                <div className="space-y-2.5">
                  {pathResponse.paths.map((path, idx) => (
                    <div
                      key={idx}
                      onClick={() => onHighlightPath(path)}
                      className={`cursor-pointer rounded-xl border p-3 transition ${
                        path.is_recommended_warmest
                          ? 'border-emerald-500/60 bg-emerald-950/20 hover:bg-emerald-950/30'
                          : 'border-slate-800 bg-slate-950/60 hover:border-slate-600'
                      }`}
                    >
                      <div className="flex items-center justify-between mb-1.5">
                        <span
                          className={`inline-flex items-center gap-1 text-xs font-semibold px-2 py-0.5 rounded-full ${
                            path.is_recommended_warmest
                              ? 'bg-emerald-500/20 text-emerald-300'
                              : 'bg-slate-800 text-slate-300'
                          }`}
                        >
                          {path.is_recommended_warmest && <Flame className="w-3.5 h-3.5" />}
                          {path.label}
                        </span>
                        <span className="text-xs text-slate-300">
                          {path.hop_count} Adım • Ort. Sıcaklık:{' '}
                          <strong className="text-white">{path.avg_warmth}</strong>
                        </span>
                      </div>

                      {path.nodes.length >= 2 && path.edges.length >= 1 && (
                        <div className="text-[11px] text-indigo-300 mb-2">
                          Aracı:{' '}
                          <strong className="text-white">
                            {path.nodes[1]?.full_name}
                          </strong>{' '}
                          ({REL_SHORT_TR[path.edges[0].relationship_type] || path.edges[0].relationship_type})
                          {path.edges.length > 1 &&
                            ` → Hedefe: ${REL_SHORT_TR[path.edges[path.edges.length - 1].relationship_type] || path.edges[path.edges.length - 1].relationship_type}`}
                        </div>
                      )}

                      <div className="flex flex-wrap items-center gap-1.5 text-xs text-slate-200 mb-2">
                        {path.nodes.map((node, nIdx) => (
                          <React.Fragment key={`${node.id}_${nIdx}`}>
                            <span
                              className={`inline-flex items-center gap-1 rounded px-2 py-0.5 border ${
                                node.is_masked
                                  ? 'bg-amber-950/40 border-amber-500/40 text-amber-200'
                                  : 'bg-slate-900 border-slate-700'
                              }`}
                            >
                              {node.is_masked && <Lock className="w-3 h-3 text-amber-400" />}
                              {node.full_name}
                            </span>
                            {nIdx < path.edges.length && (
                              <span className="text-[10px] text-emerald-400">
                                —({REL_SHORT_TR[path.edges[nIdx].relationship_type] || ''} • {Math.round(path.edges[nIdx].warmth_score)})→
                              </span>
                            )}
                          </React.Fragment>
                        ))}
                      </div>

                      <div className="flex justify-end">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            setIntroPath({ target: pathResponse.target, path });
                          }}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 text-xs font-medium text-white"
                        >
                          <Send className="w-3.5 h-3.5" /> Onaylı Tanıştırma Başlat
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-1.5">
            {[
              'ABD elektrik mühendisi',
              'İsviçre fabrika genel müdürü',
              'Üniversite rektörü',
            ].map((preset) => (
              <button
                key={preset}
                type="button"
                onClick={() => handleGoalSearch(preset)}
                className="inline-flex items-center gap-1 rounded-full border border-indigo-500/40 bg-indigo-950/40 px-2.5 py-1 text-[11px] text-indigo-200 hover:bg-indigo-900/50"
              >
                <Sparkles className="w-3 h-3" /> {preset}
              </button>
            ))}
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
            <input
              value={goalQuery}
              onChange={(e) => setGoalQuery(e.target.value)}
              placeholder="Serbest hedef (örn: elektrik mühendisi)"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
            />
            <input
              value={goalCountry}
              onChange={(e) => setGoalCountry(e.target.value)}
              placeholder="Ülke (örn: ABD, İsviçre)"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
            />
            <div className="flex gap-2">
              <input
                value={goalSector}
                onChange={(e) => setGoalSector(e.target.value)}
                placeholder="Sektör"
                className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
              <button
                type="button"
                onClick={() => handleGoalSearch()}
                disabled={loading}
                className="rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white hover:bg-indigo-500"
              >
                Ara
              </button>
            </div>
          </div>

          <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
            {goalResults.map((item) => (
              <div
                key={item.target.id}
                onClick={() => item.best_path && onHighlightPath(item.best_path)}
                className="cursor-pointer rounded-xl border border-slate-800 bg-slate-950/70 p-3 hover:border-indigo-500/50 transition"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="text-sm font-semibold text-white">
                      {item.target.full_name}
                      {item.target.is_notable && (
                        <span className="ml-2 text-[10px] rounded bg-yellow-500/20 text-yellow-300 px-1.5 py-0.5">
                          Tanınmış Kişi
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-slate-400">
                      {[item.target.job_title, item.target.company, item.target.city, item.target.country]
                        .filter(Boolean)
                        .join(' • ')}
                    </div>
                  </div>
                  {item.best_path ? (
                    <span className="text-xs rounded-full bg-emerald-500/20 text-emerald-300 px-2.5 py-0.5 shrink-0">
                      {item.hop_count} Adım • Skor {item.warmth_score}
                    </span>
                  ) : (
                    <span className="text-xs text-slate-500">Yol yok</span>
                  )}
                </div>

                {item.best_path && (
                  <div className="mt-2 flex items-center justify-between gap-2">
                    <div className="text-xs text-slate-300 truncate">
                      Köprü: {item.best_path.nodes.map((n) => n.full_name).join(' → ')}
                    </div>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setIntroPath({ target: item.target, path: item.best_path! });
                      }}
                      className="shrink-0 rounded bg-indigo-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-indigo-500"
                    >
                      Tanıştır
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {introPath && (
        <form
          onSubmit={submitIntro}
          className="rounded-xl border border-indigo-500/50 bg-slate-900 p-4 space-y-3"
        >
          <div className="text-sm font-semibold text-white">
            Onaylı Tanıştırma Talebi: {introPath.target.full_name}
          </div>
          <div className="text-xs text-slate-400">
            Rota: {introPath.path.nodes.map((n) => n.full_name).join(' → ')}
          </div>
          <textarea
            required
            rows={3}
            value={introMessage}
            onChange={(e) => setIntroMessage(e.target.value)}
            placeholder="Köprü kişiye ve hedefe iletilecek kısa tanışma bağlamını yazın..."
            className="w-full rounded-lg border border-slate-700 bg-slate-950 p-2.5 text-xs text-white"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setIntroPath(null)}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300"
            >
              İptal
            </button>
            <button
              type="submit"
              disabled={loading}
              className="rounded-lg bg-emerald-600 px-4 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500"
            >
              Talebi Gönder
            </button>
          </div>
        </form>
      )}

      {emailReport && (
        <EmailReportModal report={emailReport} onClose={() => setEmailReport(null)} />
      )}
    </div>
  );
};
