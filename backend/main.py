"""
DAIKN — Distributed AI Knowledge Network
CLI Entry Point

Usage:
  python main.py                  → start interactive CLI
  python main.py --ingest         → admin: ingest sample documents only
"""

import sys
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
import os
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
import datetime
import argparse
from pathlib import Path
from colorama import Fore, Style, init

from nodes import DistributedNetwork, DEPARTMENTS
from okf import normalize_to_okf
from agents import run_query_pipeline
from sample_data import SAMPLE_DOCUMENTS
from ingest import IngestionEngine, SUPPORTED_EXTENSIONS
from storage import get_security_store, SecurityStore

init(autoreset=True)

# The CLI reads the agent trace as it prints, so it asks for a pause between
# the steps. The API does not.
os.environ.setdefault("DAIKN_STEP_DELAY", "0.3")

# ── Audit Log ─────────────────────────────────────────────────

def audit(event: str, role: str, detail: str = "", username: str = "system", status: str = "SUCCESS"):
    """Record an audit entry into persistent SQLite storage and print colored notification."""
    store = get_security_store()
    store.log_event(action=event, role=role, detail=detail, username=username, status=status)
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    color = Fore.MAGENTA if status == "SUCCESS" else Fore.RED
    print(f"{color}[AUDIT] {timestamp} | {role.upper()} | {event}{Style.RESET_ALL}"
          + (f" — {detail}" if detail else ""))


# ── RBAC-Enforced Data Ingestion ──────────────────────────────

def execute_ingest_samples(network: DistributedNetwork, role: str, username: str = "system") -> None:
    """Ingest sample documents into nodes, respecting role write permissions."""
    store = get_security_store()
    if not store.can_ingest(role):
        print(f"{Fore.RED}⛔ Access Denied: Role '{role.upper()}' has read-only access and cannot ingest documents.{Style.RESET_ALL}")
        audit("INGEST_DENIED", role, "Unauthorized sample ingestion attempt", username=username, status="DENIED")
        return

    writable = store.get_writable_departments(role)
    print(f"\n{Fore.CYAN}{'═' * 60}")
    print(f"  DAIKN SAMPLE DATA INGESTION PIPELINE")
    print(f"  Role: {role.upper()} | Authorized Target Nodes: {[w.upper() for w in writable]}")
    print(f"{'═' * 60}{Style.RESET_ALL}\n")

    total_chunks = 0
    for dept, docs in SAMPLE_DOCUMENTS.items():
        if role != "admin" and dept not in writable:
            continue  # Department head only ingests their own domain samples
        node = network.get_node(dept)
        print(f"{Fore.YELLOW}▶ {dept.upper()} Node{Style.RESET_ALL}")
        for doc_info in docs:
            okf_doc = normalize_to_okf(
                raw_text   = doc_info["content"],
                title      = doc_info["title"],
                department = dept,
                source_file= doc_info["source_file"],
                author     = doc_info["author"],
                doc_type   = doc_info["doc_type"],
            )
            node.ingest(okf_doc)
            total_chunks += len(okf_doc.chunks)
            print(f"  {Fore.GREEN}✔{Style.RESET_ALL} {okf_doc.title} ({len(okf_doc.chunks)} chunks)")
            audit("INGESTED", role, f"{dept.upper()} ← {okf_doc.title} ({len(okf_doc.chunks)} chunks)", username=username)

    print(f"\n{Fore.GREEN}  ✔ Ingestion complete: {total_chunks} chunks indexed.{Style.RESET_ALL}\n")


