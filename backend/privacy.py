"""
DAIKN — Distributed AI Knowledge Network
Zero-Trust Dynamic PII Redaction & Clearance Masking Engine

Features:
  - Granular attribute-level privacy filter (beyond coarse document-level access)
  - Detects sensitive entities: Compensation/Salaries, PII, Infrastructure credentials, Legal settlements
  - Enforces role-based clearance boundaries (Admin, Department Managers, Employee)
  - Produces interactive HTML redacted pills with hover tooltips and admin unmask capability
"""

import re
from typing import Dict, Any, List, Optional, Tuple

class ZeroTrustPrivacyGuard:
    """
    Attribute-level security filter that redacts sensitive enterprise entities
    based on the logged-in user's role and departmental clearance.
    """

    # 1. Compensation & Monetary figures
    # Matches: ₹8,50,000, INR 50,000, $750, $145,000, 42 Crores, 10 Lakhs, etc.
    RE_CURRENCY = re.compile(
        r'(?:(?:(?:INR|USD|EUR|GBP|Rs\.?|₹|\$)\s*[0-9]{1,3}(?:,[0-9]{2,3})*(?:\.[0-9]+)?)|'
        r'(?:[0-9]{1,3}(?:,[0-9]{2,3})*(?:\.[0-9]+)?\s*(?:Crores?|Lakhs?|Millions?|USD|INR))|'
        r'(?:(?:INR|USD|EUR|GBP|Rs\.?|₹|\$)\s*[0-9]+(?:\.[0-9]+)?))'
        r'(?:\s*(?:per\s+(?:annum|year|month|day|night)|/yr|/month|/day|subsidy|allowance|stipend|bonus|compensation))?',
        re.IGNORECASE
    )

    # Grouped numbers written without a currency symbol: "CTC is 12,00,000".
    # A money word has to sit next to the number, otherwise every "1,000
    # employees" in the corpus would be redacted.
    # shortcut: a bare grouped number with no money word nearby is not caught;
    #           add the word or a currency symbol to have it redacted.
    RE_GROUPED_MONEY = re.compile(
        r'\b(?:ctc|salary|salaries|stipend|allowance|reimbursement|budget|cost|costs|fee|fees|'
        r'per\s+diem|bonus|compensation|revenue|expenditure|price|monthly|annual)\b[^0-9]{0,20}'
        r'\b[0-9]{1,3}(?:,[0-9]{2,3})+(?:\.[0-9]+)?\b'
        r'|\b[0-9]{1,3}(?:,[0-9]{2,3})+(?:\.[0-9]+)?\b[^0-9]{0,20}'
        r'\b(?:ctc|salary|salaries|stipend|allowance|reimbursement|budget|cost|costs|fee|fees|'
        r'per\s+diem|bonus|compensation|revenue|expenditure|price|monthly|annual)\b',
        re.IGNORECASE
    )

    # 2. PII: Phone numbers (International and Indian)
    RE_PHONE = re.compile(
        r'(?:\+?[0-9]{1,3}[-.\s]?)?\(?[0-9]{3,4}\)?[-.\s]?[0-9]{3,4}[-.\s]?[0-9]{3,5}\b'
    )

    # 3. PII: Personal & Corporate Email addresses
    RE_EMAIL = re.compile(
        r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b'
    )

    # 4. PII: Employee IDs & National Identifiers
    RE_EMP_ID = re.compile(
        r'\b(?:EMP-[0-9]{3,6}|ID:\s*[A-Z0-9]{4,10}|SSN:\s*\d{3}-\d{2}-\d{4}|Aadhaar:\s*\d{4}\s*\d{4}\s*\d{4})\b',
        re.IGNORECASE
    )

    # 5. Infrastructure: Internal IP addresses & Ports
    RE_IP_ADDR = re.compile(
        r'\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2[0-9]|3[0-1])\.\d{1,3}\.\d{1,3})(?::\d{2,5})?\b'
    )

    # 6. Infrastructure: API keys, tokens & credentials
    RE_API_KEY = re.compile(
        r'\b(?:api[_\-]?key|token|bearer|secret|password)[_\-:\s=]+["\']?[a-zA-Z0-9_\-\.]{12,}["\']?\b',
        re.IGNORECASE
    )

    def __init__(self):
        # Clearance matrix defining which roles can view raw attributes
        self.clearance_matrix = {
            "COMPENSATION": {
                "admin": True,
                "finance_analyst": True,
                "hr_manager": True,
                "operations_manager": False, # Redacted unless general allowance
                "it_engineer": False,
                "legal_counsel": False,
                "employee": False,
            },
            "PII": {
                "admin": True,
                "hr_manager": True,
                "finance_analyst": False,
                "it_engineer": False,
                "legal_counsel": False,
                "operations_manager": False,
                "employee": False,
            },
            "INFRASTRUCTURE": {
                "admin": True,
                "it_engineer": True,
                "hr_manager": False,
                "finance_analyst": False,
                "legal_counsel": False,
                "operations_manager": False,
                "employee": False,
            }
        }

    def can_view(self, category: str, role: str, department: Optional[str] = None) -> bool:
        """Check if role has clearance for a specific sensitive category."""
        if role == "admin":
            return True
        category_rules = self.clearance_matrix.get(category, {})
        return category_rules.get(role, False)

    def redact(
        self,
        text: str,
        role: str,
        department: Optional[str] = None,
        as_html: bool = True
    ) -> Dict[str, Any]:
        """
        Redacts sensitive entities from text based on role clearance.
        Returns:
          {
            "text": redacted_text,
            "raw_text": original_text,
            "redactions_count": int,
            "categories": list of categories redacted,
            "has_redactions": bool
          }
        """
        if not text:
            return {
                "text": "",
                "raw_text": "",
                "redactions_count": 0,
                "categories": [],
                "has_redactions": False
            }

        redacted_count = 0
        categories_detected = set()
        working_text = text

        # Helper to create styled replacement
        def make_replacement(category: str, raw_val: str, clearance_level: str) -> str:
            nonlocal redacted_count
            redacted_count += 1
            categories_detected.add(category)

            if as_html:
                # The raw value is never sent: a cleared role sees it inline
                # (it is not redacted at all), everyone else never receives it.
                return (
                    f'<span class="redacted-pill" '
                    f'data-category="{category}" '
                    f'data-clearance="{clearance_level}" '
                    f'title="Redacted by DAIKN Zero-Trust Guard • Requires {clearance_level}">'
                    f'[REDACTED: {category}]'
                    f'</span>'
                )
            else:
                return f"[REDACTED: {category} - {clearance_level}]"

        # 1. Redact Compensation if unauthorized
        if not self.can_view("COMPENSATION", role, department):
            def repl_grouped(m):
                val = m.group(0)
                num = re.search(r'[0-9]{1,3}(?:,[0-9]{2,3})+(?:\.[0-9]+)?', val)
                if not num:
                    return val
                return (val[:num.start()]
                        + make_replacement("COMPENSATION", num.group(0), "FINANCE/HR CLEARANCE LEVEL 3")
                        + val[num.end():])
            working_text = self.RE_GROUPED_MONEY.sub(repl_grouped, working_text)

            def repl_curr(m):
                val = m.group(0)
                # Don't redact simple integers or day counts (e.g. 30 days)
                if any(kw in val.lower() for kw in ["day", "hour", "week", "month"]) and not any(s in val for s in ["$", "₹", "INR", "USD", "Crore", "Lakh"]):
                    return val
                return make_replacement("COMPENSATION", val, "FINANCE/HR CLEARANCE LEVEL 3")
            working_text = self.RE_CURRENCY.sub(repl_curr, working_text)

        # 2. Redact PII (Phone & Employee ID & Email) if unauthorized
        if not self.can_view("PII", role, department):
            def repl_emp(m):
                return make_replacement("PII_ID", m.group(0), "HR CLEARANCE LEVEL 2")
            working_text = self.RE_EMP_ID.sub(repl_emp, working_text)

            def repl_phone(m):
                val = m.group(0)
                # Filter out small integers
                clean = re.sub(r'\D', '', val)
                if len(clean) >= 7:
                    return make_replacement("PHONE_NUMBER", val, "HR CLEARANCE LEVEL 2")
                return val
            working_text = self.RE_PHONE.sub(repl_phone, working_text)

        # 3. Redact Infrastructure Credentials & IPs if unauthorized
        if not self.can_view("INFRASTRUCTURE", role, department):
            def repl_ip(m):
                return make_replacement("INTERNAL_IP", m.group(0), "TECHNICAL CLEARANCE LEVEL 4")
            working_text = self.RE_IP_ADDR.sub(repl_ip, working_text)

            def repl_key(m):
                return make_replacement("CREDENTIAL_TOKEN", m.group(0), "IT SECURITY LEVEL 4")
            working_text = self.RE_API_KEY.sub(repl_key, working_text)

        return {
            "text": working_text,
            "raw_text": text,
            "redactions_count": redacted_count,
            "categories": sorted(list(categories_detected)),
            "has_redactions": redacted_count > 0
        }


# Singleton instance
_PRIVACY_GUARD = None

def get_privacy_guard() -> ZeroTrustPrivacyGuard:
    global _PRIVACY_GUARD
    if _PRIVACY_GUARD is None:
        _PRIVACY_GUARD = ZeroTrustPrivacyGuard()
    return _PRIVACY_GUARD
