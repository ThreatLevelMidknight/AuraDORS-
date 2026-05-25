import sys
import os

# Add the workspace root to Python path
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from src.database import init_db, SessionLocal
from src.collector.s3_inventory import S3InventoryLoader
from src.analyzer.exact_duplicates import ExactDuplicateDetector
from src.analyzer.near_duplicates import MinHashLSHDetector
from src.analyzer.semantic import SemanticSimilarityEngine
from src.analyzer.heuristics import HeuristicScorer
from src.api.main import get_dashboard_summary, get_governance_recommendations

def main():
    print("=" * 60)
    print("        AuraDORS POC CLI VERIFICATION RUNNER")
    print("=" * 60)
    
    # 1. Initialize SQLite fallback database (SQLite will be created locally if Postgres isn't running)
    print("\n[Step 1] Initializing catalog database...")
    init_db()
    print(" -> Success: Catalog database initialized.")

    db = SessionLocal()
    try:
        # 2. Seed database catalog with simulated files
        print("\n[Step 2] Seeding mock S3 inventory records...")
        seeded = S3InventoryLoader.seed_mock_s3_data(db)
        print(f" -> Success: Ingested {seeded} simulated S3 object keys.")

        # 3. Execute Exact Duplicate detection
        print("\n[Step 3] Launching Exact Duplicate Hashing Engine...")
        exact_res = ExactDuplicateDetector.run_detection(db)
        print(f" -> Groups Found: {exact_res['groups_found']}")
        print(f" -> Total Duplicates Flagged: {exact_res['total_duplicates_flagged']}")

        # 4. Execute MinHash/LSH near-duplicate matching
        print("\n[Step 4] Launching MinHash & LSH Fuzzy Matching Engine...")
        near_res = MinHashLSHDetector.run_near_duplicate_matching(db)
        print(f" -> Near-Duplicate Groups Found: {near_res['groups_found']}")
        print(f" -> Total Fuzzy Duplicates Flagged: {near_res['total_duplicates_flagged']}")

        # 5. Execute CPU-local semantic analysis
        print("\n[Step 5] Launching Local Semantic Similarity Engine (all-MiniLM-L6-v2)...")
        print("          (Warming model weights in CPU cache, please wait...)")
        semantic_res = SemanticSimilarityEngine.run_semantic_deduplication(db)
        print(f" -> Semantic Redundancies Discovered: {semantic_res['matches_found']}")

        # 6. Execute multi-variable fallback heuristics
        print("\n[Step 6] Running Stale Fallback Heuristics Engine...")
        heuristics_res = HeuristicScorer.run_heuristics_evaluation(db)
        print(f" -> Files Evaluated: {heuristics_res['files_evaluated']}")
        print(f" -> Stale/Obsolete Candidates Flagged: {heuristics_res['stale_candidates_found']}")

        # 6.5. Generate Structured Excel Report
        print("\n[Step 6.5] Generating multi-sheet Excel Analytical Report (XLSX)...")
        from src.reporter.excel_generator import ExcelReportGenerator
        report_path = "auradors_reclamation_report.xlsx"
        ExcelReportGenerator.generate_excel_report(db, report_path)
        print(f" -> Success: Excel report compiled at '{os.path.abspath(report_path)}'")

        # 7. Compile Dashboard metrics
        print("\n" + "=" * 60)
        print("          OBSERVATIONAL DORS DASHBOARD METRICS")
        print("=" * 60)
        summary = get_dashboard_summary(db)
        
        print(f"Total Files Scanned:       {summary.total_files}")
        print(f"Total Bytes Scanned:       {summary.total_bytes / (1024*1024):.2f} MB")
        print(f"Obsolete Files Found:      {summary.obsolete_files} ({summary.obsolete_bytes / (1024*1024):.2f} MB)")
        print(f"Redundant Files Found:     {summary.redundant_files} ({summary.redundant_bytes / (1024*1024):.2f} MB)")
        print(f"Exact Duplicate Groups:    {summary.exact_duplicate_groups}")
        print(f"Near-Duplicate Groups:     {summary.near_duplicate_groups}")
        print("-" * 60)
        print(f"POTENTIAL STORAGE RECLAIM: {summary.potential_savings_bytes / (1024*1024):.2f} MB")
        print("=" * 60)

        # 8. Render Governance Remediation suggestions
        print("\n" + "=" * 60)
        print("          GOVERNANCE & REMEDIATION RECOMMENDATIONS")
        print("=" * 60)
        recs = get_governance_recommendations(db)
        
        for idx, rec in enumerate(recs, 1):
            print(f"\nRecommendation #{idx} [{rec.severity} Severity]")
            print(f" Category:    {rec.category}")
            print(f" Target:      {rec.description}")
            print(f" Remediation: {rec.remediation_suggestion}")
            print(f" Impact:      Reclaims {rec.impact_bytes / (1024*1024):.2f} MB ({rec.impact_files_count} redundant files)")
            print("-" * 60)

    except Exception as e:
        print(f"\n[ERROR] Verification pipeline failed: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    main()
