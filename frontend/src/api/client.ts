const API_ORIGIN = (
  import.meta.env.VITE_API_URL ||
  import.meta.env.VITE_API_BASE_URL ||
  ''
).replace(/\/+$/, '');
export const API_BASE = `${API_ORIGIN}/api/v1`;

function getToken(): string | null {
  return localStorage.getItem('baglanti_token');
}

export function setToken(token: string | null) {
  if (token) {
    localStorage.setItem('baglanti_token', token);
  } else {
    localStorage.removeItem('baglanti_token');
  }
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string> | undefined),
  };
  if (!(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      ...options,
      headers,
    });
  } catch {
    throw new ApiError(
      'Sunucuya ulaşılamıyor. Backend servisinin çalıştığından emin olun.',
      0
    );
  }

  if (!res.ok) {
    let detail: string | null = null;
    try {
      const err = await res.json();
      if (err && typeof err.detail === 'string') {
        detail = err.detail;
      }
    } catch {
      // Boş gövde veya HTML/düz metin proxy hatası (ör. backend kapalıyken 500/502/503)
    }
    if (!detail && [500, 502, 503, 504].includes(res.status)) {
      detail = 'Sunucuya ulaşılamıyor (Backend servisi çalışmıyor veya yeniden başlıyor olabilir).';
    }
    throw new ApiError(detail || `HTTP ${res.status}`, res.status);
  }
  return res.json();
}

