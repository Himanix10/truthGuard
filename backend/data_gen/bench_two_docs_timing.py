"""
Two-Document End-to-End Ingestion & TPCG Timing Benchmark for TruthGuard-Chronos.

Generates two rich, single-domain (Enterprise Information Security & Access Control)
compliance PDFs spanning 7-10 pages each inside `backend/data/timing_test/`,
verifies page counts, and benchmarks exact wall-clock timings for:
  1. PDF text extraction (`app.ingestion.pdf_extractor.extract_pdf_text`)
  2. Metadata extraction (`app.ingestion.metadata_extractor.extract_document_metadata`)
  3. TPCG graph node addition, relationship inference, conflict detection,
     document comparison, and JSON snapshot serialization.

Usage:
    python data_gen/bench_two_docs_timing.py
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

from pypdf import PdfReader

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.graph.comparator import compare_two_documents
from app.graph.conflict_detector import ConflictDetector
from app.graph.tpcg import TemporalProvenanceConflictGraph
from app.ingestion.metadata_extractor import extract_document_metadata
from app.ingestion.pdf_extractor import extract_pdf_text
from data_gen.generate_compliance_corpus import (
    PolicySpec,
    SectionSpec,
    render_policy_pdf,
)


TIMING_DIR = BACKEND_DIR / "data" / "timing_test"


def _build_doc1_spec() -> PolicySpec:
    """Builds Doc 1 (~8 pages): POL-SEC-101 v1.0 Enterprise Security & Access Baseline."""
    sections: List[SectionSpec] = [
        SectionSpec(
            heading="1. Purpose, Charter, and Governance Mandate",
            clauses=[
                "1.1 Purpose: The Enterprise Information Security and Access Control Standard (POL-SEC-101) establishes baseline administrative, technical, and operational safeguards governing workforce identities, privileged infrastructure, and corporate cloud accounts.",
                "1.2 Authority: Ratified by the Enterprise Information Security Steering Committee (EISSC), compliance with this standard is mandatory for all business units, engineering squads, and managed production environments.",
                "1.3 Control Framework Alignment: Clauses herein trace directly to ISO/IEC 27001:2022 Annex A, NIST SP 800-53 Rev. 5 (AC, IA, AU, SC families), and SOC 2 Trust Services Criteria.",
                "1.4 Policy Custody: The Head of Security Governance owns annual review cadence, control interpretation, and exception tracking.",
            ],
        ),
        SectionSpec(
            heading="2. Scope, Covered Identities, and Infrastructure Boundaries",
            clauses=[
                "2.1 Covered Personnel: Applies to all full-time employees, part-time personnel, interns, embedded consultants, and third-party contractors granted logical access to corporate systems.",
                "2.2 Covered Environments: Encompasses corporate Identity Providers (IdPs), AWS/GCP/Azure production and staging landing zones, Kubernetes control planes, CI/CD runners, and MDM-enrolled laptops.",
                "2.3 Service Accounts & Workloads: Non-human service principals, API integrations, and automated deployment bots fall under the credential lifecycle provisions of Section 6.",
                "2.4 Regional Precedence: Local statutory mandates (e.g., EU GDPR, India CERT-In, US FedRAMP) supplement this baseline where stricter residency or reporting timelines apply.",
            ],
        ),
        SectionSpec(
            heading="3. Normative Definitions",
            clauses=[
                "3.1 Authoritative Identity Store: The corporate SSO directory designated as the canonical source of truth for employee status, group memberships, and multi-factor authentication enrollment.",
                "3.2 Privileged Entitlement: Any IAM role, database admin group, Kubernetes cluster-admin binding, or KMS key policy permitting modification of security state or bulk customer data access.",
                "3.3 Compensating Control: An approved technical or procedural safeguard providing equivalent risk reduction when a baseline requirement cannot be met immediately on legacy platforms.",
                "3.4 Security Exception: A time-limited waiver (maximum 90 calendar days) approved jointly by the Engineering VP and CISO with documented remediation milestones.",
            ],
        ),
        SectionSpec(
            heading="4. Roles, Responsibilities, and Segregation of Duties",
            clauses=[
                "4.1 Chief Information Security Officer (CISO): Approves high-risk policy deviations, exercises emergency access freeze authority, and chairs quarterly risk reviews.",
                "4.2 Identity & Access Engineering: Operates SSO federation, RBAC role catalogs, PAM session proxies, and automated HRIS joiner-mover-leaver connectors.",
                "4.3 Cloud Platform Engineering: Embeds preventive Service Control Policies (SCPs), Terraform policy checks, and network boundary templates across landing zones.",
                "4.4 Segregation of Duties: Developers authoring application code shall not self-approve production IAM privilege escalations or bypass CI/CD security review gates.",
            ],
            table_rows=[
                ["Governance Role", "Core Accountability", "Cadence"],
                ["CISO / EISSC", "Exception approval & policy charter", "Quarterly"],
                ["IAM Engineering", "SSO, MFA, PAM & JML automation", "Continuous"],
                ["Platform Engineering", "Cloud SCPs & IaC security baselines", "Every PR"],
                ["Internal Audit", "Independent control sampling", "Semi-annual"],
            ],
        ),
        SectionSpec(
            heading="5. Authentication, Password, and MFA Baseline (v1.0)",
            clauses=[
                "5.1 Single Sign-On Requirement: All enterprise web applications supporting SAML 2.0 or OIDC must federate authentication through the central corporate IdP; local application passwords are prohibited.",
                "5.2 Multi-Factor Authentication (MFA): Under v1.0, TOTP authenticator apps, push MFA notifications, and hardware tokens are approved second factors; SMS OTP is restricted to legacy fallback only.",
                "5.3 Session & Device Trust: Standard corporate SSO sessions expire after 12 hours; trusted browser MFA cookies may persist for 7 days on MDM-compliant endpoints.",
                "5.4 Password Baseline: Where local console or break-glass passwords remain unavoidable, passwords must be at least 16 random characters stored exclusively in the PAM vault.",
            ],
            table_rows=[
                ["Auth Control", "v1.0 Baseline Parameter", "Enforcement"],
                ["SSO Session TTL", "12 hours maximum", "IdP Global Policy"],
                ["MFA Cookie Trust", "7 days on MDM devices", "Conditional Access"],
                ["Break-Glass Password", ">= 16 random characters", "PAM Vault Policy"],
            ],
        ),
        SectionSpec(
            heading="6. Access Control, RBAC, and Contractor Governance",
            clauses=[
                "6.1 Least-Privilege Provisioning: Workforce entitlements are assigned via role-based access groups synchronized from HRIS job codes; standing wildcard ('*:*') permissions in production are prohibited.",
                "6.2 Contractor Temporary Access: Under v1.0 Clause 6.2, external contractor access grants expire automatically after 60 calendar days unless renewed by the sponsoring manager.",
                "6.3 Privileged Elevation: Production administrative changes must route through bastion proxies or PAM checkout workflows with ticket references.",
                "6.4 Dormant Account Suspension: Any workforce or service credential inactive for 60 consecutive days is automatically suspended pending owner re-verification.",
                "6.5 Termination Revocation SLA: Involuntary offboarding triggers IdP session termination within 30 minutes of HR notification.",
            ],
        ),
        SectionSpec(
            heading="7. Remote Connectivity, VPN, and Endpoint Hardening",
            clauses=[
                "7.1 Encrypted Remote Tunneling: Remote access to internal engineering environments requires authenticated IPSec or TLS 1.2+ corporate VPN gateways; split tunneling is disabled for production subnets.",
                "7.2 Endpoint Disk Encryption: Corporate laptops must enable AES-256 full-disk encryption (BitLocker or FileVault) with recovery keys escrowed in MDM.",
                "7.3 Idle Screen Lock: Under v1.0 Clause 7.3, managed workstations must lock automatically after 10 minutes of user inactivity.",
                "7.4 EDR Telemetry: Approved Endpoint Detection and Response agents must report healthy status within the past 72 hours for VPN/SSO admission.",
            ],
        ),
        SectionSpec(
            heading="8. Cryptographic Controls and Workload Secrets",
            clauses=[
                "8.1 Transport Security: External APIs and internal service endpoints must enforce TLS 1.2 or TLS 1.3 with forward-secret cipher suites; SSLv3, TLS 1.0, and TLS 1.1 are disabled.",
                "8.2 Data-at-Rest Encryption: Cloud object storage, block volumes, and relational databases must use AES-256 encryption with KMS-managed keys rotated every 365 days.",
                "8.3 Workload Secrets: Static cloud IAM access keys are discouraged; where legacy integrations require static keys, rotation is mandatory every 90 days.",
                "8.4 Secret Scanning: Automated pre-commit and CI scanners block repositories containing plaintext API tokens or private keys.",
            ],
        ),
        SectionSpec(
            heading="9. Audit Logging, SIEM Retention, and Monitoring",
            clauses=[
                "9.1 Audit Event Capture: Authentication successes/failures, IAM policy mutations, KMS decrypt operations, and firewall drops must stream to the central SIEM.",
                "9.2 Log Retention Schedule: Security audit logs remain hot/searchable for 90 days and retained in immutable archive storage for 365 days.",
                "9.3 Time Synchronization: Production servers and log collectors must synchronize clocks via enterprise NTP within 500 milliseconds drift tolerance.",
                "9.4 Alert Response: Critical identity compromise alerts require SOC analyst triage within 30 minutes.",
            ],
        ),
        SectionSpec(
            heading="10. Vulnerability Remediation and Patch SLAs",
            clauses=[
                "10.1 Continuous Scanning: Production container registries and cloud hosts undergo daily vulnerability scans against NVD feeds.",
                "10.2 Remediation Windows: Critical CVEs (CVSS >= 9.0) must be remediated within 7 calendar days; High CVEs within 21 calendar days; Medium CVEs within 60 calendar days.",
                "10.3 Verification Evidence: Closure of Critical or High tickets requires automated re-scan confirmation.",
            ],
        ),
        SectionSpec(
            heading="11. Network Segmentation, Cloud Landing Zones, and VPC Isolation",
            clauses=[
                "11.1 Environment Separation: Production, staging, and development workloads must execute in isolated cloud accounts or projects with zero shared IAM trust paths or shared KMS encryption keys.",
                "11.2 Default-Deny Security Groups: VPC subnets and Kubernetes namespaces enforce default-deny ingress and egress policies; SSH (22), RDP (3389), and database ports must never open to 0.0.0.0/0.",
                "11.3 Service-to-Service Authentication: Microservices communicating across shared clusters must enforce TLS with authenticated service identities.",
                "11.4 Egress Proxy Controls: Outbound internet requests from production compute instances traverse inspected egress proxies enforcing approved package registry and vendor allowlists.",
            ],
        ),
        SectionSpec(
            heading="12. Third-Party Vendor Access, Contractors, and Supply Chain Controls",
            clauses=[
                "12.1 Pre-Engagement Security Vetting: Vendors accessing Internal or Confidential enterprise repositories must maintain a valid SOC 2 Type II report or ISO/IEC 27001 certificate.",
                "12.2 Managed VDI Isolation: External contractors must connect via corporate-managed VDI workspaces with local file download and clipboard exfiltration disabled.",
                "12.3 Executed Confidentiality Agreements: No third-party account activates in the corporate IdP without an executed Mutual NDA and Data Processing Addendum where applicable.",
                "12.4 Software Bill of Materials (SBOM): Production container artifacts must produce an SPDX or CycloneDX SBOM stored in the enterprise artifact registry.",
            ],
        ),
        SectionSpec(
            heading="13. Data Classification, Retention, and Sanitization",
            clauses=[
                "13.1 Four-Tier Classification: All enterprise datasets, repositories, and object stores carry explicit labels: Public, Internal, Confidential, or Restricted.",
                "13.2 Non-Production Masking: Production Confidential and Restricted customer records shall not be restored into staging or developer sandboxes without deterministic tokenization.",
                "13.3 Media & Storage Sanitization: Decommissioned storage volumes and retired devices undergo cryptographic key destruction or NIST SP 800-88 Purge verification.",
                "13.4 DLP Inspection: Automated outbound Data Loss Prevention policies inspect email and cloud file-sharing channels for bulk PII exports or leaked API credentials.",
            ],
            table_rows=[
                ["Classification", "Handling Requirement", "Encryption Rule"],
                ["Public", "Approved external release", "TLS in transit"],
                ["Internal", "Authenticated corporate only", "Standard AES-256"],
                ["Confidential", "Need-to-know RBAC + DLP", "CMK AES-256"],
                ["Restricted", "Strict ACL + PAM logging", "Dedicated HSM CMK"],
            ],
        ),
        SectionSpec(
            heading="14. Incident Escalation, Forensics, and Continuity Readiness",
            clauses=[
                "14.1 Incident Triage & Escalation: Suspected credential compromises, unauthorized IAM mutations, or anomalous data transfers must be reported to the SOC within 1 hour of detection.",
                "14.2 Forensic Snapshot Preservation: Compromised compute instances must undergo volatile memory capture and isolated volume snapshotting prior to termination.",
                "14.3 Recovery Objectives: Tier-0 identity and authentication services maintain RTO <= 4 hours and RPO <= 15 minutes tested semi-annually.",
                "14.4 Post-Incident Review: Every Severity-1 or Severity-2 incident concludes with a blameless root-cause analysis published within 5 business days.",
            ],
        ),
        SectionSpec(
            heading="15. Exceptions, Enforcement, and Annual Review Schedule",
            clauses=[
                "15.1 Formal Exceptions: Deviations require documented compensating controls and written CISO/VP approval valid for up to 90 days.",
                "15.2 Enforcement: Workloads failing mandatory admission checks are quarantined or blocked at CI/CD deployment gates.",
                "15.3 Annual Review: POL-SEC-101 undergoes scheduled review every 12 months or upon material architectural or regulatory change.",
                "15.4 Disciplinary Remedies: Intentional bypass of authentication, cryptographic, or audit controls constitutes a material policy breach.",
            ],
            table_rows=[
                ["Version", "Effective Date", "Status"],
                ["1.0", "2025-01-15", "Initial Baseline (POL-SEC-101)"],
            ],
        ),
        SectionSpec(
            heading="Appendix A. Control Implementation & Evidence Verification Schedule",
            clauses=[
                "A.1 Onboarding Gate (Day 0-30): New engineering squads complete IAM role mapping, KMS CMK configuration, and SIEM log routing prior to production traffic cutover.",
                "A.2 Pre-Production CI/CD Validation: Automated Terraform static analysis and container vulnerability gates verify baseline compliance on every pull request.",
                "A.3 Quarterly Access Attestation: Department managers review and certify all privileged entitlements, contractor grants, and service account ownership every 90 days.",
                "A.4 External Audit Sampling: Compliance Assurance exports immutable configuration snapshots and ticket approvals for annual SOC 2 and ISO 27001 fieldwork.",
            ],
            table_rows=[
                ["Control Domain", "Evidence Source", "Review Cadence"],
                ["SSO & MFA", "IdP conditional access logs", "Continuous / Monthly"],
                ["IAM & RBAC", "HRIS sync & PAM session logs", "Quarterly attestation"],
                ["Encryption", "KMS rotation & TLS probe", "Weekly CSPM scan"],
                ["Audit Logging", "WORM archive SHA-256 manifest", "Annual audit"],
            ],
        ),
        SectionSpec(
            heading="Appendix B. Escalation Tiers, Sanctions, and Operational Runbook References",
            clauses=[
                "B.1 Tier-1 Critical Breach: Exposure of Restricted keys, disabled disk encryption on an active device, or unauthorized production root access requires immediate containment and 15-minute CISO notification.",
                "B.2 Tier-2 High Deviation: Overdue Critical patches, missing MFA enforcement, or unapproved static IAM keys require remediation within 48 hours or formal CISO exception sign-off.",
                "B.3 Tier-3 Operational Finding: Missing resource tags or stale documentation must be corrected within 14 calendar days.",
                "B.4 Operational Runbook Index: Detailed implementation playbooks reside in the Enterprise Security Wiki under IAM-RB-01, CRYPTO-RB-04, and SOC-TRIAGE-09.",
            ],
            table_rows=[
                ["Severity", "Remediation SLA", "Escalation Owner"],
                ["Tier-1 Critical", "Immediate / <= 1h", "SOC + CISO"],
                ["Tier-2 High", "<= 48 hours", "Security Governance"],
                ["Tier-3 Low/Med", "<= 14 days", "Engineering Lead"],
            ],
        ),
        SectionSpec(
            heading="Appendix C. Physical Security, Hardware Custody, and Workforce Screening",
            clauses=[
                "C.1 Facility Controls: Hyperscaler data centers hosting corporate cloud accounts must maintain current ISO 27001 and SOC 2 Type II physical security attestations.",
                "C.2 Office Badge & Visitor Policy: Corporate engineering floors enforce badge + PIN entry after hours and continuous escort of external visitors.",
                "C.3 Hardware Token Inventory: Issued FIDO2 keys and encrypted laptops are tracked in the corporate CMDB from procurement through certified disposal.",
                "C.4 Pre-Employment Verification: Background screening commensurate with data access tier completes prior to IdP account activation.",
            ],
        ),
        SectionSpec(
            heading="Appendix D. Policy Change Log, Cross-References, and Executive Attestation",
            clauses=[
                "D.1 Baseline Publication: POL-SEC-101 v1.0 establishes the unified 2025 enterprise security and access control baseline.",
                "D.2 Related Standards: Operates alongside Cloud Governance, Incident Response, and Data Classification standards.",
                "D.3 Executive Sign-Off: Endorsed by the Chief Information Security Officer, VP of Infrastructure, and General Counsel effective 2025-01-15.",
            ],
            table_rows=[
                ["Signatory Role", "Approval Date", "Scope"],
                ["CISO", "2025-01-10", "GLOBAL Enterprise"],
                ["VP Infrastructure", "2025-01-12", "Cloud & Endpoints"],
                ["General Counsel", "2025-01-14", "Legal & Compliance"],
            ],
        ),
        SectionSpec(
            heading="Appendix E. Glossary of Access Control & Cryptographic Terms",
            clauses=[
                "E.1 Attribute-Based Access Control (ABAC): Dynamic authorization model evaluating principal identity, resource tags, environment tier, and session risk posture.",
                "E.2 Customer-Managed Key (CMK): Cloud KMS encryption key whose rotation schedule, access policy, and revocation lifecycle remain solely under enterprise control.",
                "E.3 Identity-Aware Proxy: Reverse proxy terminating TLS and verifying SSO + device posture claims before forwarding requests to internal web or SSH backends.",
                "E.4 Write-Once-Read-Many (WORM): Immutable object storage lock preventing deletion or alteration of security audit records prior to statutory expiry.",
            ],
        ),
        SectionSpec(
            heading="Appendix F. Annual Compliance Sampling & Attestation Calendar",
            clauses=[
                "F.1 Q1 Access Recertification: Privileged IAM, Kubernetes cluster-admin, and database superuser entitlements reviewed across all engineering teams.",
                "F.2 Q2 Disaster Recovery & Key Ceremony: Tier-0 failover simulation and HSM root key custodian attestation executed.",
                "F.3 Q3 External Penetration Testing: Accredited third-party gray-box testing across external APIs, SSO gateways, and cloud perimeters.",
                "F.4 Q4 SOC 2 Type II & ISO 27001 Surveillance: External audit evidence package frozen and sampled against production telemetry.",
            ],
        ),
    ]
    return PolicySpec(
        filename="pol_sec_101_v1.pdf",
        tier="timing_benchmark",
        title="Enterprise Information Security and Access Control Standard (v1.0)",
        policy_id="POL-SEC-101",
        version="1.0",
        effective_date="2025-01-15",
        scope="GLOBAL",
        target_pages=(7, 10),
        sections=sections,
    )


def _build_doc2_spec() -> PolicySpec:
    """Builds Doc 2 (~9 pages): POL-SEC-102 v2.0 Zero-Trust Update & Amendment."""
    sections: List[SectionSpec] = [
        SectionSpec(
            heading="1. Purpose, Supersession Scope, and Amendment Authority",
            clauses=[
                "1.1 Purpose: Enterprise Information Security and Access Control Standard v2.0 (POL-SEC-102) upgrades enterprise authentication, zero-trust networking, contractor governance, and workload identity safeguards.",
                "1.2 Supersession & Amendment Notice: Issued as Version 2.0, this document explicitly supersedes POL-SEC-101 legacy authentication/VPN baselines and amends contractor access (Clause 6.2), idle screen lock (Clause 7.3), static key rotation (Clause 8.3), and patch SLAs (Section 10).",
                "1.3 Alignment: Updated controls satisfy NIST SP 800-207 (Zero Trust Architecture), CISA Binding Operational Directives for KEV remediation, and ISO/IEC 27001:2022.",
                "1.4 Binding Applicability: Mandatory across all production and staging cloud accounts, corporate IdPs, CI/CD runners, and global workforce endpoints as of 2026-02-01.",
            ],
        ),
        SectionSpec(
            heading="2. Expanded Scope and Zero-Trust Trust Boundaries",
            clauses=[
                "2.1 Elimination of Implicit Network Trust: Corporate office IP addresses and internal VPC CIDR ranges no longer confer implicit authorization; every request requires continuous identity and device-posture verification.",
                "2.2 Covered Principals: Encompasses all workforce employees, temporary contractors, vendor support engineers, Kubernetes workloads, and serverless automation identities.",
                "2.3 Multi-Cloud Parity: Guardrails defined herein apply uniformly across AWS, Azure, and GCP landing zones via declarative policy-as-code.",
                "2.4 Regulatory Interface: Stricter regional mandates (EU GDPR residency, India CERT-In 6-hour reporting, US FedRAMP FIPS 140-3) remain enforced within their respective jurisdictions.",
            ],
        ),
        SectionSpec(
            heading="3. Updated Definitions for Zero-Trust Operations",
            clauses=[
                "3.1 Phishing-Resistant MFA: Cryptographic FIDO2/WebAuthn authenticators bound to origin domain and user presence, immune to adversary-in-the-middle (AiTM) credential proxy attacks.",
                "3.2 Ephemeral Workload Identity: Short-lived OIDC/STS or SPIFFE SVID credentials dynamically issued at runtime with maximum lifetime <= 60 minutes.",
                "3.3 Hardware Device Attestation: Cryptographic proof from endpoint TPM 2.0 or Secure Enclave verifying disk encryption, OS integrity, and MDM enrollment.",
                "3.4 Known Exploited Vulnerability (KEV): Any CVE cataloged by CISA as actively exploited in the wild, triggering accelerated 48-hour emergency remediation.",
            ],
        ),
        SectionSpec(
            heading="4. Governance Roles and Automated Enforcement Ownership",
            clauses=[
                "4.1 CISO & Zero-Trust Steering Lead: Oversees phishing-resistant migration milestones and holds exclusive authority over emergency production break-glass policies.",
                "4.2 Identity Platform Squad: Enforces WebAuthn/FIDO2 conditional access rules, 4-hour privileged session re-authentication, and automated 15-minute leaver termination.",
                "4.3 Cloud Security Architecture: Maintains organization-level SCPs blocking static IAM key creation and enforcing CMK encryption on all storage primitives.",
                "4.4 SOC Detection Engineering: Operates real-time SIEM detections for anomalous OIDC token exchange, MFA fatigue attempts, and NTP drift breaches.",
            ],
            table_rows=[
                ["Role", "v2.0 Expanded Mandate", "Verification"],
                ["Identity Squad", "FIDO2 enforcement & 15m offboarding", "IdP telemetry"],
                ["Cloud Security", "Zero static IAM keys & ZTNA proxies", "Cloud SCPs"],
                ["SOC Engineering", "50ms NTP & 15m Sev-1 triage", "SOAR metrics"],
            ],
        ),
        SectionSpec(
            heading="5. Phishing-Resistant Authentication & Session Hardening (v2.0)",
            clauses=[
                "5.1 Retirement of SMS & Legacy Push MFA: Replacing v1.0 Section 5.2, SMS OTP and unverified push MFA notifications are strictly prohibited across all corporate and cloud accounts.",
                "5.2 Mandatory FIDO2/WebAuthn: All employees and contractors must authenticate using hardware FIDO2 security keys or TPM-backed platform passkeys.",
                "5.3 Shortened Session & Zero Cookie Bypass: Replacing v1.0 Section 5.3, persistent 7-day MFA trust cookies are eliminated (0-day bypass); privileged sessions expire after 4 hours and standard ZTNA sessions after 8 hours.",
                "5.4 Break-Glass Credentials: Emergency PAM console passwords increase from 16 to >= 24 random characters protected by dual-custody hardware FIDO2 keys.",
            ],
            table_rows=[
                ["Auth Control", "v1.0 Retired", "v2.0 Enforced"],
                ["Permitted MFA", "TOTP / Push / Fallback SMS", "FIDO2 / WebAuthn Only"],
                ["MFA Trust Cookie", "7 days", "0 days (Disabled)"],
                ["Privileged Session", "12 hours", "4 hours w/ re-auth"],
                ["Break-Glass Length", ">= 16 chars", ">= 24 chars + Dual FIDO2"],
            ],
        ),
        SectionSpec(
            heading="6. Amended Access Control & Contractor Access Window",
            clauses=[
                "6.1 Just-In-Time (JIT) Privileged Access: Standing production admin roles are fully eliminated; engineers must request time-bounded PAM elevation (max 2 hours) linked to an approved change ticket.",
                "6.2 Amended Contractor Access Window: Amending POL-SEC-101 Clause 6.2, external contractor logical access grants expire automatically after 14 calendar days (reduced from 60 days) and require explicit VP sponsor re-attestation.",
                "6.3 Dormant Account Lockout: Amending v1.0 Clause 6.4, inactive human or service accounts are suspended automatically after 30 days (tightened from 60 days).",
                "6.4 Involuntary Termination SLA: Accelerated from 30 minutes to <= 15 minutes via automated HRIS-to-IdP webhook revocation.",
            ],
        ),
        SectionSpec(
            heading="7. Zero-Trust Network Access (ZTNA) & Endpoint Hardening",
            clauses=[
                "7.1 ZTNA Replacement of Legacy VPN: Legacy IPSec VPN concentrators are decommissioned in favor of identity-aware ZTNA mTLS proxies inspecting per-request device posture.",
                "7.2 Continuous Device Posture Gate: Endpoints offline from EDR > 24 hours (tightened from 72 hours) or missing current OS security patches within 7 days are quarantined from internal apps.",
                "7.3 Amended Idle Screen-Lock Timeout: Amending POL-SEC-101 Clause 7.3, corporate workstations must lock automatically after 3 minutes of inactivity (reduced from 10 minutes).",
                "7.4 Writable USB Block: Writable USB mass-storage ports are blocked globally on corporate endpoints; only FIDO2 security keys are permitted.",
            ],
        ),
        SectionSpec(
            heading="8. TLS 1.3 Cryptographic Upgrade & Ephemeral Workload Identity",
            clauses=[
                "8.1 Mandatory TLS 1.3 Perimeter: Upgrading v1.0 Section 8.1, external-facing endpoints must enforce TLS 1.3 with TLS_AES_256_GCM_SHA384 and ECDHE-P384; RSA-2048 key exchange is deprecated.",
                "8.2 Ephemeral Secrets & Ban on Static IAM Keys: Replacing v1.0 Clause 8.3, long-lived static cloud IAM access keys are strictly prohibited in production; workloads must use ephemeral OIDC/STS tokens (<= 60 min TTL).",
                "8.3 Dynamic Database Leasing: Production database credentials are dynamically leased via Vault with automatic 1-hour expiration and zero static password storage.",
                "8.4 Hardware HSM Custody: Root CA and KMS master keys remain non-exportable inside FIPS 140-3 Level 3 HSMs with 365-day automated rotation.",
            ],
        ),
        SectionSpec(
            heading="9. Enhanced Audit Telemetry, Precision Timing, and SIEM Rules",
            clauses=[
                "9.1 Immutable Cross-Account Logging: All cloud audit trails, ZTNA decision logs, and FIDO2 assertion telemetry stream within 60 seconds to a WORM-locked security vault account.",
                "9.2 Tightened Clock Sync: Amending v1.0 Section 9.3, SIEM collectors and auth nodes must maintain NTP clock drift within 50 milliseconds (tightened from 500 milliseconds).",
                "9.3 Detection-as-Code: Correlation rules map to MITRE ATT&CK and undergo automated synthetic attack regression tests on every rule pull request.",
                "9.4 Accelerated SOC Triage: Critical identity or ransomware alerts require SOC acknowledgment within 15 minutes and CISO escalation within 30 minutes.",
            ],
        ),
        SectionSpec(
            heading="10. Accelerated Vulnerability & KEV Patch SLAs",
            clauses=[
                "10.1 Internet-Facing KEV SLA: Upgrading v1.0 Section 10.2, internet-facing Critical CVEs and CISA KEV vulnerabilities must be patched or virtually shielded within 48 hours.",
                "10.2 Internal Critical & High SLAs: Internal Critical CVEs must be remediated within 5 calendar days (reduced from 7 days); High CVEs within 14 calendar days (reduced from 21 days); Medium within 45 days.",
                "10.3 Blocking Container Admission: Production Kubernetes clusters block unsigned images and images carrying unpatched Critical CVEs at the admission webhook.",
            ],
        ),
        SectionSpec(
            heading="11. Micro-Segmentation, ZTNA Mesh, and Container Runtime Enforcement",
            clauses=[
                "11.1 Pod Security & Non-Root Enforcement: Kubernetes admission controllers enforce Restricted Pod Security Standards, requiring runAsNonRoot: true, read-only root filesystems, and dropped Linux capabilities.",
                "11.2 Signed Artifact Attestation: Production clusters reject container images lacking valid cryptographic signatures and verified SBOM provenance.",
                "11.3 Service Mesh mTLS: East-west microservice communication enforces strict SPIFFE-backed mTLS with automated short-lived certificate rotation.",
                "11.4 Serverless Least Privilege: Cloud functions attach dedicated per-function IAM roles constrained to explicit storage/queue ARNs and VPC private subnets.",
            ],
        ),
        SectionSpec(
            heading="12. Updated Third-Party, SaaS OAuth, and Supply-Chain Controls",
            clauses=[
                "12.1 Scoped OAuth & Webhook Governance: Third-party SaaS integrations must request minimal read/write OAuth scopes, enforce short token TTLs, and undergo automated unused-app revocation after 60 days.",
                "12.2 Subprocessor Notification: Critical vendors handling Confidential or Restricted enterprise data must provide 30-day advance written notice before onboarding new subprocessors.",
                "12.3 Dependency Provenance: Build pipelines enforce lockfile integrity verification and SLSA Level 2+ provenance attestations prior to release promotion.",
                "12.4 Sandboxed Vendor Support: External vendor support engineers require time-boxed, recorded ZTNA sessions approved per ticket.",
            ],
        ),
        SectionSpec(
            heading="13. Data Residency, AI Egress Guardrails, and DLP Enforcement",
            clauses=[
                "13.1 Controlled AI Coding Assistance: Proprietary Internal or Confidential source code must not be transmitted outside enterprise VPC boundaries to external third-party SaaS AI training endpoints.",
                "13.2 Telemetry Scrubbing: Logging pipelines redact bearer tokens, private keys, session cookies, and national identifiers prior to SIEM ingestion.",
                "13.3 Regional Storage Locks: Cloud organization policies enforce regional boundary locks preventing EU/IN regulated PII from replicating outside authorized jurisdictions.",
                "13.4 Outbound DLP Blocking: Automated DLP rules block unencrypted bulk customer exports and unauthorized cloud file sharing.",
            ],
        ),
        SectionSpec(
            heading="14. Compliance Verification Matrix, Exceptions, and Transition",
            clauses=[
                "14.1 Automated Continuous Assurance: OPA/Gatekeeper CI checks and 4-hour CSPM posture sweeps validate 100% of v2.0 controls continuously.",
                "14.2 Exception Tightening: Maximum exception duration narrows to 60 days for internet-facing or authentication controls and requires dual CISO + VP Engineering sign-off.",
                "14.3 Archival of v1.0: POL-SEC-101 remains preserved strictly for historical point-in-time audit queries dated prior to 2026-02-01.",
                "14.4 Automated Drift Quarantine: Unapproved security group exposures (0.0.0.0/0 on admin ports) or unencrypted buckets trigger automated quarantine within 5 minutes.",
            ],
            table_rows=[
                ["Control Delta", "POL-SEC-101 (2025)", "POL-SEC-102 (2026)"],
                ["MFA Standard", "TOTP / Push", "FIDO2 WebAuthn Mandatory"],
                ["Contractor Access", "60 days", "14 days"],
                ["Screen Lock", "10 minutes", "3 minutes"],
                ["Static IAM Keys", "90-day rotation", "Prohibited (OIDC <= 60m)"],
                ["Critical Patch SLA", "7 days", "48h KEV / 5d Internal"],
            ],
        ),
        SectionSpec(
            heading="15. Appendix A: Audit Sampling Evidence & Framework Mapping",
            clauses=[
                "15.1 Quarterly Attestation Evidence: Control owners export signed telemetry snapshots verifying zero static production IAM keys, 100% FIDO2 workforce enrollment, and 14-day contractor expiry enforcement.",
                "15.2 External Audit Mapping: Evidence artifacts map directly to SOC 2 CC6.1-CC7.3, NIST SP 800-207 Zero Trust tenets, and ISO 27001:2022 Annex A.5/A.8 controls.",
                "15.3 Evidence Retention Integrity: Audit evidence bundles carry SHA-256 integrity manifests stored in immutable WORM object vaults for 365 days.",
            ],
            table_rows=[
                ["Framework", "Mapped Control Families", "Verification Cadence"],
                ["ISO 27001:2022", "A.5.15, A.8.5, A.8.24", "Semi-annual audit"],
                ["NIST SP 800-53", "AC-2, IA-2, SC-12, SI-2", "Continuous CSPM"],
                ["SOC 2 Type II", "CC6.1, CC6.7, CC7.1, CC7.2", "Annual attestation"],
            ],
        ),
        SectionSpec(
            heading="16. Appendix B: Rollout Milestones & Executive Sign-Off",
            clauses=[
                "16.1 Phased Cutover Verification: Identity migration to FIDO2 WebAuthn, ZTNA proxy cutover, and contractor 14-day window enforcement completed validation prior to 2026-02-01.",
                "16.2 Post-Deployment Regression Checks: Security Operations executes monthly synthetic adversary tests against MFA, ZTNA posture gates, and SIEM alerting pipelines.",
                "16.3 Ratification: Approved by CISO, VP Cloud Engineering, and Head of Compliance Assurance effective 2026-02-01.",
            ],
        ),
        SectionSpec(
            heading="17. Appendix C: Legacy Migration Exceptions & Cutover Decommissioning",
            clauses=[
                "17.1 Concentrator Decommissioning: Legacy IPSec VPN concentrators and static IAM service accounts were drained and disabled following ZTNA/OIDC validation.",
                "17.2 Sunset Gatekeeping: Any legacy workload unable to adopt OIDC by 2026-02-01 required an explicit 60-day CISO-signed transition waiver with network isolation.",
                "17.3 Break-Glass Dry Runs: Quarterly emergency access drills validate dual-custody FIDO2 hardware recovery without relying on retired SMS OTP fallback.",
                "17.4 Retired Control Disposal: Obsolete v1.0 SSO cookie policies and 60-day contractor templates were purged from Terraform modules.",
            ],
            table_rows=[
                ["Retired Control", "Decommission Action", "Completion Gate"],
                ["SMS OTP Fallback", "Disabled in IdP policy", "2026-01-20"],
                ["Static Prod IAM Keys", "Blocked by Org SCP", "2026-01-28"],
                ["IPSec Concentrators", "Replaced by ZTNA Proxy", "2026-02-01"],
            ],
        ),
        SectionSpec(
            heading="18. Appendix D: Continuous Telemetry KPIs & Executive Governance Sign-Off",
            clauses=[
                "18.1 Monthly Security Scorecard: Security Engineering reports FIDO2 adoption percentage, mean time to patch KEV CVEs, and ephemeral workload token ratio to the EISSC.",
                "18.2 Automated Policy Regression Suite: Every IdP and cloud SCP repository runs automated OPA unit tests simulating unauthorized privilege escalation and split-tunnel attempts.",
                "18.3 Non-Compliance Quarantine: Assets failing Critical v2.0 posture rules for > 24 hours are automatically isolated from production VPC peering.",
                "18.4 Final Ratification: Executed by Chief Information Security Officer, VP of Cloud Engineering, and Chief Compliance Officer.",
            ],
            table_rows=[
                ["KPI Metric", "v2.0 Target", "Measurement Source"],
                ["FIDO2 Coverage", "100% workforce", "Corporate IdP"],
                ["KEV Patch MTTR", "<= 48 hours", "CSPM + Scanner"],
                ["Ephemeral Token Ratio", "100% prod workloads", "AWS/GCP IAM Audit"],
            ],
        ),
        SectionSpec(
            heading="19. Appendix E: Regional Regulatory Interface Schedule (EU, IN, US)",
            clauses=[
                "19.1 European Union (GDPR): Personal telemetry for EU subjects remains confined to eu-central-1 and eu-west-1 regions with mandatory 72-hour supervisory breach notice.",
                "19.2 India (CERT-In & DPDP): Security and authentication logs for India operations retain locally in ap-south-1 for 180 days with 6-hour CERT-In incident reporting.",
                "19.3 United States (FedRAMP & SOX): GovCloud workloads enforce FIPS 140-3 Level 3 modules and US-person support boundaries; SOX financial systems enforce dual-controller quarterly recertification.",
                "19.4 Scope Isolation Guarantee: Regional directives augment POL-SEC-102 strictly within their named jurisdiction and do not relax global baseline protections.",
            ],
        ),
        SectionSpec(
            heading="20. Appendix F: Automated Guardrail Catalog & Exception Register Schema",
            clauses=[
                "20.1 Preventive SCP Guardrails: Organization root policies deny public S3 ACLs, IMDSv1 metadata calls, unencrypted EBS volumes, and IAM user access-key creation.",
                "20.2 Conditional Access Policies: Corporate IdP denies login sessions lacking hardware FIDO2 assertion, active MDM enrollment, or healthy EDR heartbeat.",
                "20.3 Exception Register Fields: Every approved exception records Unique ID, Owning VP, Affected Clause, Compensating Controls, Blast Radius, and Hard Expiry Timestamp.",
                "20.4 Automated Expiry Enforcement: Upon exception expiry timestamp, CI/CD and CSPM monitors immediately revert the waiver flag and open a P2 remediation ticket.",
            ],
            table_rows=[
                ["Guardrail ID", "Target Plane", "Enforcement Mode"],
                ["SCP-IAM-001", "AWS Org Root", "Preventive Deny"],
                ["CA-MFA-002", "Enterprise IdP", "Blocking Conditional"],
                ["OPA-K8S-003", "Kubernetes Admission", "Webhook Reject"],
            ],
        ),
        SectionSpec(
            heading="21. Appendix G: Incident Escalation Playbook & Forensic Readiness Controls",
            clauses=[
                "21.1 Automated Session Kill-Switch: Confirmed impossible-travel FIDO2 anomalies or anomalous STS AssumeRole chains trigger immediate IdP session revocation within 60 seconds.",
                "21.2 Volatile Forensic Capture: Incident responders snapshot EBS volumes, container overlay layers, and memory dumps into an isolated security-forensics AWS account prior to host termination.",
                "21.3 Legal Hold & Evidence Chain: Every forensic snapshot records SHA-256 digests, responder principal, and UTC acquisition timestamp inside an immutable custody ledger.",
                "21.4 Post-Incident Control Hardening: Every Severity-1 incident concludes with mandatory Terraform guardrail updates preventing recurrence across all sibling cloud accounts.",
            ],
        ),
        SectionSpec(
            heading="22. Appendix H: Third-Party Auditor Attestation & Continuous Compliance Schedule",
            clauses=[
                "22.1 Monthly Control Drift Review: Security Governance publishes automated compliance scores by business unit covering FIDO2 coverage, patch SLA adherence, and KMS rotation hygiene.",
                "22.2 Semi-Annual Tabletop Simulation: Cross-functional engineering, legal, and SOC responders rehearse ransomware containment and emergency break-glass key recovery.",
                "22.3 External Assessor Read-Only Portal: SOC 2 Type II and ISO 27001 auditors inspect live immutable evidence exports without manual screenshot manipulation.",
                "22.4 Document Control Metadata: Canonical Policy ID POL-SEC-102 (Version 2.0, Effective 2026-02-01, Scope GLOBAL) amending and superseding POL-SEC-101.",
            ],
            table_rows=[
                ["Audit Cycle", "Control Scope", "Responsible Owner"],
                ["Monthly", "KEV Patch & Ephemeral IAM", "Cloud Security"],
                ["Quarterly", "Privileged Access & SOX", "IAM Engineering"],
                ["Semi-Annual", "Failover & Tabletop Drills", "SOC + SRE"],
                ["Annual", "Full ISO/SOC 2 Surveillance", "Compliance Lead"],
            ],
        ),
    ]
    return PolicySpec(
        filename="pol_sec_101_v2_amendment.pdf",
        tier="timing_benchmark",
        title="Enterprise Information Security and Access Control Standard (v2.0 Amendment)",
        policy_id="POL-SEC-102",
        version="2.0",
        effective_date="2026-02-01",
        scope="GLOBAL",
        supersedes="POL-SEC-101",
        amends="POL-SEC-101",
        target_pages=(7, 10),
        sections=sections,
    )


def _fmt_ms(seconds: float) -> str:
    return f"{seconds * 1000.0:8.2f} ms ({seconds:.4f} s)"


def main() -> None:
    TIMING_DIR.mkdir(parents=True, exist_ok=True)
    specs = [_build_doc1_spec(), _build_doc2_spec()]

    # ------------------------------------------------------------------
    # Step 1: Generate PDFs & Verify 7-10 Page Requirement
    # ------------------------------------------------------------------
    doc_paths: List[Path] = []
    gen_timings: Dict[str, float] = {}
    page_counts: Dict[str, int] = {}

    for spec in specs:
        out_path = TIMING_DIR / spec.filename
        t0 = time.perf_counter()
        render_policy_pdf(spec, out_path)
        t_gen = time.perf_counter() - t0

        actual_pages = len(PdfReader(str(out_path)).pages)
        if not (7 <= actual_pages <= 10):
            raise AssertionError(
                f"Expected 7-10 pages for {spec.filename}, got {actual_pages} pages."
            )
        doc_paths.append(out_path)
        gen_timings[spec.filename] = t_gen
        page_counts[spec.filename] = actual_pages

    # ------------------------------------------------------------------
    # Step 2: Benchmark Parsing & Metadata Extraction per Document
    # ------------------------------------------------------------------
    extracted_texts: Dict[str, str] = {}
    extracted_meta: Dict[str, Any] = {}
    parse_timings: Dict[str, float] = {}
    meta_timings: Dict[str, float] = {}

    for path in doc_paths:
        t0 = time.perf_counter()
        text = extract_pdf_text(path)
        t_parse = time.perf_counter() - t0

        t1 = time.perf_counter()
        meta = extract_document_metadata(text, fallback_filename=path.name)
        t_meta = time.perf_counter() - t1

        extracted_texts[path.name] = text
        extracted_meta[path.name] = meta
        parse_timings[path.name] = t_parse
        meta_timings[path.name] = t_meta

    # ------------------------------------------------------------------
    # Step 3: Benchmark TPCG Graph Conversion, Conflict Check & Snapshot
    # ------------------------------------------------------------------
    tpcg = TemporalProvenanceConflictGraph()
    node_timings: Dict[str, float] = {}

    for path in doc_paths:
        t0 = time.perf_counter()
        tpcg.add_document_node(
            saved_filename=path.name,
            original_filename=path.name,
            metadata=extracted_meta[path.name],
            raw_text=extracted_texts[path.name],
        )
        node_timings[path.name] = time.perf_counter() - t0

    t_edge_start = time.perf_counter()
    tpcg.infer_relationships()
    t_edges = time.perf_counter() - t_edge_start

    t_cd_start = time.perf_counter()
    detector = ConflictDetector(tpcg)
    conflicts = detector.detect_conflicts()
    t_conflict = time.perf_counter() - t_cd_start

    t_cmp_start = time.perf_counter()
    cmp_res = compare_two_documents(
        file_a=doc_paths[0].name,
        file_b=doc_paths[1].name,
        tpcg=tpcg,
        upload_dir=TIMING_DIR,
    )
    t_compare = time.perf_counter() - t_cmp_start

    t_ser_start = time.perf_counter()
    snapshot_json = json.dumps(tpcg.to_dict())
    t_serialize = time.perf_counter() - t_ser_start

    # Totals
    per_doc_pipeline: Dict[str, float] = {}
    for name in [p.name for p in doc_paths]:
        per_doc_pipeline[name] = parse_timings[name] + meta_timings[name] + node_timings[name]

    combined_ingest_and_graph = (
        sum(per_doc_pipeline.values()) + t_edges + t_conflict + t_compare + t_serialize
    )
    combined_with_pdf_gen = sum(gen_timings.values()) + combined_ingest_and_graph

    # ------------------------------------------------------------------
    # Print Clean Summary & Timing Breakdown Table
    # ------------------------------------------------------------------
    print("\n=== Document Verification & Extracted Metadata ===")
    for p in doc_paths:
        m = extracted_meta[p.name]
        print(
            f"- {p.name}: {page_counts[p.name]} pages | {len(extracted_texts[p.name]):,} chars | "
            f"ID={m.policy_or_document_identifier} | Ver={m.version_number} | "
            f"Eff={m.effective_date} | Scope={m.geographic_or_organizational_scope} | "
            f"ParentRef={m.referenced_parent_or_previous_policy_identifier}"
        )

    print(
        f"\nTPCG Graph State: {tpcg.node_count} nodes, {tpcg.edge_count} edges, "
        f"snapshot={len(snapshot_json):,} bytes"
    )
    for edge in tpcg.get_edges():
        print(
            f"  Edge: {edge['source']} --[{edge['relationship']}]--> {edge['target']} "
            f"({edge.get('evidence', '')})"
        )
    print(
        f"ConflictDetector findings: {len(conflicts)} | "
        f"Comparator outcome: {cmp_res.get('outcome')} (rel={cmp_res.get('relationship')})"
    )

    print("\n=== Timing Breakdown Table ===")
    header = f"{'Stage / Step':<44} | {'Doc 1 (v1.0)':<22} | {'Doc 2 (v2.0)':<22} | {'Combined / Shared':<22}"
    sep = "-" * len(header)
    print(sep)
    print(header)
    print(sep)
    d1, d2 = doc_paths[0].name, doc_paths[1].name
    print(f"{'PDF Generation (fpdf2)':<44} | {_fmt_ms(gen_timings[d1]):<22} | {_fmt_ms(gen_timings[d2]):<22} | {_fmt_ms(sum(gen_timings.values())):<22}")
    print(f"{'PDF Parsing (pdf_extractor.py)':<44} | {_fmt_ms(parse_timings[d1]):<22} | {_fmt_ms(parse_timings[d2]):<22} | {_fmt_ms(sum(parse_timings.values())):<22}")
    print(f"{'Metadata Extraction (metadata_extractor.py)':<44} | {_fmt_ms(meta_timings[d1]):<22} | {_fmt_ms(meta_timings[d2]):<22} | {_fmt_ms(sum(meta_timings.values())):<22}")
    print(f"{'TPCG Node Addition (tpcg.add_document_node)':<44} | {_fmt_ms(node_timings[d1]):<22} | {_fmt_ms(node_timings[d2]):<22} | {_fmt_ms(sum(node_timings.values())):<22}")
    print(f"{'Per-Doc Ingestion Subtotal (Parse+Meta+Node)':<44} | {_fmt_ms(per_doc_pipeline[d1]):<22} | {_fmt_ms(per_doc_pipeline[d2]):<22} | {_fmt_ms(sum(per_doc_pipeline.values())):<22}")
    print(sep)
    print(f"{'TPCG Edge Inference (infer_relationships)':<44} | {'--':<22} | {'--':<22} | {_fmt_ms(t_edges):<22}")
    print(f"{'Conflict Detection (ConflictDetector)':<44} | {'--':<22} | {'--':<22} | {_fmt_ms(t_conflict):<22}")
    print(f"{'Side-by-Side Diff (compare_two_documents)':<44} | {'--':<22} | {'--':<22} | {_fmt_ms(t_compare):<22}")
    print(f"{'TPCG Snapshot JSON Serialization (to_dict)':<44} | {'--':<22} | {'--':<22} | {_fmt_ms(t_serialize):<22}")
    print(sep)
    print(f"{'TOTAL End-to-End (Ingest + Graph + Diff)':<44} | {_fmt_ms(per_doc_pipeline[d1]):<22} | {_fmt_ms(per_doc_pipeline[d2]):<22} | {_fmt_ms(combined_ingest_and_graph):<22}")
    print(f"{'TOTAL Including PDF Generation':<44} | {_fmt_ms(gen_timings[d1] + per_doc_pipeline[d1]):<22} | {_fmt_ms(gen_timings[d2] + per_doc_pipeline[d2]):<22} | {_fmt_ms(combined_with_pdf_gen):<22}")
    print(sep)


if __name__ == "__main__":
    main()
