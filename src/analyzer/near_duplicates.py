import hashlib
import uuid
import re
import random
from sqlalchemy.orm import Session
from src.database import FileMetadataModel

# Seed for reproducible MinHash coefficients
random.seed(42)

class MinHashLSHDetector:
    def __init__(self, num_hashes: int = 128, num_bands: int = 16, threshold: float = 0.8):
        self.num_hashes = num_hashes
        self.num_bands = num_bands
        self.rows_per_band = num_hashes // num_bands
        self.threshold = threshold
        
        # Pre-generate 128 linear hash coefficients (a * x + b) % c
        # to simulate 128 independent hash functions
        random_gen = re.compile(r'\d+') # just dummy coefficient seeds
        self.hash_coefs_a = [random.randint(1, 999999) for _ in range(num_hashes)]
        self.hash_coefs_b = [random.randint(0, 999999) for _ in range(num_hashes)]
        self.prime = 4294967311 # large prime for modulo

    @staticmethod
    def get_shingles(text: str, k: int = 5) -> set[str]:
        """
        Creates character k-shingles from text (sliding window of size k).
        """
        # Clean text
        clean_text = re.sub(r'\s+', ' ', text).lower().strip()
        shingles = set()
        for i in range(len(clean_text) - k + 1):
            shingles.add(clean_text[i:i+k])
        return shingles

    def compute_minhash_signature(self, shingles: set[str]) -> list[int]:
        """
        Computes the 128-element MinHash signature for a set of shingles.
        """
        signature = [float('inf')] * self.num_hashes
        
        for shingle in shingles:
            # Hash the shingle into an integer hash value
            shingle_hash = int(hashlib.md5(shingle.encode()).hexdigest(), 16) % self.prime
            
            for i in range(self.num_hashes):
                # Apply the permutation hash function: (a * x + b) % prime
                permuted_hash = (self.hash_coefs_a[i] * shingle_hash + self.hash_coefs_b[i]) % self.prime
                if permuted_hash < signature[i]:
                    signature[i] = permuted_hash
                    
        return [int(x) if x != float('inf') else 0 for x in signature]

    @staticmethod
    def run_near_duplicate_matching(db: Session) -> dict:
        """
        Runs near-duplicate clustering on text candidates inside the database.
        For the POC, we simulate the content of our text files to compute their
        MinHash signatures and band hashes.
        """
        # Filter files likely to be text/scripts (e.g. key ends with .sh, .log, .tmp, .txt)
        candidates = db.query(FileMetadataModel).filter(
            FileMetadataModel.key.like("%.sh") | 
            FileMetadataModel.key.like("%.log") | 
            FileMetadataModel.key.like("%.txt") |
            FileMetadataModel.key.like("%.tmp")
        ).all()

        if len(candidates) < 2:
            return {"status": "SUCCESS", "message": "Insufficient text candidates for near-duplicate analysis.", "groups_found": 0}

        # Clear previous near-duplicate groups
        for c in candidates:
            c.near_duplicate_group = None
        db.commit()

        # Simulated file contents for the POC candidates
        simulated_contents = {
            "deploy/scripts/setup_v1.sh": "echo 'Initializing setup...' && apt-get update && apt-get install -y python3 git nginx && echo 'Setup complete!'",
            "deploy/scripts/setup_v2.sh": "echo 'Initializing setup v2...' && apt-get update && apt-get install -y python3 git nginx docker.io && echo 'Setup complete successfully!'",
            "temp/test_data_dump.tmp": "1,John,Doe,john@example.com\n2,Jane,Smith,jane@example.com\n3,Bob,Johnson,bob@example.com",
        }

        # Compute signatures and LSH buckets
        # LSH buckets maps: (band_index, band_hash) -> list of file records
        lsh_buckets = {}
        detector = MinHashLSHDetector()
        
        file_signatures = {}

        for c in candidates:
            content = simulated_contents.get(c.key, f"Default content for object key: {c.key} with size {c.size}")
            shingles = detector.get_shingles(content, k=5)
            if not shingles:
                continue
            
            sig = detector.compute_minhash_signature(shingles)
            file_signatures[c.id] = (c, sig)

            # Insert signature into LSH bands
            for band_idx in range(detector.num_bands):
                start = band_idx * detector.rows_per_band
                end = start + detector.rows_per_band
                band_slice = tuple(sig[start:end])
                
                # Hash the band slice
                band_hash = hash(band_slice)
                bucket_key = (band_idx, band_hash)
                lsh_buckets.setdefault(bucket_key, []).append(c)

        # Cluster candidate matches
        groups_created = 0
        assigned_files = set()

        for (band_idx, band_hash), files in lsh_buckets.items():
            if len(files) > 1:
                # We have candidate near-duplicates sharing at least one band!
                # Group them together if they aren't already clustered
                unassigned = [f for f in files if f.id not in assigned_files]
                if len(unassigned) > 1:
                    group_id = str(uuid.uuid4())
                    for f in unassigned:
                        f.near_duplicate_group = group_id
                        assigned_files.add(f.id)
                    groups_created += 1

        db.commit()

        return {
            "status": "SUCCESS",
            "message": "Fuzzy LSH near-duplicate detection complete.",
            "candidates_evaluated": len(candidates),
            "groups_found": groups_created,
            "total_duplicates_flagged": len(assigned_files)
        }
