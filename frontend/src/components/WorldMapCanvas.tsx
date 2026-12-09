import React, { useMemo, useState } from 'react';
import { geoNaturalEarth1, geoPath } from 'd3-geo';
import { feature } from 'topojson-client';
import countries110m from 'world-atlas/countries-110m.json';
import { MapPin, Minus, Plus, RotateCcw, Search, X } from 'lucide-react';
import type { GraphSnapshot, PathDetail } from '../types';
import { resolveLocationCoords } from '../utils/geoLookup';

interface WorldMapCanvasProps {
  snapshot: GraphSnapshot | null;
  highlightedPath: PathDetail | null;
  onSelectNode?: (nodeId: string) => void;
}

const WIDTH = 960;
const HEIGHT = 500;

export const WorldMapCanvas: React.FC<WorldMapCanvasProps> = ({
  snapshot,
  highlightedPath,
  onSelectNode,
}) => {
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [mapQuery, setMapQuery] = useState('');

  const countries = useMemo(() => {
    const topo = countries110m as any;
    const fc = feature(topo, topo.objects.countries) as any;
    return fc.features || [];
  }, []);

  const projection = useMemo(
    () =>
      geoNaturalEarth1()
        .scale(175)
        .translate([WIDTH / 2, HEIGHT / 2 + 12]),
    []
  );

  const pathGen = useMemo(() => geoPath(projection), [projection]);

  const highlightedNodeIds = useMemo(
    () => new Set(highlightedPath?.nodes.map((n) => n.id) || []),
    [highlightedPath]
  );

  const highlightedEdgeKeys = useMemo(() => {
    const set = new Set<string>();
    if (highlightedPath) {
      for (const e of highlightedPath.edges) {
        set.add(`${e.source_id}__${e.target_id}`);
        set.add(`${e.target_id}__${e.source_id}`);
      }
    }
    return set;
  }, [highlightedPath]);

  const { locatedNodes, unlocatedNodes, allPlacedNodes, nodeMap } = useMemo(() => {
    const loc: Array<{
      node: GraphSnapshot['nodes'][number];
      lonLat: [number, number];
      xy: [number, number];
      isUnlocatedCluster?: boolean;
    }> = [];
    const unloc: GraphSnapshot['nodes'] = [];
    const allPlaced: Array<{
      node: GraphSnapshot['nodes'][number];
      lonLat: [number, number];
      xy: [number, number];
      isUnlocatedCluster?: boolean;
    }> = [];
    const map = new Map<
      string,
      {
        lonLat: [number, number];
        xy: [number, number];
        node: GraphSnapshot['nodes'][number];
        isUnlocatedCluster?: boolean;
      }
    >();

    if (!snapshot) {
      return { locatedNodes: loc, unlocatedNodes: unloc, allPlacedNodes: allPlaced, nodeMap: map };
    }

    const coordUsage = new Map<string, number>();
    for (const n of snapshot.nodes) {
      const effectiveCity = n.city || n.map_city;
      const effectiveCountry = n.country || n.map_country;
      const baseCoords = resolveLocationCoords(effectiveCity, effectiveCountry);
      if (!baseCoords) {
        unloc.push(n);
        continue;
      }

      const projectedBase = projection(baseCoords);
      if (!projectedBase) continue;

      const key = `${baseCoords[0].toFixed(2)},${baseCoords[1].toFixed(2)}`;
      const idx = coordUsage.get(key) || 0;
      coordUsage.set(key, idx + 1);

      // Aynı şehir/ülkedeki binlerce kişinin çakışmasını önlemek için SVG piksel uzayında altın açı spirali
      let xy: [number, number] = [projectedBase[0], projectedBase[1]];
      if (idx > 0) {
        const angle = idx * 2.399963229728653; // altın açı (radyan)
        const radiusPx = Math.min(34, 1.85 * Math.sqrt(idx));
        xy = [
          projectedBase[0] + Math.cos(angle) * radiusPx,
          projectedBase[1] + Math.sin(angle) * radiusPx * 0.85,
        ];
      }

      const entry = { node: n, lonLat: baseCoords, xy, isUnlocatedCluster: false };
      loc.push(entry);
      allPlaced.push(entry);
      map.set(n.id, entry);
    }

    // Konumu hiç bilinmeyen kişileri de haritanın sol-alt okyanus bölgesinde ayrı bir ağ kümesi olarak göster
    const unlocCenter: [number, number] = [125, 365];
    const unlocLonLat: [number, number] = [-135, -30];
    for (let i = 0; i < unloc.length; i++) {
      const n = unloc[i];
      let xy: [number, number] = [unlocCenter[0], unlocCenter[1]];
      if (i > 0) {
        const angle = i * 2.399963229728653;
        const radiusPx = Math.min(54, 1.35 * Math.sqrt(i));
        xy = [
          unlocCenter[0] + Math.cos(angle) * radiusPx,
          unlocCenter[1] + Math.sin(angle) * radiusPx * 0.85,
        ];
      }
      const entry = { node: n, lonLat: unlocLonLat, xy, isUnlocatedCluster: true };
      allPlaced.push(entry);
      map.set(n.id, entry);
    }

    // Bağlantı sayısı fazla olan merkez noktaların küçük noktaların altında kalmaması için dereceye göre sırala
    allPlaced.sort((a, b) => (a.node.degree || 0) - (b.node.degree || 0));

    return { locatedNodes: loc, unlocatedNodes: unloc, allPlacedNodes: allPlaced, nodeMap: map };
  }, [snapshot, projection]);

  const arcs = useMemo(() => {
    if (!snapshot) return [];
    const out: Array<{
      key: string;
      d: string;
      isHl: boolean;
      warmth: number;
      color: string;
      isLongDistance: boolean;
      isOwnNetwork: boolean;
    }> = [];

    const MAX_BG_ARCS = 1500;
    let bgCount = 0;

    // Uzun mesafeli (farklı konumlar arası) bağlantıları önceliklendir
    const sortedEdges = [...snapshot.edges].sort((a, b) => {
      const sa = nodeMap.get(a.source);
      const ta = nodeMap.get(a.target);
      const sb = nodeMap.get(b.source);
      const tb = nodeMap.get(b.target);
      const da = sa && ta ? Math.hypot(sa.lonLat[0] - ta.lonLat[0], sa.lonLat[1] - ta.lonLat[1]) : 0;
      const db = sb && tb ? Math.hypot(sb.lonLat[0] - tb.lonLat[0], sb.lonLat[1] - tb.lonLat[1]) : 0;
      return db - da;
    });

    for (let i = 0; i < sortedEdges.length; i++) {
      const e = sortedEdges[i];
      const src = nodeMap.get(e.source);
      const tgt = nodeMap.get(e.target);
      if (!src || !tgt) continue;
      const isHl = highlightedEdgeKeys.has(`${e.source}__${e.target}`);
      const isLongDistance =
        Math.hypot(src.lonLat[0] - tgt.lonLat[0], src.lonLat[1] - tgt.lonLat[1]) > 1;
      if (!isHl) {
        if (bgCount >= MAX_BG_ARCS) continue;
        if (src.isUnlocatedCluster && tgt.isUnlocatedCluster && sortedEdges.length > MAX_BG_ARCS) {
          continue;
        }
        bgCount++;
      }
      const d = pathGen({
        type: 'LineString',
        coordinates: [src.lonLat, tgt.lonLat],
      } as any);
      if (!d) continue;
      out.push({
        key: `${i}_${e.source}_${e.target}`,
        d,
        isHl,
        warmth: e.warmth_score,
        color: e.cluster_color || '#6366f1',
        isLongDistance,
        isOwnNetwork: e.is_own_network !== false,
      });
    }
    // Vurgulanan yolları en üste çiz
    out.sort((a, b) => Number(a.isHl) - Number(b.isHl));
    return out;
  }, [snapshot, nodeMap, pathGen, highlightedEdgeKeys]);

  const selectedEntry = selectedId ? nodeMap.get(selectedId) : null;

  const searchMatches = useMemo(() => {
    const q = mapQuery.trim().toLowerCase();
    if (q.length < 2) return [];
    const res = [];
    for (const item of allPlacedNodes) {
      const hay = `${item.node.full_name} ${item.node.city || ''} ${item.node.country || ''} ${item.node.company || ''}`.toLowerCase();
      if (hay.includes(q)) {
        res.push(item);
        if (res.length >= 6) break;
      }
    }
    return res;
  }, [mapQuery, allPlacedNodes]);

  const focusOnNode = (entry: { node: GraphSnapshot['nodes'][number]; xy: [number, number] }) => {
    const targetZoom = 3.5;
    setZoom(targetZoom);
    setPan({
      x: (WIDTH / 2 - entry.xy[0]) * targetZoom,
      y: (HEIGHT / 2 - entry.xy[1]) * targetZoom,
    });
    setSelectedId(entry.node.id);
    setMapQuery('');
    if (onSelectNode) onSelectNode(entry.node.id);
  };

  const countryStats = useMemo(() => {
    const counts = new Map<string, number>();
    for (const item of locatedNodes) {
      const c = item.node.country || item.node.map_country || item.node.city || item.node.map_city || 'Diğer';
      counts.set(c, (counts.get(c) || 0) + 1);
    }
    return Array.from(counts.entries())
      .sort((a, b) => b[1] - a[1])
      .slice(0, 6);
  }, [locatedNodes]);

  const handleWheel = (e: React.WheelEvent<SVGSVGElement>) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.15 : 0.87;
    setZoom((z) => Math.min(6, Math.max(1, Number((z * factor).toFixed(2)))));
  };

  return (
    <div className="relative h-full w-full bg-slate-950 overflow-hidden select-none">
      <svg
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        className={`w-full h-full ${dragging ? 'cursor-grabbing' : 'cursor-grab'}`}
        onWheel={handleWheel}
        onMouseDown={(e) => {
          setDragging(true);
          setDragStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
        }}
        onMouseMove={(e) => {
          if (!dragging) return;
          setPan({ x: e.clientX - dragStart.x, y: e.clientY - dragStart.y });
        }}
        onMouseUp={() => setDragging(false)}
        onMouseLeave={() => setDragging(false)}
      >
        <defs>
          <radialGradient id="oceanGrad" cx="50%" cy="45%" r="65%">
            <stop offset="0%" stopColor="#0f172a" />
            <stop offset="100%" stopColor="#020617" />
          </radialGradient>
        </defs>
        <rect width={WIDTH} height={HEIGHT} fill="url(#oceanGrad)" />

        <g
          transform={`translate(${WIDTH / 2 + pan.x}, ${HEIGHT / 2 + pan.y}) scale(${zoom}) translate(${-WIDTH / 2}, ${-HEIGHT / 2})`}
        >
          {/* Ülke Sınırları */}
          <g>
            {countries.map((geo: any, idx: number) => (
              <path
                key={geo.id || idx}
                d={pathGen(geo) || ''}
                fill="#1e293b"
                stroke="#334155"
                strokeWidth={0.55 / zoom}
              />
            ))}
          </g>

          {/* Bağlantı Yayları */}
          <g>
            {arcs.map((arc) => (
              <path
                key={arc.key}
                d={arc.d}
                fill="none"
                stroke={arc.isHl ? '#10b981' : arc.color}
                strokeWidth={(arc.isHl ? 2.6 : arc.isLongDistance ? 1.35 : 0.95) / zoom}
                strokeOpacity={arc.isHl ? 0.95 : !arc.isOwnNetwork ? 0.16 : arc.isLongDistance ? 0.55 : 0.28}
                strokeDasharray={arc.isHl || arc.isLongDistance ? undefined : `${3 / zoom} ${2 / zoom}`}
              />
            ))}
          </g>

          {/* Konumu Belirtilmemiş Ağ Kümesi Bölgesi */}
          {unlocatedNodes.length > 0 && (
            <g transform="translate(125, 365)">
              <circle
                r={58}
                fill="#0f172a"
                fillOpacity={0.65}
                stroke="#475569"
                strokeWidth={1 / zoom}
                strokeDasharray={`${4 / zoom} ${3 / zoom}`}
              />
              <text
                y={-64}
                textAnchor="middle"
                fill="#94a3b8"
                fontSize={9 / zoom}
                fontWeight={600}
              >
                Konumsuz Ağ Kümesi ({unlocatedNodes.length})
              </text>
            </g>
          )}

          {/* Kişi Noktaları */}
          <g>
            {allPlacedNodes.map(({ node, xy }) => {
              const isHl = highlightedNodeIds.has(node.id);
              const isSelected = selectedId === node.id;
              const denseMode = allPlacedNodes.length > 500;
              const deg = Math.max(0, node.degree || 0);
              let fill = node.cluster_color || (node.profile_type === 'SHADOW' ? '#92400e' : '#4f46e5');
              let stroke = node.cluster_color ? '#e2e8f0' : (node.profile_type === 'SHADOW' ? '#f59e0b' : '#818cf8');
              // Bağlantı sayısına göre estetik boyutlandırma (1 bağlantılı ile 100+ bağlantılı belirgin farklı)
              let radius = denseMode
                ? 2.1 + Math.min(8.5, Math.sqrt(deg) * 0.58)
                : 4.2 + Math.min(8.5, Math.sqrt(deg) * 0.65);
              if (node.is_notable) {
                stroke = '#eab308';
                radius = Math.max(radius, denseMode ? 4.8 : 7.5);
              }
              if (node.is_self) {
                fill = '#06b6d4';
                stroke = '#a5f3fc';
                radius = Math.max(radius, denseMode ? 5.5 : 8);
              }
              if (isHl) {
                fill = '#10b981';
                stroke = '#6ee7b7';
                radius = Math.max(radius, denseMode ? 5.5 : 8);
              }
              if (isSelected) {
                radius += 2.2;
              }
              const showLabel =
                node.is_self ||
                isHl ||
                node.is_notable ||
                isSelected ||
                (zoom >= 1.8 && allPlacedNodes.length <= 350);

              return (
                <g
                  key={node.id}
                  transform={`translate(${xy[0]}, ${xy[1]})`}
                  className="cursor-pointer"
                  onClick={(e) => {
                    e.stopPropagation();
                    setSelectedId(node.id);
                    if (onSelectNode) onSelectNode(node.id);
                  }}
                >
                  {(node.is_self || isHl || deg >= 25) && (
                    <circle
                      r={(radius + 3.5) / zoom}
                      fill={fill}
                      fillOpacity={0.2}
                    />
                  )}
                  <circle
                    r={radius / zoom}
                    fill={fill}
                    fillOpacity={node.is_own_network === false && !node.is_self && !isHl && !isSelected ? 0.34 : 1}
                    stroke={stroke}
                    strokeOpacity={node.is_own_network === false && !node.is_self && !isHl && !isSelected ? 0.42 : 1}
                    strokeWidth={(node.is_notable || node.is_self || isHl ? 1.8 : denseMode ? 0.7 : 1.3) / zoom}
                    strokeDasharray={
                      !denseMode && node.profile_type === 'SHADOW' && !isHl
                        ? `${2 / zoom} ${1.5 / zoom}`
                        : undefined
                    }
                  />
                  {showLabel && (
                    <text
                      y={-(radius + 4) / zoom}
                      textAnchor="middle"
                      fill="#f8fafc"
                      fontSize={9.5 / zoom}
                      fontWeight={node.is_self || isHl ? 700 : 500}
                      style={{
                        paintOrder: 'stroke',
                        stroke: '#020617',
                        strokeWidth: 2.5 / zoom,
                      }}
                    >
                      {node.full_name}
                    </text>
                  )}
                </g>
              );
            })}
          </g>
        </g>
      </svg>

      {/* Sağ Alt Harita Yakınlaştırma & Hızlı Arama Kontrolleri */}
      <div className="absolute bottom-3 right-3 z-20 flex items-center gap-2">
        <div className="relative">
          <div className="flex items-center rounded-lg border border-slate-700 bg-slate-950/90 px-2 py-1 shadow-lg">
            <Search className="w-3.5 h-3.5 text-slate-400 mr-1.5" />
            <input
              type="text"
              value={mapQuery}
              onChange={(e) => setMapQuery(e.target.value)}
              placeholder="Haritada kişi / şehir ara..."
              className="bg-transparent text-xs text-slate-100 placeholder-slate-500 outline-none w-40 sm:w-48"
            />
            {mapQuery && (
              <button
                type="button"
                onClick={() => setMapQuery('')}
                className="text-slate-400 hover:text-white ml-1"
              >
                <X className="w-3 h-3" />
              </button>
            )}
          </div>
          {searchMatches.length > 0 && (
            <div className="absolute bottom-9 right-0 w-64 rounded-xl border border-slate-700 bg-slate-950/95 shadow-2xl overflow-hidden divide-y divide-slate-800">
              {searchMatches.map((m) => (
                <button
                  key={m.node.id}
                  type="button"
                  onClick={() => focusOnNode(m)}
                  className="w-full text-left px-3 py-2 hover:bg-slate-800/80 flex items-center gap-2 transition"
                >
                  {m.node.avatar_url ? (
                    <img
                      src={m.node.avatar_url}
                      alt={m.node.full_name}
                      className="h-6 w-6 rounded-full object-cover border border-slate-700 shrink-0"
                    />
                  ) : (
                    <div className="h-6 w-6 rounded-full bg-indigo-900/70 flex items-center justify-center text-[10px] font-bold text-indigo-200 shrink-0">
                      {(m.node.full_name || '?').slice(0, 2).toUpperCase()}
                    </div>
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-medium text-white truncate">{m.node.full_name}</div>
                    <div className="text-[10px] text-slate-400 truncate">
                      {[m.node.city || m.node.map_city, m.node.country || m.node.map_country]
                        .filter(Boolean)
                        .join(', ') || 'Konumsuz küme'}{' '}
                      • {m.node.degree || 0} bağ
                    </div>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-950/90 p-1">
        <button
          type="button"
          onClick={() => setZoom((z) => Math.min(6, Number((z * 1.35).toFixed(2))))}
          className="rounded p-1.5 text-slate-300 hover:bg-slate-800 hover:text-white"
          title="Yakınlaştır"
        >
          <Plus className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          onClick={() => setZoom((z) => Math.max(1, Number((z * 0.75).toFixed(2))))}
          className="rounded p-1.5 text-slate-300 hover:bg-slate-800 hover:text-white"
          title="Uzaklaştır"
        >
          <Minus className="w-3.5 h-3.5" />
        </button>
        <button
          type="button"
          onClick={() => {
            setZoom(1);
            setPan({ x: 0, y: 0 });
          }}
          className="rounded p-1.5 text-slate-300 hover:bg-slate-800 hover:text-white"
          title="Haritayı Sıfırla"
        >
          <RotateCcw className="w-3.5 h-3.5" />
        </button>
        </div>
      </div>

      {/* Üst Sol Ülke Dağılım Özeti */}
      <div className="pointer-events-none absolute top-3 left-3 flex flex-wrap gap-1.5 max-w-[68%]">
        <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/50 bg-emerald-950/85 px-2.5 py-1 text-[11px] text-emerald-200">
          Haritada: <strong className="text-white">{allPlacedNodes.length}</strong> kişi
        </span>
        {countryStats.map(([country, count]) => (
          <span
            key={country}
            className="inline-flex items-center gap-1 rounded-full border border-slate-700/80 bg-slate-950/85 px-2.5 py-1 text-[11px] text-slate-200"
          >
            <MapPin className="w-3 h-3 text-indigo-400" />
            {country}: <strong className="text-white">{count}</strong>
          </span>
        ))}
        {unlocatedNodes.length > 0 && (
          <span className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-950/85 px-2.5 py-1 text-[11px] text-slate-300">
            Konumsuz küme: <strong className="text-white">{unlocatedNodes.length}</strong>
          </span>
        )}
      </div>

      {/* Seçili Kişi Bilgi Kartı */}
      {selectedEntry && (
        <div className="absolute bottom-14 left-3 max-w-xs rounded-xl border border-indigo-500/40 bg-slate-950/95 p-3 shadow-xl text-xs">
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-2.5">
              {selectedEntry.node.avatar_url ? (
                <img
                  src={selectedEntry.node.avatar_url}
                  alt={selectedEntry.node.full_name}
                  className="h-9 w-9 rounded-full object-cover border border-indigo-400/50 shrink-0"
                  onError={(e) => {
                    (e.currentTarget as HTMLImageElement).style.display = 'none';
                  }}
                />
              ) : (
                <div className="h-9 w-9 rounded-full bg-indigo-900/60 border border-indigo-500/40 flex items-center justify-center text-xs font-bold text-indigo-200 shrink-0">
                  {(selectedEntry.node.full_name || '?').slice(0, 2).toUpperCase()}
                </div>
              )}
              <div>
                <div className="font-bold text-white">{selectedEntry.node.full_name}</div>
                <div className="text-[10px] text-slate-400">
                  Bağlantı: <strong className="text-slate-200">{selectedEntry.node.degree || 0}</strong>
                </div>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setSelectedId(null)}
              className="text-slate-400 hover:text-white text-[11px]"
            >
              ✕
            </button>
          </div>
          {(selectedEntry.node.job_title || selectedEntry.node.company) && (
            <div className="text-slate-300 mt-0.5">
              {[selectedEntry.node.job_title, selectedEntry.node.company].filter(Boolean).join(' • ')}
            </div>
          )}
          <div className="text-indigo-300 mt-1 flex items-center gap-1">
            <MapPin className="w-3 h-3" />
            {[
              selectedEntry.node.city || selectedEntry.node.map_city,
              selectedEntry.node.country || selectedEntry.node.map_country,
            ]
              .filter(Boolean)
              .join(', ') || 'Konum belirtilmemiş'}
            {selectedEntry.node.location_source === 'network' && (
              <span className="text-[10px] text-amber-300 ml-1">(Ağ tahmini)</span>
            )}
            {selectedEntry.node.location_source === 'language' && (
              <span className="text-[10px] text-amber-300 ml-1">(Dil tahmini)</span>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
