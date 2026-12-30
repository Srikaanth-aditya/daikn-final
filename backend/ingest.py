"""
DAIKN Document Ingestion Engine
Supports multi-format file parsing (PDF, DOCX, Markdown, Text),
Open Knowledge Format (OKF) normalization, smart department routing,
and distributed ChromaDB indexing.
"""

import os
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
import sys
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import re
import datetime
from pathlib import Path
from typing import Optional, Tuple, Dict, Any, List
from colorama import Fore, Style

from okf import OKFDocument, normalize_to_okf
from nodes import DistributedNetwork, DEPARTMENTS

# Try importing parsers
try:
    import fitz  # PyMuPDF
    HAVE_FITZ = True
except ImportError:
    HAVE_FITZ = False

try:
    import docx
    HAVE_DOCX = True
except ImportError:
    HAVE_DOCX = False


# ── Domain Keywords for Smart Department Classification ───────

DEPARTMENT_VOCABULARY = {
    "hr": [
        "leave", "sick", "vacation", "holiday", "employee", "onboarding",
        "performance", "salary", "bonus", "benefits", "hiring", "recruitment",
        "maternity", "paternity", "harassment", "grievance", "probation"
    ],
    "finance": [
        "budget", "expense", "reimbursement", "invoice", "travel allowance",
        "accounting", "audit", "fiscal", "tax", "quarterly", "revenue",
        "profit", "capital", "expenditure", "payroll", "balance sheet"
    ],
    "legal": [
        "contract", "nda", "non-disclosure", "compliance", "regulatory",
        "intellectual property", "trademark", "patent", "copyright", "liability",
        "indemnity", "jurisdiction", "dispute", "confidentiality", "arbitration"
    ],
    "technical": [
        "architecture", "server", "api", "database", "security", "firewall",
        "cloud", "aws", "azure", "docker", "kubernetes", "encryption",
        "vpn", "access control", "git", "ci/cd", "deployment", "password", "ssh"
    ],
    "operations": [
        "procurement", "vendor", "inventory", "supply chain", "facility",
        "logistics", "shipping", "equipment", "maintenance", "sop",
        "sla", "incident response", "disaster recovery", "office"
    ],
    "marketing": [
        "campaign", "brand", "seo", "lead", "advertising",
        "promotion", "marketing", "social", "content", "event",
        "sponsorship", "outreach", "engagement"
    ]
}

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".doc", ".md", ".markdown", ".txt", ".csv", ".json"}


# ── File Format Parsers ────────────────────────────────────────

def parse_pdf(file_path: str) -> Tuple[str, Dict[str, Any]]:
    """Extract text and metadata from a PDF file using PyMuPDF (fitz)."""
    if not HAVE_FITZ:
        raise ImportError("PyMuPDF (fitz) is not installed. PDF parsing unavailable.")

    doc = fitz.open(file_path)
    pages_text = []
    for page_num in range(len(doc)):
        page = doc[page_num]
        text = page.get_text("text").strip()
        if text:
            pages_text.append(text)

    full_text = "\n\n".join(pages_text)
    meta = doc.metadata or {}

    extracted_meta = {
        "title": meta.get("title") or Path(file_path).stem.replace("_", " ").title(),
        "author": meta.get("author") or "Enterprise Author",
        "doc_type": "policy" if "policy" in file_path.lower() else "manual",
        "page_count": len(doc),
        "parser": "PyMuPDF",
    }
    doc.close()
    return full_text, extracted_meta


def parse_docx(file_path: str) -> Tuple[str, Dict[str, Any]]:
    """Extract text and metadata from a Word (.docx) file using python-docx."""
    if not HAVE_DOCX:
        raise ImportError("python-docx is not installed. DOCX parsing unavailable.")

    doc = docx.Document(file_path)
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]

    # Also extract table contents if present
    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            if row_text:
                paragraphs.append(row_text)

    full_text = "\n\n".join(paragraphs)

    props = doc.core_properties
    title = props.title if (props and props.title) else ""
    if not title:
        # Fallback to first non-empty paragraph or filename
        title = paragraphs[0][:60] if paragraphs else Path(file_path).stem.replace("_", " ").title()

    extracted_meta = {
        "title": title,
        "author": props.author if (props and props.author) else "Enterprise Author",
        "doc_type": "report" if "report" in file_path.lower() else "policy",
        "paragraph_count": len(paragraphs),
        "parser": "python-docx",
    }
    return full_text, extracted_meta


