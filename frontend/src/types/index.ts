export type ProfileType = 'REGISTERED' | 'SHADOW';

export type RelationshipType =
  | 'FAMILY'
  | 'CLOSE_FRIEND'
  | 'FRIEND'
  | 'COLLEAGUE'
  | 'SCHOOLMATE'
  | 'ACQUAINTANCE'
  | 'FOLLOWER';

export const RELATIONSHIP_LABELS: Record<RelationshipType, string> = {
  FAMILY: 'Aile Bağlantısı (95)',
  CLOSE_FRIEND: 'Çok Yakın Arkadaş (90)',
  FRIEND: 'Arkadaş (75)',
  COLLEAGUE: 'İş Arkadaşı (70)',
  SCHOOLMATE: 'Okul Arkadaşı (65)',
  ACQUAINTANCE: 'Tanıdık (40)',
  FOLLOWER: 'Sosyal Takipçi (20)',
};

export interface Profile {
  id: string;
  full_name: string;
  email?: string | null;
  profile_type: ProfileType;
  is_verified: boolean;
  is_admin?: boolean;
  is_hidden: boolean;
  verification_badges: string[];
  avatar_url?: string | null;
  social_handles: Record<string, string>;
  languages?: string[];
  city?: string | null;
  country?: string | null;
  sector?: string | null;
  company?: string | null;
  job_title?: string | null;
  university?: string | null;
  is_notable: boolean;
  allow_path_visibility: boolean;
  allow_intro_requests: boolean;
  is_masked?: boolean;
  is_fuzzy_match?: boolean;
  match_score?: number | null;
}

export interface NetworkStats {
  direct_connections_count: number;
  countries_count: number;
  top_countries: Array<{ name: string; count: number }>;
  sectors_count: number;
  top_sectors: Array<{ name: string; count: number }>;
  notable_reach: Array<{
    id: string;
    full_name: string;
    job_title?: string | null;
    company?: string | null;
    hop_count: number;
    warmth_score: number;
  }>;
}

export interface ShadowCandidate {
  shadow_id: string;
  full_name: string;
  match_score: number;
  match_reasons: string[];
  listed_by: string[];
  city?: string | null;
  company?: string | null;
  social_handles: Record<string, string>;
}

export interface ConnectionItem {
  id: string;
  source_id: string;
  target_id: string;
  target_profile: Profile;
  platforms: string[];
  relationship_type: RelationshipType;
  base_strength: number;
  mutual_friends_count: number;
  warmth_score: number;
  notes?: string | null;
}

export interface PathEdgeDetail {
  source_id: string;
  target_id: string;
  relationship_type: string;
  platforms: string[];
  base_strength: number;
  mutual_friends_count: number;
  warmth_score: number;
}

export interface PathDetail {
  label: string;
  is_recommended_warmest: boolean;
  hop_count: number;
  total_warmth: number;
  avg_warmth: number;
  bottleneck_warmth: number;
  nodes: Profile[];
  edges: PathEdgeDetail[];
}

export interface PathSearchResponse {
  target: Profile;
  reachable: boolean;
  reason?: string | null;
  paths: PathDetail[];
}

export interface GoalSearchResult {
  target: Profile;
  best_path?: PathDetail | null;
  hop_count?: number | null;
  warmth_score?: number | null;
}

export interface IntroRequestItem {
  id: string;
  requester: Profile;
  target: Profile;
  path_nodes: Profile[];
  current_step_index: number;
  current_approver_id?: string | null;
  status: 'PENDING' | 'IN_PROGRESS' | 'APPROVED' | 'REJECTED' | 'CANCELLED';
  message: string;
  approvals: Array<{
    approver_id: string;
    approver_name: string;
    decision: string;
    note?: string | null;
    timestamp: string;
  }>;
  created_at: string;
  updated_at: string;
}

export interface GraphSnapshot {
  compact?: boolean;
  degree_mode?: boolean;
  total_profiles?: number;
  total_connections?: number;
  total_clusters?: number;
  colors?: string[];
  locations?: Array<[string, string, string]>;
  packed_nodes?: Array<[string, string, number, number, number, number]>;
  location_arcs?: Array<[number, number, number, number, number]>;
  nodes: Array<{
    id: string;
    full_name: string;
    profile_type: ProfileType;
    avatar_url?: string | null;
    job_title?: string | null;
    company?: string | null;
    city?: string | null;
    country?: string | null;
    map_city?: string | null;
    map_country?: string | null;
    location_source?: 'explicit' | 'network' | 'language' | 'unlocated';
    languages?: string[];
    sector?: string | null;
    is_notable: boolean;
    is_verified: boolean;
    degree: number;
    cluster_id?: number;
    cluster_color?: string;
    is_self: boolean;
    is_own_network?: boolean;
    is_masked?: boolean;
    connection_degree?: number | null;
  }>;
  edges: Array<{
    source: string;
    target: string;
    relationship_type: string;
    platforms: string[];
    warmth_score: number;
    mutual_friends_count: number;
    cluster_id?: number;
    cluster_color?: string;
    is_own_network?: boolean;
    connection_degree?: number | null;
  }>;
}
