from pydantic import BaseModel
from datetime import datetime
from typing import Optional, List

class FileMetadataResponse(BaseModel):
    id: str
    bucket: str
    key: str
    size: int
    etag: Optional[str] = None
    storage_class: str
    last_modified: datetime
    chunk_hash: Optional[str] = None
    content_hash: Optional[str] = None
    exact_duplicate_group: Optional[str] = None
    near_duplicate_group: Optional[str] = None
    staleness_score: float
    is_stale: bool
    pii_tags: Optional[str] = None
    classification: str

    class Config:
        from_attributes = True

class DORSSummaryResponse(BaseModel):
    total_files: int
    total_bytes: int
    obsolete_files: int
    obsolete_bytes: int
    redundant_files: int
    redundant_bytes: int
    exact_duplicate_groups: int
    near_duplicate_groups: int
    potential_savings_bytes: int

class RemediationRecommendation(BaseModel):
    id: str
    category: str  # e.g., "Exact Duplicate", "Stale / Obsolete", "Fuzzy / Redundant"
    description: str
    impact_bytes: int
    impact_files_count: int
    severity: str  # "HIGH", "MEDIUM", "LOW"
    remediation_suggestion: str
