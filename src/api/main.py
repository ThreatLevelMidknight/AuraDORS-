from fastapi import FastAPI, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from src.database import get_db, init_db, FileMetadataModel
from src.api.schemas import FileMetadataResponse, DORSSummaryResponse, RemediationRecommendation
from src.collector.s3_inventory import S3InventoryLoader
from src.analyzer.exact_duplicates import ExactDuplicateDetector
from src.analyzer.near_duplicates import MinHashLSHDetector
from src.analyzer.semantic import SemanticSimilarityEngine
from src.analyzer.heuristics import HeuristicScorer
import uuid
from typing import List

app = FastAPI(
    title="AuraDORS Control Plane",
    description="Observational duplicate, obsolete, redundant, and stale data intelligence engine for S3 object storage",
    version="1.0.0"
)

@app.on_event("startup")
def startup_event():
    # Automatically initialize tables in the target database catalog
    init_db()

@app.post("/api/v1/catalog/seed", tags=["Ingestion"])
def seed_mock_data(db: Session = Depends(get_db)):
    """
    Seeds the PostgreSQL metadata catalog with high-fidelity, simulated S3 storage files
    representing a petabyte-scale environment across multiple buckets.
    """
    added = S3InventoryLoader.seed_mock_s3_data(db)
    return {"status": "SUCCESS", "message": f"Seeded {added} files into the S3 metadata catalog."}

@app.post("/api/v1/analysis/run-all", tags=["Analysis"])
def run_all_analysis(db: Session = Depends(get_db)):
    """
    Runs the full sequence of analytical scanning engines:
    1. Exact duplicate detection (grouped via ETags / hashes)
    2. Fuzzy LSH text near-duplicate detection
    3. CPU-efficient Local Sentence-Transformers semantic grouping
    4. Multi-variable fallback heuristics obsolescence scoring
    """
    # 1. Exact duplicates
    exact_res = ExactDuplicateDetector.run_detection(db)
    # 2. Near duplicates (LSH)
    near_res = MinHashLSHDetector.run_near_duplicate_matching(db)
    # 3. Semantic similarity
    semantic_res = SemanticSimilarityEngine.run_semantic_deduplication(db)
    # 4. Fallback heuristics
    heuristics_res = HeuristicScorer.run_heuristics_evaluation(db)

    return {
        "exact_duplicates": exact_res,
        "near_duplicates": near_res,
        "semantic_duplicates": semantic_res,
        "heuristics": heuristics_res
    }

@app.get("/api/v1/dashboard/summary", response_model=DORSSummaryResponse, tags=["Dashboard"])
def get_dashboard_summary(db: Session = Depends(get_db)):
    """
    Returns high-level metric summaries of the entire scanned storage footprint
    to drive reporting dashboards.
    """
    all_files = db.query(FileMetadataModel).all()
    if not all_files:
        return DORSSummaryResponse(
            total_files=0, total_bytes=0,
            obsolete_files=0, obsolete_bytes=0,
            redundant_files=0, redundant_bytes=0,
            exact_duplicate_groups=0, near_duplicate_groups=0,
            potential_savings_bytes=0
        )

    total_files = len(all_files)
    total_bytes = sum(f.size for f in all_files)

    # Obsolete files (Staleness score >= 0.75)
    obsolete_files_list = [f for f in all_files if f.is_stale]
    obsolete_files = len(obsolete_files_list)
    obsolete_bytes = sum(f.size for f in obsolete_files_list)

    # Redundant files (Duplicated exact or near-duplicates)
    redundant_files_list = [f for f in all_files if (f.exact_duplicate_group or f.near_duplicate_group or f.classification == "SEMANTIC_DUPLICATE") and not f.is_stale]
    redundant_files = len(redundant_files_list)
    redundant_bytes = sum(f.size for f in redundant_files_list)

    # Count groups
    exact_groups = len(set(f.exact_duplicate_group for f in all_files if f.exact_duplicate_group))
    near_groups = len(set(f.near_duplicate_group for f in all_files if f.near_duplicate_group))

    # Calculate potential savings: if files in a duplicate group can be pruned to a single instance,
    # we save (Group Total Size - 1 * File Size)
    exact_duplicates_by_group = {}
    for f in all_files:
        if f.exact_duplicate_group:
            exact_duplicates_by_group.setdefault(f.exact_duplicate_group, []).append(f)

    savings_bytes = 0
    for group_id, files in exact_duplicates_by_group.items():
        # Keep 1, prune the rest
        sorted_files = sorted(files, key=lambda x: x.last_modified, reverse=True)
        savings_bytes += sum(x.size for x in sorted_files[1:])

    # Also add obsolete files to savings since they are completely expendable
    savings_bytes += obsolete_bytes

    return DORSSummaryResponse(
        total_files=total_files,
        total_bytes=total_bytes,
        obsolete_files=obsolete_files,
        obsolete_bytes=obsolete_bytes,
        redundant_files=redundant_files,
        redundant_bytes=redundant_bytes,
        exact_duplicate_groups=exact_groups,
        near_duplicate_groups=near_groups,
        potential_savings_bytes=savings_bytes
    )

