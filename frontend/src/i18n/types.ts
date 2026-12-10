export type LanguageCode =
  | 'en'
  | 'zh'
  | 'hi'
  | 'es'
  | 'fr'
  | 'ar'
  | 'bn'
  | 'pt'
  | 'ru'
  | 'ur'
  | 'id'
  | 'de'
  | 'ja'
  | 'tr'
  | 'ko'
  | 'vi'
  | 'it'
  | 'th'
  | 'pl'
  | 'nl'
  | 'fa';

export interface LanguageMeta {
  code: LanguageCode;
  name: string;
  nativeName: string;
  dir: 'ltr' | 'rtl';
}

export const SUPPORTED_LANGUAGES: LanguageMeta[] = [
  { code: 'en', name: 'English', nativeName: 'English', dir: 'ltr' },
  { code: 'zh', name: 'Chinese', nativeName: '中文', dir: 'ltr' },
  { code: 'hi', name: 'Hindi', nativeName: 'हिन्दी', dir: 'ltr' },
  { code: 'es', name: 'Spanish', nativeName: 'Español', dir: 'ltr' },
  { code: 'fr', name: 'French', nativeName: 'Français', dir: 'ltr' },
  { code: 'ar', name: 'Arabic', nativeName: 'العربية', dir: 'rtl' },
  { code: 'bn', name: 'Bengali', nativeName: 'বাংলা', dir: 'ltr' },
  { code: 'pt', name: 'Portuguese', nativeName: 'Português', dir: 'ltr' },
  { code: 'ru', name: 'Russian', nativeName: 'Русский', dir: 'ltr' },
  { code: 'ur', name: 'Urdu', nativeName: 'اردو', dir: 'rtl' },
  { code: 'id', name: 'Indonesian', nativeName: 'Bahasa Indonesia', dir: 'ltr' },
  { code: 'de', name: 'German', nativeName: 'Deutsch', dir: 'ltr' },
  { code: 'ja', name: 'Japanese', nativeName: '日本語', dir: 'ltr' },
  { code: 'tr', name: 'Turkish', nativeName: 'Türkçe', dir: 'ltr' },
  { code: 'ko', name: 'Korean', nativeName: '한국어', dir: 'ltr' },
  { code: 'vi', name: 'Vietnamese', nativeName: 'Tiếng Việt', dir: 'ltr' },
  { code: 'it', name: 'Italian', nativeName: 'Italiano', dir: 'ltr' },
  { code: 'th', name: 'Thai', nativeName: 'ไทย', dir: 'ltr' },
  { code: 'pl', name: 'Polish', nativeName: 'Polski', dir: 'ltr' },
  { code: 'nl', name: 'Dutch', nativeName: 'Nederlands', dir: 'ltr' },
  { code: 'fa', name: 'Persian', nativeName: 'فارسی', dir: 'rtl' },
];

export type TranslationKey =
  | 'appName'
  | 'appSubtitle'
  | 'login'
  | 'registerRealName'
  | 'email'
  | 'password'
  | 'signIn'
  | 'signingIn'
  | 'demoAccountsTitle'
  | 'fullName'
  | 'city'
  | 'country'
  | 'company'
  | 'jobTitle'
  | 'sector'
  | 'university'
  | 'socialAccountsHint'
  | 'consentGraph'
  | 'consentRealName'
  | 'continueCheckMatch'
  | 'isThisYouTitle'
  | 'isThisYouDesc'
  | 'yesThatsMe'
  | 'noCreateNew'
  | 'optOutLink'
  | 'optOutTitle'
  | 'optOutButton'
  | 'tabExplore'
  | 'tabConnections'
  | 'tabIntros'
  | 'tabAdmin'
  | 'tabAnalytics'
  | 'privacyBadges'
  | 'logout'
  | 'loading'
  | 'directConnections'
  | 'countryDistribution'
  | 'sectorDiversity'
  | 'notableReach'
  | 'findPathByPerson'
  | 'searchByGoal'
  | 'searchPlaceholder'
  | 'searchBtn'
  | 'viewPaths'
  | 'pathsFor'
  | 'emailReportBtn'
  | 'blockBtn'
  | 'reportBtn'
  | 'startWarmIntro'
  | 'steps'
  | 'avgWarmth'
  | 'bridgeLabel'
  | 'sendRequest'
  | 'cancel'
  | 'addManualConn'
  | 'saveConn'
  | 'importFileTitle'
  | 'downloadTemplate'
  | 'parseAndImport'
  | 'myConnections'
  | 'bulkLabelBtn'
  | 'platformConnectors'
  | 'incomingIntros'
  | 'sentIntros'
  | 'approveForward'
  | 'reject'
  | 'privacySettingsTitle'
  | 'allowPathVisibility'
  | 'allowIntroRequests'
  | 'hideFromMap'
  | 'deleteAccount'
  | 'saveSettings'
  | 'close'
  | 'adminPanelTitle'
  | 'analyticsTitle'
  | 'hourly'
  | 'daily'
  | 'weekly'
  | 'monthly'
  | 'yearly'
  | 'multiLangPrompt'
  | 'selectLanguage';

export type TranslationMap = Record<TranslationKey, string>;