def parse_text_or_markdown(file_path: str) -> Tuple[str, Dict[str, Any]]:
    """Extract text from plain text or markdown files with encoding fallback."""
    content = ""
    for enc in ["utf-8", "utf-8-sig", "latin-1", "cp1252"]:
        try:
            with open(file_path, "r", encoding=enc) as f:
                content = f.read()
            break
        except (UnicodeDecodeError, OSError):
            continue

    if not content:
        raise ValueError(f"Unable to decode text file: {file_path}")

    # Extract title from markdown header `# Title` if present
    title = ""
    lines = [line.strip() for line in content.splitlines() if line.strip()]
    for line in lines:
        if line.startswith("# "):
            title = line.lstrip("# ").strip()
            break

    if not title:
        title = Path(file_path).stem.replace("_", " ").title()

    ext = Path(file_path).suffix.lower()
    doc_type = "manual" if ext in [".md", ".markdown"] else "record"
    if "policy" in file_path.lower():
        doc_type = "policy"

    extracted_meta = {
        "title": title,
        "author": "Enterprise Author",
        "doc_type": doc_type,
        "line_count": len(lines),
        "parser": "built-in text",
    }
    return content, extracted_meta


def parse_document(file_path: str) -> Tuple[str, Dict[str, Any]]:
    """Route document to appropriate parser based on file extension."""
    ext = Path(file_path).suffix.lower()
    if ext == ".pdf":
        return parse_pdf(file_path)
    elif ext in [".docx", ".doc"]:
        return parse_docx(file_path)
    elif ext in [".md", ".markdown", ".txt", ".csv", ".json"]:
        return parse_text_or_markdown(file_path)
    else:
        raise ValueError(f"Unsupported file format '{ext}'. Supported: {', '.join(SUPPORTED_EXTENSIONS)}")


# ── Smart Department Classifier ────────────────────────────────

def infer_department(file_path: str, content: str = "") -> str:
    """
    Intelligently infer which departmental knowledge node this document belongs to.
    1. Checks if parent directories contain a known department name.
    2. Checks if filename matches a department name or known department keywords.
    3. Analyzes keyword frequency within document content against domain vocabularies.
    """
    path_obj = Path(file_path).resolve()

    # 1. Directory path check
    for part in path_obj.parts[:-1]:
        part_clean = part.lower()
        if part_clean in DEPARTMENTS:
            return part_clean

    # 2. Filename check
    fname_clean = path_obj.stem.lower()
    for dept in DEPARTMENTS:
        if dept in fname_clean:
            return dept

    # 3. Content semantic frequency check
    if content:
        content_lower = content.lower()
        dept_scores = {dept: 0 for dept in DEPARTMENTS}
        for dept, keywords in DEPARTMENT_VOCABULARY.items():
            for kw in keywords:
                # Count occurrences
                count = len(re.findall(r'\b' + re.escape(kw) + r'\b', content_lower))
                dept_scores[dept] += count

        best_dept = max(dept_scores, key=dept_scores.get)
        if dept_scores[best_dept] > 0:
            return best_dept

    # Default fallback
    return "operations"


# ── Ingestion Engine ───────────────────────────────────────────