@app.get("/api/v1/dashboard/recommendations", response_model=List[RemediationRecommendation], tags=["Dashboard"])
def get_governance_recommendations(db: Session = Depends(get_db)):
    """
    Generates actionable, non-destructive advisory recommendations
    for corporate governance and data platform teams.
    """
    all_files = db.query(FileMetadataModel).all()
    recommendations = []

    # 1. Exact Duplicate Recommendation
    exact_duplicates_by_group = {}
    for f in all_files:
        if f.exact_duplicate_group:
            exact_duplicates_by_group.setdefault(f.exact_duplicate_group, []).append(f)

    for group_id, files in exact_duplicates_by_group.items():
        if len(files) > 1:
            representative = files[0]
            wasted = sum(f.size for f in files[1:])
            recommendations.append(RemediationRecommendation(
                id=f"rec-exact-{group_id[:8]}",
                category="Exact Duplicate Group",
                description=f"Duplicate content found across {len(files)} files matching the size of {representative.size / (1024*1024):.2f} MB.",
                impact_bytes=wasted,
                impact_files_count=len(files) - 1,
                severity="HIGH" if wasted > 1024 * 1024 * 50 else "MEDIUM",
                remediation_suggestion=f"Consolidate copies. Retain primary instance '{representative.key}' in bucket '{representative.bucket}' and advise users of matching redundant assets."
            ))

    # 2. Stale / Obsolete Recommendation
    stale_files = [f for f in all_files if f.is_stale]
    if stale_files:
        stale_bytes = sum(f.size for f in stale_files)
        recommendations.append(RemediationRecommendation(
            id=f"rec-stale-general",
            category="Obsolete Data Block",
            description=f"Discovered {len(stale_files)} obsolete or stale files which are aged or located in temporary folders.",
            impact_bytes=stale_bytes,
            impact_files_count=len(stale_files),
            severity="HIGH" if stale_bytes > 1024 * 1024 * 100 else "MEDIUM",
            remediation_suggestion="Advise bucket owners to review these files. Since these match staleness thresholds, archive to cold tier or prepare for deletion schedule."
        ))

    # 3. Semantic / Redundancy Recommendation
    semantic_files = [f for f in all_files if f.classification == "SEMANTIC_DUPLICATE"]
    if semantic_files:
        semantic_bytes = sum(f.size for f in semantic_files)
        recommendations.append(RemediationRecommendation(
            id="rec-semantic-general",
            category="Semantic Redundancy",
            description=f"Found {len(semantic_files)} files sharing similar text structures or reports written differently.",
            impact_bytes=semantic_bytes // 2, # rough estimate of redundant part
            impact_files_count=len(semantic_files) // 2,
            severity="LOW",
            remediation_suggestion="Inform data creators that multiple reports share similar text profiles. Recommend merging or standardizing templates."
        ))

    # Sort recommendations by severity/impact
    recommendations.sort(key=lambda x: x.impact_bytes, reverse=True)
    return recommendations

@app.get("/api/v1/catalog", response_model=List[FileMetadataResponse], tags=["Catalog"])
def list_catalog(classification: Optional[str] = None, db: Session = Depends(get_db)):
    """
    Exposes a searchable metadata index catalog, allowing filtering by classification categories.
    """
    query = db.query(FileMetadataModel)
    if classification:
        query = query.filter(FileMetadataModel.classification == classification.upper())
    return query.all()

from fastapi.responses import FileResponse
from src.reporter.excel_generator import ExcelReportGenerator
import os

@app.get("/api/v1/reporter/excel", tags=["Reporting"])
def download_excel_report(db: Session = Depends(get_db)):
    """
    Generates and returns the multi-sheet Excel Analytical Report (XLSX)
    packaged with multi-level tabular metadata.
    """
    try:
        report_path = "auradors_reclamation_report.xlsx"
        ExcelReportGenerator.generate_excel_report(db, report_path)
        if not os.path.exists(report_path):
            raise HTTPException(status_code=404, detail="Excel report could not be compiled.")
        return FileResponse(
            path=report_path,
            filename="auradors_reclamation_report.xlsx",
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
