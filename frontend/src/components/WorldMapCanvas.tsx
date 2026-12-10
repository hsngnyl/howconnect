import React, { useEffect, useMemo, useRef, useState } from 'react';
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
const OFFSCREEN_SCALE = 3;

const DEGREE_COLORS: Record<number, string> = {
  0: '#06b6d4', // Ben (Cyan)
  1: '#10b981', // 1. Derece (Yeşil)
  2: '#3b82f6', // 2. Derece (Mavi)
  3: '#f59e0b', // 3. Derece (Turuncu)
  4: '#64748b', // 4+ Uzak (Gri - İsimsiz)
};

const DEGREE_LABELS: Record<number, string> = {
  0: 'Ben',
  1: '1. Derece (Doğrudan)',
  2: '2. Derece (Arkadaşın Arkadaşı)',
  3: '3. Derece Bağlantı',
  4: '4+ Uzak Bağlantı (İsim Gizli)',
};

interface NormalizedNode {
  id: string;
  full_name: string;
  profile_type: string;
  avatar_url?: string | null;
  job_title?: string | null;
  company?: string | null;
  city?: string | null;
  country?: string | null;
  map_city?: string | null;
  map_country?: string | null;
  location_source?: string;
  is_notable: boolean;
  is_verified: boolean;
  degree: number;
  cluster_color: string;
  is_self: boolean;
  is_own_network: boolean;
  is_masked_name: boolean;
  connection_degree?: number;
  is_cluster?: boolean;
  cluster_count?: number;
}

interface PlacedNode {
  node: NormalizedNode;
  lonLat: [number, number];
  xy: [number, number];
  isUnlocatedCluster: boolean;
}

interface AggregatedArc {
  key: string;
  path2d: Path2D;
  count: number;
  color: string;
  isOwnNetwork: boolean;
}

