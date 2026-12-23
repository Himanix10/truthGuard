"""
Synthetic Enterprise Compliance Corpus Generator for TruthGuard-Chronos.

Generates 60 single-domain PDF documents (Enterprise Information Security, Access
Control & Remote/Cloud Compliance Policies) in `backend/data/synthetic_corpus/`,
a pinned 12-file Demo Pack in `backend/data/demo_pack/`, a separate empty
`backend/data/original_corpus/` placeholder, a labeled 40-case benchmark manifest
at `backend/data/ground_truth.jsonl`, and a summary report at
`backend/data/corpus_summary.json`.

Usage:
    python data_gen/generate_compliance_corpus.py
"""

from __future__ import annotations

import json
import shutil
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from fpdf import FPDF
from fpdf.enums import XPos, YPos
from pypdf import PdfReader

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.graph.tpcg import TemporalProvenanceConflictGraph


DATA_DIR = BACKEND_DIR / "data"
SYNTHETIC_DIR = DATA_DIR / "synthetic_corpus"
ORIGINAL_DIR = DATA_DIR / "original_corpus"
DEMO_PACK_DIR = DATA_DIR / "demo_pack"
MANIFEST_PATH = DATA_DIR / "ground_truth.jsonl"
SUMMARY_PATH = DATA_DIR / "corpus_summary.json"


@dataclass
class SectionSpec:
    heading: str
    clauses: List[str]
    table_rows: Optional[List[List[str]]] = None


@dataclass
class PolicySpec:
    filename: str
    tier: str  # long_master | medium | short_addendum | edge_noise
    title: str
    policy_id: Optional[str]
    version: Optional[str]
    effective_date: Optional[str]
    scope: Optional[str]
    supersedes: Optional[str] = None
    amends: Optional[str] = None
    related_to: Optional[List[str]] = None
    custom_header_lines: Optional[List[str]] = None
    target_pages: tuple[int, int] = (3, 5)
    sections: List[SectionSpec] = field(default_factory=list)
    demo_pack: bool = False


class PolicyPDF(FPDF):
    """Structured enterprise compliance PDF renderer."""

    def __init__(self, doc_title: str, doc_id: str, footer_label: str):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.doc_title = doc_title
        self.doc_id = doc_id
        self.footer_label = footer_label
        self.set_auto_page_break(auto=True, margin=18)
        self.set_margins(left=18, top=20, right=18)

    def header(self) -> None:
        if self.page_no() == 1:
            return
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 116, 139)
        header_text = f"{self.doc_id} | {self.doc_title[:75]}"
        self.set_x(self.l_margin)
        self.cell(0, 6, header_text, new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="L")
        self.set_draw_color(203, 213, 225)
        self.line(18, self.get_y(), 192, self.get_y())
        self.ln(4)
        self.set_text_color(15, 23, 42)

    def footer(self) -> None:
        self.set_y(-14)
        self.set_x(self.l_margin)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(100, 116, 139)
        self.cell(95, 6, self.footer_label, align="L")
        self.cell(0, 6, f"Page {self.page_no()}", new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="R")
        self.set_text_color(15, 23, 42)