class IngestionEngine:
    """Manages file ingestion, OKF conversion, and node upserts."""

    def __init__(self, network: DistributedNetwork):
        self.network = network

    def ingest_file(
        self,
        file_path: str,
        department: Optional[str] = None,
        title: Optional[str] = None,
        author: Optional[str] = None,
        doc_type: Optional[str] = None,
        chunk_size: int = 250,
        chunk_overlap: int = 40
    ) -> OKFDocument:
        """Parse a single file, normalize to OKF, and ingest into the designated node."""
        path_obj = Path(file_path)
        if not path_obj.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        # Parse content and raw metadata
        raw_text, meta = parse_document(str(path_obj))
        if not raw_text.strip():
            raise ValueError(f"Extracted document text is empty: {file_path}")

        # Determine department
        target_dept = (department.lower() if department and department.lower() in DEPARTMENTS
                       else infer_department(str(path_obj), raw_text))

        doc_title = title or meta.get("title") or path_obj.stem.replace("_", " ").title()
        doc_author = author or meta.get("author") or "Enterprise Author"
        doc_type_val = doc_type or meta.get("doc_type") or "policy"

        # Normalize into OKF standard
        okf_doc = normalize_to_okf(
            raw_text=raw_text,
            title=doc_title,
            department=target_dept,
            source_file=path_obj.name,
            author=doc_author,
            doc_type=doc_type_val,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap
        )

        # Augment provenance with parser details
        okf_doc.provenance.update({
            "absolute_path": str(path_obj.resolve()),
            "file_size_bytes": path_obj.stat().st_size,
            "parser_used": meta.get("parser", "unknown"),
            "original_pages": meta.get("page_count", 1)
        })

        # Ingest into corresponding node
        node = self.network.get_node(target_dept)
        node.ingest(okf_doc)

        return okf_doc

    def ingest_directory(
        self,
        dir_path: str,
        default_dept: Optional[str] = None,
        recursive: bool = True
    ) -> List[OKFDocument]:
        """Scan a folder, parse all supported files, and index into nodes."""
        base_dir = Path(dir_path)
        if not base_dir.exists() or not base_dir.is_dir():
            raise NotADirectoryError(f"Directory not found: {dir_path}")

        pattern = "**/*" if recursive else "*"
        all_files = [p for p in base_dir.glob(pattern) if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS]

        ingested_docs = []
        for file_path in all_files:
            try:
                okf_doc = self.ingest_file(str(file_path), department=default_dept)
                ingested_docs.append(okf_doc)
                print(f"  {Fore.GREEN}✔ Ingested:{Style.RESET_ALL} {file_path.name} "
                      f"➔ {Fore.CYAN}[{okf_doc.department.upper()}]{Style.RESET_ALL} "
                      f"({len(okf_doc.chunks)} chunks, Q-Score: {okf_doc.quality_score})")
            except Exception as e:
                print(f"  {Fore.RED}✖ Failed to ingest {file_path.name}:{Style.RESET_ALL} {e}")

        return ingested_docs


# ── Standalone CLI Entrypoint ─────────────────────────────────

def main():
    import argparse
    parser = argparse.ArgumentParser(description="DAIKN File & Directory Ingestion Engine")
    parser.add_argument("--file", "-f", type=str, help="Path to single file to ingest")
    parser.add_argument("--dir", "-d", type=str, help="Path to directory of files to ingest")
    parser.add_argument("--dept", type=str, choices=DEPARTMENTS, help="Explicit department override")
    parser.add_argument("--persist-dir", type=str, default="./chroma_db", help="ChromaDB persistence directory")
    args = parser.parse_args()

    if not args.file and not args.dir:
        parser.print_help()
        sys.exit(1)

    print(f"\n{Fore.CYAN}{'═' * 60}")
    print(f"  DAIKN FILE INGESTION ENGINE")
    print(f"{'═' * 60}{Style.RESET_ALL}\n")

    network = DistributedNetwork(persist_dir=args.persist_dir)
    engine = IngestionEngine(network)

    if args.file:
        print(f"{Fore.YELLOW}Processing single file:{Style.RESET_ALL} {args.file}")
        try:
            doc = engine.ingest_file(args.file, department=args.dept)
            print(f"\n{Fore.GREEN}✔ Successfully ingested {doc.title}{Style.RESET_ALL}")
            print(f"  • Node:       [{doc.department.upper()}]")
            print(f"  • OKF Doc ID: {doc.doc_id}")
            print(f"  • Chunks:     {len(doc.chunks)}")
            print(f"  • Q-Score:    {doc.quality_score}")
            print(f"  • Keywords:   {', '.join(doc.keywords[:8])}")
        except Exception as e:
            print(f"{Fore.RED}✖ Error ingesting file:{Style.RESET_ALL} {e}")
            sys.exit(1)

    elif args.dir:
        print(f"{Fore.YELLOW}Scanning directory:{Style.RESET_ALL} {args.dir}")
        try:
            docs = engine.ingest_directory(args.dir, default_dept=args.dept)
            total_chunks = sum(len(d.chunks) for d in docs)
            print(f"\n{Fore.GREEN}✔ Ingestion complete! Total files: {len(docs)}, Total chunks: {total_chunks}{Style.RESET_ALL}")
            print(f"\n{Fore.CYAN}{'─' * 60}")
            print(f"  UPDATED NODE STATUS")
            print(f"{'─' * 60}{Style.RESET_ALL}")
            for dept, count in network.status().items():
                print(f"  {dept.upper():<15} {count:>4} chunks")
        except Exception as e:
            print(f"{Fore.RED}✖ Error ingesting directory:{Style.RESET_ALL} {e}")
            sys.exit(1)


if __name__ == "__main__":
    main()
