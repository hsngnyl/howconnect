import React, { createContext, useContext, useEffect, useState } from 'react';
import { API_BASE } from '../api/client';
import { Globe } from 'lucide-react';
import { TRANSLATIONS_PART1 } from './translations_part1';
import { TRANSLATIONS_PART2 } from './translations_part2';
import {
  SUPPORTED_LANGUAGES,
  type LanguageCode,
  type TranslationKey,
  type TranslationMap,
} from './types';

const ALL_TRANSLATIONS: Record<LanguageCode, TranslationMap> = {
  ...TRANSLATIONS_PART1,
  ...TRANSLATIONS_PART2,
};

interface I18nContextValue {
  lang: LanguageCode;
  setLang: (code: LanguageCode) => void;
  t: (key: TranslationKey) => string;
  officialLanguages: LanguageCode[];
  showMultiLangBanner: boolean;
  dismissMultiLangBanner: () => void;
}

const I18nContext = createContext<I18nContextValue | null>(null);

const STORAGE_KEY = 'howconnect_lang';

export const I18nProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [lang, setLangState] = useState<LanguageCode>(() => {
    const saved = localStorage.getItem(STORAGE_KEY) as LanguageCode | null;
    if (saved && ALL_TRANSLATIONS[saved]) return saved;
    const nav = (navigator.language || 'en').split('-')[0] as LanguageCode;
    return ALL_TRANSLATIONS[nav] ? nav : 'en';
  });

  const [officialLanguages, setOfficialLanguages] = useState<LanguageCode[]>([]);
  const [showMultiLangBanner, setShowMultiLangBanner] = useState(false);

  useEffect(() => {
    const meta = SUPPORTED_LANGUAGES.find((l) => l.code === lang);
    document.documentElement.lang = lang;
    document.documentElement.dir = meta?.dir || 'ltr';
  }, [lang]);

  useEffect(() => {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved) return; // Kullanıcı zaten tercih yaptıysa otomatik değiştirme

    fetch(`${API_BASE}/i18n/detect`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!data) return;
        const def = data.default_language as LanguageCode;
        if (def && ALL_TRANSLATIONS[def]) {
          setLangState(def);
        }
        if (data.has_multiple_official_languages && Array.isArray(data.official_languages)) {
          const valid = data.official_languages.filter((c: string) =>
            Boolean(ALL_TRANSLATIONS[c as LanguageCode])
          ) as LanguageCode[];
          if (valid.length > 1) {
            setOfficialLanguages(valid);
            setShowMultiLangBanner(true);
          }
        }
      })
      .catch(() => {});
  }, []);

  const setLang = (code: LanguageCode) => {
    localStorage.setItem(STORAGE_KEY, code);
    setLangState(code);
    setShowMultiLangBanner(false);
  };

  const t = (key: TranslationKey): string => {
    return ALL_TRANSLATIONS[lang]?.[key] || ALL_TRANSLATIONS.en[key] || key;
  };

  return (
    <I18nContext.Provider
      value={{
        lang,
        setLang,
        t,
        officialLanguages,
        showMultiLangBanner,
        dismissMultiLangBanner: () => setShowMultiLangBanner(false),
      }}
    >
      {children}
    </I18nContext.Provider>
  );
};

export function useI18n(): I18nContextValue {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error('useI18n must be used inside I18nProvider');
  return ctx;
}

export const LanguageSwitcher: React.FC = () => {
  const { lang, setLang, t } = useI18n();
  return (
    <div className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-200">
      <Globe className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
      <select
        aria-label={t('selectLanguage')}
        value={lang}
        onChange={(e) => setLang(e.target.value as LanguageCode)}
        className="bg-transparent text-xs text-slate-100 focus:outline-none cursor-pointer"
      >
        {SUPPORTED_LANGUAGES.map((l) => (
          <option key={l.code} value={l.code} className="bg-slate-900 text-slate-100">
            {l.nativeName} ({l.code.toUpperCase()})
          </option>
        ))}
      </select>
    </div>
  );
};

export const MultiLangBanner: React.FC = () => {
  const { showMultiLangBanner, officialLanguages, setLang, dismissMultiLangBanner, t } = useI18n();
  if (!showMultiLangBanner || officialLanguages.length < 2) return null;

  return (
    <div className="bg-indigo-950/90 border-b border-indigo-500/40 px-4 py-2 text-xs text-indigo-100 flex flex-wrap items-center justify-center gap-3">
      <span>{t('multiLangPrompt')}</span>
      <div className="flex flex-wrap gap-1.5">
        {officialLanguages.map((code) => {
          const meta = SUPPORTED_LANGUAGES.find((l) => l.code === code);
          return (
            <button
              key={code}
              onClick={() => setLang(code)}
              className="rounded-md bg-indigo-600 hover:bg-indigo-500 px-2.5 py-1 font-semibold text-white"
            >
              {meta?.nativeName || code}
            </button>
          );
        })}
      </div>
      <button onClick={dismissMultiLangBanner} className="text-indigo-300 hover:text-white ml-2">
        ✕
      </button>
    </div>
  );
};