def execute_ingest_file(network: DistributedNetwork, role: str, file_path: str, dept: str = None, username: str = "system") -> None:
    """Ingest a real document file (PDF, DOCX, TXT, MD) into an authorized node."""
    store = get_security_store()
    if not store.can_ingest(role):
        print(f"{Fore.RED}⛔ Access Denied: Role '{role.upper()}' has read-only access and cannot ingest documents.{Style.RESET_ALL}")
        audit("INGEST_DENIED", role, f"Unauthorized file ingestion attempt: {file_path}", username=username, status="DENIED")
        return

    engine = IngestionEngine(network)
    writable = store.get_writable_departments(role)

    # Determine target department
    target_dept = dept.lower() if dept else None
    if not target_dept:
        inferred = engine.infer_department(file_path)
        if role != "admin":
            target_dept = writable[0]  # Pin to department head's domain
        else:
            target_dept = inferred
    else:
        if role != "admin" and target_dept not in writable:
            print(f"{Fore.RED}⛔ Access Denied: '{role.upper()}' cannot ingest into '{target_dept.upper()}'. Your writable department(s): {[w.upper() for w in writable]}{Style.RESET_ALL}")
            audit("INGEST_DENIED", role, f"Cross-department ingest blocked: {file_path} to {target_dept.upper()}", username=username, status="DENIED")
            return

    try:
        doc = engine.ingest_file(file_path, department=target_dept)
        print(f"\n{Fore.GREEN}✔ Ingested file successfully:{Style.RESET_ALL} {doc.title}")
        print(f"   Node:       [{doc.department.upper()}]")
        print(f"   OKF Doc ID: {doc.doc_id}")
        print(f"   Chunks:     {len(doc.chunks)}")
        print(f"   Quality:    {doc.quality_score}")
        print(f"   Keywords:   {', '.join(doc.keywords[:6])}")
        audit("INGEST_FILE", role, f"Ingested {file_path} ➔ {doc.department.upper()} ({len(doc.chunks)} chunks)", username=username)
    except Exception as e:
        print(f"{Fore.RED}✖ Ingestion failed:{Style.RESET_ALL} {e}")
        audit("INGEST_FAILED", role, f"{file_path} error: {str(e)[:50]}", username=username, status="FAILURE")


def execute_ingest_directory(network: DistributedNetwork, role: str, dir_path: str, dept: str = None, username: str = "system") -> None:
    """Recursively ingest a directory of real files into authorized nodes."""
    store = get_security_store()
    if not store.can_ingest(role):
        print(f"{Fore.RED}⛔ Access Denied: Role '{role.upper()}' has read-only access and cannot ingest documents.{Style.RESET_ALL}")
        audit("INGEST_DENIED", role, f"Unauthorized directory ingestion attempt: {dir_path}", username=username, status="DENIED")
        return

    writable = store.get_writable_departments(role)
    target_dept = dept.lower() if dept else None
    if role != "admin":
        if target_dept and target_dept not in writable:
            print(f"{Fore.RED}⛔ Access Denied: '{role.upper()}' cannot ingest into '{target_dept.upper()}'. Writable nodes: {[w.upper() for w in writable]}{Style.RESET_ALL}")
            audit("INGEST_DENIED", role, f"Cross-department directory ingest blocked: {dir_path} to {target_dept.upper()}", username=username, status="DENIED")
            return
        target_dept = target_dept or writable[0]

    print(f"\n{Fore.CYAN}{'═' * 60}")
    print(f"  DAIKN BATCH DIRECTORY INGESTION: {dir_path}")
    print(f"  Role: {role.upper()} | Target Node: {target_dept.upper() if target_dept else 'AUTO-CLASSIFIED'}")
    print(f"{'═' * 60}{Style.RESET_ALL}\n")

    engine = IngestionEngine(network)
    try:
        docs = engine.ingest_directory(dir_path, default_dept=target_dept)
        total_chunks = sum(len(d.chunks) for d in docs)
        print(f"\n{Fore.GREEN}✔ Batch ingestion complete! Indexed {len(docs)} documents ({total_chunks} chunks).{Style.RESET_ALL}")
        audit("INGEST_DIR", role, f"Directory {dir_path}: {len(docs)} files, {total_chunks} chunks", username=username)
    except Exception as e:
        print(f"{Fore.RED}✖ Batch ingestion failed:{Style.RESET_ALL} {e}")
        audit("INGEST_FAILED", role, f"Directory {dir_path} error: {str(e)[:50]}", username=username, status="FAILURE")


# Backwards compatibility aliases
admin_ingest_samples = execute_ingest_samples
admin_ingest_file = execute_ingest_file
admin_ingest_directory = execute_ingest_directory


