"""
DAIKN — Distributed AI Knowledge Network
Security, RBAC & Persistent Audit Storage Engine

Features:
  - SQLite persistence for users, roles, and audit trail
  - PBKDF2-HMAC-SHA256 password hashing with 128-bit cryptographic salt
  - Constant-time password comparison (prevents timing attacks)
  - Pre-seeded enterprise users and departmental permissions
  - Comprehensive immutable audit logging with filtering and export (CSV/JSON)
"""

import os
import sqlite3
import hashlib
import secrets
import hmac
import datetime
import time
import csv
import json
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple

DEFAULT_DB_PATH = os.environ.get("DAIKN_DB_PATH", str(Path(__file__).parent / "daikn_security.db"))

# Default Enterprise Role Hierarchy & Department Access
DEFAULT_ROLE_PERMISSIONS: Dict[str, List[str]] = {
    "admin":              ["finance", "legal", "hr", "operations", "technical", "marketing"],
    "hr_manager":         ["hr", "operations"],
    "finance_analyst":    ["finance", "operations"],
    "legal_counsel":      ["legal", "hr"],
    "it_engineer":        ["technical", "operations"],
    "operations_manager": ["operations"],
    "marketing_manager":  ["marketing", "operations"],
    "employee":           ["hr", "operations"],  # Read-only general staff
}

# Departmental Write/Ingestion Rights (Department Heads manage their own node)
ROLE_WRITE_PERMISSIONS: Dict[str, List[str]] = {
    "admin":              ["finance", "legal", "hr", "operations", "technical", "marketing"],
    "hr_manager":         ["hr"],
    "finance_analyst":    ["finance"],
    "legal_counsel":      ["legal"],
    "it_engineer":        ["technical"],
    "operations_manager": ["operations"],
    "marketing_manager":  ["marketing"],
    "employee":           [],  # Read-only (no write/ingest privileges)
}

# Default Pre-Seeded Enterprise Users
DEFAULT_SEED_USERS = [
    {
        "username":   "admin",
        "password":   "admin@123",
        "name":       "System Administrator",
        "role":       "admin",
        "department": "ALL",
    },
    {
        "username":   "priya",
        "password":   "hr@pass",
        "name":       "Priya Sharma",
        "role":       "hr_manager",
        "department": "hr",
    },
    {
        "username":   "ravi",
        "password":   "fin@pass",
        "name":       "Ravi Kumar",
        "role":       "finance_analyst",
        "department": "finance",
    },
    {
        "username":   "meena",
        "password":   "legal@pass",
        "name":       "Meena Iyer",
        "role":       "legal_counsel",
        "department": "legal",
    },
    {
        "username":   "kiran",
        "password":   "tech@pass",
        "name":       "Kiran Patel",
        "role":       "it_engineer",
        "department": "technical",
    },
    {
        "username":   "suresh",
        "password":   "ops@pass",
        "name":       "Suresh Nair",
        "role":       "operations_manager",
        "department": "operations",
    },
    {
        "username":   "anil",
        "password":   "user@pass",
        "name":       "Anil Verma",
        "role":       "employee",
        "department": "general",
    },
    {
        "username":   "neha",
        "password":   "marketing@pass",
        "name":       "Neha Reddy",
        "role":       "marketing_manager",
        "department": "marketing",
    },
]


from contextlib import contextmanager

