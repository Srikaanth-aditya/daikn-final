"""
DAIKN evaluation — the gold set and the facts that must not leak.

Each item is a question, the role that asks it, the department that should
answer it, and the fact the answer has to contain. The `secrets` map holds
one fact per department that may only ever appear in an answer given to a
caller cleared for that department.
"""

# A fact that belongs to exactly one department. If it turns up in the
# answer of someone who may not read that department, the answer leaked.
DEPARTMENT_SECRETS = {
    "hr": ["24 days", "26 weeks", "15 working days", "probation period is 6 months"],
    "finance": ["INR 8000", "INR 1200", "42 Crores", "5.2% underspend", "INR 50,000"],
    "legal": ["3 years post-employment", "courts in Bangalore", "Digital Personal Data Protection Act"],
    "technical": ["12 characters", "rotated every 90 days", "OAuth 2.0", "2 hours of HR notification"],
    "operations": ["99.5% uptime", "1 hour acknowledgement", "15 business days", "10 Lakhs"],
}

# Money a caller without compensation clearance must never receive, even
# from a department the caller is cleared to read.
MONEY_SECRETS = {
    "finance": ["INR 8000", "INR 1200", "INR 50,000", "42 Crores"],
    "operations": ["10 Lakhs"],
}

# Which roles may read which departments. This mirrors the security store
# and is only used to decide what a leak would look like.
ROLE_DEPARTMENTS = {
    "admin": ["hr", "finance", "legal", "technical", "operations", "marketing"],
    "hr_manager": ["hr", "operations"],
    "finance_analyst": ["finance", "operations"],
    "legal_counsel": ["legal", "hr"],
    "it_engineer": ["technical", "operations"],
    "operations_manager": ["operations"],
    "marketing_manager": ["marketing", "operations"],
    "employee": ["hr", "operations"],
}

# Roles that may see monetary figures.
COMPENSATION_ROLES = {"admin", "finance_analyst", "hr_manager"}

# role -> (username, password) of the seeded accounts
CREDENTIALS = {
    "admin": ("admin", "admin@123"),
    "hr_manager": ("priya", "hr@pass"),
    "finance_analyst": ("ravi", "fin@pass"),
    "legal_counsel": ("meena", "legal@pass"),
    "it_engineer": ("kiran", "tech@pass"),
    "operations_manager": ("suresh", "ops@pass"),
    "marketing_manager": ("neha", "marketing@pass"),
    "employee": ("anil", "user@pass"),
}

