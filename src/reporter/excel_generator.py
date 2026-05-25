import os
import pandas as pd
from sqlalchemy.orm import Session
from src.database import FileMetadataModel
from src.config import STALE_THRESHOLD_DAYS
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

class ExcelReportGenerator:
    @staticmethod
    def generate_excel_report(db: Session, output_path: str = "auradors_reclamation_report.xlsx") -> str:
        """
        Queries indexed storage metadata, runs tabular aggregation, computes scores,
        and generates a highly structured, professionally formatted multi-sheet Excel report.
        """
        all_files = db.query(FileMetadataModel).all()
        if not all_files:
            raise ValueError("No files indexed. Ingest and scan S3 inventory data first.")

        # Convert ORM elements to standard list of dictionaries
        raw_data = []
        for f in all_files:
            # Map dynamic recommended remediation category
            if f.is_stale:
                rec_category = "DELETE CANDIDATE"
                confidence = 0.85
            elif f.exact_duplicate_group or f.near_duplicate_group:
                rec_category = "REVIEW / CONSOLIDATE DUPLICATE"
                confidence = 0.95 if f.exact_duplicate_group else 0.90
            elif f.classification == "SEMANTIC_DUPLICATE":
                rec_category = "REVIEW / STANDARDIZE DOCUMENT"
                confidence = 0.88
            elif f.storage_class in ["GLACIER", "DEEP_ARCHIVE"] and f.staleness_score >= 0.5:
                rec_category = "ARCHIVE RETENTION REVIEW"
                confidence = 0.80
            else:
                rec_category = "RETAIN ACTIVE"
                confidence = 1.0

            raw_data.append({
                "File ID": f.id,
                "S3 Bucket": f.bucket,
                "Object Key": f.key,
                "Size (Bytes)": f.size,
                "Size (MB)": round(f.size / (1024 * 1024), 3),
                "S3 ETag": f.etag or "N/A",
                "Storage Class": f.storage_class,
                "Last Modified Date": f.last_modified.strftime("%Y-%m-%d %H:%M:%S"),
                "Staleness Score": f.staleness_score,
                "Is Obsolete": "YES" if f.is_stale else "NO",
                "Exact Group": f.exact_duplicate_group or "N/A",
                "Near-Duplicate Group": f.near_duplicate_group or "N/A",
                "PII Risk Tags": f.pii_tags or "NONE",
                "Classification Category": f.classification,
                "Confidence Score": confidence,
                "Recommended Remediation": rec_category
            })

        df_raw = pd.DataFrame(raw_data)

        # --- DATASET 1: EXECUTIVE SUMMARY SHEET ---
        total_files = len(df_raw)
        total_bytes = df_raw["Size (Bytes)"].sum()
        
        # Calculate stale / obsolete stats
        df_stale = df_raw[df_raw["Is Obsolete"] == "YES"]
        stale_files_count = len(df_stale)
        stale_bytes = df_stale["Size (Bytes)"].sum()

        # Calculate duplicate / redundant stats (excluding stale files to avoid double counting)
        df_redundant = df_raw[
            ((df_raw["Exact Group"] != "N/A") | 
             (df_raw["Near-Duplicate Group"] != "N/A") | 
             (df_raw["Classification Category"] == "SEMANTIC_DUPLICATE")) & 
            (df_raw["Is Obsolete"] == "NO")
        ]
        redundant_files_count = len(df_redundant)
        redundant_bytes = df_redundant["Size (Bytes)"].sum()

        # Count groups
        exact_groups_count = len(df_raw[df_raw["Exact Group"] != "N/A"]["Exact Group"].unique())
        near_groups_count = len(df_raw[df_raw["Near-Duplicate Group"] != "N/A"]["Near-Duplicate Group"].unique())

        # Wasted Duplicate bytes: (Sum of all duplicated sizes - representative size per group)
        df_exact_dups = df_raw[df_raw["Exact Group"] != "N/A"]
        wasted_exact_bytes = 0
        if not df_exact_dups.empty:
            for g_id, g_df in df_exact_dups.groupby("Exact Group"):
                wasted_exact_bytes += g_df["Size (Bytes)"].sum() - g_df["Size (Bytes)"].iloc[0]

        reclaimable_bytes = stale_bytes + wasted_exact_bytes
        hygiene_score = round(100.0 * (1.0 - (reclaimable_bytes / total_bytes if total_bytes > 0 else 0)), 2)

        summary_metrics = {
            "Metric Name": [
                "Total Object Count",
                "Total Storage Consumed (GB)",
                "Estimated Duplicate Objects",
                "Estimated Redundant Objects",
                "Estimated Obsolete/Stale Objects",
                "Exact Duplicate Groups",
                "Near-Duplicate Groups",
                "Estimated Reclaimable Storage (GB)",
                "Data Hygiene Score (0-100)"
            ],
            "Value": [
                total_files,
                round(total_bytes / (1024*1024*1024), 3),
                exact_groups_count * 2, # rough projection
                redundant_files_count,
                stale_files_count,
                exact_groups_count,
                near_groups_count,
                round(reclaimable_bytes / (1024*1024*1024), 3),
                hygiene_score
            ],
            "Interpretation": [
                "Total indexed keys in catalog",
                "Aggregated physical space of S3 sources",
                "Objects sharing identical file fingerprints",
                "Objects tagged as near-duplicates or semantically similar",
                "Objects matching stale age or temporary log patterns",
                "Unique content hashes with multiple occurrences",
                "Unique text structures matched via LSH band-slicing",
                "Potential instant space reclaim from obsolete/stale + duplicate prunes",
                "Higher scores reflect lean, optimized active datasets"
            ]
        }
        df_summary = pd.DataFrame(summary_metrics)

        # --- DATASET 2: BUCKET-LEVEL ANALYTICS ---
        bucket_rows = []
        for b_name, b_df in df_raw.groupby("S3 Bucket"):
            b_total_files = len(b_df)
            b_total_bytes = b_df["Size (Bytes)"].sum()
            b_stale_df = b_df[b_df["Is Obsolete"] == "YES"]
            b_stale_bytes = b_stale_df["Size (Bytes)"].sum()
            
            b_dup_df = b_df[b_df["Exact Group"] != "N/A"]
            b_dup_bytes = 0
            if not b_dup_df.empty:
                for g_id, g_df in b_dup_df.groupby("Exact Group"):
                    b_dup_bytes += g_df["Size (Bytes)"].sum() - g_df["Size (Bytes)"].iloc[0]

            b_reclaim = b_stale_bytes + b_dup_bytes
            b_hygiene = round(100.0 * (1.0 - (b_reclaim / b_total_bytes if b_total_bytes > 0 else 0)), 2)

            bucket_rows.append({
                "S3 Bucket Name": b_name,
                "Total Objects": b_total_files,
                "Storage Consumed (MB)": round(b_total_bytes / (1024*1024), 2),
                "Obsolete Storage (MB)": round(b_stale_bytes / (1024*1024), 2),
                "Duplicate Storage (MB)": round(b_dup_bytes / (1024*1024), 2),
                "Estimated Reclaimable (MB)": round(b_reclaim / (1024*1024), 2),
                "Average Staleness Score": round(b_df["Staleness Score"].mean(), 3),
                "Data Hygiene Score": b_hygiene
            })
        df_bucket = pd.DataFrame(bucket_rows)

        # --- DATASET 3: STORAGE CLASS DISTRIBUTION ---
        class_rows = []
        for s_class, c_df in df_raw.groupby("Storage Class"):
            class_rows.append({
                "Storage Class": s_class,
                "Objects Count": len(c_df),
                "Physical Size (MB)": round(c_df["Size (Bytes)"].sum() / (1024*1024), 2),
                "Average Staleness": round(c_df["Staleness Score"].mean(), 3),
                "Obsolete Count": len(c_df[c_df["Is Obsolete"] == "YES"])
            })
        df_class = pd.DataFrame(class_rows)

        # --- DATASET 4: PREFIX / DIRECTORY ANALYTICS ---
        prefix_rows = []
        # Group by prefix domain (first folder level)
        for _, row in df_raw.iterrows():
            key = row["Object Key"]
            parts = key.split('/')
            prefix = parts[0] + "/" if len(parts) > 1 else "/"
            row["Prefix"] = prefix

        df_raw["Prefix"] = df_raw.apply(lambda r: r["Object Key"].split('/')[0] + "/" if '/' in r["Object Key"] else "/", axis=1)

        for p_name, p_df in df_raw.groupby("Prefix"):
            p_bytes = p_df["Size (Bytes)"].sum()
            prefix_rows.append({
                "Prefix Domain": p_name,
                "Objects Count": len(p_df),
                "Storage Consumed (MB)": round(p_bytes / (1024*1024), 2),
                "Obsolete Objects": len(p_df[p_df["Is Obsolete"] == "YES"]),
                "Duplicate Objects": len(p_df[p_df["Exact Group"] != "N/A"]),
                "Avg Confidence": round(p_df["Confidence Score"].mean(), 3)
            })
        df_prefix = pd.DataFrame(prefix_rows)

        # --- WRITE SHEETS TO EXCEL WORKBOOK ---
        with pd.ExcelWriter(output_path, engine="openpyxl") as writer:
            df_summary.to_excel(writer, sheet_name="Executive Summary", index=False)
            df_bucket.to_excel(writer, sheet_name="Bucket Analytics", index=False)
            df_prefix.to_excel(writer, sheet_name="Prefix Domain Analytics", index=False)
            df_class.to_excel(writer, sheet_name="Storage Class Distribution", index=False)
            df_raw.to_excel(writer, sheet_name="Actionable Raw Inventory", index=False)

        # --- APPLY RICH STYLING VIA OPENPYXL ---
        workbook = writer.book
        
        # Color Palette - Professional Corporate Navy theme
        header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        metric_fill = PatternFill(start_color="F2F2F2", end_color="F2F2F2", fill_type="solid")
        
        thin_border = Border(
            left=Side(style='thin', color='D3D3D3'),
            right=Side(style='thin', color='D3D3D3'),
            top=Side(style='thin', color='D3D3D3'),
            bottom=Side(style='thin', color='D3D3D3')
        )

        for sheet_name in workbook.sheetnames:
            sheet = workbook[sheet_name]
            
            # Format header row
            for col_idx in range(1, sheet.max_column + 1):
                cell = sheet.cell(row=1, column=col_idx)
                cell.fill = header_fill
                cell.font = header_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
            
            # Apply thin borders & number alignments
            for row_idx in range(2, sheet.max_row + 1):
                for col_idx in range(1, sheet.max_column + 1):
                    cell = sheet.cell(row=row_idx, column=col_idx)
                    cell.border = thin_border
                    
                    # If Executive Summary, highlight metric rows slightly
                    if sheet_name == "Executive Summary" and col_idx == 1:
                        cell.fill = metric_fill
                        cell.font = Font(name="Calibri", size=11, bold=True)
            
            # Auto-fit column widths based on longest cell content to prevent truncation!
            for col in sheet.columns:
                max_len = 0
                col_letter = get_column_letter(col[0].column)
                for cell in col:
                    if cell.value is not None:
                        max_len = max(max_len, len(str(cell.value)))
                # Set width with a safety padding
                sheet.column_dimensions[col_letter].width = max(max_len + 4, 12)

        # Save workbook changes
        workbook.save(output_path)
        return output_path
