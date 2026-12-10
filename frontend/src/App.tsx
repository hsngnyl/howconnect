import React, { useEffect, useState } from 'react';
import {
  BarChart3,
  Home,
  Inbox,
  LogOut,
  Network,
  Route,
  Shield,
  ShieldCheck,
  User,
  Users,
} from 'lucide-react';
import { api, ApiError, setToken } from './api/client';
import { GraphCanvas } from './components/GraphCanvas';
import { PathExplorer } from './components/PathExplorer';
import { ConnectionsManager } from './components/ConnectionsManager';
import { WarmIntroInbox } from './components/WarmIntroInbox';
import { PrivacyModal } from './components/PrivacyModal';
import { ProfileModal } from './components/ProfileModal';
import { StatsBar } from './components/StatsBar';
import { AdminPanel } from './components/AdminPanel';
import { AnalyticsPage } from './components/AnalyticsPage';
import { AuthPage } from './pages/AuthPage';
import { LandingPage } from './pages/LandingPage';
import { LanguageSwitcher, MultiLangBanner, useI18n } from './i18n/I18nContext';
import type { GraphSnapshot, PathDetail, Profile } from './types';

type ActiveTab = 'explore' | 'connections' | 'intros' | 'admin' | 'analytics';

export function App() {
  const { t } = useI18n();
  const [user, setUser] = useState<Profile | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [activeTab, setActiveTab] = useState<ActiveTab>('explore');
  const [snapshot, setSnapshot] = useState<GraphSnapshot | null>(null);
  const [highlightedPath, setHighlightedPath] = useState<PathDetail | null>(null);
  const [showPrivacy, setShowPrivacy] = useState(false);
  const [showProfile, setShowProfile] = useState(false);
  const [introRefreshKey, setIntroRefreshKey] = useState(0);
  const [isVizExpanded, setIsVizExpanded] = useState(false);
  const [adminNetworkData, setAdminNetworkData] = useState<any | null>(null);
  const [adminMapSnapshot, setAdminMapSnapshot] = useState<GraphSnapshot | null>(null);
  const [selectedAdminCluster, setSelectedAdminCluster] = useState<number | null>(null);
  const [guestView, setGuestView] = useState<'landing' | 'login' | 'register'>('landing');
  const [showHomeAfterLogin, setShowHomeAfterLogin] = useState(false);

  const loadAdminNetworks = async (clusterId: number | null = selectedAdminCluster, includeMap = false) => {
    try {
      const netRes = await api.getAdminGlobalNetwork(clusterId, 280);
      setAdminNetworkData(netRes);
      if (includeMap) {
        const mapRes = await api.getAdminGlobalMap();
        setAdminMapSnapshot(mapRes);
      }
    } catch {
      // ignore
    }
  };

  const loadGraph = async (targetUser?: Profile | null) => {
    const activeUser = targetUser ?? user;
    try {
      const data = await api.getEgoGraph(3);
      setSnapshot(data);
      if (activeUser?.is_admin) {
        await loadAdminNetworks(selectedAdminCluster);
      }
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    const token = localStorage.getItem('baglanti_token');
    if (!token) {
      setCheckingAuth(false);
      return;
    }
    api
      .getMe()
      .then((u) => {
        setUser(u);
        return loadGraph(u);
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) {
          setToken(null);
        }
      })
      .finally(() => setCheckingAuth(false));
  }, []);

  useEffect(() => {
    if (!user) return;
    let lastFetched = -1;
    let alive = true;
    let timer: number | undefined;
    const pollBackgroundJobs = async () => {
      let hasRunning = false;
      try {
        const jobs = await api.listSyncJobs();
        const total = jobs.reduce((acc: number, j: any) => acc + (j.total_fetched || 0), 0);
        hasRunning = jobs.some((j: any) => j.status === 'RUNNING');
        if (lastFetched >= 0 && total > lastFetched && alive) {
          await loadGraph();
          setIntroRefreshKey((k) => k + 1);
        }
        lastFetched = total;
      } catch {
        // yoksay
      }
      // Çalışan iş varken sık, boştayken seyrek sorgula (gereksiz istek yükünü azalt)
      if (alive) timer = window.setTimeout(pollBackgroundJobs, hasRunning ? 4000 : 30000);
    };
    pollBackgroundJobs();
    return () => {
      alive = false;
      if (timer) window.clearTimeout(timer);
    };
  }, [user?.id]);

  const handleLogout = () => {
    setToken(null);
    setUser(null);
    setSnapshot(null);
    setHighlightedPath(null);
    setAdminNetworkData(null);
    setAdminMapSnapshot(null);
    setSelectedAdminCluster(null);
  };

  if (checkingAuth) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-950 text-slate-400 text-sm">
        {t('loading')}
      </div>
    );
  }

  if (!user) {
    if (guestView === 'landing') {
      return (
        <>
          <MultiLangBanner />
          <LandingPage
            onEnterLogin={() => setGuestView('login')}
            onEnterRegister={() => setGuestView('register')}
          />
        </>
      );
    }
    return (
      <>
        <MultiLangBanner />
        <AuthPage
          initialMode={guestView === 'register' ? 'register' : 'login'}
          onBackToHome={() => setGuestView('landing')}
          onAuthenticated={(u) => {
            setUser(u);
            setShowHomeAfterLogin(false);
            loadGraph(u);
          }}
        />
      </>
    );
  }

  if (showHomeAfterLogin) {
    return (
      <>
        <MultiLangBanner />
        <LandingPage
          isAuthenticated
          userName={user.full_name}
          onEnterLogin={() => setShowHomeAfterLogin(false)}
          onEnterRegister={() => setShowHomeAfterLogin(false)}
          onReturnToApp={() => setShowHomeAfterLogin(false)}
        />
      </>
    );
  }

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 flex flex-col">
      <MultiLangBanner />
      {/* Üst Bar */}
      <header className="border-b border-slate-800 bg-slate-900/80 backdrop-blur px-6 py-3 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="h-9 w-9 rounded-lg bg-indigo-600/20 border border-indigo-500/40 flex items-center justify-center text-indigo-400">
            <Network className="w-5 h-5" />
          </div>
          <div>
            <div className="text-sm font-bold text-white">{t('appName')}</div>
            <div className="text-[11px] text-slate-400">
              {user.full_name} • {[user.job_title, user.company].filter(Boolean).join(' @ ')}
            </div>
          </div>
        </div>

        <nav className="flex flex-wrap items-center gap-1 bg-slate-950 p-1 rounded-lg border border-slate-800">
          <button
            onClick={() => setShowHomeAfterLogin(true)}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium text-slate-300 hover:text-white hover:bg-slate-800/70 transition"
          >
            <Home className="w-3.5 h-3.5 text-cyan-400" /> Anasayfa
          </button>
          <button
            onClick={() => setActiveTab('explore')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition ${
              activeTab === 'explore'
                ? 'bg-indigo-600 text-white'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <Route className="w-3.5 h-3.5" /> {t('tabExplore')}
          </button>
          <button
            onClick={() => setActiveTab('connections')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition ${
              activeTab === 'connections'
                ? 'bg-indigo-600 text-white'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <Users className="w-3.5 h-3.5" /> {t('tabConnections')}
          </button>
          <button
            onClick={() => setActiveTab('intros')}
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition ${
              activeTab === 'intros'
                ? 'bg-indigo-600 text-white'
                : 'text-slate-400 hover:text-white'
            }`}
          >
            <Inbox className="w-3.5 h-3.5" /> {t('tabIntros')}
          </button>
          {user.is_admin && (
            <>
              <button
                onClick={() => setActiveTab('admin')}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition ${
                  activeTab === 'admin'
                    ? 'bg-amber-600 text-white'
                    : 'text-amber-300 hover:text-white'
                }`}
              >
                <ShieldCheck className="w-3.5 h-3.5" /> {t('tabAdmin')}
              </button>
              <button
                onClick={() => setActiveTab('analytics')}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition ${
                  activeTab === 'analytics'
                    ? 'bg-emerald-600 text-white'
                    : 'text-emerald-300 hover:text-white'
                }`}
              >
                <BarChart3 className="w-3.5 h-3.5" /> {t('tabAnalytics')}
              </button>
            </>
          )}
        </nav>

        <div className="flex items-center gap-2">
          <LanguageSwitcher />
          <button
            onClick={() => setShowProfile(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-950/50 hover:bg-indigo-900/50 px-3 py-1.5 text-xs font-medium text-indigo-200"
          >
            <User className="w-3.5 h-3.5 text-indigo-400" /> Profilim
          </button>
          <button
            onClick={() => setShowPrivacy(true)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 hover:bg-slate-800 px-3 py-1.5 text-xs text-slate-200"
          >
            <Shield className="w-3.5 h-3.5 text-emerald-400" /> {t('privacyBadges')}
          </button>
          <button
            onClick={handleLogout}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-800 hover:bg-slate-800 px-3 py-1.5 text-xs text-slate-400 hover:text-white"
          >
            <LogOut className="w-3.5 h-3.5" /> {t('logout')}
          </button>
        </div>
      </header>

      {/* Ana İçerik */}
      <main className="flex-1 p-4 sm:p-6 max-w-[1600px] w-full mx-auto">
        {activeTab === 'explore' && (
          <div>
            {!user.is_admin && snapshot && !snapshot.edges.some((e) => e.is_own_network !== false) && (
              <div className="mb-4 rounded-xl border border-amber-500/40 bg-amber-950/30 p-4 flex flex-wrap items-center justify-between gap-3">
                <div className="text-xs text-amber-100">
                  <strong className="text-amber-300">Ağınız henüz boş:</strong> Sosyal medya
                  hesaplarınızı tek tıkla otomatik eşitleyerek bağlantılarınızı graf ağına
                  indeksleyebilirsiniz.
                </div>
                <button
                  onClick={() => setActiveTab('connections')}
                  className="rounded-lg bg-amber-600 hover:bg-amber-500 px-3.5 py-1.5 text-xs font-semibold text-white"
                >
                  Hesapları Otomatik Eşitle →
                </button>
              </div>
            )}
            <StatsBar refreshKey={introRefreshKey} />
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 h-full">
              <div
                className={
                  isVizExpanded
                    ? 'lg:col-span-12 min-h-[740px] lg:h-[78vh] order-1'
                    : 'lg:col-span-8 min-h-[620px] lg:h-[700px] lg:order-2'
                }
              >
                <GraphCanvas
                  snapshot={snapshot}
                  highlightedPath={highlightedPath}
                  isExpanded={isVizExpanded}
                  onToggleExpand={() => setIsVizExpanded((v) => !v)}
                  isAdminMode={Boolean(user.is_admin)}
                  adminNetworkData={adminNetworkData}
                  adminMapSnapshot={adminMapSnapshot}
                  selectedCluster={selectedAdminCluster}
                  onSelectCluster={(cid) => {
                    setSelectedAdminCluster(cid);
                    api
                      .getAdminGlobalNetwork(cid, 280)
                      .then((res) => setAdminNetworkData(res))
                      .catch(() => {});
                  }}
                  onRefreshAdminNetwork={() => loadAdminNetworks(selectedAdminCluster)}
                />
              </div>
              <div
                className={`${
                  isVizExpanded ? 'lg:col-span-12 order-2' : 'lg:col-span-4 lg:order-1'
                } rounded-xl border border-slate-800 bg-slate-900/60 p-4`}
              >
                <PathExplorer
                  onHighlightPath={(p) => setHighlightedPath(p)}
                  onIntroCreated={() => setIntroRefreshKey((k) => k + 1)}
                />
              </div>
            </div>
          </div>
        )}

        {activeTab === 'connections' && (
          <ConnectionsManager onGraphChanged={loadGraph} />
        )}

        {activeTab === 'intros' && (
          <WarmIntroInbox currentUser={user} refreshKey={introRefreshKey} />
        )}

        {activeTab === 'admin' && user.is_admin && <AdminPanel />}

        {activeTab === 'analytics' && user.is_admin && <AnalyticsPage />}
      </main>

      {showProfile && (
        <ProfileModal
          user={user}
          onUpdated={(u) => {
            setUser(u);
            loadGraph();
          }}
          onClose={() => setShowProfile(false)}
        />
      )}

      {showPrivacy && (
        <PrivacyModal
          user={user}
          onUpdated={(u) => {
            setUser(u);
            loadGraph();
          }}
          onAccountDeleted={() => {
            setShowPrivacy(false);
            handleLogout();
          }}
          onClose={() => setShowPrivacy(false)}
        />
      )}
    </div>
  );
}

export default App;
