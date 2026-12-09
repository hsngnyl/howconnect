import React from 'react';
import { Download, Mail, CheckCircle2 } from 'lucide-react';

interface EmailReportModalProps {
  report: {
    delivered: boolean;
    delivery_mode: string;
    mail_from: string;
    recipient: string;
    subject: string;
    message: string;
    html_body: string;
  };
  onClose: () => void;
}

export const EmailReportModal: React.FC<EmailReportModalProps> = ({ report, onClose }) => {
  const handleDownloadHtml = () => {
    const blob = new Blob([report.html_body], { type: 'text/html;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'howconnect-kopru-raporu.html';
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
      <div className="w-full max-w-3xl rounded-2xl border border-slate-800 bg-slate-900 overflow-hidden shadow-2xl flex flex-col max-h-[90vh]">
        <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between">
          <div>
            <div className="text-sm font-bold text-white flex items-center gap-2">
              <Mail className="w-4 h-4 text-emerald-400" /> {report.subject}
            </div>
            <div className="text-xs text-slate-400 mt-0.5">
              Gönderen: <strong className="text-slate-200">{report.mail_from}</strong> → Alıcı:{' '}
              <strong className="text-slate-200">{report.recipient}</strong>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handleDownloadHtml}
              className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 text-xs font-medium text-white"
            >
              <Download className="w-3.5 h-3.5" /> HTML İndir
            </button>
            <button
              onClick={onClose}
              className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300 hover:text-white"
            >
              Kapat ✕
            </button>
          </div>
        </div>

        <div className="px-5 py-2.5 bg-emerald-950/30 border-b border-emerald-500/30 text-xs text-emerald-200 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{report.message}</span>
        </div>

        <div className="flex-1 bg-slate-100 overflow-auto">
          <iframe
            title="E-posta Rapor Önizleme"
            srcDoc={report.html_body}
            className="w-full h-[520px] border-0"
          />
        </div>
      </div>
    </div>
  );
};