# ── View Audit Log ────────────────────────────────────────────

def show_audit_log(role: str, filter_action: str = None, limit: int = 30) -> None:
    if role != "admin":
        print(f"{Fore.RED}⛔ Access Denied: Audit log is admin-only.{Style.RESET_ALL}")
        return
    store = get_security_store()
    logs = store.get_audit_logs(limit=limit, action=filter_action)
    print(f"\n{Fore.MAGENTA}{'─' * 85}")
    print(f"  PERSISTENT AUDIT TRAIL ({len(logs)} most recent records)")
    print(f"{'─' * 85}{Style.RESET_ALL}")
    print(f"  {'TIMESTAMP':<20} {'USER':<10} {'ROLE':<18} {'ACTION':<15} {'DETAIL'}")
    print(f"  {'-'*19:<20} {'-'*9:<10} {'-'*17:<18} {'-'*14:<15} {'-'*25}")
    for entry in logs:
        status_color = Fore.GREEN if entry.get("status") == "SUCCESS" else Fore.RED
        print(f"  {entry['timestamp']:<20} {entry['username']:<10} {entry['role'].upper():<18} "
              f"{status_color}{entry['action']:<15}{Style.RESET_ALL} {entry.get('detail', '')}")
    print()


# ── User Management (Admin Only) ──────────────────────────────

def show_users(role: str) -> None:
    if role != "admin":
        print(f"{Fore.RED}⛔ Access Denied: User directory is admin-only.{Style.RESET_ALL}")
        return
    store = get_security_store()
    users = store.list_users()
    print(f"\n{Fore.CYAN}{'─' * 85}")
    print(f"  DAIKN USER DIRECTORY ({len(users)} registered enterprise accounts)")
    print(f"{'─' * 85}{Style.RESET_ALL}")
    print(f"  {'ID':<4} {'USERNAME':<12} {'FULL NAME':<22} {'ROLE':<20} {'DEPT':<12} {'STATUS'}")
    print(f"  {'-'*3:<4} {'-'*11:<12} {'-'*21:<22} {'-'*19:<20} {'-'*11:<12} {'-'*6}")
    for u in users:
        status = f"{Fore.GREEN}ACTIVE{Style.RESET_ALL}" if u["is_active"] else f"{Fore.RED}INACTIVE{Style.RESET_ALL}"
        print(f"  {u['id']:<4} {u['username']:<12} {u['name']:<22} {u['role']:<20} {str(u['department']):<12} {status}")
    print()


def admin_add_user(role: str, admin_user: str) -> None:
    if role != "admin":
        print(f"{Fore.RED}⛔ Access Denied: Only admins can add new users.{Style.RESET_ALL}")
        return
    store = get_security_store()
    print(f"\n{Fore.CYAN}--- CREATE NEW ENTERPRISE USER ---{Style.RESET_ALL}")
    username = input("Username: ").strip().lower()
    if not username:
        print(f"{Fore.RED}Username cannot be empty.{Style.RESET_ALL}")
        return
    if store.get_user(username):
        print(f"{Fore.RED}User '{username}' already exists!{Style.RESET_ALL}")
        return
    password = input("Password (min 6 chars): ").strip()
    if len(password) < 6:
        print(f"{Fore.RED}Password too short (minimum 6 characters).{Style.RESET_ALL}")
        return
    name = input("Full Name: ").strip() or username.title()
    print(f"Allowed roles: admin, hr_manager, finance_analyst, legal_counsel, it_engineer, operations_manager")
    user_role = input("Role: ").strip().lower()
    department = input(f"Department (optional: {', '.join(DEPARTMENTS)}): ").strip().lower() or None

    success = store.create_user(
        username=username,
        password=password,
        name=name,
        role=user_role,
        department=department,
        created_by=admin_user
    )
    if success:
        print(f"{Fore.GREEN}✔ User '{username}' successfully registered with salted PBKDF2 hash!{Style.RESET_ALL}\n")
    else:
        print(f"{Fore.RED}✖ Failed to create user.{Style.RESET_ALL}\n")


