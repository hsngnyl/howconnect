import React, { useEffect, useRef, useState } from 'react';
import cytoscape from 'cytoscape';
import { Loader2, Maximize2, Network, RefreshCw, Search } from 'lucide-react';
import { api } from '../api/client';

interface AdminGlobalNetworkViewProps {
  onSelectNode: (profileId: string) => void;
}

export const AdminGlobalNetworkView: React.FC<AdminGlobalNetworkViewProps> = ({
  onSelectNode,
}) => {
  const [data, setData] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [selectedCluster, setSelectedCluster] = useState<number | null>(null);
  const [searchTerm, setSearchTerm] = useState('');
  const [autoRefresh, setAutoRefresh] = useState(false);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<cytoscape.Core | null>(null);

  const load = async (clusterId: number | null) => {
    setLoading(true);
    try {
      const res = await api.getAdminGlobalNetwork(clusterId, 260);
      setData(res);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load(selectedCluster);
  }, [selectedCluster]);

  useEffect(() => {
    if (!autoRefresh) return;
    const id = window.setInterval(() => {
      load(selectedCluster);
    }, 8000);
    return () => window.clearInterval(id);
  }, [autoRefresh, selectedCluster]);

  useEffect(() => {
    if (!containerRef.current || !data) return;

    const q = searchTerm.trim().toLowerCase();
    const elements: cytoscape.ElementDefinition[] = [
      ...data.nodes.map((n: any) => {
        const matched = q.length >= 2 && (n.full_name || '').toLowerCase().includes(q);
        const deg = Number(n.degree || 0);
        const somaSize = n.is_hub
          ? Math.min(62, 42 + Math.sqrt(deg) * 2)
          : n.profile_type === 'REGISTERED'
          ? 34
          : Math.min(28, 18 + Math.sqrt(deg) * 1.4);
        return {
          data: {
            id: n.id,
            label: n.full_name,
            color: n.cluster_color || '#06b6d4',
            profile_type: n.profile_type,
            is_hub: n.is_hub ? 'yes' : 'no',
            matched: matched ? 'yes' : 'no',
            size: somaSize,
          },
        };
      }),
      ...data.edges.map((e: any, idx: number) => ({
        data: {
          id: `syn_${idx}_${e.source}_${e.target}`,
          source: e.source,
          target: e.target,
          color: e.cluster_color || '#22d3ee',
          width: Math.max(1.1, Math.min(3.4, (Number(e.warmth_score) || 40) / 38)),
        },
      })),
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
            'background-color': 'data(color)',
            'background-opacity': 0.92,
            label: 'data(label)',
            color: '#f1f5f9',
            'font-size': '9.5px',
            'text-valign': 'bottom',
            'text-margin-y': 5,
            'text-background-color': '#020617',
            'text-background-opacity': 0.82,
            'text-background-padding': '2px',
            width: 'data(size)',
            height: 'data(size)',
            'border-width': 2,
            'border-color': '#e2e8f0',
            'underlay-color': 'data(color)',
            'underlay-opacity': 0.16,
            'underlay-padding': 6,
          } as any,
        },
        {
          selector: 'node[profile_type = "SHADOW"]',
          style: {
            'border-style': 'dashed',
            'border-width': 1.5,
            'border-color': '#94a3b8',
            'font-size': '8.5px',
            'underlay-opacity': 0.08,
            'underlay-padding': 3,
          } as any,
        },
        {
          selector: 'node[is_hub = "yes"]',
          style: {
            'border-width': 4,
            'border-color': '#ffffff',
            'font-size': '12px',
            'font-weight': 'bold',
            'underlay-opacity': 0.34,
            'underlay-padding': 11,
          } as any,
        },
        {
          selector: 'node[matched = "yes"]',
          style: {
            'background-color': '#10b981',
            'border-color': '#6ee7b7',
            'border-width': 4,
            'underlay-color': '#10b981',
            'underlay-opacity': 0.45,
            'underlay-padding': 12,
          } as any,
        },
        {
          selector: 'edge',
          style: {
            width: 'data(width)',
            'line-color': 'data(color)',
            opacity: 0.48,
            'curve-style': 'unbundled-bezier',
            'control-point-distances': [18],
            'control-point-weights': [0.5],
          } as any,
        },
      ],
      layout: {
        name: 'cose',
        animate: false,
        padding: 44,
        nodeRepulsion: () => 10500,
        idealEdgeLength: () => 105,
        componentSpacing: 150,
        gravity: 0.25,
      } as any,
    });

    cy.on('tap', 'node', (evt) => {
      onSelectNode(evt.target.id());
    });

    cyRef.current = cy;
    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [data, searchTerm, onSelectNode]);

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="text-sm font-semibold text-white flex items-center gap-2">
            <Network className="w-4 h-4 text-cyan-400" />
            Küresel Sinir Hücresi Ağı — Nöron &amp; Sinaps Görünümü
          </div>
          <p className="text-xs text-slate-400 mt-0.5">
            Her merkez kişi bir sinir hücresi gövdesi (soma), bağlantılar ise akson/dendrit sinapsları olarak modellenir. Birbirinden kopuk ağ kümeleri de aynı uzayda canlı izlenir.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="Nöron / kişi vurgula..."
              className="rounded-lg border border-slate-700 bg-slate-950 pl-8 pr-3 py-1.5 text-xs text-slate-200 placeholder-slate-500 w-44"
            />
          </div>
          <button
            type="button"
            onClick={() => setAutoRefresh((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs transition ${
              autoRefresh
                ? 'border-emerald-500/60 bg-emerald-950/60 text-emerald-200'
                : 'border-slate-700 bg-slate-950 text-slate-300 hover:bg-slate-800'
            }`}
          >
            <span className={`w-2 h-2 rounded-full ${autoRefresh ? 'bg-emerald-400 animate-pulse' : 'bg-slate-500'}`} />
            Canlı İzle
          </button>
          <button
            type="button"
            onClick={() => cyRef.current?.fit(undefined, 36)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 hover:bg-slate-800 px-2.5 py-1.5 text-xs text-slate-200"
            title="Tüm sinir ağını ekrana sığdır"
          >
            <Maximize2 className="w-3.5 h-3.5" /> Sığdır
          </button>
          <button
            type="button"
            onClick={() => load(selectedCluster)}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950 hover:bg-slate-800 px-2.5 py-1.5 text-xs text-slate-200"
          >
            <RefreshCw className="w-3.5 h-3.5" /> Yenile
          </button>
        </div>
      </div>

      {/* Kopuk Nöron Kümeleri Seçici */}
      {data?.clusters && (
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => setSelectedCluster(null)}
            className={`rounded-full border px-3 py-1 text-[11px] font-medium transition ${
              selectedCluster === null
                ? 'border-white bg-slate-800 text-white'
                : 'border-slate-800 bg-slate-950 text-slate-400 hover:text-white'
            }`}
          >
            Tüm Sinir Kümeleri ({data.total_clusters} küme • {data.total_profiles} nöron)
          </button>
          {data.clusters.map((cl: any) => (
            <button
              key={cl.cluster_id}
              type="button"
              onClick={() => setSelectedCluster(cl.cluster_id)}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-[11px] font-medium transition ${
                selectedCluster === cl.cluster_id
                  ? 'border-white bg-slate-800 text-white'
                  : 'border-slate-800 bg-slate-950 text-slate-300 hover:border-slate-600'
              }`}
            >
              <span
                className="w-2.5 h-2.5 rounded-full inline-block"
                style={{ backgroundColor: cl.color }}
              />
              {cl.label} ({cl.size})
            </button>
          ))}
        </div>
      )}

      {/* Sinir Hücresi Tuvali */}
      <div
        className="relative h-[680px] rounded-xl border border-slate-800 overflow-hidden"
        style={{
          background: 'radial-gradient(circle at 50% 45%, #0b162c 0%, #020617 78%)',
        }}
      >
        {loading && (
          <div className="absolute inset-0 z-10 flex items-center justify-center bg-slate-950/75 text-xs text-slate-300 gap-2">
            <Loader2 className="w-5 h-5 animate-spin text-cyan-400" />
            Sinir hücresi ağı yükleniyor...
          </div>
        )}
        <div ref={containerRef} className="w-full h-full" />
        <div className="pointer-events-none absolute bottom-3 left-3 flex flex-wrap items-center gap-3 rounded-lg border border-slate-800 bg-slate-950/90 px-3 py-1.5 text-[11px] text-slate-300">
          <span className="inline-flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-full bg-cyan-400 border-2 border-white inline-block" /> Soma (Merkez Nöron)
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-indigo-400 border border-white inline-block" /> Kayıtlı Nöron
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full bg-slate-500 border border-dashed border-slate-300 inline-block" /> Gölge Nöron
          </span>
          <span className="text-slate-400">• Sinaps kalınlığı bağ gücünü gösterir • Detay için düğüme tıklayın</span>
        </div>
      </div>
    </div>
  );
};
