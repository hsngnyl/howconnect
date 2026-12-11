from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, EmailStr, Field

from app.models.entities import IntroStatus, ProfileType, RelationshipType


class SocialHandles(BaseModel):
    linkedin: Optional[str] = None
    instagram: Optional[str] = None
    facebook: Optional[str] = None
    x: Optional[str] = None
    bluesky: Optional[str] = None
    github: Optional[str] = None
    mastodon: Optional[str] = None


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=200)
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=100)
    city: Optional[str] = None
    country: Optional[str] = None
    sector: Optional[str] = None
    company: Optional[str] = None
    job_title: Optional[str] = None
    university: Optional[str] = None
    social_handles: SocialHandles
    consent_graph_processing: bool
    consent_real_name_policy: bool
    claim_shadow_id: Optional[str] = None


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=2, max_length=255)
    password: str


class ShadowCandidate(BaseModel):
    shadow_id: str
    full_name: str
    match_score: float
    match_reasons: list[str]
    listed_by: list[str]
    city: Optional[str] = None
    company: Optional[str] = None
    social_handles: dict[str, Any] = Field(default_factory=dict)


class RegisterPreviewResponse(BaseModel):
    requires_claim_decision: bool
    candidates: list[ShadowCandidate]


class ProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    email: Optional[EmailStr] = None
    city: Optional[str] = None
    country: Optional[str] = None
    languages: Optional[list[str]] = None
    sector: Optional[str] = None
    company: Optional[str] = None
    job_title: Optional[str] = None
    university: Optional[str] = None
    social_handles: Optional[SocialHandles] = None
    allow_path_visibility: Optional[bool] = None
    allow_intro_requests: Optional[bool] = None
    is_hidden: Optional[bool] = None


class ProfileOut(BaseModel):
    id: str
    full_name: str
    username: Optional[str] = None
    email: Optional[str] = None
    profile_type: ProfileType
    is_verified: bool
    is_admin: bool = False
    is_hidden: bool
    verification_badges: list[str] = Field(default_factory=list)
    avatar_url: Optional[str] = None
    social_handles: dict[str, Any] = Field(default_factory=dict)
    languages: list[str] = Field(default_factory=list)
    city: Optional[str] = None
    country: Optional[str] = None
    sector: Optional[str] = None
    company: Optional[str] = None
    job_title: Optional[str] = None
    university: Optional[str] = None
    is_notable: bool = False
    allow_path_visibility: bool = True
    allow_intro_requests: bool = True
    blocked_user_ids: list[str] = Field(default_factory=list)
    is_masked: bool = False
    is_fuzzy_match: bool = False
    match_score: Optional[float] = None

    class Config:
        from_attributes = True


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: ProfileOut


class ManualConnectionCreate(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=200)
    email: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    sector: Optional[str] = None
    company: Optional[str] = None
    job_title: Optional[str] = None
    university: Optional[str] = None
    social_handles: Optional[SocialHandles] = None
    platforms: list[str] = Field(default_factory=lambda: ["manual"])
    relationship_type: RelationshipType = RelationshipType.ACQUAINTANCE
    notes: Optional[str] = None


class BulkLabelRequest(BaseModel):
    connection_ids: list[str]
    relationship_type: RelationshipType


class ConnectionOut(BaseModel):
    id: str
    source_id: str
    target_id: str
    target_profile: ProfileOut
    platforms: list[str]
    relationship_type: RelationshipType
    base_strength: int
    mutual_friends_count: int = 0
    warmth_score: float = 0.0
    notes: Optional[str] = None


class PathEdgeDetail(BaseModel):
    source_id: str
    target_id: str
    relationship_type: str
    platforms: list[str]
    base_strength: int
    mutual_friends_count: int
    warmth_score: float


class PathDetail(BaseModel):
    label: str
    is_recommended_warmest: bool = False
    hop_count: int
    total_warmth: float
    avg_warmth: float
    bottleneck_warmth: float
    nodes: list[ProfileOut]
    edges: list[PathEdgeDetail]