def admin_export_audit(role: str, format_type: str = "csv", out_path: str = None) -> None:
    if role != "admin":
        print(f"{Fore.RED}⛔ Access Denied: Audit export is admin-only.{Style.RESET_ALL}")
        return
    store = get_security_store()
    now_str = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    if format_type.lower() == "json":
        filepath = out_path or f"audit_export_{now_str}.json"
        saved = store.export_audit_json(filepath)
    else:
        filepath = out_path or f"audit_export_{now_str}.csv"
        saved = store.export_audit_csv(filepath)
    print(f"{Fore.GREEN}✔ Audit log exported successfully to:{Style.RESET_ALL} {saved}\n")


# ── Network Status ────────────────────────────────────────────

def show_status(network: DistributedNetwork, role: str) -> None:
    print(f"\n{Fore.CYAN}{'─' * 60}")
    print(f"  DAIKN DISTRIBUTED NODE STATUS")
    print(f"{'─' * 60}{Style.RESET_ALL}")
    store = get_security_store()
    permitted = store.get_role_permissions(role)
    status = network.status()
    for dept, count in status.items():
        access = (Fore.GREEN + "✔ ACCESSIBLE" if (dept in permitted or role == "admin")
                  else Fore.RED + "✖ NO ACCESS")
        print(f"  {dept.upper():<15} {count:>3} chunks   {access}{Style.RESET_ALL}")
    print()


# ── RBAC Persistent Login ─────────────────────────────────────

def login() -> tuple[str, str]:
    store = get_security_store()
    print(f"\n{Fore.CYAN}{'═' * 60}")
    print(f"  DAIKN — Distributed AI Knowledge Network")
    print(f"  Secure Enterprise Login (PBKDF2-HMAC-SHA256)")
    print(f"{'═' * 60}{Style.RESET_ALL}")
    print(f"{Fore.WHITE}Default accounts: admin / priya / ravi / meena / kiran / suresh{Style.RESET_ALL}")
    print(f"{Fore.WHITE}(Default passwords: admin@123, hr@pass, fin@pass, legal@pass, tech@pass, ops@pass){Style.RESET_ALL}\n")

    for attempt in range(3):
        username = input(f"{Fore.YELLOW}Username: {Style.RESET_ALL}").strip()
        password = input(f"{Fore.YELLOW}Password: {Style.RESET_ALL}").strip()
        user = store.authenticate(username, password)
        if user:
            role = user["role"]
            name = user.get("name", username.title())
            dept = user.get("department", "ALL")
            print(f"\n{Fore.GREEN}✔ Login successful. Welcome, {name}! Role: {role.upper()} [{dept}]{Style.RESET_ALL}")
            return user["username"], role
        else:
            print(f"{Fore.RED}✖ Invalid credentials. {2 - attempt} attempts remaining.{Style.RESET_ALL}")

    print(f"{Fore.RED}Access locked. Exiting.{Style.RESET_ALL}")
    sys.exit(1)


