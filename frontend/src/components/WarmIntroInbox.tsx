import React, { useEffect, useState } from 'react';
import { CheckCircle2, Clock, Inbox, Send, XCircle } from 'lucide-react';
import { api } from '../api/client';
import { useI18n } from '../i18n/I18nContext';
import type { IntroRequestItem, Profile } from '../types';

interface WarmIntroInboxProps {
  currentUser: Profile;
  refreshKey: number;
}

const STATUS_BADGE: Record<string, string> = {
  PENDING: 'bg-amber-500/20 text-amber-300',
  IN_PROGRESS: 'bg-indigo-500/20 text-indigo-300',
  APPROVED: 'bg-emerald-500/20 text-emerald-300',
  REJECTED: 'bg-red-500/20 text-red-300',
  CANCELLED: 'bg-slate-700 text-slate-300',
};

export const WarmIntroInbox: React.FC<WarmIntroInboxProps> = ({ currentUser, refreshKey }) => {
  const { t } = useI18n();
  const [inbox, setInbox] = useState<IntroRequestItem[]>([]);
  const [sent, setSent] = useState<IntroRequestItem[]>([]);
  const [noteById, setNoteById] = useState<Record<string, string>>({});

  const load = async () => {
    const [inb, snt] = await Promise.all([api.listInboxIntros(), api.listSentIntros()]);
    setInbox(inb);
    setSent(snt);
  };

  useEffect(() => {
    load();
  }, [refreshKey]);

  const handleDecision = async (id: string, decision: 'APPROVED' | 'REJECTED') => {
    await api.decideIntro(id, decision, noteById[id]);
    await load();
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      {/* Gelen Onay Talepleri */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-white">
          <Inbox className="w-4 h-4 text-amber-400" /> {t('incomingIntros')} ({inbox.length})
        </div>
        {inbox.length === 0 ? (
          <p className="text-xs text-slate-400">Onayınızı bekleyen bir tanıştırma talebi yok.</p>
        ) : (
          <div className="space-y-3">
            {inbox.map((item) => {
              const myTurn =
                item.current_approver_id === currentUser.id &&
                (item.status === 'PENDING' || item.status === 'IN_PROGRESS');
              return (
                <div
                  key={item.id}
                  className="rounded-lg border border-slate-800 bg-slate-950 p-3 space-y-2"
                >
                  <div className="flex items-center justify-between">
                    <div className="text-xs font-semibold text-white">
                      {item.requester.full_name} → {item.target.full_name}
                    </div>
                    <span
                      className={`text-[10px] px-2 py-0.5 rounded-full ${
                        STATUS_BADGE[item.status] || ''
                      }`}
                    >
                      {item.status}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-400">
                    Köprü Zinciri: {item.path_nodes.map((n) => n.full_name).join(' → ')}
                  </div>
                  <p className="text-xs text-slate-200 bg-slate-900 rounded p-2 border border-slate-800">
                    "{item.message}"
                  </p>
                  {myTurn && (
                    <div className="space-y-2 pt-1">
                      <input
                        value={noteById[item.id] || ''}
                        onChange={(e) => setNoteById({ ...noteById, [item.id]: e.target.value })}
                        placeholder="İsteğe bağlı onay/red notu..."
                        className="w-full rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-white"
                      />
                      <div className="flex gap-2">
                        <button
                          onClick={() => handleDecision(item.id, 'APPROVED')}
                          className="flex-1 inline-flex items-center justify-center gap-1 rounded bg-emerald-600 hover:bg-emerald-500 py-1.5 text-xs font-semibold text-white"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" /> Onayla & İlet
                        </button>
                        <button
                          onClick={() => handleDecision(item.id, 'REJECTED')}
                          className="flex-1 inline-flex items-center justify-center gap-1 rounded bg-red-600/80 hover:bg-red-500 py-1.5 text-xs font-semibold text-white"
                        >
                          <XCircle className="w-3.5 h-3.5" /> Reddet
                        </button>
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Gönderdiğim Talepler */}
      <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-white">
          <Send className="w-4 h-4 text-indigo-400" /> {t('sentIntros')} ({sent.length})
        </div>
        {sent.length === 0 ? (
          <p className="text-xs text-slate-400">Henüz bir tanıştırma talebi göndermediniz.</p>
        ) : (
          <div className="space-y-3">
            {sent.map((item) => (
              <div
                key={item.id}
                className="rounded-lg border border-slate-800 bg-slate-950 p-3 space-y-2"
              >
                <div className="flex items-center justify-between">
                  <div className="text-xs font-semibold text-white">
                    Hedef: {item.target.full_name}
                  </div>
                  <span
                    className={`text-[10px] px-2 py-0.5 rounded-full ${
                      STATUS_BADGE[item.status] || ''
                    }`}
                  >
                    {item.status}
                  </span>
                </div>
                <div className="text-[11px] text-slate-400">
                  Rota: {item.path_nodes.map((n) => n.full_name).join(' → ')}
                </div>
                {item.approvals.length > 0 && (
                  <div className="space-y-1 pt-1 border-t border-slate-800">
                    {item.approvals.map((a, idx) => (
                      <div key={idx} className="text-[11px] text-slate-300 flex items-center gap-1.5">
                        <Clock className="w-3 h-3 text-emerald-400" />
                        <span>
                          <strong>{a.approver_name}</strong>: {a.decision}
                          {a.note ? ` — "${a.note}"` : ''}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
