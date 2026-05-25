import os

# Database and Cache Connection Settings
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://auradors:auradors_password@localhost:5432/auradors_catalog")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# Fallback Heuristics Weighting System (Telemetry-Absent Buckets)
# These represent default proportions that sum up to 1.0
WEIGHT_AGE = float(os.getenv("HEURISTIC_WEIGHT_AGE", "0.4"))         # Sensitivity to last modified date
WEIGHT_TIER = float(os.getenv("HEURISTIC_WEIGHT_TIER", "0.3"))       # Sensitivity to cost/glacier status
WEIGHT_PATTERN = float(os.getenv("HEURISTIC_WEIGHT_PATTERN", "0.3"))   # Sensitivity to path extensions (.tmp, log, etc.)

# Obsolescence Age Boundaries (POC Defaults)
STALE_THRESHOLD_DAYS = int(os.getenv("STALE_THRESHOLD_DAYS", "365")) # 1 year is standard business obsolescence
COLD_AGE_THRESHOLD_DAYS = int(os.getenv("COLD_AGE_THRESHOLD_DAYS", "180")) # 6 months is semi-stale

# Image or text size settings for deduplication checks
MIN_FILE_SIZE_BYTES = int(os.getenv("MIN_FILE_SIZE_BYTES", "1024")) # 1KB minimum to avoid trivial small files
CHUNK_SIZE_BYTES = int(os.getenv("CHUNK_SIZE_BYTES", "1048576"))    # 1MB chunk size for exact check pre-hash