@contextmanager
def db_session(db_path: str = DEFAULT_DB_PATH):
    """Context manager for SQLite database connection that ensures proper closing."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
    finally:
        conn.close()


def hash_password(password: str, salt: Optional[str] = None) -> Tuple[str, str]:
    """
    Hash a password using PBKDF2-HMAC-SHA256 with 100,000 iterations.
    Returns (hex_hash, hex_salt).
    """
    if salt is None:
        salt = secrets.token_hex(16)  # 128-bit random salt
    pwd_bytes = password.encode("utf-8")
    salt_bytes = bytes.fromhex(salt)
    pwd_hash = hashlib.pbkdf2_hmac("sha256", pwd_bytes, salt_bytes, 100_000).hex()
    return pwd_hash, salt


def verify_password(password: str, stored_hash: str, stored_salt: str) -> bool:
    """Verify a plain password against stored PBKDF2 hash using constant-time comparison."""
    computed_hash, _ = hash_password(password, stored_salt)
    return hmac.compare_digest(computed_hash, stored_hash)


class SecurityStore:
    """
    SQLite-backed Security & Audit Engine.
    Handles users, password hashes, role permissions, and immutable audit logs.
    """

    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        self.db_path = db_path
        self._init_db()

    def _init_db(self) -> None:
        """Create tables if they don't exist and seed default users and permissions."""
        with db_session(self.db_path) as conn:
            # 1. Users Table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL COLLATE NOCASE,
                    password_hash TEXT NOT NULL,
                    salt TEXT NOT NULL,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL,
                    department TEXT,
                    created_at TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1
                );
            """)

            # 2. Role Permissions Table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS role_permissions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL,
                    department TEXT NOT NULL,
                    can_read INTEGER NOT NULL DEFAULT 1,
                    can_write INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    UNIQUE(role, department)
                );
            """)

            # 3. Audit Logs Table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    username TEXT NOT NULL,
                    role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    detail TEXT,
                    status TEXT NOT NULL DEFAULT 'SUCCESS',
                    ip_address TEXT NOT NULL DEFAULT '127.0.0.1',
                    prev_hash TEXT NOT NULL DEFAULT '',
                    row_hash TEXT NOT NULL DEFAULT ''
                );
            """)
            # Stores made before the hash chain predate its columns.
            columns = {r["name"] for r in conn.execute("PRAGMA table_info(audit_logs)").fetchall()}
            for name in ("prev_hash", "row_hash"):
                if name not in columns:
                    conn.execute(f"ALTER TABLE audit_logs ADD COLUMN {name} TEXT NOT NULL DEFAULT ''")

            # 4. Sessions Table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    username TEXT NOT NULL,
                    name TEXT,
                    role TEXT NOT NULL,
                    department TEXT,
                    created_at TEXT NOT NULL,
                    expires_at REAL NOT NULL
                );
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions(expires_at)
            """)

            # 4. Policy Conflicts Table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS policy_conflicts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    dept_a TEXT NOT NULL,
                    dept_b TEXT NOT NULL,
                    doc_a_title TEXT NOT NULL,
                    doc_a_excerpt TEXT NOT NULL,
                    doc_b_title TEXT NOT NULL,
                    doc_b_excerpt TEXT NOT NULL,
                    severity TEXT NOT NULL DEFAULT 'WARNING',
                    category TEXT NOT NULL DEFAULT 'COMPLIANCE',
                    root_cause TEXT NOT NULL,
                    recommended_resolution TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ACTIVE',
                    resolved_by TEXT,
                    resolution_note TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
            """)
            conn.commit()

            # Seed/sync default roles permissions
            now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            for role, depts in DEFAULT_ROLE_PERMISSIONS.items():
                for dept in depts:
                    can_write = 1 if dept in ROLE_WRITE_PERMISSIONS.get(role, []) else 0
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO role_permissions 
                        (role, department, can_read, can_write, created_at)
                        VALUES (?, ?, 1, ?, ?)
                        """,
                        (role, dept, can_write, now_str)
                    )
                    # Update write permission to ensure department heads have write access even in existing DBs
                    if can_write:
                        conn.execute(
                            "UPDATE role_permissions SET can_write = 1 WHERE role = ? AND department = ?",
                            (role, dept)
                        )
            conn.commit()

            # Seed default enterprise users if missing
            for u in DEFAULT_SEED_USERS:
                row = conn.execute("SELECT id FROM users WHERE username = ?", (u["username"],)).fetchone()
                if not row:
                    pwd_hash, salt = hash_password(u["password"])
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO users 
                        (username, password_hash, salt, name, role, department, created_at, is_active)
                        VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                        """,
                        (u["username"], pwd_hash, salt, u["name"], u["role"], u["department"], now_str)
                    )
            conn.commit()

            # Seed default cross-node policy conflicts if missing
            self.seed_default_conflicts(conn)

    # ── User Management ───────────────────────────────────────

    def authenticate(self, username: str, password: str, ip_address: str = "127.0.0.1") -> Optional[Dict[str, Any]]:
        """
        Authenticate a user by username and password.
        Returns user dictionary if valid and active, else None.
        Logs authentication event to audit log.
        """
        username_clean = username.strip().lower()
        with db_session(self.db_path) as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ? AND is_active = 1",
                (username_clean,)
            ).fetchone()

            if not row:
                self.log_event(
                    action="LOGIN_FAILED",
                    role="unknown",
                    username=username_clean,
                    detail=f"Authentication failed: username not found or inactive",
                    status="FAILURE",
                    ip_address=ip_address
                )
                return None

            user = dict(row)
            if verify_password(password, user["password_hash"], user["salt"]):
                self.log_event(
                    action="LOGIN",
                    role=user["role"],
                    username=user["username"],
                    detail=f"User authenticated successfully",
                    status="SUCCESS",
                    ip_address=ip_address
                )
                # Don't expose hash/salt in returned user dict
                del user["password_hash"]
                del user["salt"]
                return user
            else:
                self.log_event(
                    action="LOGIN_FAILED",
                    role=user["role"],
                    username=user["username"],
                    detail=f"Authentication failed: invalid password",
                    status="FAILURE",
                    ip_address=ip_address
                )
                return None

    def create_user(
        self,
        username: str,
        password: str,
        name: str,
        role: str,
        department: Optional[str] = None,
        created_by: str = "admin"
    ) -> bool:
        """Create a new user with salted hashed password."""
        username_clean = username.strip().lower()
        pwd_hash, salt = hash_password(password)
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        try:
            with db_session(self.db_path) as conn:
                conn.execute(
                    """
                    INSERT INTO users (username, password_hash, salt, name, role, department, created_at, is_active)
                    VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                    """,
                    (username_clean, pwd_hash, salt, name.strip(), role.strip().lower(), department, now_str)
                )
                conn.commit()

            self.log_event(
                action="USER_CREATED",
                role="admin",
                username=created_by,
                detail=f"Created user '{username_clean}' (role: {role}, dept: {department})",
                status="SUCCESS"
            )
            return True
        except sqlite3.IntegrityError:
            return False

    def get_user(self, username: str) -> Optional[Dict[str, Any]]:
        """Retrieve user details by username (excluding password credentials)."""
        with db_session(self.db_path) as conn:
            row = conn.execute(
                "SELECT id, username, name, role, department, created_at, is_active FROM users WHERE username = ?",
                (username.strip().lower(),)
            ).fetchone()
            return dict(row) if row else None

    def list_users(self) -> List[Dict[str, Any]]:
        """List all users."""
        with db_session(self.db_path) as conn:
            rows = conn.execute(
                "SELECT id, username, name, role, department, created_at, is_active FROM users ORDER BY id ASC"
            ).fetchall()
            return [dict(r) for r in rows]

    def update_password(self, username: str, new_password: str, updated_by: str = "admin") -> bool:
        """Update a user's password."""
        pwd_hash, salt = hash_password(new_password)
        with db_session(self.db_path) as conn:
            cur = conn.execute(
                "UPDATE users SET password_hash = ?, salt = ? WHERE username = ?",
                (pwd_hash, salt, username.strip().lower())
            )
            conn.commit()
            if cur.rowcount > 0:
                self.log_event(
                    action="PASSWORD_UPDATED",
                    role="admin",
                    username=updated_by,
                    detail=f"Password updated for user '{username}'",
                    status="SUCCESS"
                )
                return True
            return False

    def deactivate_user(self, username: str, deactivated_by: str = "admin") -> bool:
        """Deactivate a user account."""
        with db_session(self.db_path) as conn:
            cur = conn.execute(
                "UPDATE users SET is_active = 0 WHERE username = ?",
                (username.strip().lower(),)
            )
            conn.commit()
            if cur.rowcount > 0:
                self.log_event(
                    action="USER_DEACTIVATED",
                    role="admin",
                    username=deactivated_by,
                    detail=f"User '{username}' deactivated",
                    status="SUCCESS"
                )
                return True
            return False

    # ── Role Permissions ──────────────────────────────────────

    def get_role_permissions(self, role: str) -> List[str]:
        """Get accessible departments for a role."""
        with db_session(self.db_path) as conn:
            rows = conn.execute(
                "SELECT department FROM role_permissions WHERE role = ? AND can_read = 1",
                (role.strip().lower(),)
            ).fetchall()
            if rows:
                return [r["department"] for r in rows]
            # Fallback to default permissions map
            return DEFAULT_ROLE_PERMISSIONS.get(role, [])

    def get_writable_departments(self, role: str) -> List[str]:
        """Get departments where the role has write/ingest permissions."""
        if role == "admin":
            return ["finance", "legal", "hr", "operations", "technical", "marketing"]
        with db_session(self.db_path) as conn:
            rows = conn.execute(
                "SELECT department FROM role_permissions WHERE role = ? AND can_write = 1",
                (role.strip().lower(),)
            ).fetchall()
            if rows:
                return [r["department"] for r in rows]
            return ROLE_WRITE_PERMISSIONS.get(role.strip().lower(), [])

    def can_ingest(self, role: str, department: Optional[str] = None) -> bool:
        """
        Check if role has permission to ingest documents.
        If department is specified, checks write permission for that node.
        If department is None, checks if role has write permission for ANY node.
        """
        if role == "admin":
            return True
        writable = self.get_writable_departments(role)
        if not writable:
            return False
        if department is None:
            return len(writable) > 0
        return department.strip().lower() in [d.lower() for d in writable]

    def has_department_access(self, role: str, department: str) -> bool:
        """Check if role has read access to department."""
        if role == "admin":
            return True
        permitted = self.get_role_permissions(role)
        return department.lower() in [d.lower() for d in permitted]

    # ── Sessions ───────────────────────────────────────────────

    def create_session(self, token: str, user: Dict[str, Any], ttl_seconds: int) -> Dict[str, Any]:
        """Open a session. It is stored, so it survives a restart."""
        now = time.time()
        session = {
            "token": token,
            "username": user["username"],
            "name": user.get("name", user["username"].title()),
            "role": user["role"],
            "department": user.get("department", "ALL"),
            "created_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "expires_at": now + ttl_seconds,
        }
        with db_session(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO sessions (token, username, name, role, department, created_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (session["token"], session["username"], session["name"], session["role"],
                 session["department"], session["created_at"], session["expires_at"])
            )
            conn.commit()
        return session

    def get_session(self, token: str) -> Optional[Dict[str, Any]]:
        """The session behind a token, or None if it is unknown or expired."""
        with db_session(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT * FROM sessions WHERE token = ?", (token,)
            ).fetchone()
            if row is None:
                return None
            if row["expires_at"] <= time.time():
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
                conn.commit()
                return None
            return dict(row)

    def delete_session(self, token: str) -> None:
        with db_session(self.db_path) as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.commit()

    def delete_user_sessions(self, username: str) -> None:
        """End every session of one account."""
        with db_session(self.db_path) as conn:
            conn.execute("DELETE FROM sessions WHERE username = ?", (username,))
            conn.commit()

    def list_session_tokens(self) -> List[str]:
        with db_session(self.db_path) as conn:
            rows = conn.execute("SELECT token FROM sessions").fetchall()
            return [r["token"] for r in rows]

    def purge_expired_sessions(self) -> int:
        with db_session(self.db_path) as conn:
            cursor = conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (time.time(),))
            conn.commit()
            return cursor.rowcount

    # ── Audit Trail ───────────────────────────────────────────

    @staticmethod
    def _row_hash(prev_hash: str, now_str: str, username: str, role: str,
                  action: str, detail: str, status: str, ip_address: str) -> str:
        """Hash of one audit row together with the hash of the row before it."""
        payload = "|".join([prev_hash, now_str, username, role, action,
                            detail or "", status, ip_address])
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def log_event(
        self,
        action: str,
        role: str,
        detail: str = "",
        username: str = "system",
        status: str = "SUCCESS",
        ip_address: str = "127.0.0.1"
    ) -> int:
        """
        Record an audit log entry.

        Each row carries the hash of the row before it, so an edited or
        removed row breaks the chain and verify_audit_chain says where.
        Returns the inserted log record ID.
        """
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with db_session(self.db_path) as conn:
            # Read the previous hash and write the row under one write lock:
            # two processes must not both chain from the same row.
            conn.execute("BEGIN IMMEDIATE")
            prev = conn.execute(
                "SELECT row_hash FROM audit_logs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev_hash = prev["row_hash"] if prev else ""
            row_hash = self._row_hash(prev_hash, now_str, username, role,
                                      action, detail, status, ip_address)
            cur = conn.execute(
                """
                INSERT INTO audit_logs (timestamp, username, role, action, detail, status, ip_address, prev_hash, row_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (now_str, username, role, action, detail, status, ip_address, prev_hash, row_hash)
            )
            conn.commit()
            return cur.lastrowid

    def verify_audit_chain(self) -> Dict[str, Any]:
        """
        Walk the audit trail and report the first row that does not fit.

        Returns {"intact": bool, "rows": int, "broken_at": id or None}.
        """
        with db_session(self.db_path) as conn:
            rows = conn.execute(
                "SELECT id, timestamp, username, role, action, detail, status, ip_address, prev_hash, row_hash "
                "FROM audit_logs ORDER BY id ASC"
            ).fetchall()
            prev_hash = ""
            chained = 0
            for row in rows:
                if not row["row_hash"]:
                    # A row written before the chain existed: it starts the chain.
                    if chained:
                        return {"intact": False, "rows": len(rows), "broken_at": row["id"]}
                    continue
                expected = self._row_hash(prev_hash, row["timestamp"], row["username"],
                                          row["role"], row["action"], row["detail"],
                                          row["status"], row["ip_address"])
                if row["row_hash"] != expected or row["prev_hash"] != prev_hash:
                    return {"intact": False, "rows": len(rows), "broken_at": row["id"]}
                prev_hash = row["row_hash"]
                chained += 1
        return {"intact": True, "rows": len(rows), "chained": chained, "broken_at": None}

    def get_audit_logs(
        self,
        limit: int = 50,
        action: Optional[str] = None,
        username: Optional[str] = None,
        role: Optional[str] = None,
        status: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Retrieve audit log entries with optional filtering."""
        query = "SELECT * FROM audit_logs WHERE 1=1"
        params: list[Any] = []

        if action:
            query += " AND action LIKE ?"
            params.append(f"%{action}%")
        if username:
            query += " AND username = ?"
            params.append(username)
        if role:
            query += " AND role = ?"
            params.append(role)
        if status:
            query += " AND status = ?"
            params.append(status)

        query += " ORDER BY id DESC LIMIT ?"
        params.append(limit)

        with db_session(self.db_path) as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def export_audit_csv(
        self,
        filepath: str,
        action: Optional[str] = None,
        username: Optional[str] = None,
        role: Optional[str] = None,
        status: Optional[str] = None,
    ) -> str:
        """Export the audit trail to a CSV file with optional filtering."""
        logs = self.get_audit_logs(limit=10000, action=action, username=username, role=role, status=status)
        logs.reverse()  # Chronological order

        p = Path(filepath)
        p.parent.mkdir(parents=True, exist_ok=True)

        fieldnames = ["id", "timestamp", "username", "role", "action", "detail", "status", "ip_address", "prev_hash", "row_hash"]
        with open(p, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for row in logs:
                writer.writerow({k: row.get(k, "") for k in fieldnames})

        return str(p.resolve())

    def export_audit_json(
        self,
        filepath: str,
        action: Optional[str] = None,
        username: Optional[str] = None,
        role: Optional[str] = None,
        status: Optional[str] = None,
    ) -> str:
        """Export the audit trail to a JSON file with optional filtering."""
        logs = self.get_audit_logs(limit=10000, action=action, username=username, role=role, status=status)
        logs.reverse()

        p = Path(filepath)
        p.parent.mkdir(parents=True, exist_ok=True)

        with open(p, "w", encoding="utf-8") as f:
            json.dump(logs, f, indent=2)

        return str(p.resolve())

    # ── Policy Conflicts Engine ───────────────────────────────

    def seed_default_conflicts(self, conn=None) -> None:
        """Seed realistic enterprise cross-node policy conflicts if table is empty."""
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conflicts_data = [
            {
                "title": "WFH Ergonomic Subsidy Submission Deadline Conflict",
                "dept_a": "hr",
                "dept_b": "finance",
                "doc_a_title": "HR Hybrid & Remote Work Policy 2024",
                "doc_a_excerpt": "The company provides a one-time home office equipment subsidy of $750 for new remote hires... Expense receipts must be submitted via the HR Portal within 45 days of hire.",
                "doc_b_title": "Finance Expense Reimbursement Policy 2024",
                "doc_b_excerpt": "All employees must submit expense claims within 30 days of incurring the expense using the Finance portal. Claims submitted beyond 30 days will not be processed without explicit CFO approval.",
                "severity": "CRITICAL",
                "category": "EXPENSE_TIMELINE",
                "root_cause": "HR grants a 45-day claim window for new hire equipment receipts, whereas Finance strict financial controls automatically reject any claim submitted after 30 days without CFO exception, creating reimbursement rejections and employee friction.",
                "recommended_resolution": "Harmonize submission window: Update Finance expense policy to explicitly authorize a 45-day submission window for remote onboarding equipment, or synchronize HR policy to enforce 30 days.",
            },
            {
                "title": "Probationary Duration Discrepancy for Remote Work Eligibility",
                "dept_a": "hr",
                "dept_b": "operations",
                "doc_a_title": "HR Global Hybrid Work Policy 2024",
                "doc_a_excerpt": "Full-time permanent employees who have successfully completed their 90-day probationary period are eligible for hybrid work. Employees may work remotely up to 3 days per week with manager approval.",
                "doc_b_title": "Recruitment & Onboarding Guidelines 2024",
                "doc_b_excerpt": "Probation period is 6 months for all positions, during which performance is reviewed monthly. Salary increments are processed annually in April based on performance appraisal scores.",
                "severity": "WARNING",
                "category": "PROBATION_PERIOD",
                "root_cause": "Hybrid work documentation specifies a 90-day probation for remote eligibility, but company recruitment standards prescribe a 6-month probation. Managers lack clarity on remote eligibility between months 3 and 6.",
                "recommended_resolution": "Clarify that total enterprise probation is 6 months, but an interim 90-day performance review unlocks hybrid work privileges for candidates in good standing.",
            },
            {
                "title": "Post-Employment Non-Disclosure and Confidentiality Horizon",
                "dept_a": "legal",
                "dept_b": "hr",
                "doc_a_title": "Legal Non-Disclosure Agreement Standard Terms",
                "doc_a_excerpt": "Confidentiality obligations extend for 3 years post-employment. Violation of NDA terms may result in disciplinary action including termination and legal proceedings.",
                "doc_b_title": "HR Employee Separation Guidelines",
                "doc_b_excerpt": "Employees departing the organization are reminded of proprietary asset protection and ongoing confidentiality covenants covering proprietary trade secrets in perpetuity.",
                "severity": "CRITICAL",
                "category": "COMPLIANCE",
                "root_cause": "Legal NDA establishes a finite 3-year post-employment confidentiality horizon, whereas HR separation handbook claims perpetual confidentiality, risking unenforceability in Indian courts under Section 27 of the Contract Act.",
                "recommended_resolution": "Reconcile exit documentation with the master NDA contract: Differentiate general commercial data (3-year horizon) from proprietary core IP/source code (perpetual protection where lawful).",
            },
            {
                "title": "Procurement Bidding Limit vs. Advance Vendor Approval",
                "dept_a": "finance",
                "dept_b": "operations",
                "doc_a_title": "Finance Expense Reimbursement Policy 2024",
                "doc_a_excerpt": "Advance payments to vendors exceeding INR 50,000 require CFO approval. All vendor payments are processed within 30 days of invoice submission.",
                "doc_b_title": "Operations Vendor Management and SLA Policy",
                "doc_b_excerpt": "Procurement above INR 10 Lakhs requires a competitive bidding process with minimum 3 vendor quotations. New vendor onboarding takes a minimum of 15 business days.",
                "severity": "WARNING",
                "category": "PROCUREMENT_THRESHOLD",
                "root_cause": "Operations allows sole-source vendor contracting up to 10 Lakhs, yet Finance mandates executive CFO sign-off on any advance payment above 50,000 INR, stalling critical vendor work orders between 50K and 10L.",
                "recommended_resolution": "Establish unified procurement approval tiers: Add a streamlined Finance payment pre-approval threshold for standard Operations vendors under 10 Lakhs with validated contracts.",
            },
            {
                "title": "Offboarding Account Deprovisioning SLA Mismatch",
                "dept_a": "technical",
                "dept_b": "hr",
                "doc_a_title": "IT Security Policy and Access Control",
                "doc_a_excerpt": "Terminated employee accounts are disabled within 2 hours of HR notification. Security incidents must be reported to the IT Security team immediately.",
                "doc_b_title": "HR Employee Separation Guidelines",
                "doc_b_excerpt": "HR Business Partners submit the final separation notification to IT and Payroll by end of the final working day (6:00 PM).",
                "severity": "ADVISORY",
                "category": "SECURITY_SOP",
                "root_cause": "IT mandates immediate 2-hour account deactivation upon notification, but HR batches departure notifications at end-of-day, creating an exposure window where departed staff retain system access post exit interview.",
                "recommended_resolution": "Automate offboarding triggers: Integrate HR management system directly with IT Identity Provider (IdP) for immediate automated credential revocation upon exit interview completion.",
            }
        ]

        def _do_seed(c):
            count = c.execute("SELECT COUNT(*) FROM policy_conflicts").fetchone()[0]
            if count == 0:
                for item in conflicts_data:
                    c.execute("""
                        INSERT INTO policy_conflicts (
                            title, dept_a, dept_b, doc_a_title, doc_a_excerpt,
                            doc_b_title, doc_b_excerpt, severity, category,
                            root_cause, recommended_resolution, status, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE', ?, ?)
                    """, (
                        item["title"], item["dept_a"], item["dept_b"],
                        item["doc_a_title"], item["doc_a_excerpt"],
                        item["doc_b_title"], item["doc_b_excerpt"],
                        item["severity"], item["category"],
                        item["root_cause"], item["recommended_resolution"],
                        now_str, now_str
                    ))
                c.commit()

        if conn is not None:
            _do_seed(conn)
        else:
            with db_session(self.db_path) as c:
                _do_seed(c)

    def get_conflicts(
        self,
        role: str,
        department: Optional[str] = None,
        status: Optional[str] = None,
        severity: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Get policy conflicts filtered by role permissions and optional query parameters.
        - admin: can see all conflicts across all nodes
        - department managers: can see conflicts where dept_a or dept_b matches their department
        - employee: strictly blocked (empty list)
        """
        if role == "employee":
            return []

        with db_session(self.db_path) as conn:
            query = "SELECT * FROM policy_conflicts WHERE 1=1"
            params: List[Any] = []

            # RBAC filter for non-admin
            if role != "admin":
                user_dept = (department or "").lower()
                if not user_dept or user_dept == "all":
                    for d in ["hr", "finance", "legal", "technical", "operations"]:
                        if d in role:
                            user_dept = d
                            break

                if user_dept:
                    query += " AND (dept_a = ? OR dept_b = ?)"
                    params.extend([user_dept, user_dept])

            if status:
                query += " AND status = ?"
                params.append(status.upper())

            if severity:
                query += " AND severity = ?"
                params.append(severity.upper())

            query += " ORDER BY CASE severity WHEN 'CRITICAL' THEN 1 WHEN 'WARNING' THEN 2 ELSE 3 END, id ASC"

            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def resolve_conflict(
        self,
        conflict_id: int,
        username: str,
        resolution_note: str,
        role: str = "admin",
        user_dept: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Resolve a conflict with audit logging, respecting role permissions."""
        if role == "employee":
            return None

        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with db_session(self.db_path) as conn:
            row = conn.execute("SELECT * FROM policy_conflicts WHERE id = ?", (conflict_id,)).fetchone()
            if not row:
                return None
            conflict = dict(row)

            # Check manager authorization: must be admin or belong to dept_a/dept_b
            if role != "admin":
                dept_clean = (user_dept or "").lower()
                if dept_clean not in [conflict["dept_a"], conflict["dept_b"]]:
                    return None

            conn.execute("""
                UPDATE policy_conflicts
                SET status = 'RESOLVED',
                    resolved_by = ?,
                    resolution_note = ?,
                    updated_at = ?
                WHERE id = ?
            """, (username, resolution_note, now_str, conflict_id))
            conn.commit()

            updated = conn.execute("SELECT * FROM policy_conflicts WHERE id = ?", (conflict_id,)).fetchone()

        self.log_event(
            action="CONFLICT_RESOLVED",
            role=role,
            username=username,
            detail=f"Resolved conflict #{conflict_id} '{conflict['title']}': {resolution_note[:100]}",
            status="SUCCESS"
        )
        return dict(updated) if updated else None

# Singleton instance for general use across DAIKN
_STORE_INSTANCE: Optional[SecurityStore] = None

def get_security_store(db_path: str = DEFAULT_DB_PATH) -> SecurityStore:
    """Get or initialize the global SecurityStore instance."""
    global _STORE_INSTANCE
    if _STORE_INSTANCE is None or _STORE_INSTANCE.db_path != db_path:
        _STORE_INSTANCE = SecurityStore(db_path=db_path)
    return _STORE_INSTANCE
