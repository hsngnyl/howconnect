import React, { useEffect, useRef, useState } from 'react';
import cytoscape from 'cytoscape';
import { Globe2, MapPin, Maximize2, Minimize2, Network, RefreshCw, X } from 'lucide-react';
import { api } from '../api/client';
import type { GraphSnapshot, PathDetail } from '../types';
import { WorldMapCanvas } from './WorldMapCanvas';

interface GraphCanvasProps {
  snapshot: GraphSnapshot | null;
  highlightedPath: PathDetail | null;
  onSelectNode?: (nodeId: string) => void;
  isExpanded?: boolean;
  onToggleExpand?: () => void;
  isAdminMode?: boolean;
  adminNetworkData?: any | null;
  adminMapSnapshot?: GraphSnapshot | null;
  selectedCluster?: number | null;
  onSelectCluster?: (clusterId: number | null) => void;
  onRefreshAdminNetwork?: () => void;
}

export const GraphCanvas: React.FC<GraphCanvasProps> = ({
  snapshot,
  highlightedPath,
  onSelectNode,
  isExpanded = false,
  onToggleExpand,
  isAdminMode = false,
  adminNetworkData = null,
  adminMapSnapshot = null,
  selectedCluster = null,
  onSelectCluster,
  onRefreshAdminNetwork,
}) => {
  const [viewMode, setViewMode] = useState<'graph' | 'map'>('graph');
  const [inspectedNode, setInspectedNode] = useState<any | null>(null);
  const [memberMapSnapshot, setMemberMapSnapshot] = useState<GraphSnapshot | null>(null);
  const [localAdminMapSnapshot, setLocalAdminMapSnapshot] = useState<GraphSnapshot | null>(null);
  const [memberMapLoading, setMemberMapLoading] = useState(false);
  const [mapError, setMapError] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<cytoscape.Core | null>(null);

  const loadGlobalMapForView = () => {
    setMapError(null);
    setMemberMapLoading(true);
    const req = isAdminMode ? api.getAdminGlobalMap() : api.getMemberGlobalMap();
    req
      .then((res) => {
        if (isAdminMode) {
          setLocalAdminMapSnapshot(res);
        } else {
          setMemberMapSnapshot(res);
        }
      })
      .catch((err: any) => {
        setMapError(err?.message || 'Küresel harita verisi yüklenemedi.');
      })
      .finally(() => setMemberMapLoading(false));
  };

  useEffect(() => {
    if (viewMode !== 'map') return;
    if (isAdminMode) {
      if (!adminMapSnapshot && !localAdminMapSnapshot && !memberMapLoading) {
        loadGlobalMapForView();
      }
    } else if (!memberMapSnapshot && !memberMapLoading) {
      loadGlobalMapForView();
    }
  }, [viewMode, isAdminMode, adminMapSnapshot, localAdminMapSnapshot, memberMapSnapshot]);

  const handleNodeTap = async (nodeId: string) => {
    if (onSelectNode) onSelectNode(nodeId);
    if (isAdminMode) {
      try {
        const res = await api.inspectAdminProfile(nodeId);
        setInspectedNode(res);
      } catch {
        // yoksay
      }
    }
  };

  useEffect(() => {
    const activeGraph = isAdminMode && adminNetworkData ? adminNetworkData : snapshot;
    if (viewMode !== 'graph' || !containerRef.current || !activeGraph) return;

    const highlightedNodeIds = new Set(highlightedPath?.nodes.map((n) => n.id) || []);
    const highlightedEdgeKeys = new Set<string>();
    if (highlightedPath) {
      for (const e of highlightedPath.edges) {
        highlightedEdgeKeys.add(`${e.source_id}__${e.target_id}`);
        highlightedEdgeKeys.add(`${e.target_id}__${e.source_id}`);
      }
    }

    const useClusterColors = Boolean(isAdminMode && adminNetworkData);

    const elements: cytoscape.ElementDefinition[] = [
      ...activeGraph.nodes.map((n: any) => {
        const deg = typeof n.connection_degree === 'number'
          ? n.connection_degree
          : n.is_self
          ? 0
          : n.is_own_network === false
          ? 4
          : 1;
        const isMasked = !useClusterColors && (Boolean(n.is_masked) || deg >= 4);
        return {
          data: {
            id: n.id,
            label: isMasked ? '' : n.full_name || '',
            subtitle: isMasked ? '' : n.company || n.job_title || '',
            profile_type: n.profile_type,
            is_self: n.is_self ? 'yes' : 'no',
            is_notable: n.is_notable ? 'yes' : 'no',
            is_hub: n.is_hub ? 'yes' : 'no',
            is_own_network: n.is_own_network === false ? 'no' : 'yes',
            connection_degree: String(Math.min(4, Math.max(0, deg))),
            cluster_color: n.cluster_color || '#4f46e5',
            highlighted: highlightedNodeIds.has(n.id) ? 'yes' : 'no',
          },
        };
      }),
      ...activeGraph.edges.map((e: any, idx: number) => {
        const isHl = highlightedEdgeKeys.has(`${e.source}__${e.target}`);
        const edgeDeg = typeof e.connection_degree === 'number'
          ? Math.min(4, Math.max(1, e.connection_degree))
          : e.is_own_network === false
          ? 4
          : 1;
        return {
          data: {
            id: `e_${idx}_${e.source}_${e.target}`,
            source: e.source,
            target: e.target,
            warmth: e.warmth_score,
            label: useClusterColors || edgeDeg > 1 ? '' : `${Math.round(e.warmth_score)}`,
            is_own_network: e.is_own_network === false ? 'no' : 'yes',
            connection_degree: String(edgeDeg),
            cluster_color: e.cluster_color || '#475569',
            highlighted: isHl ? 'yes' : 'no',
          },
        };
      }),
    ];

    if (cyRef.current) {
      cyRef.current.destroy();
    }

    const cy = cytoscape({
      container: containerRef.current,
      elements,
      style: [
        {
          selector: 'node',
          style: {
            'background-color': useClusterColors ? 'data(cluster_color)' : '#334155',
            label: 'data(label)',
            color: '#e2e8f0',
            'font-size': useClusterColors ? '10px' : '11px',
            'text-valign': 'bottom',
            'text-margin-y': 6,
            'text-background-color': '#0f172a',
            'text-background-opacity': 0.75,
            'text-background-padding': '2px',
            width: useClusterColors ? 28 : 34,
            height: useClusterColors ? 28 : 34,
            'border-width': 2,
            'border-color': useClusterColors ? '#cbd5e1' : '#64748b',
          },
        },
        ...(useClusterColors
          ? [
              {
                selector: 'node[profile_type = "REGISTERED"]',
                style: {
                  width: 34,
                  height: 34,
                  'border-color': '#ffffff',
                },
              },
              {
                selector: 'node[is_hub = "yes"]',
                style: {
                  width: 44,
                  height: 44,
                  'border-width': 4,
                  'border-color': '#ffffff',
                  'font-size': '12px',
                  'font-weight': 'bold' as const,
                },
              },
            ]
          : [
              {
                selector: 'node[connection_degree = "1"]',
                style: {
                  'background-color': '#10b981',
                  'border-color': '#6ee7b7',
                  width: 36,
                  height: 36,
                },
              },
              {
                selector: 'node[connection_degree = "2"]',
                style: {
                  'background-color': '#3b82f6',
                  'border-color': '#93c5fd',
                  width: 32,
                  height: 32,
                },
              },
              {
                selector: 'node[connection_degree = "3"]',
                style: {
                  'background-color': '#f59e0b',
                  'border-color': '#fcd34d',
                  width: 28,
                  height: 28,
                },
              },
              {
                selector: 'node[connection_degree = "4"]',
                style: {
                  'background-color': '#64748b',
                  'border-color': '#94a3b8',
                  width: 22,
                  height: 22,
                  opacity: 0.45,
                  'text-opacity': 0,
                },
              },
              {
                selector: 'node[profile_type = "SHADOW"]',
                style: {
                  'border-style': 'dashed' as const,
                },
              },
            ]),
        ...(useClusterColors
          ? [
              {
                selector: 'node[profile_type = "SHADOW"]',
                style: {
                  'border-style': 'dashed' as const,
                  'border-width': 1.5,
                  'border-color': '#94a3b8',
                  'font-size': '8.5px',
                },
              },
            ]
          : []),
        {
          selector: 'node[is_notable = "yes"]',
          style: {
            'border-color': '#eab308',
            'border-width': 3,
            width: 40,
            height: 40,
          },
        },
        {
          selector: 'node[is_self = "yes"]',
          style: {
            'background-color': '#06b6d4',
            'border-color': '#a5f3fc',
            'border-width': 4,
            width: 44,
            height: 44,
          },
        },
        {
          selector: 'node[is_own_network = "no"]',
          style: {
            opacity: 0.36,
            'text-opacity': 0.55,
          },
        },
        {
          selector: 'node[highlighted = "yes"]',
          style: {
            'background-color': '#ec4899',
            'border-color': '#fbcfe8',
            'border-width': 4,
            width: 44,
            height: 44,
            opacity: 1,
            'text-opacity': 1,
          },
        },
        {
          selector: 'edge',
          style: {
            width: useClusterColors ? 1.5 : 2,
            'line-color': useClusterColors ? 'data(cluster_color)' : '#475569',
            'curve-style': 'bezier',
            opacity: useClusterColors ? 0.5 : 0.75,
            label: 'data(label)',
            'font-size': '9px',
            color: '#94a3b8',
            'text-background-color': '#0f172a',
            'text-background-opacity': 0.8,
            'text-background-padding': '2px',
          },
        },
        ...(!useClusterColors
          ? [
              {
                selector: 'edge[connection_degree = "1"]',
                style: {
                  'line-color': '#10b981',
                  width: 2.4,
                  opacity: 0.85,
                },
              },
              {
                selector: 'edge[connection_degree = "2"]',
                style: {
                  'line-color': '#3b82f6',
                  width: 1.9,
                  opacity: 0.65,
                },
              },
              {
                selector: 'edge[connection_degree = "3"]',
                style: {
                  'line-color': '#f59e0b',
                  width: 1.5,
                  opacity: 0.5,
                },
              },
            ]
          : []),
        {
          selector: 'edge[is_own_network = "no"]',
          style: {
            width: 1.2,
            'line-color': '#64748b',
            opacity: 0.22,
            'line-style': 'dashed' as const,
          },
        },
        {
          selector: 'edge[highlighted = "yes"]',
          style: {
            width: 4.5,
            'line-color': '#ec4899',
            opacity: 1,
            color: '#fbcfe8',
            'font-size': '11px',
          },
        },
      ],
      layout: {
        name: 'cose',
        animate: false,
        padding: 40,
        nodeRepulsion: () => 9500,
        idealEdgeLength: () => (useClusterColors ? 95 : 125),
        componentSpacing: useClusterColors ? 130 : 40,
      } as any,
    });

    cy.on('tap', 'node', (evt) => {
      const id = evt.target.id();
      handleNodeTap(id);
    });

    cyRef.current = cy;
    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [snapshot, adminNetworkData, isAdminMode, highlightedPath, onSelectNode, viewMode, isExpanded]);

  return (
    <div className="relative h-full w-full min-h-[600px] rounded-xl border border-slate-800 bg-slate-900/70 overflow-hidden">
      {/* Normal Kullanıcı Sistem Toplam İndeks Özeti (Graf görünümünde) */}
      {!isAdminMode && viewMode === 'graph' && snapshot && (snapshot.total_profiles || 0) > 0 && (
        <div className="pointer-events-none absolute top-3 left-3 z-20 flex flex-wrap items-center gap-1.5">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-slate-950/90 px-3 py-1 text-[11px] text-slate-200 shadow">
            Sistemde: <strong className="text-white">{(snapshot.total_profiles || 0).toLocaleString('tr-TR')}</strong> kişi •{' '}
            <strong className="text-white">{(snapshot.total_connections || 0).toLocaleString('tr-TR')}</strong> bağlantı
          </span>
        </div>
      )}

      {/* Yönetici Tüm Ağlar İzleme Çubuğu (Graf görünümünde) */}
      {isAdminMode && viewMode === 'graph' && adminNetworkData && (
        <div className="absolute top-3 left-3 z-20 flex flex-wrap items-center gap-1.5 max-w-[62%]">
          <button
            type="button"
            onClick={() => onSelectCluster && onSelectCluster(null)}
            className={`rounded-full border px-2.5 py-1 text-[11px] font-medium transition shadow ${
              selectedCluster === null
                ? 'border-cyan-400 bg-cyan-600/30 text-cyan-100'
                : 'border-slate-700 bg-slate-950/90 text-slate-300 hover:border-slate-500'
            }`}
          >
            Tüm Ağlar ({adminNetworkData.total_clusters} küme • {adminNetworkData.total_profiles} kişi)
          </button>
          {(adminNetworkData.clusters || []).slice(0, 6).map((c: any) => (
            <button
              key={c.cluster_id}
              type="button"
              onClick={() => onSelectCluster && onSelectCluster(c.cluster_id)}
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] transition shadow ${
                selectedCluster === c.cluster_id
                  ? 'border-white bg-slate-800 text-white'
                  : 'border-slate-700 bg-slate-950/90 text-slate-300 hover:border-slate-500'
              }`}
            >
              <span
                className="w-2 h-2 rounded-full inline-block"
                style={{ backgroundColor: c.color }}
              />
              <span className="truncate max-w-[110px]">{c.label}</span>
              <span className="text-[10px] text-slate-400">({c.size})</span>
            </button>
          ))}
          {onRefreshAdminNetwork && (
            <button
              type="button"
              onClick={onRefreshAdminNetwork}
              className="rounded-full border border-slate-700 bg-slate-950/90 hover:bg-slate-800 p-1.5 text-slate-300 hover:text-white shadow"
              title="Ağları Yenile"
            >
              <RefreshCw className="w-3 h-3" />
            </button>
          )}
        </div>
      )}

      {/* Görünüm Değiştirici & Genişletme Araç Çubuğu */}
      <div className="absolute top-3 right-3 z-20 flex items-center gap-2">
        <div className="flex items-center rounded-lg border border-slate-700 bg-slate-950/90 p-0.5 shadow-lg">
          <button
            type="button"
            onClick={() => setViewMode('graph')}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              viewMode === 'graph'
                ? 'bg-indigo-600 text-white'
                : 'text-slate-300 hover:text-white'
            }`}
          >
            <Network className="w-3.5 h-3.5" /> Bağlantı Grafı
          </button>
          <button
            type="button"
            onClick={() => setViewMode('map')}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition ${
              viewMode === 'map'
                ? 'bg-emerald-600 text-white'
                : 'text-slate-300 hover:text-white'
            }`}
          >
            <Globe2 className="w-3.5 h-3.5" /> Dünya Haritası
          </button>
        </div>

        {onToggleExpand && (
          <button
            type="button"
            onClick={onToggleExpand}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-950/90 hover:bg-slate-800 px-2.5 py-1.5 text-xs text-slate-200 shadow-lg transition"
            title={isExpanded ? 'Normal Boyuta Dön' : 'Görseli Genişlet'}
          >
            {isExpanded ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
            <span className="hidden sm:inline">{isExpanded ? 'Daralt' : 'Genişlet'}</span>
          </button>
        )}
      </div>

      {viewMode === 'graph' ? (
        <div key="graph-view" ref={containerRef} className="h-full w-full min-h-[600px]" />
      ) : (
        <div key="map-view" className="relative h-full w-full min-h-[600px]">
          {memberMapLoading && (
            <div className="absolute inset-0 z-30 flex items-center justify-center bg-slate-950/80 text-xs text-slate-300">
              Tüm küresel bağlantılar haritaya yükleniyor...
            </div>
          )}
          {mapError && !memberMapLoading && (
            <div className="absolute top-14 left-1/2 -translate-x-1/2 z-30 flex items-center gap-3 rounded-xl border border-rose-500/40 bg-rose-950/90 px-4 py-2 text-xs text-rose-100 shadow-xl">
              <span>{mapError}</span>
              <button
                type="button"
                onClick={loadGlobalMapForView}
                className="rounded-md bg-rose-600 hover:bg-rose-500 px-2.5 py-1 text-[11px] font-semibold text-white"
              >
                Tekrar Dene
              </button>
            </div>
          )}
          <WorldMapCanvas
            snapshot={
              isAdminMode
                ? adminMapSnapshot || localAdminMapSnapshot || snapshot
                : memberMapSnapshot || snapshot
            }
            highlightedPath={highlightedPath}
            onSelectNode={handleNodeTap}
          />
        </div>
      )}

      {/* Yönetici Kişi İzleme Kartı */}
      {isAdminMode && inspectedNode?.profile && (
        <div className="absolute bottom-14 right-3 z-20 w-72 rounded-xl border border-cyan-500/40 bg-slate-950/95 p-3 shadow-2xl text-xs">
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-start gap-2.5">
              {inspectedNode.profile.avatar_url ? (
                <img
                  src={inspectedNode.profile.avatar_url}
                  alt={inspectedNode.profile.full_name}
                  className="h-9 w-9 rounded-full object-cover border border-cyan-400/50 shrink-0"
                  onError={(e) => {
                    (e.currentTarget as HTMLImageElement).style.display = 'none';
                  }}
                />
              ) : (
                <div className="h-9 w-9 rounded-full bg-cyan-950 border border-cyan-500/40 flex items-center justify-center text-xs font-bold text-cyan-200 shrink-0">
                  {(inspectedNode.profile.full_name || '?').slice(0, 2).toUpperCase()}
                </div>
              )}
              <div>
                <div className="font-bold text-white flex items-center gap-1.5 flex-wrap">
                  {inspectedNode.profile.full_name}
                  <span className="text-[10px] rounded bg-indigo-500/20 text-indigo-300 px-1.5 py-0.5">
                    {inspectedNode.profile.profile_type}
                  </span>
                </div>
                {(inspectedNode.profile.job_title || inspectedNode.profile.company) && (
                  <div className="text-slate-300 mt-0.5">
                    {[inspectedNode.profile.job_title, inspectedNode.profile.company]
                      .filter(Boolean)
                      .join(' • ')}
                  </div>
                )}
              </div>
            </div>
            <button
              type="button"
              onClick={() => setInspectedNode(null)}
              className="text-slate-400 hover:text-white"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
          {(inspectedNode.profile.city || inspectedNode.profile.country) && (
            <div className="text-indigo-300 mt-1.5 flex items-center gap-1">
              <MapPin className="w-3 h-3" />
              {[inspectedNode.profile.city, inspectedNode.profile.country].filter(Boolean).join(', ')}
            </div>
          )}
          <div className="mt-2 pt-2 border-t border-slate-800 flex items-center justify-between text-[11px] text-slate-400">
            <span>Bağlantı: <strong className="text-white">{inspectedNode.connections?.length || 0}</strong></span>
            <span>Oluşturan: <strong className="text-slate-200 truncate max-w-[120px] inline-block align-bottom">{inspectedNode.created_by_name || 'Sistem'}</strong></span>
          </div>
        </div>
      )}

      {/* Ortak Renk Açıklaması */}
      <div className="pointer-events-none absolute bottom-3 left-3 z-20 flex flex-wrap gap-3 rounded-lg bg-slate-950/85 px-3 py-2 text-xs text-slate-300 border border-slate-800">
        {isAdminMode && adminNetworkData ? (
          <>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-full bg-cyan-500 border-2 border-white inline-block" /> Ağ Merkezi (Hub)
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-full bg-indigo-500 border border-white inline-block" /> Kayıtlı Üye
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-full bg-slate-600 border border-dashed border-slate-300 inline-block" /> Gölge Profil
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-full bg-pink-500 border border-pink-200 inline-block" /> Seçili Köprü Yolu
            </span>
          </>
        ) : (
          <>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-full bg-cyan-500 border border-cyan-200 inline-block" /> Ben
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-full bg-emerald-500 border border-emerald-200 inline-block" /> 1. Derece (Doğrudan)
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-full bg-blue-500 border border-blue-200 inline-block" /> 2. Derece
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-full bg-amber-500 border border-amber-200 inline-block" /> 3. Derece
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-full bg-slate-500/70 border border-slate-400 inline-block" /> 4+ Uzak (İsimsiz)
            </span>
            <span className="flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-full bg-pink-500 border border-pink-200 inline-block" /> Seçili Köprü Yolu
            </span>
          </>
        )}
      </div>
    </div>
  );
};
