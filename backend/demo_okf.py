"""
demo_okf.py — Standalone OKF Normalization Demo
Run: python demo_okf.py

Shows how a raw document is converted into DAIKN's Open Knowledge Format.
"""

from colorama import Fore, Style, init
from okf import normalize_to_okf

init(autoreset=True)

# ── Sample raw document (simulating an uploaded PDF) ──────────

RAW_DOCUMENT = """
HR Policy Document - Leave Entitlements
Issued by: Human Resources Department, DAIKN Enterprises

All permanent employees are entitled to 24 days of Earned Leave per calendar year.
Maternity Leave is 26 weeks for female employees. Paternity Leave is 15 working days.
Sick Leave is 12 days per year with a valid medical certificate for absences over 3 days.
Casual Leave is 8 days per year and cannot be carried forward to the next year.
All leave requests must be submitted through the HR portal at least 2 days in advance.
Unused Earned Leave up to 30 days can be carried forward to the following year.
Leave Without Pay may be granted after all accumulated leave is exhausted.
"""

def divider(title="", color=Fore.CYAN):
    print(f"\n{color}{'━' * 60}")
    if title:
        print(f"  {title}")
        print(f"{'━' * 60}{Style.RESET_ALL}")
    else:
        print(Style.RESET_ALL, end="")

def main():
    print(f"\n{Fore.CYAN}{'═' * 60}")
    print(f"  DAIKN — Open Knowledge Format (OKF) Demo")
    print(f"{'═' * 60}{Style.RESET_ALL}")

    # Step 1: Show raw input
    divider("STEP 1 │ RAW INPUT DOCUMENT", Fore.YELLOW)
    print(f"{Fore.WHITE}Source File  : hr_leave_policy.pdf")
    print(f"Department   : HR")
    print(f"Author       : HR Department{Style.RESET_ALL}")
    print(f"\n{Fore.WHITE}Raw Content (truncated):{Style.RESET_ALL}")
    print(f"{Fore.WHITE}{RAW_DOCUMENT[:300].strip()}...{Style.RESET_ALL}")

    # Step 2: OKF Normalization
    divider("STEP 2 │ OKF NORMALIZATION", Fore.CYAN)
    print(f"{Fore.WHITE}Processing...{Style.RESET_ALL}")
    okf = normalize_to_okf(
        raw_text    = RAW_DOCUMENT,
        title       = "Leave Entitlements Policy",
        department  = "hr",
        source_file = "hr_leave_policy.pdf",
        author      = "HR Department",
        doc_type    = "policy"
    )
    print(f"{Fore.GREEN}✔ Normalization complete!{Style.RESET_ALL}")

    # Step 3: Show OKF Output
    divider("STEP 3 │ OKF NORMALIZED OUTPUT", Fore.MAGENTA)

    print(f"\n{Fore.YELLOW}── METADATA ──────────────────────────────────{Style.RESET_ALL}")
    print(f"  doc_id       : {okf.doc_id}")
    print(f"  title        : {okf.title}")
    print(f"  department   : {okf.department.upper()}")
    print(f"  source_file  : {okf.source_file}")
    print(f"  author       : {okf.author}")
    print(f"  doc_type     : {okf.doc_type}")
    print(f"  ingested_at  : {okf.ingested_at}")
    print(f"  quality_score: {okf.quality_score}")

    print(f"\n{Fore.YELLOW}── CHUNKS (text split for retrieval) ─────────{Style.RESET_ALL}")
    for i, chunk in enumerate(okf.chunks):
        print(f"  Chunk [{i+1}]: {Fore.WHITE}{chunk[:100].strip()}...{Style.RESET_ALL}")

    print(f"\n{Fore.YELLOW}── KEYWORDS (BM25 index tokens) ───────────────{Style.RESET_ALL}")
    print(f"  {Fore.WHITE}{', '.join(okf.keywords)}{Style.RESET_ALL}")

    print(f"\n{Fore.YELLOW}── PROVENANCE (source traceability) ───────────{Style.RESET_ALL}")
    for k, v in okf.provenance.items():
        print(f"  {k:<15}: {v}")

    print(f"\n{Fore.YELLOW}── EMBEDDINGS ─────────────────────────────────{Style.RESET_ALL}")
    print(f"  {Fore.WHITE}Each chunk above → converted to a 384-dim vector{Style.RESET_ALL}")
    print(f"  {Fore.WHITE}by 'all-MiniLM-L6-v2' → stored in ChromaDB (HR Node){Style.RESET_ALL}")

    # Summary
    divider("SUMMARY", Fore.GREEN)
    print(f"  Raw text       → {len(RAW_DOCUMENT.split())} words")
    print(f"  OKF Chunks     → {len(okf.chunks)} retrievable segments")
    print(f"  Keywords       → {len(okf.keywords)} indexed tokens")
    print(f"  Doc ID         → {okf.doc_id} (content hash)")
    print(f"  Quality Score  → {okf.quality_score}")
    print(f"\n{Fore.GREEN}  This OKF document is now ready to be indexed")
    print(f"  into the HR distributed node for hybrid retrieval.{Style.RESET_ALL}\n")


if __name__ == "__main__":
    main()
