# AuraDORS: Data Observability & Redundancy Sweeper
### Highly Scalable, Cloud-Native ROT & Duplicate Data Analytics Engine for AWS S3

AuraDORS is a production-grade Proof of Concept (POC) designed to scan massive-scale AWS S3 object storage systems, identify **ROT (Redundant, Obsolete, Trivial)** and **DORS (Duplicate, Obsolete, Redundant, and Stale)** data blocks, and generate high-fidelity, actionable Excel metrics. 

The platform is strictly **observational and analytical**—it does not alter or delete S3 assets, serving instead as a non-intrusive intelligence suite for data governance and platform engineering teams.

---

## 1. Repository Directory Structure

```
├── .github/
│   └── workflows/
│       └── ci-cd.yml                # GitHub Actions automated lint & build pipeline
├── docker-compose.yml              # Multi-container orchestration (App, Postgres, Redis)
├── Dockerfile                      # Builds App container, pre-caching all-MiniLM-L6-v2
├── requirements.txt                # System dependencies list
├── README.md                        # Documentation blueprint (this file)
├── verify_poc.py                    # Unified CLI scan & Excel generation harness
├── terraform/
│   ├── main.tf                      # AWS Cloud Infrastructure (VPC, S3, RDS, ECS Cluster)
│   ├── variables.tf                 # Provisioning inputs & region keys
│   └── outputs.tf                   # Target endpoint configurations
├── k8s/
│   ├── configmap.yaml               # Application environment bindings
│   ├── deployment.yaml              # App & Worker deployments
│   └── service.yaml                 # Net Ingress & LoadBalancer services
└── src/
    ├── __init__.py
    ├── config.py                   # Configurable staleness weights
    ├── database.py                 # SQLite failover database connection loader
    ├── collector/
    │   ├── __init__.py
    │   └── s3_inventory.py         # Simulated S3 metadata seeding & ingestion
    ├── analyzer/
    │   ├── __init__.py
    │   ├── exact_duplicates.py     # Size + S3 ETag verification
    │   ├── near_duplicates.py      # MinHash + Locality Sensitive Hashing (LSH)
    │   ├── semantic.py             # CPU-local Sentence Transformers (all-MiniLM-L6-v2)
    │   └── heuristics.py           # Inconsistent Telemetry Fallback Engine
    ├── reporter/
    │   ├── __init__.py
    │   └── excel_generator.py       # Multi-sheet openpyxl workbook generator
    └── api/
        ├── __init__.py
        ├── main.py                 # REST catalog, summary, and recommendation endpoints
        └── schemas.py              # Strong Pydantic request/response structures
```

---

## 2. Core Detection Methodologies & Heuristics

### exact Duplication
*   **Dual-Stage Verification**: Scans objects by size first. Matches matching elements against ETags (which act as MD5 hashes for single-part uploads) or simulated block hashing to guarantee duplicate groupings without querying central tables repeatedly.

### Fuzzy Text & Near-Duplicate (MinHash & LSH)
*   **K-Shingling**: Converts texts and scripts into sets of character-based sliding-window segments ($k=5$).
*   **MinHashing**: Generates a signature array of 128 elements using linear permutations.
*   **LSH Bucketing**: Divides signatures into 16 bands of 8 rows and hashes them, performing comparisons strictly on bucket collisions ($O(N)$ lookup complexity).

### Semantic Deduplication
*   **CPU-Local Inference**: Pre-downloads the sentence-transformer model **`all-MiniLM-L6-v2`** inside the container. Compiles 384-dimensional dense vectors representing text contents offline and maps relationships using Cosine Similarity checks.

### Inconsistent Telemetry Fallback (Obsolescence Score)
To handle buckets lacking active server access logs or CloudTrail trackers, AuraDORS calculates a weighted Data Staleness Score ($S$) between $0.0$ and $1.0$:

$$S = (w_{\text{age}} \cdot A) + (w_{\text{tier}} \cdot T) + (w_{\text{pattern}} \cdot P)$$

Where:
*   $A$: Normalized age factor calculated from last modified timestamp.
*   $T$: Storage Class factor ($1.0$ for Glacier, $0.6$ for IA, $0.1$ for Standard) reflecting corporate access assumptions.
*   $P$: Path pattern risk ($1.0$ for keys containing `/tmp/`, `temp/`, `.bak`, or `.tmp`).
*   An object is flagged as **Obsolete (ROT candidate)** when $S \ge 0.75$.