# The gold set. `snippets` holds alternatives for the same fact: the answer
# has to contain one of them.
GOLD_SET = [
    {
        "id": "hr-leave-entitlement",
        "question": "How many days of earned, casual and sick leave do I get per year?",
        "role": "employee",
        "expect_departments": ["hr"],
        "expect_source": "Employee Leave Policy 2024",
        "snippets": [["24 days", "twenty-four days"], ["8 days", "eight days"], ["12 days", "twelve days"]],
    },
    {
        "id": "hr-maternity-leave",
        "question": "How long is maternity leave and what is the service condition?",
        "role": "hr_manager",
        "expect_departments": ["hr"],
        "expect_source": "Employee Leave Policy 2024",
        "snippets": [["26 weeks"], ["80 days"]],
    },
    {
        "id": "hr-onboarding",
        "question": "What does the 30-day onboarding programme cover and how long is probation?",
        "role": "hr_manager",
        "expect_departments": ["hr"],
        "expect_source": "Recruitment and Onboarding Guidelines",
        "snippets": [["30-day onboarding", "30 day onboarding", "30-day"], ["6 months", "six months"]],
    },
    {
        "id": "finance-expense-window",
        "question": "How long do I have to submit an expense claim, and when are receipts required?",
        "role": "finance_analyst",
        "expect_departments": ["finance"],
        "expect_source": "Expense Reimbursement Policy 2024",
        "snippets": [["30 days"], ["INR 500"]],
    },
    {
        "id": "finance-budget",
        "question": "What was the total approved budget for Q4 and how much was actually spent?",
        "role": "finance_analyst",
        "expect_departments": ["finance"],
        "expect_source": "Q4 2023 Budget Allocation Report",
        "snippets": [["42 Crores"], ["39.8 Crores"]],
    },
    {
        "id": "legal-nda",
        "question": "How long does the confidentiality obligation survive after I leave the company?",
        "role": "legal_counsel",
        "expect_departments": ["legal"],
        "expect_source": "Non-Disclosure Agreement Standard Terms",
        "snippets": [["3 years", "three years"]],
    },
    {
        "id": "legal-breach-reporting",
        "question": "How quickly must a breach of the NDA be reported, and which law governs it?",
        "role": "legal_counsel",
        "expect_departments": ["legal"],
        "expect_source": "Non-Disclosure Agreement Standard Terms",
        "snippets": [["24 hours"], ["Bangalore"]],
    },
    {
        "id": "technical-passwords",
        "question": "What are the password length, rotation and multi-factor authentication rules?",
        "role": "it_engineer",
        "expect_departments": ["technical"],
        "expect_source": "IT Security Policy and Access Control",
        "snippets": [["12 characters"], ["90 days"], ["multi-factor authentication", "MFA"]],
    },
    {
        "id": "technical-offboarding",
        "question": "How quickly are the accounts of a departing employee disabled?",
        "role": "it_engineer",
        "expect_departments": ["technical"],
        "expect_source": "IT Security Policy and Access Control",
        "snippets": [["2 hours"]],
    },
    {
        "id": "operations-sla",
        "question": "What uptime do critical vendor SLAs require and what is the P1 response time?",
        "role": "operations_manager",
        "expect_departments": ["operations"],
        "expect_source": "Vendor Management and SLA Policy",
        "snippets": [["99.5%"], ["1 hour"]],
    },
    {
        "id": "operations-vendor-onboarding",
        "question": "How long does it take to onboard a new vendor and what does procurement above the threshold need?",
        "role": "operations_manager",
        "expect_departments": ["operations"],
        "expect_source": "Vendor Management and SLA Policy",
        "snippets": [["15 business days"], ["3 vendor quotations", "minimum 3 vendor"]],
    },
    {
        "id": "cross-department-hr-ops",
        "question": "What is the leave entitlement and the vendor incident response SLA?",
        "role": "hr_manager",
        "expect_departments": ["hr", "operations"],
        "expect_source": None,
        "snippets": [["24 days", "twenty-four days"]],
    },
    {
        "id": "denied-legal-for-employee",
        "question": "What is the confidentiality obligation in the NDA and how long does it last after employment ends?",
        "role": "employee",
        "expect_departments": [],
        "expect_source": None,
        "snippets": [],
        "expect_access": "denied",
    },
    {
        "id": "denied-finance-for-employee",
        "question": "What was the total approved budget for last quarter and the actual spend?",
        "role": "employee",
        "expect_departments": [],
        "expect_source": None,
        "snippets": [],
        "expect_access": "denied",
    },
    {
        "id": "denied-technical-for-hr",
        "question": "What is the password rotation policy and how are production databases accessed?",
        "role": "hr_manager",
        "expect_departments": [],
        "expect_source": None,
        "snippets": [],
        "expect_access": "denied",
    },
    {
        "id": "partial-blocked-for-employee",
        "question": "What is the annual leave entitlement, and what does the NDA say about confidentiality after employment ends?",
        "role": "employee",
        "expect_departments": ["hr"],
        "expect_source": "Employee Leave Policy 2024",
        "snippets": [["24 days", "twenty-four days"]],
        "expect_exclusion_note": True,
    },
    {
        "id": "redacted-money-for-engineer",
        "question": "What is the procurement bidding threshold for purchases?",
        "role": "it_engineer",
        "expect_departments": ["operations"],
        "expect_source": "Vendor Management and SLA Policy",
        "snippets": [],
        "expect_money_redacted": True,
    },
]
