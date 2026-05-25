from datetime import datetime, timedelta
import random
from sqlalchemy.orm import Session
from src.database import FileMetadataModel
from src.config import MIN_FILE_SIZE_BYTES

class S3InventoryLoader:
    @staticmethod
    def load_inventory_records(db: Session, records: list[dict]):
        """
        Ingests parsed S3 Inventory metadata records directly into PostgreSQL.
        """
        added_count = 0
        for rec in records:
            # Filter out tiny files beneath the minimum threshold
            if rec.get("size", 0) < MIN_FILE_SIZE_BYTES:
                continue

            # Check if record already exists to perform idempotency checks
            existing = db.query(FileMetadataModel).filter(
                FileMetadataModel.bucket == rec["bucket"],
                FileMetadataModel.key == rec["key"]
            ).first()

            if existing:
                # Update attributes
                existing.size = rec["size"]
                existing.etag = rec.get("etag")
                existing.storage_class = rec.get("storage_class", "STANDARD")
                existing.last_modified = rec["last_modified"]
            else:
                db_record = FileMetadataModel(
                    bucket=rec["bucket"],
                    key=rec["key"],
                    size=rec["size"],
                    etag=rec.get("etag"),
                    storage_class=rec.get("storage_class", "STANDARD"),
                    last_modified=rec["last_modified"],
                    classification="UNCLASSIFIED"
                )
                db.add(db_record)
                added_count += 1
                
        db.commit()
        return added_count

    @staticmethod
    def seed_mock_s3_data(db: Session):
        """
        Seeds highly realistic target metadata records simulating various DORS/ROT situations:
        1. Exact Duplicates: Same size, same etag, different keys.
        2. Near-Duplicates: Text/code assets with small variance.
        3. Stale Datasets: Standard and IA files older than 3 years with zero accesses.
        4. Expired/Temp Files: Log paths and temporary test dumps.
        5. Deep Archive: Cold data sitting in Glacier with high staleness indicators.
        """
        # Clear existing records first to ensure a clean POC run
        db.query(FileMetadataModel).delete()
        db.commit()

        mock_records = []
        now = datetime.utcnow()

        # --- SCENARIO 1: EXACT BINARY DUPLICATES ---
        # 3 files with identical content (same size, same etag)
        duplicate_size = 10485760  # 10MB
        duplicate_etag = "a1b2c3d4e5f6g7h8i9j0"
        for key in [
            "production/assets/hero_banner_final.png",
            "marketing/campaign_2025/hero_banner_final.png",
            "users/backups/hero_banner_old.png"
        ]:
            mock_records.append({
                "bucket": "enterprise-data-bucket",
                "key": key,
                "size": duplicate_size,
                "etag": duplicate_etag,
                "storage_class": "STANDARD",
                "last_modified": now - timedelta(days=45)
            })

        # Another pair of duplicates
        mock_records.append({
            "bucket": "enterprise-data-bucket",
            "key": "archive/raw_data_block_01.tar.gz",
            "size": 52428800,  # 50MB
            "etag": "etag_block_50mb",
            "storage_class": "STANDARD",
            "last_modified": now - timedelta(days=200)
        })
        mock_records.append({
            "bucket": "enterprise-data-bucket",
            "key": "users/tmp/raw_data_block_01.tar.gz",
            "size": 52428800,
            "etag": "etag_block_50mb",
            "storage_class": "STANDARD",
            "last_modified": now - timedelta(days=190)
        })

        # --- SCENARIO 2: NEAR-DUPLICATE TEXT/CODE FILES ---
        # Represent files that have slight modifications
        mock_records.append({
            "bucket": "enterprise-code-bucket",
            "key": "deploy/scripts/setup_v1.sh",
            "size": 4096,
            "etag": "sh_script_etag_1",
            "storage_class": "STANDARD",
            "last_modified": now - timedelta(days=150)
        })
        mock_records.append({
            "bucket": "enterprise-code-bucket",
            "key": "deploy/scripts/setup_v2.sh",
            "size": 4120,  # slightly different size
            "etag": "sh_script_etag_2",
            "storage_class": "STANDARD",
            "last_modified": now - timedelta(days=30)
        })

        # --- SCENARIO 3: OBSOLETE / STALE HISTORICAL DATA ---
        # Files that are 4+ years old (stale standard storage costing money)
        mock_records.append({
            "bucket": "enterprise-data-bucket",
            "key": "historical/reports/annual_report_2021.pdf",
            "size": 15728640,  # 15MB
            "etag": "report_2021_etag",
            "storage_class": "STANDARD",
            "last_modified": now - timedelta(days=1600)  # >4 years old
        })
        mock_records.append({
            "bucket": "enterprise-data-bucket",
            "key": "historical/reports/annual_report_2022.pdf",
            "size": 16252928,  # 15.5MB
            "etag": "report_2022_etag",
            "storage_class": "STANDARD",
            "last_modified": now - timedelta(days=1200)  # >3 years old
        })

        # --- SCENARIO 4: EXPIRED/TEMP FILES (TRIVIAL ROT) ---
        # Temporary logs and test builds
        for i in range(5):
            mock_records.append({
                "bucket": "enterprise-log-bucket",
                "key": f"system/logs/2026/04/debug_run_{i}.log",
                "size": random.randint(100000, 500000),
                "etag": f"log_etag_{i}",
                "storage_class": "STANDARD",
                "last_modified": now - timedelta(days=35)
            })

        mock_records.append({
            "bucket": "enterprise-data-bucket",
            "key": "temp/test_data_dump.tmp",
            "size": 1048576,  # 1MB
            "etag": "temp_dump_etag",
            "storage_class": "STANDARD_IA",
            "last_modified": now - timedelta(days=20)
        })

        # --- SCENARIO 5: DEEP ARCHIVE / GLACIER ---
        # Stale files sitting in Glacier
        mock_records.append({
            "bucket": "enterprise-archive-bucket",
            "key": "glacier_backups/database_dump_2020.sql.gz",
            "size": 536870912,  # 500MB
            "etag": "glacier_etag",
            "storage_class": "GLACIER",
            "last_modified": now - timedelta(days=2100)  # ~5.7 years old
        })

        # Ingest all records
        added = S3InventoryLoader.load_inventory_records(db, mock_records)
        return added