# ── Main CLI Loop ─────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="DAIKN CLI")
    parser.add_argument("--ingest", "--ingest-sample", dest="ingest_sample", action="store_true", help="Admin: ingest sample documents and exit")
    parser.add_argument("--ingest-file", type=str, help="Admin: ingest a single file (PDF, DOCX, TXT, MD)")
    parser.add_argument("--ingest-dir", type=str, help="Admin: ingest a directory of documents")
    parser.add_argument("--dept", type=str, choices=DEPARTMENTS, help="Target department node override")
    parser.add_argument("--list-users", action="store_true", help="Admin: list all registered users and exit")
    parser.add_argument("--export-audit", choices=["csv", "json"], nargs="?", const="csv", help="Admin: export audit log (csv/json) and exit")
    args = parser.parse_args()

    print(f"\n{Fore.CYAN}Initializing DAIKN Distributed Network...{Style.RESET_ALL}")
    network = DistributedNetwork(persist_dir="./chroma_db")
    print(f"{Fore.GREEN}✔ All 5 departmental nodes ready.{Style.RESET_ALL}")

    username, role = login()

    # CLI flag actions
    if args.list_users:
        show_users(role)
        return
    elif args.export_audit:
        admin_export_audit(role, format_type=args.export_audit)
        return
    elif args.ingest_sample:
        admin_ingest_samples(network, role)
        return
    elif args.ingest_file:
        admin_ingest_file(network, role, args.ingest_file, dept=args.dept)
        return
    elif args.ingest_dir:
        admin_ingest_directory(network, role, args.ingest_dir, dept=args.dept)
        return

    # Interactive loop
    print(f"\n{Fore.WHITE}Commands: 'status' | 'users' | 'adduser' | 'audit [filter]' | 'export-audit [csv|json]' | 'ingest' | 'quit' | or ask any question{Style.RESET_ALL}\n")
    while True:
        try:
            user_input = input(f"{Fore.CYAN}DAIKN > {Style.RESET_ALL}").strip()
        except (KeyboardInterrupt, EOFError):
            print(f"\n{Fore.YELLOW}Goodbye.{Style.RESET_ALL}")
            break

        if not user_input:
            continue
        elif user_input.lower() in ("quit", "exit"):
            audit("LOGOUT", role, f"User '{username}' logged out", username=username)
            print(f"{Fore.YELLOW}Session ended. Goodbye!{Style.RESET_ALL}")
            break
        elif user_input.lower() == "status":
            show_status(network, role)
        elif user_input.lower() == "users":
            show_users(role)
        elif user_input.lower() == "adduser":
            admin_add_user(role, username)
        elif user_input.lower().startswith("export-audit"):
            parts = user_input.split()
            fmt = parts[1] if len(parts) > 1 else "csv"
            admin_export_audit(role, format_type=fmt)
        elif user_input.lower().startswith("audit"):
            parts = user_input.split()
            filter_act = parts[1] if len(parts) > 1 else None
            show_audit_log(role, filter_action=filter_act)
        elif user_input.lower().startswith("ingest"):
            parts = user_input.split()
            if len(parts) == 1:
                # Interactive prompt
                if role != "admin":
                    print(f"{Fore.RED}⛔ Access Denied: Only admins can ingest documents.{Style.RESET_ALL}")
                    audit("INGEST_DENIED", role, "Unauthorized ingestion attempt", username=username, status="DENIED")
                    continue
                print(f"\n{Fore.CYAN}--- INGESTION MENU ---{Style.RESET_ALL}")
                print("1) Ingest sample benchmark dataset")
                print("2) Ingest a file (PDF, DOCX, TXT, MD)")
                print("3) Ingest a directory (batch recursive)")
                choice = input("Select option (1-3): ").strip()
                if choice == "1":
                    admin_ingest_samples(network, role)
                elif choice == "2":
                    fpath = input("Enter file path: ").strip()
                    dname = input(f"Target department (optional: {', '.join(DEPARTMENTS)}): ").strip() or None
                    admin_ingest_file(network, role, fpath, dept=dname)
                elif choice == "3":
                    dpath = input("Enter directory path: ").strip()
                    dname = input(f"Target department (optional: {', '.join(DEPARTMENTS)}): ").strip() or None
                    admin_ingest_directory(network, role, dpath, dept=dname)
                else:
                    print(f"{Fore.RED}Invalid option.{Style.RESET_ALL}")
            elif len(parts) >= 2:
                target_path = parts[1]
                dept_override = parts[2] if len(parts) > 2 else None
                p = Path(target_path)
                if p.is_dir():
                    admin_ingest_directory(network, role, str(p), dept=dept_override)
                elif p.is_file():
                    admin_ingest_file(network, role, str(p), dept=dept_override)
                else:
                    print(f"{Fore.RED}Path not found: {target_path}{Style.RESET_ALL}")
        else:
            audit("QUERY", role, user_input[:60], username=username)
            store = get_security_store()
            permitted = store.get_role_permissions(role) if role != "admin" else DEPARTMENTS
            run_query_pipeline(user_input, role, network, permitted=permitted)


if __name__ == "__main__":
    main()