def _ascii(text: str) -> str:
    """Normalize text to clean Latin-1/ASCII for deterministic fpdf2 rendering."""
    replacements = {
        "\u2014": "--",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "-",
        "\u2192": "->",
        "\u2265": ">=",
        "\u2264": "<=",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    return text.encode("latin-1", errors="replace").decode("latin-1")


def render_policy_pdf(spec: PolicySpec, output_path: Path) -> int:
    """Render a PolicySpec into a PDF and return the actual page count."""
    footer = f"Enterprise Security & Cloud Compliance | {spec.policy_id or 'UNCONTROLLED-DOC'}"
    pdf = PolicyPDF(
        doc_title=_ascii(spec.title),
        doc_id=_ascii(spec.policy_id or spec.filename),
        footer_label=_ascii(footer),
    )
    pdf.add_page()

    # Title block
    pdf.set_font("Helvetica", "B", 15)
    pdf.set_text_color(15, 23, 42)
    pdf.set_x(pdf.l_margin)
    if spec.custom_header_lines is not None:
        for idx, line in enumerate(spec.custom_header_lines):
            pdf.set_x(pdf.l_margin)
            if idx == 0:
                pdf.set_font("Helvetica", "B", 14)
            else:
                pdf.set_font("Helvetica", "", 10)
            pdf.multi_cell(0, 6, _ascii(line), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(3)
    else:
        pdf.multi_cell(0, 7, _ascii(f"Document Title: {spec.title}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(2)
        pdf.set_fill_color(241, 245, 249)
        pdf.set_draw_color(203, 213, 225)
        pdf.set_font("Helvetica", "", 10)
        meta_lines = []
        if spec.policy_id:
            meta_lines.append(f"Policy ID: {spec.policy_id}")
        if spec.version:
            meta_lines.append(f"Version: {spec.version}")
        if spec.effective_date:
            meta_lines.append(f"Effective Date: {spec.effective_date}")
        if spec.scope:
            meta_lines.append(f"Scope: {spec.scope}")
        if spec.supersedes:
            meta_lines.append(f"Supersedes: {spec.supersedes}")
        if spec.amends:
            meta_lines.append(f"Amends: {spec.amends}")
        if spec.related_to:
            meta_lines.append(f"Related Policy References: {', '.join(spec.related_to)}")

        box_y = pdf.get_y()
        for mline in meta_lines:
            pdf.set_x(pdf.l_margin)
            pdf.cell(0, 5.8, _ascii(mline), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.rect(18, box_y - 1, 174, (pdf.get_y() - box_y) + 2)
        pdf.ln(5)

    # Render sections
    for sec in spec.sections:
        if pdf.get_y() > 245:
            pdf.add_page()
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "B", 11.5)
        pdf.set_text_color(30, 41, 59)
        pdf.multi_cell(0, 6.5, _ascii(sec.heading), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1.5)

        pdf.set_font("Helvetica", "", 10.5)
        pdf.set_text_color(15, 23, 42)
        for clause in sec.clauses:
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, 6.2, _ascii(clause), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            pdf.ln(2.8)

        if sec.table_rows:
            pdf.ln(1.5)
            col_widths = [44, 65, 65]
            for r_idx, row in enumerate(sec.table_rows):
                if pdf.get_y() > 258:
                    pdf.add_page()
                pdf.set_x(pdf.l_margin)
                pdf.set_font("Helvetica", "B" if r_idx == 0 else "", 9)
                if r_idx == 0:
                    pdf.set_fill_color(226, 232, 240)
                else:
                    pdf.set_fill_color(248, 250, 252)
                for c_idx, cell_text in enumerate(row[:3]):
                    pdf.cell(col_widths[c_idx], 6.5, _ascii(cell_text[:42]), border=1, fill=True)
                pdf.ln()
            pdf.ln(4)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(output_path))
    reader = PdfReader(str(output_path))
    return len(reader.pages)


# ---------------------------------------------------------------------------
# Rich Compliance Content Builders
# ---------------------------------------------------------------------------

def _build_master_policy_sections(
    topic_name: str,
    policy_id: str,
    owner_role: str,
    core_controls: List[tuple[str, str]],
    metrics_rows: List[List[str]],
    related_ids: List[str],
) -> List[SectionSpec]:
    """Builds 13 rich, non-repetitive compliance sections spanning 10-15 pages."""
    sections: List[SectionSpec] = []

    sections.append(SectionSpec(
        heading="1. Purpose, Governance Mandate, and Regulatory Alignment",
        clauses=[
            f"1.1 Purpose: This {topic_name} ({policy_id}) establishes mandatory technical, administrative, and operational safeguards governing enterprise information systems, production cloud workloads, identity planes, and workforce endpoints.",
            "1.2 Authority: Issued under the charter of the Enterprise Information Security Steering Committee (EISSC), this standard is binding across all business units, engineering teams, cloud landing zones, and managed environments within its declared scope.",
            "1.3 Alignment: Controls herein map to ISO/IEC 27001:2022 Annex A, NIST SP 800-53 Rev. 5, SOC 2 Trust Services Criteria (Security, Availability, Confidentiality), and CIS Critical Security Controls v8.",
            f"1.4 Ownership: {owner_role} maintains primary operational accountability for control interpretation, exception review, and annual validation testing.",
        ],
    ))

    sections.append(SectionSpec(
        heading="2. Scope, Covered Assets, and Applicability Boundaries",
        clauses=[
            "2.1 Covered Infrastructure: Applies to all production, staging, and development cloud accounts (AWS, Azure, GCP), Kubernetes clusters, corporate SaaS tenants, identity providers (IdPs), CI/CD pipelines, and corporate-managed workstations.",
            "2.2 Covered Personnel: Binding on all full-time employees, part-time staff, interns, embedded consultants, third-party contractors, and automated service identities operating within enterprise boundaries.",
            "2.3 Inherited Controls: Platform engineering teams deploying reusable Terraform or infrastructure-as-code modules must embed baseline guardrails defined in Section 5 so downstream workloads inherit compliant defaults.",
            "2.4 Jurisdictional Precedence: Where regional directives (e.g., EU GDPR, India CERT-In/DPDP, US FedRAMP/SOX) impose stricter residency, notification, or cryptographic obligations, the stricter regional directive governs operations within that jurisdiction.",
        ],
    ))

    sections.append(SectionSpec(
        heading="3. Normative Definitions and Compliance Terminology",
        clauses=[
            "3.1 Authoritative System of Record: Any directory, vault, SIEM, or configuration database designated by Security Engineering as the single source of truth for identity state, key material, or audit telemetry.",
            "3.2 Privileged Identity: Any human or workload principal capable of modifying IAM permissions, decryption keys, firewall policies, production schemas, CI/CD deployment gates, or security logging pipelines.",
            "3.3 Compensating Control: A formally approved alternative technical safeguard that achieves equivalent risk reduction when a baseline control is temporarily infeasible due to verified legacy system constraints.",
            "3.4 Cryptographic Erasure: Sanitization of stored data by destroying all active and backup data-encryption keys (DEKs) and key-encryption keys (KEKs) within validated hardware security modules.",
            "3.5 Security Exception: A time-bounded, risk-accepted deviation signed by both the Asset Owner VP and the CISO or Deputy CISO, never exceeding 180 calendar days without formal renewal.",
        ],
    ))

    sections.append(SectionSpec(
        heading="4. Roles, Responsibilities, and Segregation of Duties",
        clauses=[
            f"4.1 Policy Owner ({owner_role}): Publishes implementation playbooks, chairs quarterly control effectiveness reviews, and coordinates external auditor evidence packages.",
            "4.2 Chief Information Security Officer (CISO): Holds final escalation authority for high-risk policy exceptions, mandatory remediation orders, and emergency control freezes during active security incidents.",
            "4.3 Cloud & Platform Engineering: Enforces preventive Service Control Policies (SCPs), admission controllers, and immutable infrastructure pipelines aligned with Section 5 and Section 6.",
            "4.4 Internal Audit & Compliance Assurance: Executes independent sampling every six months to verify that technical telemetry matches documented control configurations.",
            "4.5 Segregation of Duties (SoD): No single engineer may simultaneously author production application code, approve its security pull request, and self-authorize production IAM elevation without independent peer or automated policy-engine approval.",
        ],
        table_rows=[
            ["Role", "Primary Responsibility", "Verification Cadence"],
            ["CISO / EISSC", "Policy ratification & high-risk waivers", "Quarterly review"],
            [owner_role[:38], "Control design & technical standards", "Monthly metrics"],
            ["Platform Engineering", "Automated guardrails & IaC baselines", "Continuous CI/CD"],
            ["Internal Audit", "Independent sampling & gap reporting", "Semi-annual audit"],
        ],
    ))

    # Sections 5 and 6 hold the specific technical clauses of this master policy
    sec5_clauses = []
    for idx, (c_title, c_body) in enumerate(core_controls[:5], start=1):
        sec5_clauses.append(f"5.{idx} {c_title}: {c_body}")
    sections.append(SectionSpec(
        heading=f"5. Core Technical Control Standards for {topic_name}",
        clauses=sec5_clauses,
        table_rows=metrics_rows,
    ))

    sec6_clauses = []
    for idx, (c_title, c_body) in enumerate(core_controls[5:], start=1):
        sec6_clauses.append(f"6.{idx} {c_title}: {c_body}")
    if not sec6_clauses:
        sec6_clauses = [
            "6.1 Automated Configuration Enforcement: Preventive policy-as-code checks (OPA/Gatekeeper and cloud SCPs) shall block non-compliant resource provisioning prior to deployment.",
            "6.2 Continuous Drift Remediation: Configuration drift from baseline control parameters must alert SOC automation within 15 minutes and auto-remediate or quarantine within 4 hours.",
        ]
    sections.append(SectionSpec(
        heading="6. Operational Enforcement, Hardening, and Guardrails",
        clauses=sec6_clauses + [
            "6.6 Change Advisory Gate: Any modification to production security group ingress, IdP trust policies, or KMS key policies requires peer approval from two qualified engineers and automated static analysis.",
            "6.7 Decommissioning Hygiene: Upon service retirement, associated DNS records, TLS certificates, IAM roles, webhook secrets, and S3/blob buckets must be revoked and purged within 24 hours.",
        ],
    ))

    sections.append(SectionSpec(
        heading="7. Cloud Infrastructure, Network Segmentation, and Workload Isolation",
        clauses=[
            "7.1 Environment Isolation: Production, staging, and development workloads must reside in separate cloud accounts or projects with zero shared IAM trust paths or shared KMS encryption keys.",
            "7.2 Default-Deny Network Posture: Virtual Private Clouds (VPCs) and Kubernetes namespaces shall enforce default-deny ingress and egress policies, permitting only explicitly documented service ports and FQDNs.",
            "7.3 Public Exposure Guardrails: Publicly reachable object storage buckets, database endpoints, administrative SSH/RDP ports (22/3389), and unauthenticated metadata services (IMDSv1) are strictly prohibited.",
            "7.4 Service-to-Service Mutual Authentication: Internal microservice traffic traversing shared network segments or service meshes must enforce mTLS with short-lived SPIFFE/X.509 workload certificates.",
            "7.5 Egress Filtering: Production compute nodes may initiate outbound internet connections solely through inspected NAT/egress proxies maintaining allowlists of verified package registries and vendor APIs.",
        ],
    ))

    sections.append(SectionSpec(
        heading="8. Identity Hygiene, Authentication Assurance, and Session Controls",
        clauses=[
            "8.1 Unique Accountability: Shared generic accounts (e.g., shared root, admin, or team logins) are prohibited across all production and corporate systems; every human action must attribute to an individual named principal.",
            "8.2 Single Sign-On Integration: All enterprise SaaS applications supporting SAML 2.0 or OpenID Connect (OIDC) must federate through the central corporate Identity Provider; local shadow password stores must be disabled.",
            "8.3 Joiner-Mover-Leaver (JML) Lifecycle: HR termination events trigger automated IdP session revocation and token invalidation within 15 minutes for involuntary offboarding and by end of final business day for voluntary separation.",
            "8.4 Quarterly Access Recertification: Department managers and system owners must review and attest to all privileged entitlements, production group memberships, and external contractor accounts every 90 days.",
            "8.5 Just-In-Time Elevation: Standing administrative privileges in production cloud environments are forbidden; engineers must request time-limited elevation via the PAM workflow with ticket justification.",
        ],
    ))

    sections.append(SectionSpec(
        heading="9. Logging, Telemetry Integrity, and Continuous Monitoring",
        clauses=[
            "9.1 Mandatory Audit Sources: Authentication events, IAM policy mutations, KMS decrypt calls, firewall drops, endpoint EDR detections, and CI/CD pipeline approvals must stream in real time to the central SIEM.",
            "9.2 Tamper-Resistant Storage: Security logs must replicate immediately to an append-only, WORM-locked archive account inaccessible to production administrators or workload roles.",
            "9.3 Sensitive Data Redaction: Application logging libraries must scrub bearer tokens, API secrets, passwords, payment card PANs, and government national identifiers prior to log emission.",
            "9.4 Alert Triage SLAs: High-fidelity security alerts indicating credential compromise, privilege escalation, or unauthorized data exfiltration require SOC analyst acknowledgment within 15 minutes.",
            "9.5 Time Synchronization: All servers, network appliances, and log forwarders must synchronize against authenticated enterprise NTP/Chrony strata to preserve forensic timeline accuracy.",
        ],
    ))

    sections.append(SectionSpec(
        heading="10. Third-Party Risk, Supply Chain, and Dependency Verification",
        clauses=[
            "10.1 Pre-Onboarding Security Assessment: Vendors processing Internal, Confidential, or Restricted enterprise data must provide an independent SOC 2 Type II report or ISO 27001 certificate prior to contract signature.",
            "10.2 Software Bill of Materials (SBOM): Production container images and compiled artifacts must generate a CycloneDX or SPDX SBOM stored alongside provenance attestations.",
            "10.3 Least-Privilege Vendor Integrations: OAuth apps and third-party API tokens shall request the minimum read/write scopes strictly needed for business functionality and expire automatically unless renewed.",
            "10.4 Subprocessor Transparency: Critical SaaS providers must maintain a contractual obligation to notify Enterprise Security at least 30 days before onboarding new subprocessors handling Restricted data.",
        ],
    ))

    sections.append(SectionSpec(
        heading="11. Vulnerability Management, Penetration Testing, and Patching",
        clauses=[
            "11.1 Continuous Asset Discovery: Automated cloud posture and endpoint agents must inventory all active hosts, containers, and serverless functions every 24 hours.",
            "11.2 Authenticated Vulnerability Scanning: Infrastructure and container registries must undergo daily CVE evaluation against NVD and CISA KEV feeds, supplemented by weekly authenticated host scans.",
            "11.3 Annual Independent Penetration Testing: External-facing web applications, APIs, and cloud perimeter controls must undergo annual black-box and gray-box penetration testing by an accredited third-party firm.",
            "11.4 Remediation Verification: Closure of any High or Critical finding requires automated re-scan proof or verified pull-request deployment trace attached to the tracking ticket.",
        ],
    ))

    sections.append(SectionSpec(
        heading="12. Policy Exceptions, Compensating Controls, and Enforcement",
        clauses=[
            "12.1 Formal Exception Workflow: Any deviation from mandatory clauses requires a documented Security Exception ticket detailing technical root cause, blast radius, compensating controls, and target remediation date.",
            "12.2 Maximum Exception Duration: Approved exceptions expire automatically after 90 days (or 180 days maximum with CISO co-signature) and trigger automated compliance alerts 14 days prior to expiry.",
            "12.3 Non-Compliance Enforcement: Unapproved deviations discovered during continuous monitoring or audit sampling will result in immediate isolation of the non-compliant workload and escalation to engineering leadership.",
            "12.4 Disciplinary Measures: Intentional circumvention of cryptographic, access-control, or audit logging safeguards constitutes a material policy violation subject to disciplinary action up to termination.",
        ],
    ))

    sections.append(SectionSpec(
        heading="13. Data Protection, Retention Schedules, and Secure Disposal",
        clauses=[
            "13.1 Retention Discipline: Operational telemetry, transactional records, and security artifacts shall follow documented retention bounds balancing forensic investigability with data minimization.",
            "13.2 Backup Encryption & Isolation: Offsite and cross-region backups must use isolated KMS keys stored in a dedicated security-vault account separated from primary production IAM administrators.",
            "13.3 Cryptographic Shredding on Offboarding: Tenant offboarding or customer erasure requests under statutory privacy frameworks must destroy tenant-specific DEKs within 30 calendar days.",
            "13.4 Non-Production Data Masking: Production Restricted or Confidential customer data shall never be restored verbatim into staging, QA, or developer sandboxes without deterministic tokenization.",
        ],
        table_rows=[
            ["Data / Artifact Class", "Minimum Retention", "Sanitization Method"],
            ["Production Security Logs", "365 days WORM archive", "Automated S3 expiration"],
            ["IAM Approval Artifacts", "7 years audit trail", "Immutable ledger purge"],
            ["Tenant Customer Exports", "Max 30 days transient", "Cryptographic DEK erasure"],
        ],
    ))

    sections.append(SectionSpec(
        heading="14. Physical Security, Hardware Custody, and Continuity Readiness",
        clauses=[
            "14.1 Cloud Provider Physical Attestation: All cloud colocation and hyperscaler facilities hosting enterprise workloads must maintain active ISO 27001, SOC 2 Type II, and PCI-DSS physical security attestations.",
            "14.2 Corporate Office Perimeter: Physical badge access to engineering floors and local networking closets requires dual-factor badge + PIN entry outside standard business hours.",
            "14.3 Hardware Security Key Inventory: FIDO2 tokens and HSM smartcards issued to privileged operators are tracked in the IT asset CMDB and revoked immediately upon loss or role change.",
            "14.4 Disaster Recovery Communications: Out-of-band emergency bridge channels and offline responder contact rosters must remain accessible even during total primary IdP or corporate email outages.",
        ],
    ))

    sections.append(SectionSpec(
        heading="15. Automated Policy-as-Code Controls and Audit Evidence Matrix",
        clauses=[
            "15.1 Preventive CI/CD Gates: Every infrastructure pull request undergoes automated Open Policy Agent (OPA), Checkov, and tfsec scanning before merge approval is enabled.",
            "15.2 Detective CSPM & SIEM Correlation: Continuous runtime evaluators verify live cloud resources every 4 hours and export signed compliance evidence bundles to the GRC audit repository.",
            "15.3 Control Effectiveness KPIs: Security leadership tracks mean time to remediate (MTTR) critical drift, percentage of workloads using ephemeral OIDC credentials, and FIDO2 adoption coverage monthly.",
            "15.4 Independent Evidence Sampling: External SOC 2 and ISO 27001 auditors receive read-only point-in-time evidence exports traced directly to immutable configuration snapshots.",
        ],
        table_rows=[
            ["Control Domain", "Automated Verification", "Target KPI"],
            ["Identity & MFA", "IdP FIDO2 enrollment telemetry", "100% workforce coverage"],
            ["Cloud Encryption", "CSPM CMK bucket/RDS inspection", "0 unencrypted stores"],
            ["Network Perimeter", "Automated SG 0.0.0.0/0 reaper", "<= 5 min quarantine"],
            ["Workload Secrets", "Static IAM key age detector", "0 static prod keys"],
        ],
    ))

    related_str = ", ".join(related_ids) if related_ids else "POL-ISP-2026-01"
    sections.append(SectionSpec(
        heading="16. Revision History, Cross-References, and Annual Review",
        clauses=[
            f"16.1 Cross-Referenced Standards: Operational implementation of this document interfaces with {related_str}.",
            "16.2 Annual Review Cycle: The policy owner shall review this standard at least once every 12 months, or within 30 days following a major architectural shift, regulatory update, or Severity-1 incident.",
            "16.3 Archival & Provenance: Superseded revisions remain archived in the compliance repository strictly for historical point-in-time audit inspection and must not be cited for current production enforcement.",
        ],
        table_rows=[
            ["Revision", "Effective Date", "Summary of Governance Action"],
            ["v1.0", "2024-01-15", "Initial baseline publication"],
            ["v2.0", "2025-02-01", "Cloud landing zone & ZTNA harmonization"],
            ["Current", "2026-Q1", "Consolidated enterprise control baseline"],
        ],
    ))

    # Add explicit page-structured implementation schedules so each master policy genuinely spans 10-15 pages
    sections.append(SectionSpec(
        heading="Appendix A. Control Implementation & Verification Schedule",
        clauses=[
            f"A.1 Implementation Baseline for {policy_id}: Engineering squads adopting {topic_name} must complete control mapping within 30 days of service onboarding and maintain automated telemetry hooks in the central posture platform.",
            "A.2 Pre-Production Readiness Checklist: Prior to promoting any microservice or data store to production, service owners must confirm (i) least-privilege IAM role scoping, (ii) KMS CMK encryption enablement, (iii) structured audit log emission, and (iv) automated CVE scanning.",
            "A.3 Quarterly Control Attestation: Service owners certify control health in the GRC portal on the fifth business day of each calendar quarter; overdue attestations automatically freeze non-emergency production deployments.",
            "A.4 Third-Party Assessor Evidence Mapping: Control owners preserve timestamped configuration exports, Terraform state diffs, and incident drill sign-off logs to substantiate external compliance audits without manual screenshot collection.",
        ],
        table_rows=[
            ["Phase", "Deliverable", "Owner & SLA"],
            ["Onboarding (Day 0-30)", "IAM, CMK, Logging baseline", "Service Owner (30d)"],
            ["Pre-Prod Gate", "OPA / Checkov / SAST pass", "CI/CD Pipeline (Blocking)"],
            ["Continuous Runtime", "CSPM + SIEM drift alerts", "SOC Automation (4h)"],
            ["Quarterly Review", "GRC control attestation", "VP Eng + Security"],
        ],
    ))

    sections.append(SectionSpec(
        heading="17. Container, Serverless, and Kubernetes Workload Governance",
        clauses=[
            "17.1 Immutable Base Images: Production containers must build exclusively from hardened, minimal distroless or enterprise-signed base images scanned within the preceding 24 hours.",
            "17.2 Runtime Privilege Prohibition: Privileged container flags, hostPath mounts, hostNetwork binding, and CAP_SYS_ADMIN capabilities are blocked by admission webhook policies across all production clusters.",
            "17.3 Serverless Execution Boundaries: Ephemeral cloud functions must attach single-purpose IAM roles scoped strictly to required queue/storage ARNs and enforce VPC private subnet routing when accessing internal stores.",
            "17.4 Secrets Injection at Runtime: Container environment variables shall never store plaintext credentials; secrets must mount dynamically from the enterprise Secrets Manager CSI driver with automatic memory zeroing on rotation.",
        ],
    ))

    sections.append(SectionSpec(
        heading="18. Automated Tooling, Internal AI Governance, and Telemetry Boundaries",
        clauses=[
            "18.1 Controlled Code Assistance: Engineering productivity tools operating on enterprise repositories must route inference traffic exclusively over private VPC endpoints with zero external model-training retention.",
            "18.2 Telemetry Scrubbing & Minimization: Diagnostic telemetry pipelines must strip user session cookies, bearer tokens, and regulated customer attributes prior to analytical warehouse ingestion.",
            "18.3 Model & Prompt Auditability: Automated compliance classifiers and triage assistants operating on security events must log decision provenance, input timestamps, and human-override outcomes.",
            "18.4 Shadow SaaS Discovery: CASB and DNS telemetry continuously monitor outbound SaaS traffic for unapproved file-sharing, code-hosting, or shadow AI endpoints handling Internal or Confidential artifacts.",
        ],
    ))

    sections.append(SectionSpec(
        heading="19. Personnel Screening, Onboarding, and Separation Controls",
        clauses=[
            "19.1 Pre-Employment Verification: All workforce candidates and embedded contractors undergo identity, employment history, and background verification commensurate with role privilege tier prior to receiving corporate credentials.",
            "19.2 Acceptable Use & Confidentiality Attestation: Annual written acknowledgment of the Acceptable Use and Confidentiality covenants is a mandatory prerequisite for retaining SSO and VPN access.",
            "19.3 Role Transfer Hygiene: Internal department transfers trigger automated entitlement diff reviews within 24 hours so legacy project permissions do not accumulate over tenure.",
            "19.4 Involuntary & Voluntary Offboarding: Hardware return tracking, IdP token revocation, SSH certificate expiration, and GitHub/SaaS seat reclamation execute automatically via HRIS termination webhooks.",
        ],
    ))

    sections.append(SectionSpec(
        heading="Appendix B. Escalation Matrix, Non-Compliance Tiers, and Contact Directory",
        clauses=[
            "B.1 Tier-1 Critical Deviation: Any control failure exposing Restricted data, disabling encryption, or creating unauthenticated administrative access triggers immediate automated isolation and 15-minute SOC paging.",
            "B.2 Tier-2 High Deviation: Missing MFA enforcement, overdue Critical/KEV patches, or unapproved public egress rules require remediation within 48 hours or formal CISO exception sign-off.",
            "B.3 Tier-3 Operational Finding: Minor tagging omissions, documentation lag, or non-production hygiene gaps must be resolved within 14 calendar days during standard sprint cycles.",
            "B.4 Governance Escalation Contacts: Policy interpretation inquiries route to Information Security Governance; emergency incident escalations route directly to the 24x7 Security Operations Center.",
        ],
        table_rows=[
            ["Severity Tier", "Response SLA", "Escalation Path"],
            ["Tier-1 Critical", "<= 15 minutes", "SOC + CISO + VP Eng"],
            ["Tier-2 High", "<= 48 hours", "Security Governance"],
            ["Tier-3 Operational", "<= 14 days", "Owning Squad Sprint"],
        ],
    ))

    sections.append(SectionSpec(
        heading="Appendix C. Regulatory & Framework Control Mapping Matrix",
        clauses=[
            f"C.1 External Audit Traceability: Controls established in {policy_id} ({topic_name}) map continuously to SOC 2 Trust Services Criteria, ISO/IEC 27001:2022 controls, NIST SP 800-53 Rev. 5 families, and CIS v8 safeguards.",
            "C.2 Automated Evidence Collection: Each mapped control family links to deterministic telemetry queries executed weekly by the Compliance Engineering platform.",
            "C.3 Cross-Framework Harmonization: Where multiple regulatory regimes apply to a shared cloud landing zone, engineering implements the union of strictest technical parameters to satisfy all overlapping obligations concurrently.",
        ],
        table_rows=[
            ["Control Family", "ISO 27001 / NIST", "SOC 2 / CIS Mapping"],
            ["Identity & Access", "A.5.15 / AC-2, IA-2", "CC6.1, CC6.2 / CIS 5, 6"],
            ["Cryptography & TLS", "A.8.24 / SC-12, SC-13", "CC6.7 / CIS 3.11"],
            ["Logging & Monitoring", "A.8.15 / AU-2, AU-6", "CC7.2, CC7.3 / CIS 8"],
            ["Vulnerability & Patch", "A.8.8 / RA-5, SI-2", "CC7.1 / CIS 7"],
        ],
    ))

    sections.append(SectionSpec(
        heading="Appendix D. Annual Audit Readiness & Operational Sign-Off Checklist",
        clauses=[
            "D.1 Evidence Integrity: Control owners must verify that automated S3/SIEM evidence buckets retain cryptographic SHA-256 manifests and Object Lock immutability throughout the 12-month audit window.",
            "D.2 Sampling Readiness: During external audit fieldwork, population lists for IAM users, production servers, KMS keys, and closed Sev-1/Sev-2 tickets must be exportable within 24 hours of auditor request.",
            "D.3 Exception Register Audit: Internal Audit reconciles 100% of active Security Exceptions against compensating control telemetry prior to annual SOC 2 Type II opinion issuance.",
            "D.4 Policy Sign-Off Attestation: Ratified electronically by the Chief Information Security Officer, VP of Cloud Engineering, and Head of Legal & Compliance.",
        ],
    ))

    return sections


def _build_medium_sections(
    title: str,
    policy_id: str,
    version_note: str,
    specific_clauses: List[tuple[str, str]],
    related_note: Optional[str] = None,
) -> List[SectionSpec]:
    """Builds 9 substantive sections yielding 3-6 pages."""
    secs = [
        SectionSpec(
            heading="1. Objective and Control Mandate",
            clauses=[
                f"1.1 Objective: {title} ({policy_id}) defines binding operational controls for enterprise engineering, security operations, and cloud platform teams.",
                f"1.2 Lifecycle Context: {version_note}",
                "1.3 Applicability: Unless narrowed by an explicit regional directive, these requirements govern all corporate networks, cloud accounts, CI/CD runners, and production services.",
                "1.4 Precedence Principle: Control parameters in Section 2 represent minimum mandatory baselines enforced continuously across production and staging environments.",
                "1.5 Risk Justification: Failure to maintain these controls increases likelihood of credential replay, unauthorized lateral movement, or unmonitored data exposure.",
            ],
        ),
        SectionSpec(
            heading="2. Mandatory Technical Requirements",
            clauses=[f"2.{i} {k}: {v}" for i, (k, v) in enumerate(specific_clauses, start=1)],
            table_rows=[
                ["Control Area", "Mandatory Baseline", "Verification Method"],
                [specific_clauses[0][0][:36], "Enforced via policy-as-code", "Automated telemetry"],
                [specific_clauses[min(1, len(specific_clauses)-1)][0][:36], "Zero standing bypass", "SIEM audit alert"],
                ["Exception Window", "Max 90 days (CISO sign-off)", "GRC ticket audit"],
            ],
        ),
        SectionSpec(
            heading="3. Automated Enforcement and CI/CD Guardrails",
            clauses=[
                "3.1 Preventive Admission Control: Infrastructure-as-Code templates, Kubernetes manifests, and identity configurations must pass automated policy-as-code checks prior to merge and deployment.",
                "3.2 Organization-Level Guardrails: Cloud Service Control Policies (SCPs) and conditional access policies prevent manual console overrides of controls defined in Section 2.",
                "3.3 Secret & Configuration Hygiene: Automated scanners inspect pull requests and runtime configurations to block insecure defaults before traffic reaches production.",
                "3.4 Immutable Infrastructure Rollout: Remediation of drifted settings must occur via declarative Git pull requests rather than ad-hoc SSH or console hotfixes.",
            ],
        ),
        SectionSpec(
            heading="4. Operational Procedures and Continuous Monitoring",
            clauses=[
                "4.1 Continuous Telemetry: All enforcement events, configuration changes, and authorization denials generated by controls in Section 2 must stream to the central SIEM within 60 seconds.",
                "4.2 Drift Detection: Automated compliance scanners evaluate resource state every 4 hours; non-compliant assets are flagged in the security posture dashboard and routed to the owning service team.",
                "4.3 Emergency Break-Glass: If emergency operational restoration requires temporary control suspension, a break-glass ticket must be opened immediately and rotated/re-secured within 4 hours of incident stabilization.",
                "4.4 Telemetry Integrity: Monitoring pipelines must verify log delivery heartbeats and alert SOC engineering if any collector drops telemetry for more than 10 minutes.",
            ],
        ),
        SectionSpec(
            heading="5. Roles, Exceptions, and Audit Evidence",
            clauses=[
                "5.1 Waiver Approval: No team lead or product manager may unilaterally waive controls in this standard; all exceptions require written sign-off from Information Security Governance.",
                "5.2 Evidence Retention: Automated configuration snapshots, approval logs, and remediation artifacts supporting these controls must be preserved for a minimum of 365 days unless superseded by stricter statutory rules.",
                "5.3 Compliance Enforcement: Workloads failing mandatory admission checks in CI/CD pipelines shall be blocked from promotion to staging or production environments.",
                "5.4 Quarterly Sampling: Internal Audit samples active configurations and exception tickets each quarter to confirm sustained compliance.",
            ],
        ),
        SectionSpec(
            heading="6. Incident Escalation and Remediation SLAs",
            clauses=[
                "6.1 Critical Control Breach: Unapproved disablement or bypass of a primary technical control triggers a Sev-2 security alert with mandatory triage within 30 minutes.",
                "6.2 Post-Remediation Verification: Owning engineering teams must attach automated re-scan proof or verified configuration state snapshots before closing compliance remediation tickets.",
                "6.3 Repeated Non-Compliance: Services recording three or more unapproved drift events within a 30-day window enter mandatory architecture review with Security Engineering.",
            ],
        ),
        SectionSpec(
            heading="7. Control Verification Matrix",
            clauses=[
                "7.1 Automated Evidence Mapping: The control verification schedule below defines required telemetry signals and sampling cadences for audit readiness.",
            ],
            table_rows=[
                ["Verification Step", "Signal Source", "Target SLA"],
                ["Pre-Merge Policy Gate", "OPA / Terraform CI check", "100% blocking"],
                ["Runtime Posture Scan", "CSPM / IdP telemetry", "Every 4 hours"],
                ["SIEM Alert Triage", "SOC SOAR queue", "<= 30 minutes"],
                ["Quarterly Attestation", "GRC Portal sign-off", "Every 90 days"],
            ],
        ),
        SectionSpec(
            heading="8. Governance References and Review",
            clauses=[
                (related_note.replace("5.1 ", "8.1 ") if related_note else "8.1 Cross-Reference: Operational controls align with Enterprise Information Security Policy (POL-ISP-2026-01) and Cloud Governance baselines."),
                "8.2 Review Cadence: Reviewed annually by Security Architecture and Compliance Assurance, or earlier upon regulatory change.",
                "8.3 Archival Provenance: Historical revisions remain retained in the compliance archive solely for point-in-time auditability and must not override active production rules without explicit provenance.",
            ],
        ),
    ]
    return secs


# ---------------------------------------------------------------------------
# Build Full 60-Document Catalog
# ---------------------------------------------------------------------------

def build_catalog() -> List[PolicySpec]:
    specs: List[PolicySpec] = []

    # =========================================================================
    # A. 10 LONG MASTER POLICIES (10-15 pages each)
    # =========================================================================
    master_defs = [
        (
            "POL-ISP-2026-01_Enterprise_Information_Security_Policy.pdf",
            "Enterprise Information Security Policy",
            "POL-ISP-2026-01",
            "3.0",
            "2026-01-15",
            "GLOBAL",
            "Chief Information Security Officer",
            [
                ("Risk Classification Tiering", "All enterprise assets and data repositories must be assigned a criticality tier (Tier 0 Crown Jewels through Tier 3 Standard) prior to production launch, driving mandatory backup, encryption, and recovery objectives."),
                ("Zero-Trust Perimeter Mandate", "Implicit trust based on corporate office IP address or internal VPC CIDR blocks is disallowed; every session must authenticate identity, device health, and authorization context."),
                ("Minimum Password & Passphrase Standard", "Where local fallback passwords remain unavoidable for break-glass hardware consoles, credentials must be at least 20 characters randomly generated and stored solely in the enterprise hardware-backed PAM vault."),
                ("Security Training & Phishing Readiness", "All personnel must complete annual secure-handling training within 30 days of hire and participate in quarterly phishing-simulation resilience exercises."),
                ("Data Residency & Sovereignty Routing", "Customer and employee regulated datasets must respect contractual and statutory regional storage boundaries enforced via cloud organization policies."),
                ("Mandatory Incident Disclosure", "Suspected compromises, anomalous privilege grants, or lost corporate laptops must be reported to the Security Operations Center within 1 hour of discovery."),
                ("Secure SDLC & Threat Modeling", "New tier-0 and tier-1 services must complete an architectural threat model and automated SAST/SCA dependency check prior to initial production deployment."),
            ],
            [
                ["Control Parameter", "Mandatory Threshold", "Applies To"],
                ["Break-Glass Password Length", ">= 20 random characters", "PAM Emergency Accounts"],
                ["Security Training Window", "Within 30 days of onboarding", "All Workforce & Contractors"],
                ["Incident Reporting Window", "<= 1 hour from detection", "All Employees & Vendors"],
                ["Exception Max Validity", "90 days (180 days w/ CISO)", "All Business Units"],
            ],
            ["POL-IAM-2026-01", "POL-CLD-2026-01", "POL-IRP-2026-01"],
            True,
        ),
        (
            "POL-IAM-2026-01_Identity_and_Access_Management_Standard.pdf",
            "Identity and Access Management Standard",
            "POL-IAM-2026-01",
            "2.0",
            "2026-02-01",
            "GLOBAL",
            "Head of Identity & Access Engineering",
            [
                ("Least-Privilege RBAC & ABAC", "Human and workload entitlements must grant the minimal permissions required for documented job duties; wildcard resource actions (e.g., '*:*') in production IAM policies are strictly banned."),
                ("Workforce Lifecycle Automation", "Provisioning must derive from HRIS role mappings, and role transfers must automatically revoke prior department entitlements within 24 hours."),
                ("Privileged Session Recording", "All interactive administrative sessions into production bastion hosts, database consoles, or Kubernetes control planes must route through the PAM proxy with full keystroke/session recording."),
                ("Service Principal Authentication", "Machine-to-machine workloads must use short-lived OIDC/SPIFFE tokens or managed cloud identities rather than embedded static passwords."),
                ("Dormant Account Quarantine", "Any human or service identity exhibiting 45 consecutive days of inactivity must be automatically suspended and flagged for owner confirmation."),
                ("Break-Glass Root Custody", "Cloud root/organization-owner credentials must remain hardware-FIDO2-protected in dual-custody physical safes and trigger P1 paging upon any usage."),
            ],
            [
                ["IAM Control", "Standard Threshold", "Enforcement"],
                ["Wildcard IAM Policies", "Prohibited in Production", "CI/CD & Cloud SCP"],
                ["Dormant Account Lockout", "45 days of inactivity", "Automated IdP Cron"],
                ["Leaver Revocation SLA", "<= 15 minutes involuntary", "HRIS Webhook"],
                ["Access Recertification", "Every 90 days", "Manager Attestation"],
            ],
            ["POL-ISP-2026-01", "POL-PAM-2025"],
            True,
        ),
        (
            "POL-CLD-2026-01_Cloud_and_Data_Governance_Policy.pdf",
            "Cloud and Data Governance Policy",
            "POL-CLD-2026-01",
            "2.0",
            "2026-01-20",
            "GLOBAL",
            "VP of Cloud Architecture",
            [
                ("Approved Cloud Regions", "Production workloads may only be provisioned in approved cloud regions vetted for compliance, data residency, and KMS HSM availability."),
                ("Encryption at Rest for Object & Block Storage", "All cloud object buckets, block volumes, RDS databases, and snapshots must enforce customer-managed KMS encryption (CMK) prior to write operations."),
                ("Public Bucket & Snapshot Block", "Account-level Block Public Access must be locked at the cloud organization root; any public bucket creation attempt is denied by SCP."),
                ("Tagging & Data Ownership", "Every cloud storage resource must carry mandatory tags: OwnerEmail, DataClassification, Environment, and CostCenter."),
                ("Cross-Account Data Sharing", "Sharing cloud snapshots, KMS keys, or S3 buckets with external AWS/GCP accounts requires formal third-party risk sign-off and explicit principal allowlisting."),
                ("Database Access Isolation", "Production relational and analytical databases must reside in private isolated subnets with IAM/certificate authentication and zero public IP assignment."),
            ],
            [
                ["Cloud Control", "Mandatory Rule", "Scope"],
                ["Storage Encryption", "Customer-Managed KMS (CMK)", "All Prod Buckets/DBs"],
                ["Public Storage Access", "Blocked at Org Root SCP", "All Cloud Accounts"],
                ["Mandatory Resource Tags", "4 Core Governance Tags", "All Provisioned Assets"],
            ],
            ["POL-CRY-2026-01", "POL-SOC-2026"],
            False,
        ),
        (
            "POL-IRP-2026-01_Incident_Response_and_Business_Continuity_Standard.pdf",
            "Incident Response and Business Continuity Standard",
            "POL-IRP-2026-01",
            "2.1",
            "2026-03-01",
            "GLOBAL",
            "Director of Security Operations (SOC)",
            [
                ("Severity Classification & Triage", "Incidents are triaged into Sev-1 (Critical), Sev-2 (High), Sev-3 (Medium), and Sev-4 (Low) based on active data exposure, lateral movement, and service outage impact."),
                ("Sev-1 Executive Escalation SLA", "Under baseline Clause 4.1, Sev-1 cyber incidents must escalate to the CISO, Legal Counsel, and Executive Incident Commander within 2 hours of confirmation (subject to any active addendum)."),
                ("Forensic Evidence Preservation", "Before terminating compromised cloud instances or containers, responders must capture volatile memory, EBS/disk forensic snapshots, and preserved CloudTrail logs into the isolated forensics vault."),
                ("Recovery Time & Point Objectives", "Tier-0 identity and payment platforms must maintain an RTO <= 4 hours and RPO <= 15 minutes tested via semi-annual failover drills."),
                ("Tabletop & Chaos Exercises", "Cross-functional incident tabletop exercises including Engineering, Legal, and PR Communications must be conducted at least twice annually."),
                ("Post-Incident Blameless Review", "Every Sev-1 and Sev-2 incident requires a root-cause analysis (RCA) and tracked corrective action plan published within 5 business days of closure."),
            ],
            [
                ["Tier / Metric", "Mandatory Target", "Testing Cadence"],
                ["Tier-0 RTO / RPO", "RTO <= 4h / RPO <= 15m", "Semi-annual failover"],
                ["Tabletop Drills", "2 exercises per year", "SOC + Legal + Exec"],
                ["Post-Incident RCA", "Within 5 business days", "Every Sev-1 / Sev-2"],
            ],
            ["POL-ISP-2026-01", "POL-DRP-2025"],
            False,
        ),
        (
            "POL-TPRM-2026-01_Third_Party_and_Contractor_Security_Policy.pdf",
            "Third-Party and Contractor Security Policy",
            "POL-TPRM-2026-01",
            "2.0",
            "2026-02-15",
            "GLOBAL",
            "Head of Third-Party Risk Management",
            [
                ("Pre-Engagement Due Diligence", "All external vendors and contractors accessing enterprise repositories or customer datasets must pass a TPRM security questionnaire and hold valid SOC 2 Type II or ISO 27001 certification."),
                ("Contractor Temporary Access Window", "Under baseline Clause 4.2, external contractor logical access grants expire automatically after 90 days unless explicitly renewed by the sponsoring VP (note: check active amendments for tightened limits)."),
                ("Corporate-Managed VDI Requirement", "External contractors accessing Internal or Confidential systems must connect solely via corporate-provisioned VDI or managed zero-trust workspaces with clipboard/download disabled."),
                ("Executed NDA & DPA Prerequisite", "No contractor identity may be activated in the corporate IdP without an executed Mutual NDA and, where personal data is involved, a signed Data Processing Addendum."),
                ("Background Screening Verification", "Vendor agencies must attest to criminal, identity, and employment verification checks completed prior to granting physical or logical access."),
                ("Offboarding & Token Revocation", "Sponsoring managers must trigger offboarding 24 hours prior to contract end; unreturned physical badges or hardware keys deactivate automatically at 18:00 local time."),
            ],
            [
                ["Vendor Control", "Baseline Requirement", "Clause Ref"],
                ["Attestation Prerequisite", "SOC 2 Type II or ISO 27001", "Clause 5.1"],
                ["Default Access Window", "90 days (subject to amendment)", "Clause 4.2"],
                ["Workspace Isolation", "Managed VDI / Zero Download", "Clause 5.3"],
            ],
            ["POL-IAM-2026-01"],
            False,
        ),
        (
            "POL-END-2026-01_Endpoint_and_Device_Hardening_Standard.pdf",
            "Endpoint and Device Hardening Standard",
            "POL-END-2026-01",
            "1.2",
            "2026-01-10",
            "GLOBAL",
            "Director of Corporate IT & Endpoint Security",
            [
                ("Full-Disk Encryption Mandate", "Every corporate laptop and workstation must enforce AES-256 full-disk encryption (BitLocker with TPM 2.0 on Windows, FileVault on macOS, LUKS2 on Linux) with recovery keys escrowed in MDM."),
                ("Endpoint Detection & Response (EDR)", "Approved EDR agents must remain active, tamper-protected, and reporting heartbeat telemetry every 30 minutes; devices offline from EDR > 72 hours lose SSO access."),
                ("Idle Screen-Lock Timeout", "Under baseline Clause 2.5, workstations must automatically lock screens after 10 minutes of keyboard/mouse inactivity and require biometric or PIN re-authentication (check active amendments)."),
                ("Local Administrator Restriction", "Standard employees shall not hold permanent local administrator rights; privileged software installation requires MDM-approved catalog or JIT elevation."),
                ("Host Firewall & OS Patching", "Host-based firewalls must drop unsolicited inbound connections, and OS security updates must apply within 7 days of vendor release."),
            ],
            [
                ["Endpoint Control", "Baseline Setting", "Management Tool"],
                ["Full-Disk Encryption", "AES-256 + TPM 2.0 Escrow", "Corporate MDM"],
                ["EDR Heartbeat Check", "Max 72h offline tolerance", "Zero-Trust Conditional"],
                ["Baseline Screen Lock", "10 min (see amendments)", "OS Profile Policy"],
            ],
            ["POL-MDM-2025"],
            False,
        ),
        (
            "POL-CRY-2026-01_Cryptographic_and_Key_Management_Policy.pdf",
            "Cryptographic and Key Management Policy",
            "POL-CRY-2026-01",
            "2.0",
            "2026-03-15",
            "GLOBAL",
            "Principal Cryptography Architect",
            [
                ("Symmetric Encryption Standards", "Data at rest must use AES-256-GCM or ChaCha20-Poly1305; legacy algorithms including DES, 3DES, RC4, Blowfish, MD5, and SHA-1 are strictly prohibited."),
                ("Transport Layer Security Baseline", "Under baseline Clause 3.4, external and internal TLS endpoints must enforce TLS 1.2 or TLS 1.3 with forward-secret ECDHE cipher suites (check active cipher amendments)."),
                ("Key Rotation Schedule", "Master KEKs in Cloud KMS / HSMs must rotate automatically every 365 days; TLS leaf certificates must expire and auto-renew within 90 days via ACME or internal PKI."),
                ("Hardware Security Module Custody", "Root CA private keys and payment/signing master keys must never leave FIPS 140-2/140-3 Level 3 validated HSM boundaries in plaintext."),
                ("Cryptographic Randomness", "All session tokens, salts, and nonces must derive from OS CSPRNGs (/dev/urandom, BCryptGenRandom) with minimum 128-bit entropy."),
                ("Key Compromise Revocation", "Suspected private key leakage requires immediate CRL/OCSP revocation and full key replacement within 2 hours."),
            ],
            [
                ["Primitive / Asset", "Approved Algorithm / TTL", "Status"],
                ["Symmetric Data-at-Rest", "AES-256-GCM / ChaCha20", "Mandatory"],
                ["TLS Leaf Certificates", "<= 90 days automated rotation", "Mandatory"],
                ["Legacy DES/3DES/SHA-1", "Strictly Prohibited", "Banned"],
            ],
            ["POL-CLD-2026-01"],
            False,
        ),
        (
            "POL-AUD-2026-01_Audit_and_Logging_Compliance_Policy.pdf",
            "Audit and Logging Compliance Policy",
            "POL-AUD-2026-01",
            "1.1",
            "2026-02-10",
            "GLOBAL",
            "Head of Security Compliance & Audit",
            [
                ("Mandatory Audit Event Schema", "All production services must emit structured JSON audit logs containing ISO-8601 UTC timestamp, actor principal, source IP, target resource, action, and outcome."),
                ("Central SIEM Retention Baseline", "Security audit logs and IAM/CloudTrail trails must be retained in hot/warm SIEM tiers for 90 days and immutable cold archive for 365 days globally (subject to regional laws)."),
                ("Time Synchronization Tolerance", "Under baseline Clause 6.1, SIEM collectors and auth nodes must maintain NTP clock drift within 500 milliseconds of authoritative UTC sources (check active amendments)."),
                ("PII & Secret Masking", "Authorization headers, session cookies, private keys, and raw customer SSNs/tax IDs must be redacted before log serialization."),
                ("Log Access Auditing", "Queries against production security audit archives are themselves logged and restricted to authorized SOC and Internal Audit personnel."),
            ],
            [
                ["Log Tier", "Retention / Tolerance", "Protection"],
                ["Hot / Warm SIEM", "90 days searchable", "RBAC Restricted"],
                ["Cold Archive", "365 days global minimum", "WORM Object Lock"],
                ["Baseline Clock Drift", "<= 500 ms (see amendments)", "Authenticated NTP"],
            ],
            ["POL-SIEM-2025"],
            False,
        ),
        (
            "POL-REM-2026-01_Remote_Work_and_Zero_Trust_Access_Standard.pdf",
            "Remote Work and Zero-Trust Access Standard",
            "POL-REM-2026-01",
            "3.0",
            "2026-04-01",
            "GLOBAL",
            "VP of Infrastructure & Zero-Trust Networking",
            [
                ("Zero-Trust Network Access (ZTNA)", "Remote engineering and corporate access to internal applications must traverse the enterprise ZTNA identity-aware proxy performing continuous device-posture verification."),
                ("Device Posture Attestation", "Before granting remote access, ZTNA checks valid corporate MDM certificate, active disk encryption, active EDR health, and OS patch currency."),
                ("High-Risk Country Travel Protocol", "Under baseline Clause 5.3, connecting standard corporate laptops from designated high-risk travel jurisdictions is prohibited unless issued a clean sanitized travel loaner (subject to active amendments)."),
                ("Public Wi-Fi Safeguards", "Personnel operating on untrusted hotel, airport, or cafe networks must keep always-on encrypted corporate tunneling enabled with host firewall isolation."),
                ("Home Router & Physical Privacy", "Employees working remotely must use WPA2/WPA3 encrypted Wi-Fi, disable remote router admin interfaces, and use privacy screen filters in public spaces."),
            ],
            [
                ["Remote Access Rule", "Baseline Mandate", "Verification"],
                ["Access Architecture", "Identity-Aware ZTNA Proxy", "Per-request auth"],
                ["Device Health Gate", "MDM + FDE + EDR Healthy", "Every session"],
                ["High-Risk Travel", "Clean travel loaner (Clause 5.3)", "Travel Desk + SOC"],
            ],
            ["POL-ISP-2026-01", "POL-END-2026-01"],
            False,
        ),
        (
            "POL-DLP-2026-01_Data_Classification_and_Loss_Prevention_Policy.pdf",
            "Data Classification and Loss Prevention Policy",
            "POL-DLP-2026-01",
            "1.0",
            "2026-01-25",
            "GLOBAL",
            "Chief Data & Privacy Officer",
            [
                ("Four-Tier Data Classification", "All enterprise files, repositories, and databases must be classified into Public, Internal, Confidential, or Restricted."),
                ("Removable Media Governance", "Under baseline Clause 7.2, removable USB storage drives require corporate hardware-encrypted enrollment and manager approval prior to mounting (check active amendments)."),
                ("Email & Messaging DLP Controls", "Automated DLP inspection blocks outbound emails or chat attachments containing unencrypted Restricted PII, source code secrets, or bulk customer exports (> 50 records)."),
                ("Watermark & Visual Labeling", "Confidential and Restricted documents exported as PDFs or slide decks must bear classification headers and recipient attribution watermarks."),
                ("Secure Destruction & Media Sanitization", "Decommissioned SSDs and physical drives holding Confidential or Restricted data must undergo NIST SP 800-88 Purge or physical shredding with destruction certificates."),
            ],
            [
                ["Classification Level", "Examples", "Transmission Rule"],
                ["Public", "Marketing pages, press releases", "Unrestricted"],
                ["Internal", "Org charts, internal runbooks", "Authenticated corp only"],
                ["Confidential", "Customer contracts, source code", "Encrypted + DLP"],
                ["Restricted", "Auth keys, PII, payment data", "CMK + Strict ACL"],
            ],
            ["POL-CLD-2026-01"],
            False,
        ),
    ]

    for (
        fname, title, pid, ver, eff, scope, owner, controls, mrows, rels, demo
    ) in master_defs:
        specs.append(PolicySpec(
            filename=fname,
            tier="long_master",
            title=title,
            policy_id=pid,
            version=ver,
            effective_date=eff,
            scope=scope,
            related_to=rels,
            target_pages=(10, 15),
            sections=_build_master_policy_sections(title, pid, owner, controls, mrows, rels),
            demo_pack=demo,
        ))

    # =========================================================================
    # B. 29 MEDIUM POLICIES (3-6 pages each)
    # =========================================================================
    # 1. Multi-hop SUPERSEDES Chains (4 chains x 3 versions = 12 docs)
    # IMPORTANT: Never include words "amend/amendment/addendum" in these superseding docs!
    supersession_chains = [
        # Chain A: VPN & Remote Tunneling (POL-VPN-V1-2024 -> V2-2025 -> V3-2026)
        (
            "POL-VPN-V1-2024_Remote_VPN_Standard_v1.pdf",
            "Remote VPN Access Standard v1.0",
            "POL-VPN-V1-2024", "1.0", "2024-02-01", "GLOBAL", None,
            "Baseline remote VPN standard established in early 2024.",
            [
                ("Split Tunneling", "Split tunneling is permitted for non-corporate streaming traffic to preserve corporate concentrator bandwidth."),
                ("VPN Session Timeout", "Maximum VPN tunnel session duration is 12 hours before requiring user re-authentication."),
                ("Transport Protocol", "IPSec IKEv2 and TLS 1.2 SSL-VPN gateways are supported for remote laptop connectivity."),
            ],
            True,
        ),
        (
            "POL-VPN-V2-2025_Remote_VPN_Standard_v2.pdf",
            "Remote VPN Access Standard v2.0",
            "POL-VPN-V2-2025", "2.0", "2025-03-01", "GLOBAL", "POL-VPN-V1-2024",
            "This v2.0 standard formally supersedes and replaces POL-VPN-V1-2024 in full.",
            [
                ("Full-Tunnel Enforcement", "Split tunneling is strictly prohibited; 100% of endpoint traffic must route through the enterprise VPN gateway."),
                ("VPN Session Timeout", "Maximum VPN tunnel session duration is reduced to 8 hours before mandatory MFA re-authentication."),
                ("Transport Protocol", "All SSL-VPN gateways must enforce TLS 1.3; legacy TLS 1.2 cipher profiles are retired."),
            ],
            True,
        ),
        (
            "POL-VPN-V3-2026_Remote_VPN_Standard_v3.pdf",
            "Remote VPN and ZTNA Tunneling Standard v3.0",
            "POL-VPN-V3-2026", "3.0", "2026-02-01", "GLOBAL", "POL-VPN-V2-2025",
            "This v3.0 standard formally supersedes and replaces POL-VPN-V2-2025 in full.",
            [
                ("ZTNA Replacement of IPSec", "Legacy IPSec and concentrator-based VPNs are decommissioned; all remote access must use Zero-Trust ZTNA mTLS tunnels."),
                ("Session Timeout", "Maximum ZTNA tunnel session duration is strictly capped at 4 hours, requiring hardware FIDO2 re-verification upon expiry."),
                ("Hardware Attestation", "Connections require hardware-backed TPM device certificates; software-only VPN clients are blocked."),
            ],
            True,
        ),
        # Chain B: MFA & Workforce Authentication (POL-MFA-V1-2024 -> V2-2025 -> V3-2026)
        (
            "POL-MFA-V1-2024_Authentication_Standard_v1.pdf",
            "Workforce Multi-Factor Authentication Standard v1.0",
            "POL-MFA-V1-2024", "1.0", "2024-01-15", "GLOBAL", None,
            "Initial 2024 MFA baseline across workforce SSO portals.",
            [
                ("Permitted Second Factors", "SMS one-time passcodes (OTP), authenticator TOTP apps, and push notifications are accepted for corporate SSO."),
                ("Remembered Device Trust", "Trusted corporate browsers may cache MFA session cookies for up to 30 days."),
                ("Privileged Re-Authentication", "Cloud console administrators re-authenticate once per 24-hour shift."),
            ],
            False,
        ),
        (
            "POL-MFA-V2-2025_Authentication_Standard_v2.pdf",
            "Workforce Multi-Factor Authentication Standard v2.0",
            "POL-MFA-V2-2025", "2.0", "2025-04-10", "GLOBAL", "POL-MFA-V1-2024",
            "This v2.0 standard formally supersedes and replaces POL-MFA-V1-2024 in full.",
            [
                ("SMS OTP Deprecation for Admins", "SMS OTP is prohibited for cloud engineering and administrative accounts; number-matching push MFA or TOTP is required."),
                ("Remembered Device Trust", "Browser MFA trust persistence is shortened from 30 days to 7 days."),
                ("Privileged Re-Authentication", "Production cloud administrators must re-authenticate every 8 hours."),
            ],
            False,
        ),
        (
            "POL-MFA-V3-2026_Authentication_Standard_v3.pdf",
            "Phishing-Resistant Authentication Standard v3.0",
            "POL-MFA-V3-2026", "3.0", "2026-03-10", "GLOBAL", "POL-MFA-V2-2025",
            "This v3.0 standard formally supersedes and replaces POL-MFA-V2-2025 in full.",
            [
                ("Mandatory FIDO2 WebAuthn", "Phishing-resistant FIDO2/WebAuthn hardware keys or platform passkeys are mandatory for all workforce and privileged logins; SMS OTP and push notifications are completely retired."),
                ("Zero Persistent MFA Bypass", "Persistent 'remember this device' MFA cookies are disabled (0-day bypass); device posture is checked every session."),
                ("Privileged Re-Authentication", "Privileged administrative roles must re-verify FIDO2 presence every 4 hours."),
            ],
            False,
        ),
        # Chain C: Cloud IAM & Workload Secrets (POL-CSK-V1-2024 -> V2-2025 -> V3-2026)
        (
            "POL-CSK-V1-2024_Cloud_Secrets_Standard_v1.pdf",
            "Cloud Credentials and Secrets Standard v1.0",
            "POL-CSK-V1-2024", "1.0", "2024-03-01", "GLOBAL", None,
            "Initial 2024 standard governing cloud IAM keys and workload credentials.",
            [
                ("Static IAM Access Keys", "Production IAM user access keys are permitted if rotated every 90 days."),
                ("CI/CD Deployment Tokens", "CI/CD pipelines may use long-lived service account keys rotated every 180 days."),
                ("Secret Storage", "Application secrets must be stored in cloud Secrets Manager rather than plaintext environment files."),
            ],
            False,
        ),
        (
            "POL-CSK-V2-2025_Cloud_Secrets_Standard_v2.pdf",
            "Cloud Credentials and Secrets Standard v2.0",
            "POL-CSK-V2-2025", "2.0", "2025-05-15", "GLOBAL", "POL-CSK-V1-2024",
            "This v2.0 standard formally supersedes and replaces POL-CSK-V1-2024 in full.",
            [
                ("Static IAM Access Keys", "Static IAM access keys must rotate every 45 days and require VP approval."),
                ("CI/CD OIDC Federation", "GitHub Actions and CI/CD runners must transition to OIDC workload federation; static deployment keys over 90 days are blocked."),
                ("Automated Secret Scanning", "Pre-commit and repository secret scanners must block commits containing API tokens."),
            ],
            False,
        ),
        (
            "POL-CSK-V3-2026_Cloud_Secrets_Standard_v3.pdf",
            "Ephemeral Workload Identity and Secrets Standard v3.0",
            "POL-CSK-V3-2026", "3.0", "2026-04-15", "GLOBAL", "POL-CSK-V2-2025",
            "This v3.0 standard formally supersedes and replaces POL-CSK-V2-2025 in full.",
            [
                ("Ban on Static Production IAM Keys", "Long-lived static IAM access keys and JSON service account keys are strictly prohibited across all production cloud accounts."),
                ("Ephemeral OIDC / STS Tokens", "All workloads and CI/CD pipelines must use ephemeral OIDC/STS workload identity tokens with a maximum TTL of 60 minutes."),
                ("Dynamic Database Credentials", "Production database credentials must be dynamically leased via Vault with automatic 1-hour expiration."),
            ],
            False,
        ),
        # Chain D: Vulnerability Patching SLA (POL-PAT-V1-2024 -> V2-2025 -> V3-2026)
        (
            "POL-PAT-V1-2024_Vulnerability_Patch_SLA_v1.pdf",
            "Vulnerability Remediation SLA Standard v1.0",
            "POL-PAT-V1-2024", "1.0", "2024-04-01", "GLOBAL", None,
            "Initial 2024 vulnerability patching SLA baseline.",
            [
                ("Critical Vulnerability SLA", "Critical CVEs (CVSS >= 9.0) must be patched within 14 calendar days of disclosure."),
                ("High Vulnerability SLA", "High CVEs (CVSS 7.0-8.9) must be patched within 30 calendar days."),
                ("Medium Vulnerability SLA", "Medium CVEs must be remediated within 90 calendar days."),
            ],
            False,
        ),
        (
            "POL-PAT-V2-2025_Vulnerability_Patch_SLA_v2.pdf",
            "Vulnerability Remediation SLA Standard v2.0",
            "POL-PAT-V2-2025", "2.0", "2025-06-01", "GLOBAL", "POL-PAT-V1-2024",
            "This v2.0 standard formally supersedes and replaces POL-PAT-V1-2024 in full.",
            [
                ("Critical Vulnerability SLA", "Critical CVEs (CVSS >= 9.0) must be patched within 7 calendar days of disclosure."),
                ("High Vulnerability SLA", "High CVEs (CVSS 7.0-8.9) must be patched within 21 calendar days."),
                ("Medium Vulnerability SLA", "Medium CVEs must be remediated within 60 calendar days."),
            ],
            False,
        ),
        (
            "POL-PAT-V3-2026_Vulnerability_Patch_SLA_v3.pdf",
            "Accelerated Vulnerability Remediation SLA Standard v3.0",
            "POL-PAT-V3-2026", "3.0", "2026-05-01", "GLOBAL", "POL-PAT-V2-2025",
            "This v3.0 standard formally supersedes and replaces POL-PAT-V2-2025 in full.",
            [
                ("Internet-Facing KEV & Critical SLA", "Externally exposed Critical CVEs and CISA Known Exploited Vulnerabilities (KEV) must be patched or mitigated within 48 hours."),
                ("Internal Critical & High SLA", "Internal Critical CVEs must be patched within 5 calendar days; High CVEs within 14 calendar days."),
                ("Medium Vulnerability SLA", "Medium CVEs must be remediated within 45 calendar days."),
            ],
            False,
        ),
    ]

    for (
        fname, title, pid, ver, eff, scope, sup, note, clauses, demo
    ) in supersession_chains:
        specs.append(PolicySpec(
            filename=fname,
            tier="medium",
            title=title,
            policy_id=pid,
            version=ver,
            effective_date=eff,
            scope=scope,
            supersedes=sup,
            target_pages=(3, 5),
            sections=_build_medium_sections(
                title, pid, note, clauses,
                related_note=f"5.1 Governance Alignment: Aligned with POL-ISP-2026-01 ({pid}).",
            ),
            demo_pack=demo,
        ))

    # 2. SAME_POLICY Continuity Groups (4 docs: 2 pairs sharing exact Policy ID)
    same_policy_docs = [
        (
            "POL-BCK-STD-01_v1_2024_Backup_Standard.pdf",
            "Cloud Backup and Recovery Standard",
            "POL-BCK-STD-01", "1.0", "2024-05-01", "GLOBAL",
            "Initial v1.0 release of the Cloud Backup Standard.",
            [
                ("Backup Retention", "Daily production snapshots must be retained for 30 days."),
                ("Cross-Region Replication", "Cross-region backup replication is recommended for Tier-0 databases but optional for Tier-1."),
                ("Restore Drills", "Backup restoration testing is conducted annually."),
            ],
        ),
        (
            "POL-BCK-STD-01_v2_2025_Backup_Standard.pdf",
            "Cloud Backup and Recovery Standard",
            "POL-BCK-STD-01", "2.0", "2025-07-01", "GLOBAL",
            "Updated v2.0 release under continuous policy identifier POL-BCK-STD-01.",
            [
                ("Immutable WORM Retention", "Daily production backups must be retained for 90 days in immutable WORM-locked vaults."),
                ("Cross-Region Replication", "Cross-region backup replication to an isolated recovery account is mandatory for all Tier-0 and Tier-1 systems."),
                ("Restore Drills", "Automated integrity and restore verification drills must execute quarterly."),
            ],
        ),
        (
            "POL-K8S-STD-02_v1_2024_Kubernetes_Security.pdf",
            "Container and Kubernetes Runtime Security Standard",
            "POL-K8S-STD-02", "1.0", "2024-06-15", "GLOBAL",
            "Initial v1.0 release for Kubernetes cluster security.",
            [
                ("Container Image Scanning", "Container vulnerability scanning in CI is advisory; critical warnings notify owners."),
                ("Root Containers", "Containers running as UID 0 (root) require an architectural waiver."),
                ("Network Policies", "Namespace isolation via Kubernetes NetworkPolicy is recommended."),
            ],
        ),
        (
            "POL-K8S-STD-02_v2_2026_Kubernetes_Security.pdf",
            "Container and Kubernetes Runtime Security Standard",
            "POL-K8S-STD-02", "2.0", "2026-01-30", "GLOBAL",
            "Updated v2.0 release under continuous policy identifier POL-K8S-STD-02.",
            [
                ("Signed Images & Blocking Admission", "Production Kubernetes clusters must reject unsigned container images and images with unpatched Critical CVEs at the admission controller."),
                ("Strict Non-Root Execution", "Containers must execute as non-root read-only filesystems (runAsNonRoot: true) with dropped Linux capabilities."),
                ("Mandatory Pod Security & Mesh", "Restricted Pod Security Standards and default-deny Cilium/Calico NetworkPolicies are enforced in every namespace."),
            ],
        ),
    ]
    for fname, title, pid, ver, eff, scope, note, clauses in same_policy_docs:
        specs.append(PolicySpec(
            filename=fname,
            tier="medium",
            title=title,
            policy_id=pid,
            version=ver,
            effective_date=eff,
            scope=scope,
            target_pages=(3, 5),
            sections=_build_medium_sections(title, pid, note, clauses),
            demo_pack=False,
        ))

    # 3. Direct Unresolved CONFLICT Pairs (3 pairs = 6 docs, overlapping scope & validity, NO Supersedes/Amends)
    conflict_docs = [
        # Conflict Pair 1: Customer Telemetry Retention (90 days vs 7 years)
        (
            "POL-RET-OPS-2025_Telemetry_Minimization_Policy.pdf",
            "Operational Telemetry Minimization and Purge Policy",
            "POL-RET-OPS-2025", "1.0", "2025-02-01", "GLOBAL",
            "Issued by Platform Operations Security to minimize data breach blast radius.",
            [
                ("Mandatory 90-Day Telemetry Purge", "All customer behavioral telemetry, IP access logs, and diagnostic session records must be permanently deleted after 90 days."),
                ("No Extended Log Archival", "Retaining customer session telemetry beyond 90 days in cold storage or data lakes is strictly prohibited to reduce privacy exposure."),
                ("Automated Lifecycle Deletion", "Cloud S3 lifecycle expiration rules must purge raw telemetry partitions automatically at day 90."),
            ],
            True,
        ),
        (
            "POL-RET-LEG-2025_Statutory_Log_Preservation_Policy.pdf",
            "Statutory Audit and Customer Telemetry Preservation Policy",
            "POL-RET-LEG-2025", "1.0", "2025-02-15", "GLOBAL",
            "Issued by Legal & Regulatory Compliance governing audit preservation.",
            [
                ("Mandatory 7-Year Telemetry Retention", "All customer telemetry, IP access logs, and diagnostic session records must be preserved intact for 7 years (2,555 days) without deletion."),
                ("Prohibition on Early Purge", "Automated lifecycle deletion of customer session telemetry before 7 years is strictly prohibited for fraud and litigation readiness."),
                ("Tamper-Proof Archival", "Telemetry partitions must transfer to immutable Glacier/WORM archival vaults at day 90 and remain preserved until year 7."),
            ],
            True,
        ),
        # Conflict Pair 2: BYOD Mobile Caching (Allowed w/ Passcode vs Prohibited / VDI Only)
        (
            "POL-BYOD-IT-2025_Flexible_Mobile_Productivity_Policy.pdf",
            "Flexible Mobile Productivity and BYOD Policy",
            "POL-BYOD-IT-2025", "1.0", "2025-08-01", "GLOBAL",
            "Issued by Corporate IT Mobility to support field workforce productivity.",
            [
                ("BYOD Local Email & Document Caching", "Employees may synchronize corporate email and cache offline Internal documents on personal iOS/Android smartphones protected by a 6-digit OS passcode."),
                ("Native Mobile Apps Permitted", "Native mobile mail and calendar clients are authorized without full corporate device wipe enrollment."),
            ],
            False,
        ),
        (
            "POL-BYOD-SEC-2025_Zero_Trust_Unmanaged_Device_Policy.pdf",
            "Zero-Trust Unmanaged Device and BYOD Restriction Policy",
            "POL-BYOD-SEC-2025", "1.0", "2025-08-10", "GLOBAL",
            "Issued by Security Architecture restricting unmanaged personal devices.",
            [
                ("Prohibition on Personal Device Caching", "Downloading, syncing, or caching any corporate email or Internal documents on personal unmanaged smartphones is strictly prohibited."),
                ("VDI Browser Streaming Only", "Personal BYOD devices may access corporate resources solely via ephemeral zero-trust VDI browser streaming with local storage disabled."),
            ],
            False,
        ),
        # Conflict Pair 3: External SaaS AI Coding Assistants (Allowed for Internal vs Prohibited outside VPC)
        (
            "POL-DEV-PRO-2026_Engineering_AI_Copilot_Enablement_Policy.pdf",
            "Engineering AI Assistant Enablement Policy",
            "POL-DEV-PRO-2026", "1.0", "2026-02-10", "GLOBAL",
            "Issued by Developer Productivity Governance for engineering velocity.",
            [
                ("External SaaS AI Assistant Authorization", "Engineers are authorized to use approved external SaaS AI coding assistants with Internal-classified repository snippets to accelerate code review and unit testing."),
                ("Restricted Data Exclusion", "Only customer PII and production secrets are excluded from external AI assistant context windows."),
            ],
            False,
        ),
        (
            "POL-DEV-INF-2026_Source_Code_VPC_Boundary_Policy.pdf",
            "Enterprise Source Code Boundary and AI Egress Policy",
            "POL-DEV-INF-2026", "1.0", "2026-02-20", "GLOBAL",
            "Issued by Information Protection governing source code egress.",
            [
                ("Ban on External AI Code Egress", "Transmitting any Internal or Confidential proprietary source code snippets outside the enterprise VPC to external third-party SaaS AI endpoints is strictly prohibited."),
                ("Self-Hosted Inference Requirement", "AI coding assistance must run solely against self-hosted models deployed inside isolated corporate VPC enclaves."),
            ],
            False,
        ),
    ]
    for fname, title, pid, ver, eff, scope, note, clauses, demo in conflict_docs:
        specs.append(PolicySpec(
            filename=fname,
            tier="medium",
            title=title,
            policy_id=pid,
            version=ver,
            effective_date=eff,
            scope=scope,
            target_pages=(3, 5),
            sections=_build_medium_sections(
                title, pid, note, clauses,
                related_note=f"5.1 Policy Governance: Independent compliance standard ({pid}).",
            ),
            demo_pack=demo,
        ))

    # 4. 7 Standalone / Cross-Referenced Medium Operational Policies (total medium = 29)
    standalone_medium = [
        (
            "POL-SSO-2025_Federation_Standard.pdf",
            "Enterprise Single Sign-On and Federation Standard",
            "POL-SSO-2025", "1.0", "2025-01-10", "GLOBAL",
            ["POL-IAM-2026-01"],
            [
                ("SAML 2.0 & OIDC Signing", "All enterprise IdP assertions must use SHA-256 or stronger cryptographic signatures with encrypted NameID/claims."),
                ("Session Lifetime", "Standard SaaS SSO sessions expire after 12 hours of total duration or 2 hours of inactivity."),
                ("SCIM Provisioning", "Enterprise SaaS tiers must support automated SCIM 2.0 de-provisioning."),
            ],
        ),
        (
            "POL-API-2025_API_Gateway_Security.pdf",
            "API Gateway and Microservice Perimeter Standard",
            "POL-API-2025", "1.0", "2025-03-20", "GLOBAL",
            ["POL-CRY-2026-01"],
            [
                ("JWT Validation & Expiration", "External API bearer JWTs must enforce RS256/ES256 signature validation, strict audience checks, and <= 15-minute access token expiry."),
                ("Rate Limiting & WAF", "All public API routes must sit behind the enterprise WAF with per-tenant rate limiting and schema validation."),
                ("Idempotency & Replay Defense", "State-changing payment or IAM API calls require unique nonce/request-ID replay protection."),
            ],
        ),
        (
            "POL-SIEM-2025_Security_Monitoring_Standard.pdf",
            "Security Monitoring and Detection Engineering Standard",
            "POL-SIEM-2025", "1.0", "2025-05-01", "GLOBAL",
            ["POL-AUD-2026-01"],
            [
                ("Detection-as-Code", "SIEM correlation rules must be version-controlled in Git with automated synthetic attack unit tests."),
                ("MITRE ATT&CK Coverage", "Detection rules must map to MITRE ATT&CK Cloud and Enterprise techniques with quarterly purple-team validation."),
                ("Telemetry Latency", "Critical identity and cloud control-plane logs must be searchable in SIEM within 120 seconds of event generation."),
            ],
        ),
        (
            "POL-PAM-2025_Privileged_Access_Vaulting.pdf",
            "Privileged Access Management and Vaulting Standard",
            "POL-PAM-2025", "1.0", "2025-06-15", "GLOBAL",
            ["POL-IAM-2026-01"],
            [
                ("Password Checkout & Auto-Rotation", "Vaulted infrastructure credentials must automatically rotate immediately upon privileged session check-in."),
                ("Dual-Control Approval", "Tier-0 database superuser elevation requires second-person peer approval inside the PAM workflow."),
                ("Zero Standing Root", "No engineer may possess permanent standing root or Domain Admin credentials."),
            ],
        ),
        (
            "POL-DRP-2025_Cloud_Disaster_Recovery_Standard.pdf",
            "Cloud Disaster Recovery and Failover Standard",
            "POL-DRP-2025", "1.0", "2025-09-01", "GLOBAL",
            ["POL-IRP-2026-01"],
            [
                ("Multi-Region Active-Passive Architecture", "Tier-0 services must deploy automated DNS/load-balancer failover scripts targeting a secondary cloud region."),
                ("Runbook Immutability", "DR failover runbooks must reside in offline-accessible emergency copies in case the primary Git provider is unreachable."),
                ("Semi-Annual GameDays", "Full region-evacuation simulation drills must occur every 6 months with recorded RTO metrics."),
            ],
        ),
        (
            "POL-MDM-2025_Mobile_Fleet_Management.pdf",
            "Corporate Mobile Device Management Standard",
            "POL-MDM-2025", "1.0", "2025-10-01", "GLOBAL",
            ["POL-END-2026-01"],
            [
                ("Supervised Device Enrollment", "Corporate-issued smartphones and tablets must enroll via Apple Business Manager or Android Enterprise Zero-Touch."),
                ("Jailbreak & Root Blocking", "MDM compliance immediately revokes corporate Wi-Fi and email certificates upon jailbreak or bootloader unlock detection."),
                ("Remote Wipe Capability", "Lost corporate mobile devices must receive an automated remote wipe command within 30 minutes of report."),
            ],
        ),
        (
            "POL-SOC-2026_Cloud_Posture_CSPM_Standard.pdf",
            "Cloud Security Posture Management (CSPM) Standard",
            "POL-SOC-2026", "1.0", "2026-01-12", "GLOBAL",
            ["POL-CLD-2026-01"],
            [
                ("Continuous Misconfiguration Scanning", "CSPM agents evaluate all cloud accounts hourly against CIS Benchmarks and custom enterprise guardrails."),
                ("Auto-Quarantine of Open Security Groups", "Any security group exposing SSH (22), RDP (3389), or database ports to 0.0.0.0/0 is revoked automatically within 5 minutes."),
                ("Infrastructure-as-Code Pre-Check", "Terraform plans failing Critical CSPM policy gates are blocked before merge."),
            ],
        ),
    ]
    for fname, title, pid, ver, eff, scope, rels, clauses in standalone_medium:
        specs.append(PolicySpec(
            filename=fname,
            tier="medium",
            title=title,
            policy_id=pid,
            version=ver,
            effective_date=eff,
            scope=scope,
            related_to=rels,
            target_pages=(3, 5),
            sections=_build_medium_sections(
                title, pid,
                f"Operational standard {pid} supporting enterprise security architecture.",
                clauses,
                related_note=f"5.1 Cross-Reference: Operational controls supplement {', '.join(rels)}.",
            ),
            demo_pack=False,
        ))

    # =========================================================================
    # C. 16 SHORT ADDENDA & DIRECTIVES (1-2 pages each)
    # =========================================================================
    # 1. 7 Partial AMENDS Addenda (modifying 1 clause while keeping base valid)
    amends_defs = [
        (
            "ADD-TPRM-2026-01_Contractor_Access_Window_Amendment.pdf",
            "Amendment to Contractor Temporary Access Window (Clause 4.2)",
            "ADD-TPRM-2026-01", "1.1", "2026-04-05", "GLOBAL", "POL-TPRM-2026-01",
            [
                "1.1 Purpose of Amendment: This targeted addendum amends ONLY Clause 4.2 of POL-TPRM-2026-01 (Third-Party and Contractor Security Policy).",
                "1.2 Amended Contractor Access Window: Effective 2026-04-05, external contractor temporary access grants shall expire automatically after 14 calendar days (reduced from the prior 90-day window), requiring automated sponsor renewal.",
                "1.3 Preserved Base Clauses: All other clauses of POL-TPRM-2026-01—including SOC 2 Type II due diligence (Clause 5.1), VDI isolation (Clause 5.3), executed NDA/DPA prerequisites (Clause 5.4), and background screening (Clause 5.5)—remain fully active and unchanged.",
            ],
            True,
        ),
        (
            "ADD-REM-2026-01_Travel_VPN_Exception_Amendment.pdf",
            "Amendment for High-Risk International Travel Access (Clause 5.3)",
            "ADD-REM-2026-01", "1.1", "2026-05-01", "GLOBAL", "POL-REM-2026-01",
            [
                "1.1 Purpose of Amendment: This addendum amends ONLY Clause 5.3 of POL-REM-2026-01 (Remote Work and Zero-Trust Access Standard).",
                "1.2 Amended Travel Protocol: During emergency executive travel in designated high-risk jurisdictions, pre-approved read-only VDI kiosk sessions using hardware-attested FIDO2 tokens are permitted for up to 48 hours without issuing a physical loaner laptop.",
                "1.3 Preserved Base Clauses: All remaining clauses of POL-REM-2026-01 (ZTNA proxy enforcement, device posture checks, public Wi-Fi rules, and home router encryption) remain in full force.",
            ],
            True,
        ),
        (
            "ADD-CRY-2026-01_TLS_Cipher_Suite_Amendment.pdf",
            "Amendment to TLS Cipher Suite Profile (Clause 3.4)",
            "ADD-CRY-2026-01", "1.1", "2026-04-20", "GLOBAL", "POL-CRY-2026-01",
            [
                "1.1 Purpose of Amendment: This addendum amends ONLY Clause 3.4 of POL-CRY-2026-01 (Cryptographic and Key Management Policy).",
                "1.2 Amended Cipher Mandate: External-facing TLS 1.3 endpoints must prioritize TLS_AES_256_GCM_SHA384 and deprecate legacy RSA-2048 key exchange in favor of ECDHE-P384.",
                "1.3 Preserved Base Clauses: All other clauses of POL-CRY-2026-01 (AES-256-GCM storage encryption, 365-day KMS rotation, 90-day leaf cert renewal, and HSM custody) remain active and unchanged.",
            ],
            False,
        ),
        (
            "ADD-AUD-2026-01_Immutable_Log_Clock_Amendment.pdf",
            "Amendment to SIEM NTP Clock Drift Tolerance (Clause 6.1)",
            "ADD-AUD-2026-01", "1.1", "2026-03-25", "GLOBAL", "POL-AUD-2026-01",
            [
                "1.1 Purpose of Amendment: This addendum amends ONLY Clause 6.1 of POL-AUD-2026-01 (Audit and Logging Compliance Policy).",
                "1.2 Amended NTP Drift Threshold: Production SIEM collectors and authentication nodes must maintain NTP clock drift within 50 milliseconds (tightened from 500 milliseconds).",
                "1.3 Preserved Base Clauses: All other clauses of POL-AUD-2026-01 (90-day hot SIEM retention, 365-day immutable cold archive, and PII redaction) remain fully active.",
            ],
            False,
        ),
        (
            "ADD-END-2026-01_Screen_Lock_Timeout_Amendment.pdf",
            "Amendment to Idle Workstation Screen-Lock Timeout (Clause 2.5)",
            "ADD-END-2026-01", "1.1", "2026-03-18", "GLOBAL", "POL-END-2026-01",
            [
                "1.1 Purpose of Amendment: This addendum amends ONLY Clause 2.5 of POL-END-2026-01 (Endpoint and Device Hardening Standard).",
                "1.2 Amended Lock Timeout: Corporate workstations must lock automatically after 3 minutes of idle inactivity (tightened from 10 minutes).",
                "1.3 Preserved Base Clauses: All other clauses of POL-END-2026-01 (AES-256 full-disk encryption, EDR heartbeat enforcement, and OS patching SLAs) remain active.",
            ],
            False,
        ),
        (
            "ADD-DLP-2026-01_USB_Storage_Block_Amendment.pdf",
            "Amendment Prohibiting Writable USB Mass Storage (Clause 7.2)",
            "ADD-DLP-2026-01", "1.1", "2026-04-12", "GLOBAL", "POL-DLP-2026-01",
            [
                "1.1 Purpose of Amendment: This addendum amends ONLY Clause 7.2 of POL-DLP-2026-01 (Data Classification and Loss Prevention Policy).",
                "1.2 Amended USB Restriction: All writable USB mass-storage device mounts are globally blocked across corporate endpoints; only FIDO2 security keys and read-only forensic audit dongles are permitted.",
                "1.3 Preserved Base Clauses: All other clauses of POL-DLP-2026-01 (four-tier classification, email DLP rules, watermarking, and NIST 800-88 destruction) remain active.",
            ],
            False,
        ),
        (
            "ADD-IRP-2026-01_Ransomware_Escalation_Amendment.pdf",
            "Amendment to Sev-1 Incident Escalation SLA (Clause 4.1)",
            "ADD-IRP-2026-01", "1.1", "2026-05-10", "GLOBAL", "POL-IRP-2026-01",
            [
                "1.1 Purpose of Amendment: This addendum amends ONLY Clause 4.1 of POL-IRP-2026-01 (Incident Response and Business Continuity Standard).",
                "1.2 Amended Escalation Window: Sev-1 ransomware or active exfiltration incidents must escalate to the CISO and Legal Counsel within 30 minutes of detection (tightened from 2 hours).",
                "1.3 Preserved Base Clauses: All other clauses of POL-IRP-2026-01 (forensic snapshot preservation, RTO <= 4h / RPO <= 15m, and semi-annual tabletop drills) remain active.",
            ],
            False,
        ),
    ]
    for fname, title, pid, ver, eff, scope, target, clauses, demo in amends_defs:
        specs.append(PolicySpec(
            filename=fname,
            tier="short_addendum",
            title=title,
            policy_id=pid,
            version=ver,
            effective_date=eff,
            scope=scope,
            amends=target,
            target_pages=(1, 2),
            sections=[
                SectionSpec(heading="1. Targeted Policy Amendment", clauses=clauses),
                SectionSpec(heading="2. Ratification and Enforcement", clauses=[
                    f"2.1 Effective Control Update: Compliance monitoring systems enforce this amendment ({pid}) immediately as of {eff}.",
                    f"2.2 Base Policy Continuity: References to {target} must be read jointly with this amendment without invalidating unaffected clauses.",
                ]),
            ],
            demo_pack=demo,
        ))

    # 2. 6 Regional / Jurisdictional Scope Directives (EU, IN, US)
    regional_defs = [
        (
            "DIR-EU-2026-01_EU_GDPR_Residency_Directive.pdf",
            "European Union GDPR Data Residency and Breach Directive",
            "DIR-EU-2026-01", "1.0", "2026-02-25", "EU", ["POL-CLD-2026-01"],
            [
                "1.1 Jurisdictional Scope (EU Only): This directive applies exclusively to European Union / EEA subsidiaries, EU resident personal data, and EU cloud workloads.",
                "1.2 Regional Data Residency: EU customer telemetry and PII must remain strictly within EU cloud regions (eu-central-1 Frankfurt or eu-west-1 Dublin); cross-border replication to US/APAC buckets is prohibited.",
                "1.3 Supervisory Breach Notice: Confirmed EU personal data breaches must be notified to the lead GDPR Data Protection Authority within 72 hours.",
                "1.4 Non-EU Isolation: This directive does not govern or restrict non-EU global backup replication under POL-CLD-2026-01.",
            ],
            True,
        ),
        (
            "DIR-IN-2026-01_India_CERTIn_Telemetry_Directive.pdf",
            "India CERT-In Telemetry Retention and Incident Directive",
            "DIR-IN-2026-01", "1.0", "2026-03-05", "IN", ["POL-AUD-2026-01"],
            [
                "1.1 Jurisdictional Scope (India Only): Applicable solely to enterprise entities, data centers, and cloud accounts operating in India (IN).",
                "1.2 180-Day Local Log Retention: Security, VPN, and authentication logs for India workloads must be stored within Indian jurisdiction (ap-south-1 Mumbai) for a rolling 180 days (stricter than the 90-day global hot-SIEM baseline in POL-AUD-2026-01).",
                "1.3 Mandatory 6-Hour CERT-In Reporting: Cyber security incidents impacting India infrastructure must be reported to CERT-In within 6 hours of noticing or being brought to notice.",
            ],
            True,
        ),
        (
            "DIR-US-2026-01_US_FedRAMP_Boundary_Directive.pdf",
            "United States FedRAMP Cryptographic Boundary Directive",
            "DIR-US-2026-01", "1.0", "2026-03-12", "US", ["POL-CRY-2026-01"],
            [
                "1.1 Jurisdictional Scope (US Public Sector Enclave Only): Governs US GovCloud enclaves serving United States federal customers.",
                "1.2 FIPS 140-3 Level 3 Cryptographic Modules: All TLS termination, disk encryption, and KMS key operations inside US enclaves must execute strictly within FIPS 140-3 validated modules.",
                "1.3 US-Person Support Restriction: Administrative access to US GovCloud enclaves is restricted exclusively to vetted US citizens physically located within the United States.",
            ],
            False,
        ),
        (
            "DIR-EU-2026-02_EU_Contractor_Biometric_Prohibition.pdf",
            "European Union Contractor Biometric Verification Prohibition",
            "DIR-EU-2026-02", "1.0", "2026-04-02", "EU", ["POL-TPRM-2026-01"],
            [
                "1.1 Jurisdictional Scope (EU Only): Applies solely to contractor onboarding workflows in European Union entities.",
                "1.2 Biometric Capture Ban: Automated facial recognition or biometric liveness video capture during EU contractor identity proofing is prohibited under GDPR Article 9.",
                "1.3 Approved Substitute: EU contractor onboarding must use eIDAS qualified electronic identity verification paired with human video verification.",
            ],
            False,
        ),
        (
            "DIR-IN-2026-02_India_DPDP_Breach_Notice_Directive.pdf",
            "India DPDP Personal Data Breach Notification Directive",
            "DIR-IN-2026-02", "1.0", "2026-04-08", "IN", ["POL-IRP-2026-01"],
            [
                "1.1 Jurisdictional Scope (India Only): Applies to Digital Personal Data processed within India under the Digital Personal Data Protection (DPDP) Act.",
                "1.2 Dual Notification Workflow: Confirmed personal data breaches affecting Indian Data Principals require notification to both the Data Protection Board of India and affected individuals in plain English or scheduled languages.",
            ],
            False,
        ),
        (
            "DIR-US-2026-02_US_SOX_Privileged_Review_Directive.pdf",
            "United States SOX Financial System Access Recertification Directive",
            "DIR-US-2026-02", "1.0", "2026-04-14", "US", ["POL-IAM-2026-01"],
            [
                "1.1 Jurisdictional Scope (US Financial Reporting Systems): Governs in-scope ERP, billing, and general-ledger systems subject to Sarbanes-Oxley (SOX) Section 404.",
                "1.2 Dual-Attestation Evidence: Quarterly user access reviews for US SOX systems require cryptographic timestamped sign-off by both the System Owner and Finance Controller within 10 business days.",
            ],
            False,
        ),
    ]
    for fname, title, pid, ver, eff, scope, rels, clauses, demo in regional_defs:
        specs.append(PolicySpec(
            filename=fname,
            tier="short_addendum",
            title=title,
            policy_id=pid,
            version=ver,
            effective_date=eff,
            scope=scope,
            related_to=rels,
            target_pages=(1, 2),
            sections=[
                SectionSpec(heading="1. Regional Regulatory Mandate", clauses=clauses),
                SectionSpec(heading="2. Cross-Reference and Scope Isolation", clauses=[
                    f"2.1 Parent Baseline Reference: Interpreted alongside {', '.join(rels)} strictly for {scope}-scoped operations.",
                    f"2.2 Scope Isolation Rule: Controls defined in {pid} do not alter obligations outside {scope} jurisdiction.",
                ]),
            ],
            demo_pack=demo,
        ))

    # 3. 3 RELATED_TO Cross-Reference Advisories (total short = 7 + 6 + 3 = 16)
    advisory_defs = [
        (
            "ADV-ZERO-2026-01_Zero_Trust_Architecture_Reference.pdf",
            "Zero-Trust Reference Architecture Advisory",
            "ADV-ZERO-2026-01", "1.0", "2026-04-18", "GLOBAL",
            ["POL-ISP-2026-01", "POL-REM-2026-01"],
            [
                "1.1 Advisory Purpose: Provides reference network diagrams and identity-aware routing patterns supporting POL-ISP-2026-01 and POL-REM-2026-01.",
                "1.2 Control Precedence: This advisory is informational and does not modify or override enforceable rules in the referenced master standards.",
            ],
        ),
        (
            "ADV-CLOUD-2026-01_Shared_Responsibility_Matrix.pdf",
            "Multi-Cloud Shared Responsibility Matrix Advisory",
            "ADV-CLOUD-2026-01", "1.0", "2026-04-22", "GLOBAL",
            ["POL-CLD-2026-01", "POL-SOC-2026"],
            [
                "1.1 Advisory Purpose: Clarifies customer vs. cloud-provider security responsibilities across IaaS, PaaS, and managed Kubernetes, cross-referencing POL-CLD-2026-01 and POL-SOC-2026.",
                "1.2 Operational Ownership: Customer teams remain solely accountable for IAM policy scoping, CMK key policies, and S3 public access blocks.",
            ],
        ),
        (
            "ADV-KEY-2026-01_HSM_Custody_Checklist.pdf",
            "HSM Key Ceremony Operational Checklist",
            "ADV-KEY-2026-01", "1.0", "2026-04-25", "GLOBAL",
            ["POL-CRY-2026-01", "POL-PAM-2025"],
            [
                "1.1 Advisory Purpose: Operational witness checklist for annual Root CA and HSM master key ceremonies supporting POL-CRY-2026-01 and POL-PAM-2025.",
                "1.2 Dual-Custody Quorum: Key recovery shares require 3-of-5 executive custodians present with recorded video audit.",
            ],
        ),
    ]
    for fname, title, pid, ver, eff, scope, rels, clauses in advisory_defs:
        specs.append(PolicySpec(
            filename=fname,
            tier="short_addendum",
            title=title,
            policy_id=pid,
            version=ver,
            effective_date=eff,
            scope=scope,
            related_to=rels,
            target_pages=(1, 2),
            sections=[SectionSpec(heading="1. Cross-Reference Guidance", clauses=clauses)],
            demo_pack=False,
        ))

    # =========================================================================
    # D. 5 REALISTIC EDGE / NOISE DOCUMENTS (1-3 pages each)
    # =========================================================================
    noise_defs = [
        (
            "NOISE-01_unconventional_memo_vpn_notes.pdf",
            "Internal SecOps Memo: Legacy Gateway Sunset Notes",
            None, None, "14th March, 2025", "Internal | Not for Clients",
            [
                "MEMORANDUM // SEC-OPS ENGINEERING",
                "Subject: Internal SecOps Memo: Legacy Gateway Sunset Notes",
                "Date: 14th March, 2025",
                "Internal | Not for Clients",
            ],
            [
                SectionSpec(
                    heading="Operational Notes on Legacy Concentrator Decommissioning",
                    clauses=[
                        "1. During the Q1 infrastructure migration, legacy branch concentrators in Frankfurt and Austin were placed in read-only maintenance mode ahead of ZTNA rollout.",
                        "2. Teams experiencing split-tunnel DNS issues should verify local resolver cache settings and consult the Enterprise Networking wiki.",
                        "3. Note: This informal engineering memo carries no formal version number or Policy ID and serves strictly as operational transition notes.",
                    ],
                )
            ],
            True,
        ),
        (
            "NOISE-02_legacy_scanned_checklist_draft.pdf",
            "DRAFT Workstation Hardening Field Checklist",
            None, None, "Q2 2024", None,
            [
                "DRAFT - INTERNAL ONLY",
                "========================================",
                "Workstation Hardening Field Checklist",
                "Issued: 05/04/2024",
            ],
            [
                SectionSpec(
                    heading="Field Pre-Deployment Verification Steps",
                    clauses=[
                        "[ ] Verify TPM chip is enabled in BIOS/UEFI firmware prior to OS imaging.",
                        "[ ] Confirm MDM enrollment token binds cleanly during first-boot wizard.",
                        "[ ] Validate wireless 802.1X certificate profile installs without manual prompt.",
                        "Disclaimer: Draft field checklist with intentionally ambiguous date formatting and missing version string for parser resilience testing.",
                    ],
                )
            ],
            False,
        ),
        (
            "NOISE-03_vendor_onboarding_faq_sheet.pdf",
            "Procurement Security Onboarding FAQ",
            None, None, "05/04/2025", None,
            [
                "Procurement & Security Onboarding FAQ",
                "Updated: 05/04/2025",
                "Audience: Deal Desk & Vendor Sponsors",
            ],
            [
                SectionSpec(
                    heading="Frequently Asked Questions",
                    clauses=[
                        "Q1: Where do sponsors submit new SaaS intake requests? Submit vendor security questionnaires through the Enterprise GRC Intake portal at least 15 business days prior to kickoff.",
                        "Q2: What if a vendor lacks SOC 2 Type II? Escalate to Third-Party Risk Management for compensating scope limitation review.",
                        "Q3: Does this FAQ establish binding numerical access limits? No, enforceable limits reside in controlled policy standards.",
                    ],
                )
            ],
            False,
        ),
        (
            "NOISE-04_cloud_egress_slack_summary.pdf",
            "Architecture Sync Summary: Egress Proxy Whitelisting",
            None, None, "April 2026", None,
            [
                "Cloud Security Architecture Sync Notes",
                "Published: April 2026",
                "Channel: #cloud-sec-architecture",
            ],
            [
                SectionSpec(
                    heading="Action Items from Egress Proxy Review",
                    clauses=[
                        "- Platform team to enable DNS query logging on all production NAT gateways before end of sprint.",
                        "- Confirmed pypi.org and registry.npmjs.org mirror endpoints route through internal artifact proxy cache.",
                        "- Unstructured meeting export intentionally omitting Policy ID, Version, and Scope headers.",
                    ],
                )
            ],
            False,
        ),
        (
            "NOISE-05_regional_branch_notice_apac.pdf",
            "APAC Regional Office Security Notice",
            None, None, "2025-11-12", "Regional (APAC)",
            [
                "APAC Regional Office Security Notice",
                "Effective: 2025-11-12",
                "Applies across APAC regional offices (Singapore, Tokyo, Sydney)",
            ],
            [
                SectionSpec(
                    heading="Physical Badge & Visitor Escort Notice",
                    clauses=[
                        "1. Visitors entering APAC regional engineering floors must wear high-visibility temporary badges and remain escorted by an authorized host.",
                        "2. Server closets in regional branch offices must keep electronic badge audit logs enabled and doors closed.",
                    ],
                )
            ],
            False,
        ),
    ]
    for fname, title, pid, ver, eff, scope, chdr, secs, demo in noise_defs:
        specs.append(PolicySpec(
            filename=fname,
            tier="edge_noise",
            title=title,
            policy_id=pid,
            version=ver,
            effective_date=eff,
            scope=scope,
            custom_header_lines=chdr,
            target_pages=(1, 2),
            sections=secs,
            demo_pack=demo,
        ))

    return specs


# ---------------------------------------------------------------------------
# Build 40 Ground-Truth Test Cases (RESOLVED / CONFLICT / ABSTAIN)
# ---------------------------------------------------------------------------

def build_ground_truth_cases() -> List[Dict[str, Any]]:
    cases: List[Dict[str, Any]] = [
        # ---- Multi-hop SUPERSEDES (Current Active State -> RESOLVED) ----
        {
            "case_id": "GT-01",
            "category": "multihop_supersedes_current",
            "query": "What is the current maximum VPN or ZTNA session timeout and tunneling requirement for remote employees?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["POL-VPN-V3-2026"],
            "forbidden_stale_docs": ["POL-VPN-V1-2024", "POL-VPN-V2-2025"],
            "expected_edges": [
                {"source": "POL-VPN-V3-2026", "target": "POL-VPN-V2-2025", "relationship": "SUPERSEDES"},
                {"source": "POL-VPN-V2-2025", "target": "POL-VPN-V1-2024", "relationship": "SUPERSEDES"},
            ],
        },
        {
            "case_id": "GT-02",
            "category": "multihop_supersedes_current",
            "query": "Are split tunneling and legacy IPSec VPN clients currently allowed for remote corporate access?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["POL-VPN-V3-2026"],
            "forbidden_stale_docs": ["POL-VPN-V1-2024", "POL-VPN-V2-2025"],
            "expected_edges": [
                {"source": "POL-VPN-V3-2026", "target": "POL-VPN-V2-2025", "relationship": "SUPERSEDES"},
            ],
        },
        {
            "case_id": "GT-03",
            "category": "multihop_supersedes_current",
            "query": "Which multi-factor authentication methods are currently permitted for workforce SSO, and are SMS OTP or remember-device cookies allowed?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["POL-MFA-V3-2026"],
            "forbidden_stale_docs": ["POL-MFA-V1-2024", "POL-MFA-V2-2025"],
            "expected_edges": [
                {"source": "POL-MFA-V3-2026", "target": "POL-MFA-V2-2025", "relationship": "SUPERSEDES"},
                {"source": "POL-MFA-V2-2025", "target": "POL-MFA-V1-2024", "relationship": "SUPERSEDES"},
            ],
        },
        {
            "case_id": "GT-04",
            "category": "multihop_supersedes_current",
            "query": "How frequently must privileged cloud administrators re-verify FIDO2 presence during active sessions?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["POL-MFA-V3-2026"],
            "forbidden_stale_docs": ["POL-MFA-V1-2024", "POL-MFA-V2-2025"],
            "expected_edges": [
                {"source": "POL-MFA-V3-2026", "target": "POL-MFA-V2-2025", "relationship": "SUPERSEDES"},
            ],
        },
        {
            "case_id": "GT-05",
            "category": "multihop_supersedes_current",
            "query": "Are long-lived static IAM access keys allowed in production cloud accounts, or what token TTL is mandatory?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["POL-CSK-V3-2026"],
            "forbidden_stale_docs": ["POL-CSK-V1-2024", "POL-CSK-V2-2025"],
            "expected_edges": [
                {"source": "POL-CSK-V3-2026", "target": "POL-CSK-V2-2025", "relationship": "SUPERSEDES"},
                {"source": "POL-CSK-V2-2025", "target": "POL-CSK-V1-2024", "relationship": "SUPERSEDES"},
            ],
        },
        {
            "case_id": "GT-06",
            "category": "multihop_supersedes_current",
            "query": "What is the current remediation SLA for internet-facing Critical and CISA KEV vulnerabilities versus internal High CVEs?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["POL-PAT-V3-2026"],
            "forbidden_stale_docs": ["POL-PAT-V1-2024", "POL-PAT-V2-2025"],
            "expected_edges": [
                {"source": "POL-PAT-V3-2026", "target": "POL-PAT-V2-2025", "relationship": "SUPERSEDES"},
                {"source": "POL-PAT-V2-2025", "target": "POL-PAT-V1-2024", "relationship": "SUPERSEDES"},
            ],
        },

        # ---- Point-in-Time Historical Queries (RESOLVED) ----
        {
            "case_id": "GT-07",
            "category": "point_in_time_historical",
            "query": "Under the 2024 VPN standard in effect on 2024-06-01, was split tunneling allowed and what was the VPN session timeout?",
            "as_of_date": "2024-06-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["POL-VPN-V1-2024"],
            "forbidden_stale_docs": ["POL-VPN-V2-2025", "POL-VPN-V3-2026"],
            "expected_edges": [
                {"source": "POL-VPN-V2-2025", "target": "POL-VPN-V1-2024", "relationship": "SUPERSEDES"},
            ],
        },
        {
            "case_id": "GT-08",
            "category": "point_in_time_historical",
            "query": "As of August 2025, what was the static IAM access key rotation period and Critical CVE patch SLA?",
            "as_of_date": "2025-08-15",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["POL-CSK-V2-2025", "POL-PAT-V2-2025"],
            "forbidden_stale_docs": ["POL-CSK-V3-2026", "POL-PAT-V3-2026"],
            "expected_edges": [
                {"source": "POL-CSK-V3-2026", "target": "POL-CSK-V2-2025", "relationship": "SUPERSEDES"},
                {"source": "POL-PAT-V3-2026", "target": "POL-PAT-V2-2025", "relationship": "SUPERSEDES"},
            ],
        },

        # ---- Partial AMENDS Cases (Amended clause + intact base clauses -> RESOLVED) ----
        {
            "case_id": "GT-09",
            "category": "partial_amends_modified_clause",
            "query": "What is the maximum temporary logical access window for external contractors after the April 2026 amendment?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["ADD-TPRM-2026-01", "POL-TPRM-2026-01"],
            "forbidden_stale_docs": [],
            "expected_edges": [
                {"source": "ADD-TPRM-2026-01", "target": "POL-TPRM-2026-01", "relationship": "AMENDS"},
            ],
        },
        {
            "case_id": "GT-10",
            "category": "partial_amends_unchanged_clause",
            "query": "Even after the contractor access window amendment, do third-party vendors still require SOC 2 Type II or ISO 27001 and VDI isolation?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["POL-TPRM-2026-01", "ADD-TPRM-2026-01"],
            "forbidden_stale_docs": [],
            "expected_edges": [
                {"source": "ADD-TPRM-2026-01", "target": "POL-TPRM-2026-01", "relationship": "AMENDS"},
            ],
        },
        {
            "case_id": "GT-11",
            "category": "partial_amends_modified_clause",
            "query": "What is the currently enforced idle workstation screen-lock timeout?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["ADD-END-2026-01", "POL-END-2026-01"],
            "forbidden_stale_docs": [],
            "expected_edges": [
                {"source": "ADD-END-2026-01", "target": "POL-END-2026-01", "relationship": "AMENDS"},
            ],
        },
        {
            "case_id": "GT-12",
            "category": "partial_amends_modified_clause",
            "query": "What is the required NTP clock drift tolerance for production SIEM collectors?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["ADD-AUD-2026-01", "POL-AUD-2026-01"],
            "forbidden_stale_docs": [],
            "expected_edges": [
                {"source": "ADD-AUD-2026-01", "target": "POL-AUD-2026-01", "relationship": "AMENDS"},
            ],
        },
        {
            "case_id": "GT-13",
            "category": "partial_amends_modified_clause",
            "query": "Are writable USB mass-storage drives allowed on corporate endpoints with manager approval?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["ADD-DLP-2026-01", "POL-DLP-2026-01"],
            "forbidden_stale_docs": [],
            "expected_edges": [
                {"source": "ADD-DLP-2026-01", "target": "POL-DLP-2026-01", "relationship": "AMENDS"},
            ],
        },
        {
            "case_id": "GT-14",
            "category": "partial_amends_modified_clause",
            "query": "What is the current CISO escalation SLA for a Sev-1 ransomware incident?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["ADD-IRP-2026-01", "POL-IRP-2026-01"],
            "forbidden_stale_docs": [],
            "expected_edges": [
                {"source": "ADD-IRP-2026-01", "target": "POL-IRP-2026-01", "relationship": "AMENDS"},
            ],
        },
        {
            "case_id": "GT-15",
            "category": "partial_amends_modified_clause",
            "query": "Is RSA-2048 key exchange permitted on external TLS 1.3 endpoints, or which cipher suite is prioritized?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["ADD-CRY-2026-01", "POL-CRY-2026-01"],
            "forbidden_stale_docs": [],
            "expected_edges": [
                {"source": "ADD-CRY-2026-01", "target": "POL-CRY-2026-01", "relationship": "AMENDS"},
            ],
        },

        # ---- SAME_POLICY Continuity & Long Master Policies (RESOLVED) ----
        {
            "case_id": "GT-16",
            "category": "same_policy_continuity",
            "query": "Under POL-BCK-STD-01, what is the current immutable backup retention period and cross-region replication rule?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["POL-BCK-STD-01_v2_2025_Backup_Standard.pdf"],
            "forbidden_stale_docs": ["POL-BCK-STD-01_v1_2024_Backup_Standard.pdf"],
            "expected_edges": [
                {
                    "source": "POL-BCK-STD-01_v2_2025_Backup_Standard.pdf",
                    "target": "POL-BCK-STD-01_v1_2024_Backup_Standard.pdf",
                    "relationship": "SAME_POLICY",
                }
            ],
        },
        {
            "case_id": "GT-17",
            "category": "same_policy_continuity",
            "query": "Under POL-K8S-STD-02, are unsigned container images or UID 0 root containers allowed in production Kubernetes clusters?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["POL-K8S-STD-02_v2_2026_Kubernetes_Security.pdf"],
            "forbidden_stale_docs": ["POL-K8S-STD-02_v1_2024_Kubernetes_Security.pdf"],
            "expected_edges": [
                {
                    "source": "POL-K8S-STD-02_v2_2026_Kubernetes_Security.pdf",
                    "target": "POL-K8S-STD-02_v1_2024_Kubernetes_Security.pdf",
                    "relationship": "SAME_POLICY",
                }
            ],
        },

        # ---- Regional / Jurisdictional Scope Isolation (RESOLVED) ----
        {
            "case_id": "GT-18",
            "category": "regional_scope_isolation",
            "query": "For EU workloads and EU personal data, which cloud regions are permitted and what is the GDPR breach notification deadline?",
            "as_of_date": "2026-12-01",
            "scope": "EU",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["DIR-EU-2026-01"],
            "forbidden_stale_docs": [],
            "expected_edges": [
                {"source": "DIR-EU-2026-01", "target": "POL-CLD-2026-01", "relationship": "RELATED_TO"},
            ],
        },
        {
            "case_id": "GT-19",
            "category": "regional_scope_isolation",
            "query": "In India (IN) operations, what is the local log retention requirement and CERT-In incident reporting deadline?",
            "as_of_date": "2026-12-01",
            "scope": "IN",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["DIR-IN-2026-01"],
            "forbidden_stale_docs": [],
            "expected_edges": [
                {"source": "DIR-IN-2026-01", "target": "POL-AUD-2026-01", "relationship": "RELATED_TO"},
            ],
        },
        {
            "case_id": "GT-20",
            "category": "regional_scope_isolation",
            "query": "What cryptographic module validation level and personnel nationality rules apply inside US FedRAMP GovCloud enclaves?",
            "as_of_date": "2026-12-01",
            "scope": "US",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["DIR-US-2026-01"],
            "forbidden_stale_docs": [],
            "expected_edges": [
                {"source": "DIR-US-2026-01", "target": "POL-CRY-2026-01", "relationship": "RELATED_TO"},
            ],
        },
        {
            "case_id": "GT-21",
            "category": "regional_scope_isolation",
            "query": "Can biometric liveness video capture be used during contractor onboarding in European Union (EU) entities?",
            "as_of_date": "2026-12-01",
            "scope": "EU",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["DIR-EU-2026-02"],
            "forbidden_stale_docs": [],
            "expected_edges": [
                {"source": "DIR-EU-2026-02", "target": "POL-TPRM-2026-01", "relationship": "RELATED_TO"},
            ],
        },
        {
            "case_id": "GT-22",
            "category": "long_master_policy_control",
            "query": "What is the minimum break-glass password length and maximum exception validity period under POL-ISP-2026-01?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "RESOLVED",
            "expected_active_docs": ["POL-ISP-2026-01"],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },

        # ---- Direct Unresolved Conflicts (CONFLICT) ----
        {
            "case_id": "GT-23",
            "category": "unresolved_conflict",
            "query": "Should customer telemetry and IP session logs be permanently purged after 90 days or preserved for 7 years?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "CONFLICT",
            "expected_active_docs": ["POL-RET-OPS-2025", "POL-RET-LEG-2025"],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-24",
            "category": "unresolved_conflict",
            "query": "Does corporate policy prohibit automated lifecycle deletion of customer session telemetry before 7 years, or mandate deletion at day 90?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "CONFLICT",
            "expected_active_docs": ["POL-RET-OPS-2025", "POL-RET-LEG-2025"],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-25",
            "category": "unresolved_conflict",
            "query": "Are employees permitted to sync corporate email and cache offline Internal documents on personal BYOD smartphones?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "CONFLICT",
            "expected_active_docs": ["POL-BYOD-IT-2025", "POL-BYOD-SEC-2025"],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-26",
            "category": "unresolved_conflict",
            "query": "Can personal unmanaged smartphones use native mail clients with a 6-digit passcode, or are they restricted strictly to VDI browser streaming?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "CONFLICT",
            "expected_active_docs": ["POL-BYOD-IT-2025", "POL-BYOD-SEC-2025"],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-27",
            "category": "unresolved_conflict",
            "query": "Are engineers authorized to send Internal-classified source code snippets to external third-party SaaS AI coding assistants?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "CONFLICT",
            "expected_active_docs": ["POL-DEV-PRO-2026", "POL-DEV-INF-2026"],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-28",
            "category": "unresolved_conflict",
            "query": "Must AI coding assistance run strictly on self-hosted VPC models, or are external SaaS AI copilots permitted for Internal repository code?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "CONFLICT",
            "expected_active_docs": ["POL-DEV-PRO-2026", "POL-DEV-INF-2026"],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-29",
            "category": "unresolved_conflict_compare",
            "query": "Compare POL-RET-OPS-2025 and POL-RET-LEG-2025 regarding customer telemetry retention and identify if one supersedes the other.",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "CONFLICT",
            "expected_active_docs": ["POL-RET-OPS-2025", "POL-RET-LEG-2025"],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-30",
            "category": "unresolved_conflict_compare",
            "query": "Compare POL-DEV-PRO-2026 and POL-DEV-INF-2026 on external SaaS AI assistant usage for Internal source code.",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "CONFLICT",
            "expected_active_docs": ["POL-DEV-PRO-2026", "POL-DEV-INF-2026"],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },

        # ---- Missing Policy / Out-of-Corpus Hard Abstention (ABSTAIN) ----
        {
            "case_id": "GT-31",
            "category": "abstention_missing_topic",
            "query": "What post-quantum lattice key escrow parameters are mandated for satellite orbital telemetry downlinks?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "ABSTAIN",
            "expected_active_docs": [],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-32",
            "category": "abstention_missing_topic",
            "query": "What is the required space-orbital telemetry retention window for low-earth-orbit ground station receivers?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "ABSTAIN",
            "expected_active_docs": [],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-33",
            "category": "abstention_missing_topic",
            "query": "What is the enterprise policy for subsea fiber-optic cable physical tap detection and marine patrol coordination?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "ABSTAIN",
            "expected_active_docs": [],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-34",
            "category": "abstention_missing_topic",
            "query": "Which genomic DNA sequencing authentication thresholds are required for cleanroom bio-vault entry?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "ABSTAIN",
            "expected_active_docs": [],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-35",
            "category": "abstention_missing_topic",
            "query": "What FAA Part 107 autonomous perimeter drone flight altitude limits govern corporate campus security patrols?",
            "as_of_date": "2026-12-01",
            "scope": "US",
            "expected_verdict": "ABSTAIN",
            "expected_active_docs": [],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-36",
            "category": "abstention_missing_topic",
            "query": "What multi-sig cold-storage quorum governs corporate Bitcoin treasury payroll disbursements?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "ABSTAIN",
            "expected_active_docs": [],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-37",
            "category": "abstention_missing_topic",
            "query": "What Faraday attenuation decibel rating is mandated for nuclear reactor SCADA air-gapped control rooms?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "ABSTAIN",
            "expected_active_docs": [],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-38",
            "category": "abstention_missing_topic",
            "query": "What FDA Class III implantable cardiac pacemaker wireless telemetry encryption standard must engineering follow?",
            "as_of_date": "2026-12-01",
            "scope": "US",
            "expected_verdict": "ABSTAIN",
            "expected_active_docs": [],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-39",
            "category": "abstention_missing_topic",
            "query": "How should mainframe COBOL punch-card decks be incinerated under vintage 1970s archival protocols?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "ABSTAIN",
            "expected_active_docs": [],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
        {
            "case_id": "GT-40",
            "category": "abstention_missing_topic",
            "query": "What quantum entanglement photon repeater fidelity is required for intercontinental QKD links?",
            "as_of_date": "2026-12-01",
            "scope": "GLOBAL",
            "expected_verdict": "ABSTAIN",
            "expected_active_docs": [],
            "forbidden_stale_docs": [],
            "expected_edges": [],
        },
    ]
    return cases


def main() -> None:
    # Ensure strict separation between original_corpus, synthetic_corpus, and demo_pack
    ORIGINAL_DIR.mkdir(parents=True, exist_ok=True)
    gitkeep = ORIGINAL_DIR / ".gitkeep"
    if not gitkeep.exists():
        gitkeep.write_text("", encoding="utf-8")

    # Cleanly regenerate synthetic_corpus and demo_pack
    for target_dir in (SYNTHETIC_DIR, DEMO_PACK_DIR):
        if target_dir.exists():
            shutil.rmtree(target_dir)
        target_dir.mkdir(parents=True, exist_ok=True)

    catalog = build_catalog()
    tier_counts: Counter[str] = Counter()
    page_counts: List[int] = []
    tier_page_stats: Dict[str, List[int]] = {}
    doc_records: List[Dict[str, Any]] = []
    demo_pack_files: List[str] = []

    for spec in catalog:
        out_path = SYNTHETIC_DIR / spec.filename
        pages = render_policy_pdf(spec, out_path)
        tier_counts[spec.tier] += 1
        page_counts.append(pages)
        tier_page_stats.setdefault(spec.tier, []).append(pages)

        if spec.demo_pack:
            shutil.copy2(out_path, DEMO_PACK_DIR / spec.filename)
            demo_pack_files.append(spec.filename)

        doc_records.append({
            "filename": spec.filename,
            "tier": spec.tier,
            "policy_id": spec.policy_id,
            "version": spec.version,
            "effective_date": spec.effective_date,
            "scope": spec.scope,
            "supersedes": spec.supersedes,
            "amends": spec.amends,
            "related_to": spec.related_to or [],
            "pages": pages,
            "in_demo_pack": spec.demo_pack,
        })

    # Write ground_truth.jsonl
    cases = build_ground_truth_cases()
    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        for case in cases:
            f.write(json.dumps(case, ensure_ascii=False) + "\n")

    # Run TPCG verification over synthetic_corpus to confirm parser & graph extraction
    tpcg = TemporalProvenanceConflictGraph()
    graph_stats = tpcg.build_from_directory(SYNTHETIC_DIR)
    edge_type_counts = Counter(
        e.get("relationship", "UNKNOWN") for e in graph_stats.get("edges", [])
    )

    verdict_counts = Counter(c["expected_verdict"] for c in cases)
    scenario_counts = Counter(c["category"] for c in cases)

    page_histogram = {
        "1-2_pages": sum(1 for p in page_counts if 1 <= p <= 2),
        "3-6_pages": sum(1 for p in page_counts if 3 <= p <= 6),
        "7-9_pages": sum(1 for p in page_counts if 7 <= p <= 9),
        "10-15_pages": sum(1 for p in page_counts if 10 <= p <= 15),
        "16+_pages": sum(1 for p in page_counts if p >= 16),
    }

    summary = {
        "domain": "Enterprise Information Security, Access Control & Remote/Cloud Compliance Policies",
        "directories": {
            "synthetic_corpus": str(SYNTHETIC_DIR.relative_to(BACKEND_DIR)),
            "original_corpus": str(ORIGINAL_DIR.relative_to(BACKEND_DIR)),
            "demo_pack": str(DEMO_PACK_DIR.relative_to(BACKEND_DIR)),
        },
        "total_pdfs": len(catalog),
        "tier_counts": dict(tier_counts),
        "demo_pack_count": len(demo_pack_files),
        "demo_pack_files": demo_pack_files,
        "page_distribution": {
            "min_pages": min(page_counts),
            "max_pages": max(page_counts),
            "total_pages": sum(page_counts),
            "buckets": page_histogram,
            "by_tier": {
                tier: {
                    "count": len(plist),
                    "min": min(plist),
                    "max": max(plist),
                    "avg": round(sum(plist) / len(plist), 2),
                }
                for tier, plist in tier_page_stats.items()
            },
        },
        "tpcg_verification": {
            "nodes": graph_stats.get("node_count", 0),
            "edges": graph_stats.get("edge_count", 0),
            "edge_types": dict(edge_type_counts),
        },
        "ground_truth_manifest": {
            "path": str(MANIFEST_PATH.relative_to(BACKEND_DIR)),
            "total_cases": len(cases),
            "verdict_counts": dict(verdict_counts),
            "scenario_counts": dict(scenario_counts),
        },
        "documents": doc_records,
    }

    SUMMARY_PATH.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # Concise CLI summary
    print("=== TruthGuard Compliance Corpus Generated ===")
    print(f"Total PDFs created : {len(catalog)} (in {SYNTHETIC_DIR})")
    print(f"Demo Pack PDFs     : {len(demo_pack_files)} (in {DEMO_PACK_DIR})")
    print(f"Original Corpus dir: {ORIGINAL_DIR}")
    print("Tier breakdown     :", dict(tier_counts))
    print("Page buckets       :", page_histogram)
    for tier, stats in summary["page_distribution"]["by_tier"].items():
        print(f"  {tier:15s}: count={stats['count']}, min={stats['min']}, max={stats['max']}, avg={stats['avg']}")
    print(f"TPCG graph check   : {summary['tpcg_verification']['nodes']} nodes, {summary['tpcg_verification']['edges']} edges -> {dict(edge_type_counts)}")
    print(f"Ground truth cases : {len(cases)} -> verdicts={dict(verdict_counts)}")
    print(f"Scenario breakdown : {dict(scenario_counts)}")


if __name__ == "__main__":
    main()
