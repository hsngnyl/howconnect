import React, { useEffect, useState } from 'react';
import { Download, Link2, Plus, Tag, Upload } from 'lucide-react';
import { API_BASE, api } from '../api/client';
import { useI18n } from '../i18n/I18nContext';
import { RELATIONSHIP_LABELS, type ConnectionItem, type RelationshipType } from '../types';
import { SocialAutoSyncPanel } from './SocialAutoSyncPanel';

interface ConnectionsManagerProps {
  onGraphChanged: () => void;
}

export const ConnectionsManager: React.FC<ConnectionsManagerProps> = ({ onGraphChanged }) => {
  const { t } = useI18n();
  const [connections, setConnections] = useState<ConnectionItem[]>([]);
  const [connectors, setConnectors] = useState<any[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [bulkRel, setBulkRel] = useState<RelationshipType>('CLOSE_FRIEND');
  const [message, setMessage] = useState<string | null>(null);

  // Manual add form
  const [manual, setManual] = useState({
    full_name: '',
    company: '',
    job_title: '',
    city: '',
    country: 'Türkiye',
    linkedin: '',
    relationship_type: 'FRIEND' as RelationshipType,
  });

  // Import state
  const [importPlatform, setImportPlatform] = useState('linkedin');
  const [importRel, setImportRel] = useState<RelationshipType>('COLLEAGUE');
  const [importFile, setImportFile] = useState<File | null>(null);

  const loadData = async () => {
    const [conns, conntrs] = await Promise.all([api.listConnections(), api.listConnectors()]);
    setConnections(conns);
    setConnectors(conntrs);
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleManualAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    setMessage(null);
    await api.addManualConnection({
      full_name: manual.full_name,
      company: manual.company || null,
      job_title: manual.job_title || null,
      city: manual.city || null,
      country: manual.country || null,
      social_handles: manual.linkedin ? { linkedin: manual.linkedin } : {},
      platforms: ['manual'],
      relationship_type: manual.relationship_type,
    });
    setManual({
      full_name: '',
      company: '',
      job_title: '',
      city: '',
      country: 'Türkiye',
      linkedin: '',
      relationship_type: 'FRIEND',
    });
    setMessage('Bağlantı eklendi ve graf güncellendi.');
    await loadData();
    onGraphChanged();
  };

  const handleBulkLabel = async () => {
    if (selectedIds.length === 0) return;
    await api.bulkLabel(selectedIds, bulkRel);
    setMessage(`${selectedIds.length} bağlantı "${RELATIONSHIP_LABELS[bulkRel]}" olarak güncellendi.`);
    setSelectedIds([]);
    await loadData();
    onGraphChanged();
  };

  const handleImport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!importFile) return;
    const res = await api.importFile(importPlatform, importRel, importFile);
    setMessage(
      `${res.total_parsed} kişi ayrıştırıldı (${res.created_shadow_profiles} yeni gölge profil, ${res.matched_existing_profiles} mevcut eşleşme).`
    );
    setImportFile(null);
    await loadData();
    onGraphChanged();
  };

  return (
    <div className="space-y-6">
      {message && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/40 px-4 py-2.5 text-xs text-emerald-200">
          {message}
        </div>
      )}

      {/* Özel Otomatik Sosyal Bağlantı İndeksleme Modülü */}
      <SocialAutoSyncPanel
        onSynced={async () => {
          await loadData();
          onGraphChanged();
        }}
      />

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Manuel Bağlantı Ekleme */}
        <form
          onSubmit={handleManualAdd}
          className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3"
        >
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Plus className="w-4 h-4 text-indigo-400" /> Manuel Bağlantı Ekle
          </div>
          <div className="grid grid-cols-2 gap-2">
            <input
              required
              value={manual.full_name}
              onChange={(e) => setManual({ ...manual, full_name: e.target.value })}
              placeholder="Ad Soyad *"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
            />
            <select
              value={manual.relationship_type}
              onChange={(e) =>
                setManual({ ...manual, relationship_type: e.target.value as RelationshipType })
              }
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
            >
              {Object.entries(RELATIONSHIP_LABELS).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </select>
            <input
              value={manual.company}
              onChange={(e) => setManual({ ...manual, company: e.target.value })}
              placeholder="Şirket"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
            />
            <input
              value={manual.job_title}
              onChange={(e) => setManual({ ...manual, job_title: e.target.value })}
              placeholder="Unvan"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
            />
            <input
              value={manual.city}
              onChange={(e) => setManual({ ...manual, city: e.target.value })}
              placeholder="Şehir"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
            />
            <input
              value={manual.linkedin}
              onChange={(e) => setManual({ ...manual, linkedin: e.target.value })}
              placeholder="LinkedIn handle/URL"
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
            />
          </div>
          <button
            type="submit"
            className="rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-1.5 text-xs font-semibold text-white"
          >
            Bağlantıyı Kaydet
          </button>
        </form>

        {/* Verilerini İndir (CSV/JSON) Yükleyici */}
        <form
          onSubmit={handleImport}
          className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3"
        >
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-2 text-sm font-semibold text-white">
              <Upload className="w-4 h-4 text-emerald-400" /> "Verilerini İndir" (CSV/JSON) Yükle
            </span>
            <a
              href={`${API_BASE}/connections/templates/${importPlatform}`}
              className="inline-flex items-center gap-1 text-[11px] text-indigo-300 hover:underline"
            >
              <Download className="w-3 h-3" /> Örnek Şablon İndir
            </a>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <select
              value={importPlatform}
              onChange={(e) => setImportPlatform(e.target.value)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
            >
              <option value="linkedin">LinkedIn (Connections.csv)</option>
              <option value="instagram">Instagram (JSON)</option>
              <option value="facebook">Facebook (JSON)</option>
              <option value="x">X / Twitter (JSON)</option>
            </select>
            <select
              value={importRel}
              onChange={(e) => setImportRel(e.target.value as RelationshipType)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs text-white"
            >
              {Object.entries(RELATIONSHIP_LABELS).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <input
            type="file"
            accept=".csv,.json"
            onChange={(e) => setImportFile(e.target.files?.[0] || null)}
            className="block w-full text-xs text-slate-300 file:mr-3 file:rounded-lg file:border-0 file:bg-slate-800 file:px-3 file:py-1.5 file:text-xs file:text-white"
          />
          <button
            type="submit"
            disabled={!importFile}
            className="rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 px-4 py-1.5 text-xs font-semibold text-white"
          >
            Ayrıştır ve Graf Ağına İşle
          </button>
        </form>
      </div>

      {/* Bağlı Sosyal Hesap Özeti (salt okunur) */}
      {connectors.some((c) => c.is_connected) && (
        <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Link2 className="w-4 h-4 text-cyan-400" /> Bağlı Sosyal Hesap Özeti
          </div>
          <div className="flex flex-wrap gap-2">
            {connectors
              .filter((c) => c.is_connected)
              .map((c) => (
                <div
                  key={c.platform}
                  className="inline-flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-950 px-3 py-1.5 text-xs"
                >
                  <span className="font-bold uppercase text-indigo-300">{c.platform}</span>
                  {c.handle && <span className="text-slate-300">{c.handle}</span>}
                  <span className="rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] text-emerald-300">
                    Bağlı
                  </span>
                </div>
              ))}
          </div>
        </div>
      )}

      {/* Bağlantı Listesi ve Toplu Etiketleme */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-sm font-semibold text-white">
            Doğrudan Bağlantılarım ({connections.length})
          </div>
          <div className="flex items-center gap-2">
            <select
              value={bulkRel}
              onChange={(e) => setBulkRel(e.target.value as RelationshipType)}
              className="rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-xs text-white"
            >
              {Object.entries(RELATIONSHIP_LABELS).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={selectedIds.length === 0}
              onClick={handleBulkLabel}
              className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 disabled:opacity-40 px-3 py-1.5 text-xs font-semibold text-white"
            >
              <Tag className="w-3.5 h-3.5" /> Seçilenleri Etiketle ({selectedIds.length})
            </button>
          </div>
        </div>

        <div className="divide-y divide-slate-800 max-h-80 overflow-y-auto">
          {connections.map((conn) => {
            const checked = selectedIds.includes(conn.id);
            return (
              <div key={conn.id} className="py-2.5 flex items-center justify-between gap-3">
                <label className="flex items-center gap-3 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={(e) => {
                      if (e.target.checked) setSelectedIds([...selectedIds, conn.id]);
                      else setSelectedIds(selectedIds.filter((id) => id !== conn.id));
                    }}
                  />
                  <div>
                    <div className="text-sm font-medium text-white">
                      {conn.target_profile.full_name}
                      {conn.target_profile.profile_type === 'SHADOW' && (
                        <span className="ml-2 text-[10px] rounded bg-amber-500/20 text-amber-300 px-1.5 py-0.5">
                          Gölge
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-slate-400">
                      {[conn.target_profile.job_title, conn.target_profile.company]
                        .filter(Boolean)
                        .join(' • ')}{' '}
                      • Platformlar: {conn.platforms.join(', ')}
                    </div>
                  </div>
                </label>
                <div className="text-right text-xs">
                  <div className="font-semibold text-emerald-300">
                    Sıcaklık: {conn.warmth_score}
                  </div>
                  <div className="text-slate-400">
                    {RELATIONSHIP_LABELS[conn.relationship_type]} • {conn.mutual_friends_count} ortak
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};
