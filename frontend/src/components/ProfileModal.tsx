import React, { useState } from 'react';
import {
  BadgeCheck,
  Building2,
  CheckCircle2,
  Globe2,
  GraduationCap,
  Mail,
  MapPin,
  Save,
  User,
  X,
} from 'lucide-react';
import { api } from '../api/client';
import type { Profile } from '../types';

interface ProfileModalProps {
  user: Profile;
  onUpdated: (u: Profile) => void;
  onClose: () => void;
}

export const ProfileModal: React.FC<ProfileModalProps> = ({ user, onUpdated, onClose }) => {
  const handles = user.social_handles || {};
  const [form, setForm] = useState({
    full_name: user.full_name || '',
    email: user.email || '',
    city: user.city || '',
    country: user.country || '',
    languages_text: (user.languages || []).join(', '),
    company: user.company || '',
    job_title: user.job_title || '',
    sector: user.sector || '',
    university: user.university || '',
    linkedin: handles.linkedin || '',
    instagram: handles.instagram || '',
    x: handles.x || '',
    facebook: handles.facebook || '',
    bluesky: handles.bluesky || '',
    github: handles.github || '',
    mastodon: handles.mastodon || '',
  });
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMsg(null);
    try {
      const updated = await api.updateMe({
        full_name: form.full_name.trim(),
        email: form.email.trim() || undefined,
        city: form.city.trim() || null,
        country: form.country.trim() || null,
        languages: form.languages_text
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean),
        company: form.company.trim() || null,
        job_title: form.job_title.trim() || null,
        sector: form.sector.trim() || null,
        university: form.university.trim() || null,
        social_handles: {
          linkedin: form.linkedin.trim(),
          instagram: form.instagram.trim(),
          x: form.x.trim(),
          facebook: form.facebook.trim(),
          bluesky: form.bluesky.trim(),
          github: form.github.trim(),
          mastodon: form.mastodon.trim(),
        },
      });
      onUpdated(updated);
      setMsg({ type: 'ok', text: 'Profil bilgileriniz başarıyla güncellendi.' });
    } catch (err: any) {
      setMsg({ type: 'err', text: err?.message || 'Profil güncellenemedi.' });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4">
      <div className="w-full max-w-2xl rounded-2xl border border-slate-700 bg-slate-900 shadow-2xl overflow-hidden flex flex-col max-h-[92vh]">
        {/* Başlık */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-800 bg-slate-950/80">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-indigo-600/20 border border-indigo-500/40 flex items-center justify-center text-indigo-300">
              <User className="w-5 h-5" />
            </div>
            <div>
              <div className="text-base font-bold text-white flex items-center gap-2">
                {user.full_name}
                {user.is_verified && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
                    <BadgeCheck className="w-3 h-3" /> Doğrulanmış
                  </span>
                )}
              </div>
              <div className="text-xs text-slate-400">
                {[user.job_title, user.company].filter(Boolean).join(' @ ') || 'Profil Bilgileri & Hesap Ayarları'}
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Form */}
        <form onSubmit={handleSave} className="p-6 overflow-y-auto space-y-5">
          {msg && (
            <div
              className={`rounded-lg border px-4 py-2.5 text-xs flex items-center gap-2 ${
                msg.type === 'ok'
                  ? 'border-emerald-500/40 bg-emerald-950/40 text-emerald-200'
                  : 'border-rose-500/40 bg-rose-950/40 text-rose-200'
              }`}
            >
              {msg.type === 'ok' && <CheckCircle2 className="w-4 h-4 shrink-0" />}
              <span>{msg.text}</span>
            </div>
          )}

          {/* Temel Kimlik */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-slate-400 mb-1">Ad Soyad *</label>
              <input
                required
                value={form.full_name}
                onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
            <div>
              <label className="text-xs text-slate-400 mb-1 flex items-center gap-1">
                <Mail className="w-3 h-3" /> E-posta Adresi
              </label>
              <input
                type="email"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                placeholder="ornek@eposta.com"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
          </div>

          {/* Konum */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="text-xs text-slate-400 mb-1 flex items-center gap-1">
                <MapPin className="w-3 h-3" /> Yaşadığı Şehir
              </label>
              <input
                value={form.city}
                onChange={(e) => setForm({ ...form, city: e.target.value })}
                placeholder="Örn: İstanbul"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
            <div>
              <label className="text-xs text-slate-400 mb-1 flex items-center gap-1">
                <Globe2 className="w-3 h-3" /> Yaşadığı Ülke
              </label>
              <input
                value={form.country}
                onChange={(e) => setForm({ ...form, country: e.target.value })}
                placeholder="Örn: Türkiye"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
            <div className="sm:col-span-2">
              <label className="block text-xs text-slate-400 mb-1">
                Konuştuğu Diller (virgülle ayırın)
              </label>
              <input
                value={form.languages_text}
                onChange={(e) => setForm({ ...form, languages_text: e.target.value })}
                placeholder="Örn: Türkçe, İngilizce, Almanca"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
          </div>

          {/* İş & Eğitim */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="text-xs text-slate-400 mb-1 flex items-center gap-1">
                <Building2 className="w-3 h-3" /> Şirket
              </label>
              <input
                value={form.company}
                onChange={(e) => setForm({ ...form, company: e.target.value })}
                placeholder="Şirket adı"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1">Unvan / Pozisyon</label>
              <input
                value={form.job_title}
                onChange={(e) => setForm({ ...form, job_title: e.target.value })}
                placeholder="Örn: Yazılım Mühendisi"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1">Sektör</label>
              <input
                value={form.sector}
                onChange={(e) => setForm({ ...form, sector: e.target.value })}
                placeholder="Örn: Teknoloji, Finans"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
            <div>
              <label className="text-xs text-slate-400 mb-1 flex items-center gap-1">
                <GraduationCap className="w-3 h-3" /> Üniversite
              </label>
              <input
                value={form.university}
                onChange={(e) => setForm({ ...form, university: e.target.value })}
                placeholder="Üniversite"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
              />
            </div>
          </div>

          {/* Sosyal Medya Hesapları */}
          <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-3">
            <div className="text-xs font-semibold text-slate-200">
              Sosyal Medya Hesaplarım
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {[
                { key: 'linkedin', label: 'LinkedIn', ph: 'kullanici-adi veya URL' },
                { key: 'instagram', label: 'Instagram', ph: '@kullanici' },
                { key: 'x', label: 'X (Twitter)', ph: '@kullanici' },
                { key: 'facebook', label: 'Facebook', ph: 'profil-adi' },
                { key: 'bluesky', label: 'Bluesky', ph: 'kullanici.bsky.social' },
                { key: 'github', label: 'GitHub', ph: 'kullanici' },
              ].map((s) => (
                <div key={s.key}>
                  <label className="block text-[11px] text-slate-400 mb-1">{s.label}</label>
                  <input
                    value={(form as any)[s.key]}
                    onChange={(e) => setForm({ ...form, [s.key]: e.target.value })}
                    placeholder={s.ph}
                    className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-white"
                  />
                </div>
              ))}
            </div>
          </div>

          {/* Rozetler özeti */}
          {user.verification_badges && user.verification_badges.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] text-slate-400 mr-1">Doğrulamalar:</span>
              {user.verification_badges.map((b) => (
                <span
                  key={b}
                  className="rounded-full bg-emerald-500/15 border border-emerald-500/30 px-2.5 py-0.5 text-[10px] font-medium text-emerald-300"
                >
                  ✓ {b}
                </span>
              ))}
            </div>
          )}

          {/* Alt Butonlar */}
          <div className="flex justify-end gap-2 pt-3 border-t border-slate-800">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-slate-700 px-4 py-2 text-xs text-slate-300 hover:bg-slate-800"
            >
              Kapat
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 px-5 py-2 text-xs font-semibold text-white"
            >
              <Save className="w-3.5 h-3.5" />
              {saving ? 'Kaydediliyor...' : 'Bilgileri Güncelle'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
