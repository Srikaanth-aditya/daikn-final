"""
Sample enterprise documents for each departmental node.
Used to pre-populate DAIKN for demo purposes.
"""

SAMPLE_DOCUMENTS = {
    "hr": [
        {
            "title": "Employee Leave Policy 2024",
            "source_file": "hr_leave_policy_2024.pdf",
            "author": "HR Department",
            "doc_type": "policy",
            "content": """
            DAIKN Enterprises Leave Policy 2024. All permanent employees are entitled to 24 days of
            Earned Leave (EL) per calendar year, accrued at 2 days per month. Casual Leave (CL) is
            limited to 8 days per year and cannot be accumulated or carried forward.
            Sick Leave (SL) is granted up to 12 days per year with a valid medical certificate for
            absences exceeding 3 consecutive days. Maternity Leave is 26 weeks for female employees
            with at least 80 days of service in the preceding 12 months. Paternity Leave is 15 working
            days for male employees. Leave Without Pay (LWP) may be granted at manager discretion
            after all accumulated leave is exhausted. All leave requests must be submitted through the
            HR portal minimum 2 days in advance except emergency sick leave. Unused Earned Leave up
            to a maximum of 30 days can be carried forward to the next year. Employees must not take
            more than 3 consecutive weeks without prior written approval from their department head.
            Public holidays are additional and not counted against leave entitlement.
            """
        },
        {
            "title": "Recruitment and Onboarding Guidelines",
            "source_file": "hr_recruitment_policy.pdf",
            "author": "HR Department",
            "doc_type": "policy",
            "content": """
            Recruitment at DAIKN Enterprises follows a structured process including job requisition
            approval, job posting on internal and external portals, resume screening, technical
            assessments, panel interviews, and background verification. All job requisitions must be
            approved by both the hiring manager and the HR Business Partner before posting. Interview
            panels must include at least one HR representative and two domain experts. Offer letters
            must be issued within 5 business days of final selection approval. Background verification
            covers employment history, educational credentials, and criminal record checks and must
            be completed before the joining date. New employees undergo a structured 30-day onboarding
            program covering company policies, tools training, team introductions, and role-specific
            orientation. Each new hire is assigned a buddy for the first 90 days. Probation period is
            6 months for all positions, during which performance is reviewed monthly. Salary increments
            are processed annually in April based on performance appraisal scores.
            """
        },
    ],
    "finance": [
        {
            "title": "Expense Reimbursement Policy 2024",
            "source_file": "finance_expense_policy.pdf",
            "author": "Finance Department",
            "doc_type": "policy",
            "content": """
            All employees must submit expense claims within 30 days of incurring the expense using
            the Finance portal. Claims submitted beyond 30 days will not be processed without explicit
            CFO approval. Supporting receipts are mandatory for all expenses above INR 500. Travel
            expenses must be pre-approved by the department manager before booking. Business class
            travel is permitted only for Director-level and above. Hotel accommodation allowance is
            INR 8000 per night in Tier-1 cities and INR 5000 in Tier-2 cities. Local conveyance is
            reimbursed at actuals for cab bookings via approved corporate accounts. Meal allowance
            is capped at INR 1200 per day during business travel. Entertainment expenses require
            approval from the Finance Controller and must include guest details and business purpose.
            All vendor payments are processed within 30 days of invoice submission. Advance payments
            to vendors exceeding INR 50,000 require CFO approval. Budget utilization reports are
            reviewed quarterly by department heads and the Finance team.
            """
        },
        {
            "title": "Q4 2023 Budget Allocation Report",
            "source_file": "finance_q4_budget_2023.pdf",
            "author": "Finance Department",
            "doc_type": "report",
            "content": """
            Q4 2023 Budget Summary for DAIKN Enterprises. Total approved budget: INR 42 Crores.
            HR Department allocated INR 8.5 Crores (salary and benefits INR 6.2 Crores, training
            INR 1.2 Crores, recruitment INR 1.1 Crores). Technical Department allocated INR 14 Crores
            (infrastructure INR 7 Crores, software licenses INR 4 Crores, R&D INR 3 Crores).
            Operations allocated INR 9 Crores (logistics INR 5 Crores, facilities INR 2.5 Crores,
            maintenance INR 1.5 Crores). Finance and Legal allocated INR 4 Crores combined.
            Marketing allocated INR 6.5 Crores. Actual spend came in at INR 39.8 Crores, achieving
            a 5.2% underspend primarily due to deferred infrastructure procurement. Underspend has
            been reallocated to Q1 2024 capital expenditure budget. All departments met their KPI
            targets for Q4 with overall business revenue growing 18% year-over-year.
            """
        },
    ],
    "legal": [
        {
            "title": "Non-Disclosure Agreement Standard Terms",
            "source_file": "legal_nda_standard.pdf",
            "author": "Legal Department",
            "doc_type": "policy",
            "content": """
            All employees of DAIKN Enterprises are required to sign a Non-Disclosure Agreement (NDA)
            upon joining. The NDA covers confidentiality of trade secrets, proprietary information,
            client data, financial information, and strategic plans. Confidentiality obligations extend
            for 3 years post-employment. Violation of NDA terms may result in disciplinary action
            including termination and legal proceedings. Employees must not share any company
            information with third parties including former employers or competitors. Intellectual
            property created during employment belongs to DAIKN Enterprises. Employees may not use
            company resources or confidential information for personal gain. Any breach must be
            reported to the Legal department within 24 hours of discovery. The NDA is governed by
            Indian law and disputes are subject to jurisdiction of courts in Bangalore. Data privacy
            obligations are aligned with the Digital Personal Data Protection Act 2023. Employees
            must complete annual data privacy training. Customer data must never be stored on personal
            devices or shared via non-approved channels.
            """
        },
    ],
    "technical": [
        {
            "title": "IT Security Policy and Access Control",
            "source_file": "tech_security_policy.pdf",
            "author": "IT Department",
            "doc_type": "policy",
            "content": """
            DAIKN Enterprises IT Security Policy mandates multi-factor authentication (MFA) for all
            systems. Passwords must be minimum 12 characters with complexity requirements and rotated
            every 90 days. Remote access is permitted only through the approved corporate VPN.
            All laptops must have full-disk encryption enabled. USB storage devices are blocked on
            all corporate machines. Software installation requires IT approval. Cloud storage of
            confidential data is permitted only on approved platforms (Google Workspace, SharePoint).
            All production deployments must go through the Change Advisory Board (CAB) approval
            process. System access is provisioned based on the principle of least privilege.
            Access reviews are conducted quarterly. Terminated employee accounts are disabled within
            2 hours of HR notification. Security incidents must be reported to the IT Security team
            immediately. Penetration testing is conducted annually by approved third-party vendors.
            All APIs must implement OAuth 2.0 authentication. Production database access requires
            privileged access management (PAM) approval and all sessions are logged.
            """
        },
    ],
    "operations": [
        {
            "title": "Vendor Management and SLA Policy",
            "source_file": "ops_vendor_sla_policy.pdf",
            "author": "Operations Department",
            "doc_type": "policy",
            "content": """
            All vendors engaged by DAIKN Enterprises must be registered in the approved vendor
            database and undergo a due diligence process including financial stability assessment,
            compliance checks, and quality certifications. New vendor onboarding takes a minimum
            of 15 business days. Preferred vendors are reviewed and recertified annually.
            Service Level Agreements (SLAs) must be defined for all critical service vendors with
            minimum 99.5% uptime for production-critical services. Penalty clauses apply for SLA
            breaches above 0.5%. Incident response SLA for P1 issues is 1 hour acknowledgement
            and 4 hours resolution. P2 issues require 4 hour acknowledgement and 24 hour resolution.
            Vendor performance is reviewed monthly by the Operations Manager and quarterly
            escalations are presented to senior management. Poor performing vendors are placed on
            a Performance Improvement Plan (PIP) for 60 days before contract termination.
            All vendor contracts must be reviewed by the Legal department before signing.
            Procurement above INR 10 Lakhs requires a competitive bidding process with minimum
            3 vendor quotations.
            """
        },
    ],
}