class PathSearchResponse(BaseModel):
    target: ProfileOut
    reachable: bool
    reason: Optional[str] = None
    paths: list[PathDetail] = Field(default_factory=list)


class GoalSearchResultItem(BaseModel):
    target: ProfileOut
    best_path: Optional[PathDetail] = None
    hop_count: Optional[int] = None
    warmth_score: Optional[float] = None


class IntroRequestCreate(BaseModel):
    target_id: str
    path_node_ids: list[str]
    message: str = Field(..., min_length=5, max_length=1500)


class IntroDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(APPROVED|REJECTED)$")
    note: Optional[str] = None


class IntroRequestOut(BaseModel):
    id: str
    requester: ProfileOut
    target: ProfileOut
    path_nodes: list[ProfileOut]
    current_step_index: int
    current_approver_id: Optional[str] = None
    status: IntroStatus
    message: str
    approvals: list[dict[str, Any]]
    created_at: datetime
    updated_at: datetime


class GraphNodeVis(BaseModel):
    id: str
    full_name: str
    profile_type: ProfileType
    avatar_url: Optional[str] = None
    job_title: Optional[str] = None
    company: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    languages: list[str] = Field(default_factory=list)
    sector: Optional[str] = None
    is_notable: bool = False
    is_verified: bool = False
    degree: int = 0
    is_self: bool = False
    is_own_network: bool = True
    is_masked: bool = False
    connection_degree: Optional[int] = None


class GraphEdgeVis(BaseModel):
    source: str
    target: str
    relationship_type: str
    platforms: list[str]
    warmth_score: float
    mutual_friends_count: int
    is_own_network: bool = True
    connection_degree: Optional[int] = None


class GraphSnapshot(BaseModel):
    degree_mode: bool = False
    total_profiles: Optional[int] = None
    total_connections: Optional[int] = None
    nodes: list[GraphNodeVis]
    edges: list[GraphEdgeVis]


class MockOAuthConnectRequest(BaseModel):
    platform: str = Field(..., pattern="^(linkedin|instagram|facebook|x)$")
    handle: str = Field(..., min_length=2, max_length=200)
    shared_scopes: list[str] = Field(default_factory=lambda: ["connections", "basic_profile"])


class DirectSocialSyncRequest(BaseModel):
    platform: str = Field(..., pattern="^(bluesky|github|mastodon)$")
    handle: str = Field(..., min_length=2, max_length=200)
    default_relationship: RelationshipType = RelationshipType.FRIEND
    max_connections: int = Field(default=100, ge=1, le=500)
    consent_confirmed: bool = True


class SyncContactItem(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=200)
    handle: Optional[str] = None
    profile_url: Optional[str] = None
    avatar_url: Optional[str] = None
    email: Optional[str] = None
    company: Optional[str] = None
    job_title: Optional[str] = None
    city: Optional[str] = None
    country: Optional[str] = None
    languages: list[str] = Field(default_factory=list)
    sector: Optional[str] = None
    relationship_type: Optional[RelationshipType] = None


class SocialSyncIngestRequest(BaseModel):
    platform: str = Field(..., pattern="^(linkedin|instagram|facebook|x|bluesky|github|mastodon)$")
    account_handle: Optional[str] = None
    job_id: Optional[str] = None
    is_final_batch: bool = True
    default_relationship: RelationshipType = RelationshipType.ACQUAINTANCE
    consent_confirmed: bool = True
    contacts: list[SyncContactItem] = Field(default_factory=list)


class SyncJobOut(BaseModel):
    id: str
    platform: str
    method: str
    handle: Optional[str] = None
    status: str
    total_fetched: int
    created_shadows: int
    matched_existing: int
    error_message: Optional[str] = None
    started_at: datetime
    finished_at: Optional[datetime] = None

    class Config:
        from_attributes = True
