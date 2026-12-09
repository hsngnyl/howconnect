import React, { useState } from 'react';
import { BadgeCheck, EyeOff, Lock, Shield, Trash2 } from 'lucide-react';
import { api } from '../api/client';
import { useI18n } from '../i18n/I18nContext';
import type { Profile } from '../types';

interface PrivacyModalProps {
  user: Profile;
  onUpdated: (u: Profile) => void;
  onAccountDeleted: () => void;
  onClose: () => void;
}

export const PrivacyModal: React.FC<PrivacyModalProps> = ({
  user,
  onUpdated,
  onAccountDeleted,
  onClose,
}) => {
  const { t } = useI18n();
  const [allowPath, setAllowPath] = useState(user.allow_path_visibility);
  const [allowIntro, setAllowIntro] = useState(user.allow_intro_requests);
  const [isHidden, setIsHidden] = useState(user.is_hidden);
  const [saving, setSaving] = useState(false);

  const handleSave = async () => {
    setSaving(true);
    try {
      const updated = await api.updateMe({
        allow_path_visibility: allowPath,
        allow_intro_requests: allowIntro,
        is_hidden: isHidden,
      });
      onUpdated(updated);
      onClose();
    } finally {
      setSaving(false);
    }
  };

  const handleSimulateBadge = async (badge: string) => {
    const updated = await api.verifyBadge(badge);
    onUpdated(updated);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4">
      <div className="w-full max-w-lg rounded-2xl border border-slate-800 bg-slate-900 p-6 space-y-5 shadow-2xl">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-base font-semibold text-white">
            <Shield className="w-5 h-5 text-indigo-400" /> {t('privacySettingsTitle')}
          </div>
          <button onClick={onClose} className="text-xs text-slate-400 hover:text-white">
            {t('close')} ✕
          </button>
        </div>

        <div className="space-y-3 text-xs text-slate-300">
          <label className="flex items-start justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950 p-3 cursor-pointer">
            <div>
              <div className="font-semibold text-white">{t('allowPathVisibility')}</div>
            </div>
            <input
              type="checkbox"
              checked={allowPath}
              onChange={(e) => setAllowPath(e.target.checked)}
              className="mt-1"
            />
          </label>

          <label className="flex items-start justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950 p-3 cursor-pointer">
            <div>
              <div className="font-semibold text-white">{t('allowIntroRequests')}</div>
            </div>
            <input
              type="checkbox"
              checked={allowIntro}
              onChange={(e) => setAllowIntro(e.target.checked)}
              className="mt-1"
            />
          </label>

          <label className="flex items-start justify-between gap-3 rounded-lg border border-red-900/40 bg-red-950/20 p-3 cursor-pointer">
            <div>
              <div className="font-semibold text-red-200 flex items-center gap-1.5">
                <EyeOff className="w-3.5 h-3.5" /> {t('hideFromMap')}
              </div>
            </div>
            <input
              type="checkbox"
              checked={isHidden}
              onChange={(e) => setIsHidden(e.target.checked)}
              className="mt-1"
            />
          </label>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-950 p-3 space-y-2">
          <div className="text-xs font-semibold text-white flex items-center gap-1.5">
            <BadgeCheck className="w-4 h-4 text-emerald-400" /> Doğrulama Rozetleri (Yerel Test)
          </div>
          <div className="flex flex-wrap gap-2">
            {['email', 'phone', 'linkedin', 'instagram', 'x'].map((b) => {
              const active = user.verification_badges.includes(b);
              return (
                <button
                  key={b}
                  type="button"
                  onClick={() => !active && handleSimulateBadge(b)}
                  className={`px-2.5 py-1 rounded-full text-[11px] font-medium border ${
                    active
                      ? 'bg-emerald-500/20 border-emerald-500/50 text-emerald-300'
                      : 'bg-slate-900 border-slate-700 text-slate-400 hover:text-white'
                  }`}
                >
                  {active ? `✓ ${b}` : `+ ${b} Doğrula`}
                </button>
              );
            })}
          </div>
        </div>

        <div className="flex items-center justify-between gap-2 pt-2 border-t border-slate-800">
          <button
            type="button"
            onClick={async () => {
              if (
                window.confirm(
                  'Hesabınızı ve tüm bağlantı/talep verilerinizi kalıcı olarak silmek istediğinize emin misiniz?'
                )
              ) {
                await api.deleteMe();
                onAccountDeleted();
              }
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-red-500/40 bg-red-950/30 hover:bg-red-900/40 px-3 py-2 text-xs font-medium text-red-300"
          >
            <Trash2 className="w-3.5 h-3.5" /> {t('deleteAccount')}
          </button>
          <div className="flex gap-2">
            <button
              onClick={onClose}
              className="rounded-lg border border-slate-700 px-4 py-2 text-xs text-slate-300"
            >
              {t('cancel')}
            </button>
            <button
              onClick={handleSave}
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-4 py-2 text-xs font-semibold text-white"
            >
              <Lock className="w-3.5 h-3.5" /> {t('saveSettings')}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
