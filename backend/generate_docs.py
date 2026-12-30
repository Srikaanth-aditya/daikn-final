"""
Generate sample enterprise documents in real formats (PDF, DOCX, MD, TXT)
across the 5 DAIKN departments.
"""

import os
from pathlib import Path
import docx
import fitz

BASE_DOCS_DIR = Path("./documents")

def create_sample_docs():
    # 1. Technical (Markdown)
    tech_dir = BASE_DOCS_DIR / "technical"
    tech_dir.mkdir(parents=True, exist_ok=True)
    tech_md = tech_dir / "cloud_security_architecture.md"
    tech_md.write_text("""# Cloud Security & Zero-Trust Infrastructure Manual

## 1. Zero-Trust Principles
All microservices hosted in the AWS Elastic Kubernetes Service (EKS) must adhere to Zero-Trust Network Architecture (ZTNA). No internal workload is trusted implicitly. Mutual TLS (mTLS) with automated certificate rotation every 30 days via HashiCorp Vault is required for all ingress and egress communication.

## 2. Secrets Management & API Keys
Under no circumstances should production credentials, OAuth secrets, or database passwords be checked into Git repositories. All applications must pull environment credentials dynamically using AWS Secrets Manager or Vault CSI drivers. Any compromised API token triggers an automatic revocation within 60 seconds.

## 3. Remote Server Access
Engineers accessing production database clusters must connect through the Teleport bastion server with biometric multi-factor authentication (MFA). Direct SSH access to EC2 instances or node pools via port 22 is disabled across all production VPCs.
""", encoding="utf-8")
    print(f"Created: {tech_md}")

    # 2. HR (Plain Text)
    hr_dir = BASE_DOCS_DIR / "hr"
    hr_dir.mkdir(parents=True, exist_ok=True)
    hr_txt = hr_dir / "remote_work_and_wfh_policy.txt"
    hr_txt.write_text("""GLOBAL HYBRID WORK AND REMOTE WORK POLICY 2024
Issued by: Global Human Resources Department

Section 1: Eligibility and Core Hours
Full-time permanent employees who have successfully completed their 90-day probationary period are eligible for hybrid work. Employees may work remotely up to 3 days per week with manager approval. Core collaboration hours are 10:00 AM to 4:00 PM local time, during which employees must be reachable on Slack and email.

Section 2: Home Office Ergonomic Stipend
The company provides a one-time home office equipment subsidy of $750 for new remote hires. This allowance covers ergonomic chairs, external monitors, keyboards, and noise-canceling headsets. Expense receipts must be submitted via the HR Portal within 45 days of hire.

Section 3: Internet and Connectivity Allowance
Employees working remotely full-time receive a monthly broadband subsidy of $60 added directly to their payroll. Employees must maintain a minimum internet connection speed of 50 Mbps download and 15 Mbps upload to support video conferencing.
""", encoding="utf-8")
    print(f"Created: {hr_txt}")

    # 3. Finance (DOCX)
    fin_dir = BASE_DOCS_DIR / "finance"
    fin_dir.mkdir(parents=True, exist_ok=True)
    fin_docx = fin_dir / "corporate_budget_and_travel_guidelines.docx"
    doc = docx.Document()
    doc.core_properties.title = "Corporate Budget and Travel Expense Guidelines 2024"
    doc.core_properties.author = "Finance Strategy Committee"
    
    doc.add_heading("Corporate Budget & Business Travel Guidelines 2024", level=1)
    
    doc.add_heading("1. Corporate Card Policy & Per Diem", level=2)
    doc.add_paragraph(
        "All corporate business travel must be booked through the enterprise Navan portal at least 14 days in advance. "
        "Domestic travel per diem for meals and incidentals is capped at $85 per day. International travel per diem is capped at $125 per day."
    )
    doc.add_paragraph(
        "Lodging maximums are $250/night for tier-1 cities (New York, San Francisco, London, Tokyo) and $180/night for all other locations. "
        "Any hotel bookings exceeding these thresholds require written approval from the departmental Vice President prior to reservation."
    )

    doc.add_heading("2. Approval Matrix & Expense Limits", level=2)
    table = doc.add_table(rows=1, cols=3)
    hdr_cells = table.rows[0].cells
    hdr_cells[0].text = "Expense Amount"
    hdr_cells[1].text = "Required Approver"
    hdr_cells[2].text = "Approval SLA"

    data = [
        ("Up to $1,000", "Direct Manager", "2 Business Days"),
        ("$1,001 - $10,000", "Department Director", "3 Business Days"),
        ("$10,001 - $50,000", "VP of Finance", "5 Business Days"),
        ("Above $50,000", "Chief Financial Officer (CFO)", "7 Business Days")
    ]
    for amt, app, sla in data:
        row_cells = table.add_row().cells
        row_cells[0].text = amt
        row_cells[1].text = app
        row_cells[2].text = sla

    doc.save(str(fin_docx))
    print(f"Created: {fin_docx}")

    # 4. Legal (PDF)
    legal_dir = BASE_DOCS_DIR / "legal"
    legal_dir.mkdir(parents=True, exist_ok=True)
    legal_pdf = legal_dir / "master_services_and_nda_framework.pdf"

    pdf_doc = fitz.open()
    page = pdf_doc.new_page()
    
    text_content = """ENTERPRISE NON-DISCLOSURE AND DATA CONFIDENTIALITY FRAMEWORK
Document Reference: LGL-2024-NDA-098
Effective Date: January 1, 2024
Governing Law: State of Delaware, United States

1. DEFINITION OF CONFIDENTIAL INFORMATION
Confidential Information includes all non-public technical data, source code, trade secrets, customer financial records, AI model weights, architecture diagrams, and business forecasts disclosed by either Party.

2. NON-DISCLOSURE OBLIGATIONS
The Receiving Party agrees to protect the Confidential Information of the Disclosing Party using the same degree of care, but no less than a reasonable degree of care, that it uses to protect its own confidential information of like nature. Access shall be restricted strictly to employees and contractors with a need to know.

3. TERM AND SURVIVAL
The confidentiality obligations hereunder shall survive for a period of five (5) years following the termination of the business relationship. In the case of trade secrets, intellectual property, and cryptographic keys, confidentiality obligations survive in perpetuity.

4. BREACH AND INJUNCTIVE RELIEF
Any unauthorized disclosure of proprietary AI architectures or unreleased financial data causes irreparable harm for which monetary damages alone are inadequate. The Disclosing Party shall be entitled to seek immediate injunctive relief without the necessity of posting a bond.
"""
    rect = fitz.Rect(50, 50, 550, 750)
    page.insert_textbox(rect, text_content, fontsize=11, fontname="helv", color=(0, 0, 0))
    pdf_doc.set_metadata({
        "title": "Enterprise Non-Disclosure and Data Confidentiality Framework",
        "author": "General Counsel Office",
        "subject": "Enterprise Legal NDA Standard"
    })
    pdf_doc.save(str(legal_pdf))
    pdf_doc.close()
    print(f"Created: {legal_pdf}")

    # 5. Operations (Markdown)
    ops_dir = BASE_DOCS_DIR / "operations"
    ops_dir.mkdir(parents=True, exist_ok=True)
    ops_md = ops_dir / "disaster_recovery_and_incident_sop.md"
    ops_md.write_text("""# Standard Operating Procedure: Disaster Recovery & Incident Management

## 1. Severity Classification
- **P0 (Critical Outage)**: Core network downtime or customer-facing API failure. Recovery Time Objective (RTO) is 15 minutes. Recovery Point Objective (RPO) is 1 minute.
- **P1 (High Impact)**: Degraded system latency or secondary service failure affecting >20% of users. RTO is 1 hour.
- **P2 (Moderate)**: Internal system failure with available manual workaround. RTO is 4 hours.

## 2. Escalation & Incident Commander
During any P0 or P1 event, the On-Call Site Reliability Engineer (SRE) automatically assumes the role of Incident Commander (IC). The IC creates a dedicated Slack war room `#inc-war-room-[date]` and initiates a conference bridge within 5 minutes.

## 3. Data Center Failover Procedure
In the event of primary AWS region (us-east-1) unavailability:
1. Route 53 DNS failover automatically reroutes 100% of global ingress traffic to secondary region (us-west-2).
2. DynamoDB global tables and Aurora multi-region replica promotion triggers automatically.
3. Operations team issues a public status page notification at status.company.com within 10 minutes of failover initiation.
""", encoding="utf-8")
    print(f"Created: {ops_md}")

    print("\nAll sample enterprise documents generated successfully in ./documents/!")

if __name__ == "__main__":
    create_sample_docs()