export const api = {
  login: (email: string, password: string) =>
    request<{ access_token: string; user: any }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),

  registerPreview: (payload: any) =>
    request<{ requires_claim_decision: boolean; candidates: any[] }>('/auth/register/preview', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  register: (payload: any) =>
    request<{ access_token: string; user: any }>('/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getMe: () => request<any>('/auth/me'),

  updateMe: (payload: any) =>
    request<any>('/auth/me', {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  verifyBadge: (badge: string) =>
    request<any>(`/auth/me/verify-badge/${badge}`, { method: 'POST' }),

  deleteMe: () => request<any>('/auth/me', { method: 'DELETE' }),

  publicOptOut: (payload: { full_name: string; social_handle?: string; email?: string }) =>
    request<any>('/auth/public-opt-out', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  blockUser: (targetId: string) =>
    request<any>(`/auth/block/${targetId}`, { method: 'POST' }),

  reportUser: (targetId: string, reason: string) =>
    request<any>(`/auth/report/${targetId}`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),

  getStats: () => request<any>('/graph/stats'),

  getEgoGraph: (depth = 2) => request<any>(`/graph/ego?depth=${depth}`),
  getMemberGlobalMap: () => request<any>('/graph/global-map?compact=true'),

  searchProfiles: (q: string) =>
    request<any[]>(`/graph/profiles?q=${encodeURIComponent(q)}`),

  findPaths: (targetId: string) => request<any>(`/graph/paths/${targetId}`),

  goalSearch: (params: Record<string, string>) => {
    const qs = new URLSearchParams(
      Object.entries(params).filter(([, v]) => v && v.trim() !== '')
    ).toString();
    return request<any[]>(`/graph/goal-search?${qs}`);
  },

  listConnections: () => request<any[]>('/connections'),

  addManualConnection: (payload: any) =>
    request<any>('/connections/manual', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  bulkLabel: (connectionIds: string[], relationshipType: string) =>
    request<any>('/connections/bulk-label', {
      method: 'POST',
      body: JSON.stringify({ connection_ids: connectionIds, relationship_type: relationshipType }),
    }),

  importFile: (platform: string, defaultRelationship: string, file: File) => {
    const fd = new FormData();
    fd.append('platform', platform);
    fd.append('default_relationship', defaultRelationship);
    fd.append('file', file);
    return request<any>('/connections/import', {
      method: 'POST',
      body: fd,
    });
  },

  listConnectors: () => request<any[]>('/connections/connectors'),

  connectMockOAuth: (platform: string, handle: string, sharedScopes: string[]) =>
    request<any>('/connections/connectors/mock-oauth', {
      method: 'POST',
      body: JSON.stringify({ platform, handle, shared_scopes: sharedScopes }),
    }),

  getSyncToken: () =>
    request<{ sync_token: string; user_name: string; expires_in_days: number }>(
      '/social-sync/token'
    ),

  downloadSyncExtension: async () => {
    const token = getToken();
    const serverUrl = encodeURIComponent(window.location.origin);
    const res = await fetch(`${API_BASE}/social-sync/extension.zip?server_url=${serverUrl}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) {
      throw new Error('Senkronizasyon eklentisi indirilemedi.');
    }
    const blob = await res.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'howconnect-social-sync-extension.zip';
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);
  },

  directSocialSync: (payload: {
    platform: 'bluesky' | 'github' | 'mastodon';
    handle: string;
    default_relationship: string;
    max_connections?: number;
    consent_confirmed: boolean;
  }) =>
    request<any>('/social-sync/direct', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  listSyncJobs: () => request<any[]>('/social-sync/jobs'),

  getSavedAutoSessions: () =>
    request<Record<string, boolean>>('/social-sync/auto/saved-sessions'),

  deleteSavedAutoSession: (platform: string) =>
    request<{ platform: string; deleted: boolean }>(
      `/social-sync/auto/saved-sessions/${platform}`,
      { method: 'DELETE' }
    ),

  startAutoSyncSession: (payload: {
    platform: 'linkedin' | 'instagram' | 'x' | 'facebook';
    remember_session?: boolean;
    max_connections?: number;
    consent_confirmed: boolean;
    mobile?: boolean;
  }) =>
    request<any>('/social-sync/auto/sessions', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getAutoSyncStatus: (sessionId: string) =>
    request<any>(`/social-sync/auto/sessions/${sessionId}/status`),

  fetchAutoSyncFrameBlobUrl: async (sessionId: string): Promise<string | null> => {
    const token = getToken();
    const res = await fetch(`${API_BASE}/social-sync/auto/sessions/${sessionId}/frame`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      cache: 'no-store',
    });
    if (res.status === 204 || !res.ok) return null;
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  },

  sendAutoSyncInput: (
    sessionId: string,
    payload: {
      type: 'click' | 'type' | 'key' | 'scroll';
      x?: number;
      y?: number;
      text?: string;
      key?: string;
      deltaY?: number;
    }
  ) =>
    request<{ ok: boolean }>(`/social-sync/auto/sessions/${sessionId}/input`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  confirmAutoSyncLogin: (sessionId: string) =>
    request<any>(`/social-sync/auto/sessions/${sessionId}/confirm-login`, {
      method: 'POST',
    }),

  sendAutoSyncCredentials: (sessionId: string, identifier: string, password: string) =>
    request<{ ok: boolean; message: string }>(
      `/social-sync/auto/sessions/${sessionId}/credentials`,
      {
        method: 'POST',
        body: JSON.stringify({ identifier, password }),
      }
    ),

  cancelAutoSyncSession: (sessionId: string) =>
    request<{ cancelled: boolean }>(`/social-sync/auto/sessions/${sessionId}`, {
      method: 'DELETE',
    }),

  startSocialAuth: (payload: {
    platform: 'linkedin' | 'instagram' | 'x' | 'facebook';
    remember_session?: boolean;
    consent_confirmed: boolean;
    mobile?: boolean;
  }) =>
    request<any>('/auth/social/start', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getSocialAuthStatus: (sessionId: string) =>
    request<any>(`/auth/social/sessions/${sessionId}/status`),

  fetchSocialAuthFrameBlobUrl: async (sessionId: string): Promise<string | null> => {
    const res = await fetch(`${API_BASE}/auth/social/sessions/${sessionId}/frame`, {
      cache: 'no-store',
    });
    if (res.status === 204 || !res.ok) return null;
    const blob = await res.blob();
    return URL.createObjectURL(blob);
  },

  sendSocialAuthInput: (
    sessionId: string,
    payload: {
      type: 'click' | 'type' | 'key' | 'scroll';
      x?: number;
      y?: number;
      text?: string;
      key?: string;
      deltaY?: number;
    }
  ) =>
    request<{ ok: boolean }>(`/auth/social/sessions/${sessionId}/input`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  confirmSocialAuthLogin: (sessionId: string) =>
    request<any>(`/auth/social/sessions/${sessionId}/confirm-login`, {
      method: 'POST',
    }),

  sendSocialAuthCredentials: (sessionId: string, identifier: string, password: string) =>
    request<{ ok: boolean; message: string }>(
      `/auth/social/sessions/${sessionId}/credentials`,
      {
        method: 'POST',
        body: JSON.stringify({ identifier, password }),
      }
    ),

  cancelSocialAuthSession: (sessionId: string) =>
    request<{ cancelled: boolean }>(`/auth/social/sessions/${sessionId}`, {
      method: 'DELETE',
    }),

  submitSocialMergeDecision: (
    sessionId: string,
    payload: { action: 'merge' | 'create_new'; target_user_id?: string }
  ) =>
    request<any>(`/auth/social/sessions/${sessionId}/merge-decision`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  createIntro: (targetId: string, pathNodeIds: string[], message: string) =>
    request<any>('/intros', {
      method: 'POST',
      body: JSON.stringify({ target_id: targetId, path_node_ids: pathNodeIds, message }),
    }),

  listInboxIntros: () => request<any[]>('/intros/inbox'),
  listSentIntros: () => request<any[]>('/intros/sent'),

  decideIntro: (introId: string, decision: 'APPROVED' | 'REJECTED', note?: string) =>
    request<any>(`/intros/${introId}/decide`, {
      method: 'POST',
      body: JSON.stringify({ decision, note }),
    }),

  getAdminOverview: () => request<any>('/admin/overview'),

  getSiteAnalytics: (granularity: 'hourly' | 'daily' | 'weekly' | 'monthly' | 'yearly') =>
    request<any>(`/admin/analytics?granularity=${granularity}`),

  toggleMemberVerify: (userId: string) =>
    request<any>(`/admin/members/${userId}/toggle-verify`, { method: 'POST' }),

  listAdminIndexedProfiles: (params: {
    q?: string;
    profile_type?: 'ALL' | 'REGISTERED' | 'SHADOW';
    country?: string;
    platform?: string;
    owner_id?: string;
    has_location?: boolean;
    sort?: 'newest' | 'connections_desc' | 'name_asc';
    page?: number;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.q) qs.set('q', params.q);
    if (params.profile_type) qs.set('profile_type', params.profile_type);
    if (params.country) qs.set('country', params.country);
    if (params.platform) qs.set('platform', params.platform);
    if (params.owner_id) qs.set('owner_id', params.owner_id);
    if (params.has_location) qs.set('has_location', 'true');
    if (params.sort) qs.set('sort', params.sort);
    if (params.page) qs.set('page', String(params.page));
    if (params.limit) qs.set('limit', String(params.limit));
    return request<any>(`/admin/indexed-profiles?${qs.toString()}`);
  },

  listAdminIndexedConnections: (params: {
    q?: string;
    platform?: string;
    relationship_type?: string;
    page?: number;
    limit?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params.q) qs.set('q', params.q);
    if (params.platform) qs.set('platform', params.platform);
    if (params.relationship_type) qs.set('relationship_type', params.relationship_type);
    if (params.page) qs.set('page', String(params.page));
    if (params.limit) qs.set('limit', String(params.limit));
    return request<any>(`/admin/indexed-connections?${qs.toString()}`);
  },

  inspectAdminProfile: (profileId: string) =>
    request<any>(`/admin/indexed-profiles/${profileId}`),

  updateAdminProfile: (profileId: string, payload: any) =>
    request<any>(`/admin/indexed-profiles/${profileId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  mergeAdminProfiles: (primaryId: string, secondaryId: string) =>
    request<any>('/admin/merge-profiles', {
      method: 'POST',
      body: JSON.stringify({ primary_id: primaryId, secondary_id: secondaryId }),
    }),

  deleteAdminProfile: (profileId: string) =>
    request<any>(`/admin/indexed-profiles/${profileId}`, { method: 'DELETE' }),

  getAdminGlobalMap: (refresh = false) =>
    request<any>(`/admin/global-map?compact=true${refresh ? '&refresh=true' : ''}`),

  getAdminGlobalNetwork: (clusterId?: number | null, maxNodes = 220) => {
    const qs = new URLSearchParams({ max_nodes: String(maxNodes) });
    if (clusterId !== undefined && clusterId !== null) {
      qs.set('cluster_id', String(clusterId));
    }
    return request<any>(`/admin/global-network?${qs.toString()}`);
  },

  getAdminSchedulerStatus: () => request<any>('/admin/scheduler-status'),

  runAdminSchedulerNow: () =>
    request<any>('/admin/scheduler-run-now', { method: 'POST' }),

  getAdminDiscoveryStatus: () => request<any>('/admin/discovery-status'),

  syncAllMyAccounts: () => request<any>('/social-sync/auto/sync-all', { method: 'POST' }),

  getAutoAccountHealth: () => request<any>('/social-sync/auto/account-health'),

  updateAdminSchedulerConfig: (payload: { enabled?: boolean; interval_minutes?: number }) =>
    request<any>('/admin/scheduler-config', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  updateAdminDiscoveryConfig: (payload: {
    enabled?: boolean;
    interval_minutes?: number;
    max_profiles_per_platform?: number;
    auto_merge_enabled?: boolean;
    platforms_enabled?: string[];
    seed_handles?: Record<string, string[]>;
    search_queries?: string[];
  }) =>
    request<any>('/admin/discovery-config', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  runAdminDiscoveryNow: (payload?: {
    platforms?: string[];
    seed_handles?: Record<string, string[]>;
    max_profiles_per_platform?: number;
    search_query?: string;
  }) =>
    request<any>('/admin/discovery-run-now', {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    }),

  stopAdminDiscovery: () =>
    request<any>('/admin/discovery-stop', { method: 'POST' }),

  addAdminDiscoveryQueue: (payload: {
    queries?: string[];
    seed_handles?: Record<string, string[]>;
  }) =>
    request<any>('/admin/discovery-queue', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  runAdminAutoMerge: () =>
    request<{ merged_count: number; merges: any[] }>('/admin/auto-merge', {
      method: 'POST',
    }),

  sendSearchReportEmail: (payload: {
    target_id?: string;
    search_title?: string;
    recipient_email?: string;
    paths?: any[];
  }) =>
    request<any>('/reports/search-email', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};
