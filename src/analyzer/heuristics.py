from datetime import datetime
from sqlalchemy.orm import Session
from src.database import FileMetadataModel
from src.config import WEIGHT_AGE, WEIGHT_TIER, WEIGHT_PATTERN, STALE_THRESHOLD_DAYS, COLD_AGE_THRESHOLD_DAYS

class HeuristicScorer:
    @staticmethod
    def calculate_age_factor(last_modified: datetime) -> float:
        """
        Calculates a normalized score (0.0 to 1.0) based on object age since last modified.
        *   Older than 1 year (STALE_THRESHOLD_DAYS): 1.0 (Maximum staleness)
        *   Older than 6 months (COLD_AGE_THRESHOLD_DAYS): 0.6
        *   Older than 3 months: 0.3
        *   Otherwise: 0.0
        """
        age_days = (datetime.utcnow() - last_modified).days
        if age_days >= STALE_THRESHOLD_DAYS:
            return 1.0
        elif age_days >= COLD_AGE_THRESHOLD_DAYS:
            return 0.6
        elif age_days >= 90:
            return 0.3
        return 0.0

    @staticmethod
    def calculate_tier_factor(storage_class: str) -> float:
        """
        Assumes storage class correlates strongly with corporate data coldness:
        *   GLACIER / DEEP_ARCHIVE / COLD: 1.0 (Explicit archive - highly stale/cold)
        *   STANDARD_IA / ONEZONE_IA: 0.6 (Infrequent access - moderately cold)
        *   STANDARD: 0.1 (Active - warm)
        """
        s_class = storage_class.upper()
        if "GLACIER" in s_class or "ARCHIVE" in s_class or "COLD" in s_class:
            return 1.0
        elif "_IA" in s_class:
            return 0.6
        return 0.1

    @staticmethod
    def calculate_pattern_factor(key: str) -> float:
        """
        Scores objects based on path prefixes and naming pattern risk factors:
        *   Containing temporary/scratch keywords: 1.0 (High ROT risk)
        *   Containing standard log formats: 0.8
        *   Otherwise: 0.0
        """
        k_lower = key.lower()
        # Common temporary dump markers
        rot_patterns = [
            "temp/", "/temp", "tmp/", "/tmp", "/test", "test_",
            "_backup", "-backup", ".tmp", ".bak", "dummy", "scratch"
        ]
        
        log_patterns = [
            "/logs/", ".log", "debug_run"
        ]

        if any(pat in k_lower for pat in rot_patterns):
            return 1.0
        elif any(pat in k_lower for pat in log_patterns):
            return 0.8
        return 0.0

    @staticmethod
    def run_heuristics_evaluation(db: Session) -> dict:
        """
        Iterates over all files in the catalog and computes the final weighted
        Staleness Score. Objects exceeding a threshold of 0.75 are tagged
        as is_stale = True.
        """
        all_files = db.query(FileMetadataModel).all()
        if not all_files:
            return {"status": "SUCCESS", "message": "No files found to score.", "files_scored": 0}

        stale_count = 0

        for f in all_files:
            # 1. Compute factors
            age_f = HeuristicScorer.calculate_age_factor(f.last_modified)
            tier_f = HeuristicScorer.calculate_tier_factor(f.storage_class)
            pattern_f = HeuristicScorer.calculate_pattern_factor(f.key)

            # 2. Compute weighted score: S = w_age*A + w_tier*T + w_pattern*P
            score = (WEIGHT_AGE * age_f) + (WEIGHT_TIER * tier_f) + (WEIGHT_PATTERN * pattern_f)
            
            # Normalize to maximum 1.0
            f.staleness_score = round(min(1.0, score), 3)

            # 3. Categorize staleness threshold
            if f.staleness_score >= 0.75:
                f.is_stale = True
                f.classification = "OBSOLETE"
                stale_count += 1
            else:
                f.is_stale = False
                # If it has an exact group but isn't obsolete, it might just be a duplicate
                if f.exact_duplicate_group and f.classification == "UNCLASSIFIED":
                    f.classification = "REDUNDANT"
                elif f.classification == "UNCLASSIFIED":
                    f.classification = "ACTIVE"

            # 4. Local Mock PII identification (for POC visual richness)
            if "backup" in f.key.lower() or "user" in f.key.lower():
                f.pii_tags = "EMAIL,SSN" if "database" in f.key.lower() else "EMAIL"
            else:
                f.pii_tags = None

        db.commit()

        return {
            "status": "SUCCESS",
            "message": "Heuristics evaluation completed.",
            "files_evaluated": len(all_files),
            "stale_candidates_found": stale_count
        }