---

## 3. High-Quality Excel Reporting Model

The reporting pipeline (`src/reporter/excel_generator.py`) generates a multi-sheet spreadsheet named `auradors_reclamation_report.xlsx` specifically structured for immediate Pivot table or BI tool ingestion.

### Structured Sheets (Tabs)
1.  **Executive Summary**: High-level totals of object counts, total bytes, estimated duplicates, obsolete file counts, total storage consumed, calculated potential storage reclaim metrics, and a global **Data Hygiene Score** ($0 - 100$).
2.  **Bucket Analytics**: Normalized metrics grouped per bucket, detailing active files, duplicate percentages, average staleness ratings, and estimated reclaimable storage in megabytes.
3.  **Prefix Domain Analytics**: Root-folder grouping to identify unowned or orphaned datasets (such as `/logs/`, `/temp/`).
4.  **Storage Class Distribution**: Analyzes file counts and obsolescence rates across Standard, Infrequent Access, and Glacier tiers.
5.  **Actionable Raw Inventory**: A fully normalized table with the following key schema columns:
    *   `File ID` (UUID primary key)
    *   `S3 Bucket` / `Object Key`
    *   `Size (Bytes)` / `Size (MB)`
    *   `Storage Class` / `Last Modified Date`
    *   `Staleness Score` (0.0 to 1.0) / `Is Obsolete` (YES/NO)
    *   `Exact Group` / `Near-Duplicate Group`
    *   `PII Risk Tags` (e.g. Email/SSN flag matches)
    *   `Classification Category` (OBSOLETE / REDUNDANT / ACTIVE)
    *   `Confidence Score` (Confidence score mapping the algorithm certitude: 0.95 for exact, 0.90 for fuzzy, 0.85 for heuristics)
    *   `Recommended Remediation` (Advisory action suggestions: Archive candidate, consolidate duplicates, review retention)

---

## 4. How to Set Up & Run the POC

### Option A: Local Python Runner (Fast SQLite Fallback)
AuraDORS is coded to intelligently fall back to a local SQLite database file (`auradors_poc.db`) if it cannot reach a live PostgreSQL container, allowing instant CLI execution:
```bash
# 1. Install pip requirements
pip install -r requirements.txt

# 2. Run the validation harness
python verify_poc.py
```
Upon completion, the CLI prints a formatted metric board and creates the styled **`auradors_reclamation_report.xlsx`** spreadsheet in your workspace directory.

### Option B: Local Docker Stack (Recommended)
This boots the full three-container deployment, exposing the API and seeding capabilities:
```bash
# 1. Spin up the containers
docker-compose up --build

# 2. Open the Swagger API Documentation UI
# Open your browser and navigate to:
http://localhost:8000/docs
```
From the interactive REST UI, you can call these standard pathways:
*   `POST /api/v1/catalog/seed`: Loads the catalog with simulated metadata profiles.
*   `POST /api/v1/analysis/run-all`: Performs all exact, MinHash, semantic, and heuristics calculations.
*   `GET /api/v1/dashboard/summary`: Exposes overall metrics.
*   `GET /api/v1/reporter/excel`: Dynamically builds and compiles the structured Excel report and triggers an instant file download.

---

## 5. Production DevOps & Git Deployments

### Cloud Provisioning via Terraform
Deploy the target production AWS infrastructure (VPC network, S3 storage, Postgres RDS, and ECS Cluster on Fargate) using the IaC scripts:
```bash
cd terraform/
terraform init
terraform plan -out=tfplan
terraform apply tfplan
```

### Deploying to Kubernetes
Deploy pod replicas, cluster configs, and networking services to a live EKS/GKE cluster:
```bash
cd k8s/
kubectl apply -f configmap.yaml
kubectl apply -f deployment.yaml
kubectl apply -f service.yaml
```

### GitHub Actions CI/CD Pipeline
The project integrates automated building and linting via `.github/workflows/ci-cd.yml`. Whenever code is pushed to `main`, the workflow:
1. Runs code quality checks (`flake8`).
2. Executes testing suites (`pytest`).
3. Logs into AWS ECR, compiles the Docker container, warms the embedding cache, and pushes a versioned container image tag.