export const WorldMapCanvas: React.FC<WorldMapCanvasProps> = ({
  snapshot,
  highlightedPath,
  onSelectNode,
}) => {
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const [dragStart, setDragStart] = useState({ x: 0, y: 0 });
  const dragMovedRef = useRef(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [mapQuery, setMapQuery] = useState('');
  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const offscreenRef = useRef<HTMLCanvasElement | null>(null);
  const [containerSize, setContainerSize] = useState({ w: 960, h: 500 });

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const updateSize = () => {
      setContainerSize({
        w: Math.max(1, el.clientWidth),
        h: Math.max(1, el.clientHeight),
      });
    };
    updateSize();
    const ro = new ResizeObserver(updateSize);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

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

  const {
    locatedNodes,
    unlocatedNodes,
    unlocatedPeopleCount,
    totalProfilesCount,
    allPlacedNodes,
    nodeMap,
    locationLonLatList,
    totalConnectionsCount,
  } = useMemo(() => {
    const loc: PlacedNode[] = [];
    const unloc: NormalizedNode[] = [];
    const allPlaced: PlacedNode[] = [];
    const map = new Map<string, PlacedNode>();
    const locCoordsList: Array<[number, number] | null> = [];

    if (!snapshot) {
      return {
        locatedNodes: loc,
        unlocatedNodes: unloc,
        unlocatedPeopleCount: 0,
        totalProfilesCount: 0,
        allPlacedNodes: allPlaced,
        nodeMap: map,
        locationLonLatList: locCoordsList,
        totalConnectionsCount: 0,
      };
    }

    const coordCache = new Map<string, [number, number] | null>();
    const projCache = new Map<string, [number, number] | null>();
    const coordUsage = new Map<string, number>();

    const getCachedCoords = (city?: string | null, country?: string | null): [number, number] | null => {
      const k = `${city || ''}|${country || ''}`;
      let c = coordCache.get(k);
      if (c === undefined) {
        c = resolveLocationCoords(city, country);
        coordCache.set(k, c);
      }
      return c;
    };

    const getProjected = (coords: [number, number]): [number, number] | null => {
      const k = `${coords[0].toFixed(2)},${coords[1].toFixed(2)}`;
      let p = projCache.get(k);
      if (p === undefined) {
        p = projection(coords) || null;
        projCache.set(k, p);
      }
      return p;
    };

    const placeLocatedNode = (node: NormalizedNode, baseCoords: [number, number]) => {
      const projectedBase = getProjected(baseCoords);
      if (!projectedBase) return;
      const key = `${baseCoords[0].toFixed(2)},${baseCoords[1].toFixed(2)}`;
      const idx = coordUsage.get(key) || 0;
      coordUsage.set(key, idx + 1);

      let xy: [number, number] = [projectedBase[0], projectedBase[1]];
      if (idx > 0) {
        const angle = idx * 2.399963229728653;
        const radiusPx = Math.min(34, 1.35 * Math.sqrt(idx));
        xy = [
          projectedBase[0] + Math.cos(angle) * radiusPx,
          projectedBase[1] + Math.sin(angle) * radiusPx * 0.85,
        ];
      }

      const entry: PlacedNode = { node, lonLat: baseCoords, xy, isUnlocatedCluster: false };
      loc.push(entry);
      allPlaced.push(entry);
      map.set(node.id, entry);
    };

    if (snapshot.compact && snapshot.packed_nodes && snapshot.locations) {
      const locs = snapshot.locations;
      const colors = snapshot.colors || ['#06b6d4'];
      for (let i = 0; i < locs.length; i++) {
        const [city, country] = locs[i];
        locCoordsList.push(getCachedCoords(city, country));
      }

      const isDegreeMode = Boolean(snapshot.degree_mode);
      const packed = snapshot.packed_nodes;
      for (let i = 0; i < packed.length; i++) {
        const [id, rawName, locIdx, deg, colorIdx, flags] = packed[i];
        const locTuple = locs[locIdx] || ['', '', 'unlocated'];
        const isRegistered = (flags & 1) !== 0;
        const isNotable = (flags & 2) !== 0;
        const isVerified = (flags & 4) !== 0;
        const isOwn = (flags & 8) !== 0;
        const isSelf = (flags & 16) !== 0;
        const isCluster = (flags & 256) !== 0;
        const clusterCount = isCluster ? Math.max(1, deg) : 1;
        const connDeg = isDegreeMode ? Math.min(4, (flags >> 5) & 7) : undefined;
        const isMaskedName = isCluster || (isDegreeMode ? (connDeg ?? 4) >= 4 : (!rawName && !isOwn));
        const nodeColor = isDegreeMode
          ? DEGREE_COLORS[connDeg ?? 4] || '#64748b'
          : colors[colorIdx % colors.length] || '#06b6d4';

        const norm: NormalizedNode = {
          id,
          full_name: isMaskedName ? '' : rawName || 'Kişi',
          profile_type: isRegistered ? 'REGISTERED' : 'SHADOW',
          city: locTuple[0] || null,
          country: locTuple[1] || null,
          map_city: locTuple[0] || null,
          map_country: locTuple[1] || null,
          location_source: locTuple[2] || 'explicit',
          is_notable: isNotable,
          is_verified: isVerified,
          degree: isCluster ? 0 : deg,
          cluster_color: nodeColor,
          is_self: isSelf,
          is_own_network: isOwn,
          is_masked_name: isMaskedName,
          connection_degree: connDeg,
          is_cluster: isCluster,
          cluster_count: clusterCount,
        };

        const baseCoords = locCoordsList[locIdx];
        if (!baseCoords) {
          unloc.push(norm);
        } else {
          placeLocatedNode(norm, baseCoords);
        }
      }
    } else {
      const isDegreeMode = Boolean(snapshot.degree_mode);
      for (const n of snapshot.nodes || []) {
        const connDeg =
          typeof n.connection_degree === 'number'
            ? Math.min(4, Math.max(0, n.connection_degree))
            : isDegreeMode
            ? n.is_self
              ? 0
              : n.is_own_network === false
              ? 4
              : 1
            : undefined;
        const isMaskedName =
          Boolean(n.is_masked) ||
          (connDeg !== undefined && connDeg >= 4) ||
          !n.full_name ||
          n.full_name === 'Gizli Bağlantı' ||
          n.full_name === 'Gizli Ara Kişi';
        const nodeColor =
          connDeg !== undefined
            ? DEGREE_COLORS[connDeg] || '#64748b'
            : n.cluster_color || (n.profile_type === 'SHADOW' ? '#92400e' : '#4f46e5');
        const norm: NormalizedNode = {
          id: n.id,
          full_name: isMaskedName ? '' : n.full_name,
          profile_type: n.profile_type,
          avatar_url: n.avatar_url,
          job_title: n.job_title,
          company: n.company,
          city: n.city,
          country: n.country,
          map_city: n.map_city,
          map_country: n.map_country,
          location_source: n.location_source,
          is_notable: Boolean(n.is_notable),
          is_verified: Boolean(n.is_verified),
          degree: n.degree || 0,
          cluster_color: nodeColor,
          is_self: Boolean(n.is_self),
          is_own_network: n.is_own_network !== false,
          is_masked_name: isMaskedName,
          connection_degree: connDeg,
        };
        const effectiveCity = n.city || n.map_city;
        const effectiveCountry = n.country || n.map_country;
        const baseCoords = getCachedCoords(effectiveCity, effectiveCountry);
        if (!baseCoords) {
          unloc.push(norm);
        } else {
          placeLocatedNode(norm, baseCoords);
        }
      }
    }

    const unlocCenter: [number, number] = [125, 365];
    const unlocLonLat: [number, number] = [-135, -30];
    for (let i = 0; i < unloc.length; i++) {
      const n = unloc[i];
      let xy: [number, number] = [unlocCenter[0], unlocCenter[1]];
      if (i > 0) {
        const angle = i * 2.399963229728653;
        const radiusPx = Math.min(56, 0.85 * Math.sqrt(i));
        xy = [
          unlocCenter[0] + Math.cos(angle) * radiusPx,
          unlocCenter[1] + Math.sin(angle) * radiusPx * 0.85,
        ];
      }
      const entry: PlacedNode = { node: n, lonLat: unlocLonLat, xy, isUnlocatedCluster: true };
      allPlaced.push(entry);
      map.set(n.id, entry);
    }

    allPlaced.sort((a, b) => a.node.degree - b.node.degree);

    const totalConns =
      snapshot.total_connections !== undefined
        ? snapshot.total_connections
        : (snapshot.edges || []).length;
    const unlocCount = unloc.reduce((acc, n) => acc + (n.cluster_count || 1), 0);
    const totalProfs =
      snapshot.total_profiles !== undefined
        ? snapshot.total_profiles
        : allPlaced.reduce((acc, item) => acc + (item.node.cluster_count || 1), 0);

    return {
      locatedNodes: loc,
      unlocatedNodes: unloc,
      unlocatedPeopleCount: unlocCount,
      totalProfilesCount: totalProfs,
      allPlacedNodes: allPlaced,
      nodeMap: map,
      locationLonLatList: locCoordsList,
      totalConnectionsCount: totalConns,
    };
  }, [snapshot, projection]);

  const { aggregatedArcs, highlightedArcs } = useMemo(() => {
    const out: AggregatedArc[] = [];
    const hlList: Path2D[] = [];
    if (!snapshot) return { aggregatedArcs: out, highlightedArcs: hlList };

    const unlocLonLat: [number, number] = [-135, -30];

    if (snapshot.compact && snapshot.location_arcs) {
      const colors = snapshot.colors || ['#06b6d4'];
      for (let i = 0; i < snapshot.location_arcs.length; i++) {
        const [la, lb, cnt, colorIdx, isOwn] = snapshot.location_arcs[i];
        const lonA = locationLonLatList[la] || unlocLonLat;
        const lonB = locationLonLatList[lb] || unlocLonLat;
        if (lonA[0] === lonB[0] && lonA[1] === lonB[1]) continue;
        const d = pathGen({
          type: 'LineString',
          coordinates: [lonA, lonB],
        } as any);
        if (!d) continue;
        out.push({
          key: `arc_${la}_${lb}`,
          path2d: new Path2D(d),
          count: cnt,
          color: colors[colorIdx % colors.length] || '#06b6d4',
          isOwnNetwork: isOwn === 1,
        });
      }
    } else if (snapshot.edges) {
      const aggMap = new Map<
        string,
        { lonA: [number, number]; lonB: [number, number]; count: number; color: string; isOwn: boolean }
      >();
      for (const e of snapshot.edges) {
        const src = nodeMap.get(e.source);
        const tgt = nodeMap.get(e.target);
        if (!src || !tgt) continue;
        if (highlightedEdgeKeys.has(`${e.source}__${e.target}`)) {
          const d = pathGen({ type: 'LineString', coordinates: [src.lonLat, tgt.lonLat] } as any);
          if (d) hlList.push(new Path2D(d));
          continue;
        }
        const aKey = `${src.lonLat[0].toFixed(1)},${src.lonLat[1].toFixed(1)}`;
        const bKey = `${tgt.lonLat[0].toFixed(1)},${tgt.lonLat[1].toFixed(1)}`;
        if (aKey === bKey) continue;
        const pairKey = aKey < bKey ? `${aKey}|${bKey}` : `${bKey}|${aKey}`;
        const existing = aggMap.get(pairKey);
        const isOwn = e.is_own_network !== false;
        if (existing) {
          existing.count += 1;
          if (isOwn) existing.isOwn = true;
        } else {
          aggMap.set(pairKey, {
            lonA: src.lonLat,
            lonB: tgt.lonLat,
            count: 1,
            color: e.cluster_color || '#6366f1',
            isOwn,
          });
        }
      }
      for (const [key, item] of aggMap.entries()) {
        const d = pathGen({ type: 'LineString', coordinates: [item.lonA, item.lonB] } as any);
        if (!d) continue;
        out.push({
          key,
          path2d: new Path2D(d),
          count: item.count,
          color: item.color,
          isOwnNetwork: item.isOwn,
        });
      }
    }

    if (highlightedPath && hlList.length === 0) {
      for (const e of highlightedPath.edges) {
        const src = nodeMap.get(e.source_id);
        const tgt = nodeMap.get(e.target_id);
        if (!src || !tgt) continue;
        const d = pathGen({ type: 'LineString', coordinates: [src.lonLat, tgt.lonLat] } as any);
        if (d) hlList.push(new Path2D(d));
      }
    }

    return { aggregatedArcs: out, highlightedArcs: hlList };
  }, [snapshot, nodeMap, locationLonLatList, pathGen, highlightedEdgeKeys, highlightedPath]);

  // 100k+ arka plan noktalarını tek seferde yüksek çözünürlüklü offscreen canvas'a çiz (60fps pan/zoom)
  useEffect(() => {
    let off = offscreenRef.current;
    if (!off) {
      off = document.createElement('canvas');
      off.width = WIDTH * OFFSCREEN_SCALE;
      off.height = HEIGHT * OFFSCREEN_SCALE;
      offscreenRef.current = off;
    }
    const ctx = off.getContext('2d');
    if (!ctx) return;

    ctx.clearRect(0, 0, off.width, off.height);
    if (allPlacedNodes.length === 0) return;

    ctx.save();
    ctx.scale(OFFSCREEN_SCALE, OFFSCREEN_SCALE);

    const totalCount = allPlacedNodes.length;
    const ultraDense = totalCount > 10000;
    const denseMode = totalCount > 500;

    for (let i = 0; i < totalCount; i++) {
      const { node, xy } = allPlacedNodes[i];
      const deg = node.degree;
      const radius = node.is_cluster
        ? 2.0 + Math.min(8.0, Math.log1p(node.cluster_count || 1) * 1.05)
        : ultraDense
        ? 0.9 + Math.min(4.0, Math.sqrt(deg) * 0.2)
        : denseMode
        ? 1.9 + Math.min(6.5, Math.sqrt(deg) * 0.45)
        : 3.8 + Math.min(7.5, Math.sqrt(deg) * 0.55);

      ctx.globalAlpha = node.is_cluster
        ? 0.46
        : !node.is_own_network && !node.is_self
        ? (ultraDense ? 0.52 : 0.4)
        : 0.92;
      ctx.fillStyle = node.cluster_color;
      ctx.beginPath();
      ctx.arc(xy[0], xy[1], radius, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }, [allPlacedNodes]);

  // Ana görünüm Canvas2D çizimi
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;
    const w = containerSize.w;
    const h = containerSize.h;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }

    ctx.clearRect(0, 0, canvas.width, canvas.height);

    const baseScale = Math.min(w / WIDTH, h / HEIGHT);
    const offsetX = (w - WIDTH * baseScale) / 2;
    const offsetY = (h - HEIGHT * baseScale) / 2;

    ctx.save();
    ctx.scale(dpr, dpr);
    ctx.translate(offsetX, offsetY);
    ctx.scale(baseScale, baseScale);
    ctx.translate(WIDTH / 2 + pan.x, HEIGHT / 2 + pan.y);
    ctx.scale(zoom, zoom);
    ctx.translate(-WIDTH / 2, -HEIGHT / 2);

    // 1) Konumsuz küme çerçevesi
    if (unlocatedNodes.length > 0) {
      ctx.save();
      ctx.beginPath();
      ctx.arc(125, 365, 58, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(15, 23, 42, 0.65)';
      ctx.fill();
      ctx.lineWidth = 1 / zoom;
      ctx.strokeStyle = '#475569';
      ctx.setLineDash([4 / zoom, 3 / zoom]);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = '#94a3b8';
      ctx.font = `600 ${9 / zoom}px system-ui, sans-serif`;
      ctx.textAlign = 'center';
      ctx.fillText(`Konumsuz Ağ Kümesi (${unlocatedPeopleCount.toLocaleString('tr-TR')})`, 125, 365 - 64);
      ctx.restore();
    }

    // 2) Konum çiftleri arasındaki bağlantı yayları (175k+ kenarı temsil eder)
    for (let i = 0; i < aggregatedArcs.length; i++) {
      const arc = aggregatedArcs[i];
      ctx.strokeStyle = arc.color;
      ctx.lineWidth = Math.min(2.2, 0.5 + Math.log1p(arc.count) * 0.24) / zoom;
      ctx.globalAlpha = !arc.isOwnNetwork
        ? Math.min(0.42, 0.14 + Math.log1p(arc.count) * 0.045)
        : Math.min(0.8, 0.35 + Math.log1p(arc.count) * 0.08);
      ctx.stroke(arc.path2d);
    }

    // Vurgulanan rota yayları
    if (highlightedArcs.length > 0) {
      ctx.strokeStyle = '#ec4899';
      ctx.lineWidth = 2.6 / zoom;
      ctx.globalAlpha = 0.95;
      for (const p2d of highlightedArcs) {
        ctx.stroke(p2d);
      }
    }

    // 3) 100k+ nokta bulutunu offscreen canvas'tan anında aktar
    ctx.globalAlpha = 1;
    if (offscreenRef.current) {
      ctx.drawImage(offscreenRef.current, 0, 0, WIDTH, HEIGHT);
    }

    // 4) Merkez düğümler, kendi ağı (1-3. derece), seçili ve vurgulanan kişiler + etiketler
    const totalCount = allPlacedNodes.length;
    const labelsToDraw: Array<{ xy: [number, number]; text: string; r: number; bold: boolean; priority: number }> = [];

    for (let i = 0; i < totalCount; i++) {
      const { node, xy } = allPlacedNodes[i];
      const isHl = highlightedNodeIds.has(node.id);
      const isSelected = selectedId === node.id;
      const isNearDegree = node.connection_degree !== undefined && node.connection_degree <= 3;
      const isKeyNode =
        node.is_self ||
        isHl ||
        isSelected ||
        isNearDegree ||
        node.is_notable ||
        node.degree >= 25 ||
        (totalCount <= 500 && node.is_own_network);

      if (!isKeyNode) continue;

      let fill = node.cluster_color;
      let stroke = '#e2e8f0';
      let radius = isNearDegree
        ? node.connection_degree === 1
          ? 4.6
          : node.connection_degree === 2
          ? 3.8
          : 3.1
        : 3.2 + Math.min(6.5, Math.sqrt(node.degree) * 0.38);

      if (node.is_notable && !isNearDegree) {
        stroke = '#eab308';
        radius = Math.max(radius, 4.5);
      }
      if (node.is_self) {
        fill = '#06b6d4';
        stroke = '#a5f3fc';
        radius = Math.max(radius, 6.2);
      }
      if (isHl) {
        fill = '#ec4899';
        stroke = '#fbcfe8';
        radius = Math.max(radius, 6.2);
      }
      if (isSelected) {
        radius += 2.2;
      }

      if (node.is_self || isHl || isSelected) {
        ctx.beginPath();
        ctx.arc(xy[0], xy[1], (radius + 3.5) / zoom, 0, Math.PI * 2);
        ctx.fillStyle = fill;
        ctx.globalAlpha = 0.25;
        ctx.fill();
      }

      ctx.globalAlpha = !node.is_own_network && !node.is_self && !isHl && !isSelected ? 0.45 : 1;
      ctx.beginPath();
      ctx.arc(xy[0], xy[1], radius / zoom, 0, Math.PI * 2);
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.lineWidth = (node.is_notable || node.is_self || isHl || isSelected ? 1.6 : 0.9) / zoom;
      ctx.strokeStyle = stroke;
      ctx.stroke();

      const shouldLabel =
        !node.is_masked_name &&
        Boolean(node.full_name) &&
        (node.is_self ||
          isHl ||
          isSelected ||
          node.connection_degree === 1 ||
          (node.connection_degree === 2 && (zoom >= 1.3 || totalCount <= 500)) ||
          (node.connection_degree === 3 && (zoom >= 2.0 || totalCount <= 500)) ||
          node.is_notable ||
          (zoom >= 2.0 && totalCount <= 400));

      if (shouldLabel) {
        const priority = node.is_self || isHl || isSelected
          ? 0
          : node.connection_degree !== undefined
          ? node.connection_degree
          : 5;
        labelsToDraw.push({
          xy,
          text: node.full_name,
          r: radius,
          bold: Boolean(node.is_self || isHl || isSelected || node.connection_degree === 1),
          priority,
        });
      }
    }

    labelsToDraw.sort((a, b) => a.priority - b.priority);
    const visibleLabels = labelsToDraw.slice(0, 140);

    ctx.globalAlpha = 1;
    for (const lbl of visibleLabels) {
      ctx.font = `${lbl.bold ? 700 : 500} ${9.5 / zoom}px system-ui, sans-serif`;
      ctx.textAlign = 'center';
      ctx.lineWidth = 2.5 / zoom;
      ctx.strokeStyle = '#020617';
      ctx.strokeText(lbl.text, lbl.xy[0], lbl.xy[1] - (lbl.r + 4) / zoom);
      ctx.fillStyle = '#f8fafc';
      ctx.fillText(lbl.text, lbl.xy[0], lbl.xy[1] - (lbl.r + 4) / zoom);
    }

    ctx.restore();
  }, [
    allPlacedNodes,
    aggregatedArcs,
    highlightedArcs,
    highlightedNodeIds,
    unlocatedNodes.length,
    selectedId,
    zoom,
    pan,
    containerSize,
  ]);

  const selectedEntry = selectedId ? nodeMap.get(selectedId) : null;

  const searchMatches = useMemo(() => {
    const q = mapQuery.trim().toLowerCase();
    if (q.length < 2) return [];
    const res: PlacedNode[] = [];
    for (let i = allPlacedNodes.length - 1; i >= 0; i--) {
      const item = allPlacedNodes[i];
      if (item.node.is_masked_name) continue;
      const hay = `${item.node.full_name} ${item.node.city || ''} ${item.node.country || ''} ${item.node.company || ''}`.toLowerCase();
      if (hay.includes(q)) {
        res.push(item);
        if (res.length >= 8) break;
      }
    }
    return res;
  }, [mapQuery, allPlacedNodes]);

  const focusOnNode = (entry: PlacedNode) => {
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
      counts.set(c, (counts.get(c) || 0) + (item.node.cluster_count || 1));
    }
    return Array.from(counts.entries())
      .sort((a, b) => b[1] - a[1])
      .slice(0, 6);
  }, [locatedNodes]);

  const handleWheel = (e: React.WheelEvent<HTMLDivElement>) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.15 : 0.87;
    setZoom((z) => Math.min(8, Math.max(1, Number((z * factor).toFixed(2)))));
  };

  const handleMapClick = (e: React.MouseEvent<HTMLDivElement>) => {
    if (dragMovedRef.current) return;
    const el = containerRef.current;
    if (!el || allPlacedNodes.length === 0) return;

    const rect = el.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;

    const baseScale = Math.min(rect.width / WIDTH, rect.height / HEIGHT);
    const offsetX = (rect.width - WIDTH * baseScale) / 2;
    const offsetY = (rect.height - HEIGHT * baseScale) / 2;

    const sx = (mx - offsetX) / baseScale;
    const sy = (my - offsetY) / baseScale;
    const worldX = (sx - (WIDTH / 2 + pan.x)) / zoom + WIDTH / 2;
    const worldY = (sy - (HEIGHT / 2 + pan.y)) / zoom + HEIGHT / 2;

    const hitRadiusSq = Math.pow(9 / zoom, 2);
    let best: PlacedNode | null = null;
    let bestDistSq = hitRadiusSq;

    for (let i = allPlacedNodes.length - 1; i >= 0; i--) {
      const item = allPlacedNodes[i];
      const dx = item.xy[0] - worldX;
      const dy = item.xy[1] - worldY;
      const d2 = dx * dx + dy * dy;
      if (d2 <= bestDistSq) {
        best = item;
        bestDistSq = d2;
      }
    }

    if (best) {
      setSelectedId(best.node.id);
      if (onSelectNode) onSelectNode(best.node.id);
    } else {
      setSelectedId(null);
    }
  };

  return (
    <div
      ref={containerRef}
      className={`relative h-full w-full bg-slate-950 overflow-hidden select-none ${
        dragging ? 'cursor-grabbing' : 'cursor-grab'
      }`}
      onWheel={handleWheel}
      onMouseDown={(e) => {
        setDragging(true);
        dragMovedRef.current = false;
        setDragStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
      }}
      onMouseMove={(e) => {
        if (!dragging) return;
        const nx = e.clientX - dragStart.x;
        const ny = e.clientY - dragStart.y;
        if (Math.hypot(nx - pan.x, ny - pan.y) > 3) {
          dragMovedRef.current = true;
        }
        setPan({ x: nx, y: ny });
      }}
      onMouseUp={() => setDragging(false)}
      onMouseLeave={() => setDragging(false)}
      onClick={handleMapClick}
    >
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} className="w-full h-full pointer-events-none">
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
        </g>
      </svg>

      {/* 100k+ Kişi & Bağlantı Canvas Katmanı */}
      <canvas ref={canvasRef} className="absolute inset-0 w-full h-full pointer-events-none" />

      {/* Sağ Alt Harita Yakınlaştırma & Hızlı Arama Kontrolleri */}
      <div
        className="absolute bottom-3 right-3 z-20 flex items-center gap-2"
        onClick={(e) => e.stopPropagation()}
        onMouseDown={(e) => e.stopPropagation()}
      >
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
            onClick={() => setZoom((z) => Math.min(8, Number((z * 1.35).toFixed(2))))}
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
          Haritada: <strong className="text-white">{totalProfilesCount.toLocaleString('tr-TR')}</strong> kişi •{' '}
          <strong className="text-white">{totalConnectionsCount.toLocaleString('tr-TR')}</strong> bağlantı
        </span>
        {countryStats.map(([country, count]) => (
          <span
            key={country}
            className="inline-flex items-center gap-1 rounded-full border border-slate-700/80 bg-slate-950/85 px-2.5 py-1 text-[11px] text-slate-200"
          >
            <MapPin className="w-3 h-3 text-indigo-400" />
            {country}: <strong className="text-white">{count.toLocaleString('tr-TR')}</strong>
          </span>
        ))}
        {unlocatedPeopleCount > 0 && (
          <span className="inline-flex items-center gap-1 rounded-full border border-slate-700 bg-slate-950/85 px-2.5 py-1 text-[11px] text-slate-300">
            Konumsuz küme: <strong className="text-white">{unlocatedPeopleCount.toLocaleString('tr-TR')}</strong>
          </span>
        )}
      </div>

      {/* Seçili Kişi Bilgi Kartı */}
      {selectedEntry && (
        <div
          className="absolute bottom-14 left-3 max-w-xs rounded-xl border border-indigo-500/40 bg-slate-950/95 p-3 shadow-xl text-xs"
          onClick={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
        >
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
                  {selectedEntry.node.is_masked_name
                    ? '?'
                    : (selectedEntry.node.full_name || '?').slice(0, 2).toUpperCase()}
                </div>
              )}
              <div>
                <div className="font-bold text-white">
                  {selectedEntry.node.is_cluster
                    ? `${(selectedEntry.node.cluster_count || 1).toLocaleString('tr-TR')} Uzak Bağlantı (İsim Gizli)`
                    : selectedEntry.node.is_masked_name
                    ? 'Uzak Bağlantı (İsim Gizli)'
                    : selectedEntry.node.full_name}
                </div>
                <div className="text-[10px] text-slate-400">
                  {selectedEntry.node.is_cluster ? (
                    <span>Konum kümesi</span>
                  ) : (
                    <>
                      Bağlantı: <strong className="text-slate-200">{selectedEntry.node.degree || 0}</strong>
                    </>
                  )}
                  {selectedEntry.node.connection_degree !== undefined && (
                    <span
                      className="ml-1.5 font-medium"
                      style={{ color: DEGREE_COLORS[selectedEntry.node.connection_degree] || '#94a3b8' }}
                    >
                      • {DEGREE_LABELS[selectedEntry.node.connection_degree] || 'Uzak Bağlantı'}
                    </span>
                  )}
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
