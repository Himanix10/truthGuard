"""
TruthGuard-Chronos - Phase 2 Dedicated Test Suite: Multi-hop TPCG Lineage.

Validates:
1. Multi-hop supersession (C supersedes B supersedes A => C supersedes A)
2. Partial amendment (AMENDS does not render base document obsolete)
3. Cyclic graph resilience (A -> B -> A detected, no infinite loops, no false resolution)
4. Conflicting scopes (Regional amendment cannot override Global policy globally)
5. Branching lineage (A amended separately by B1 and B2)
6. Unrelated documents connected only by RELATED_TO (no precedence established)
7. Existing 1-hop compatibility (get_policy_lineage keys and structure preserved)
"""

import sys
import unittest
from pathlib import Path

# Add backend to path
backend_dir = Path(__file__).resolve().parent
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.graph.tpcg import TemporalProvenanceConflictGraph
from app.agents.retriever_chrono_annotator import RetrieverChronoAnnotatorAgent
from app.agents.arbitration_agent import ArbitrationAgent


class TestMultiHopTPCG(unittest.TestCase):
    def setUp(self):
        self.tpcg = TemporalProvenanceConflictGraph()

    def test_01_multihop_supersession(self):
        """
        Verify: C supersedes B, B supersedes A => C transitively supersedes A.
        A is marked SUPERSEDED, governing document is C.
        """
        # Node A: 2021 Policy
        self.tpcg.add_document_node(
            saved_filename="01_policy_a.txt",
            original_filename="policy_a.txt",
            metadata={
                "document_title": "Security Standard 2021",
                "version_number": "1.0",
                "effective_date": "2021-01-01",
                "policy_or_document_identifier": "POL-SEC-2021",
                "geographic_or_organizational_scope": "Global",
            },
            raw_text="Security Standard 2021. Requires DES encryption.",
        )
        # Node B: 2023 Policy (supersedes A)
        self.tpcg.add_document_node(
            saved_filename="02_policy_b.txt",
            original_filename="policy_b.txt",
            metadata={
                "document_title": "Security Standard 2023",
                "version_number": "2.0",
                "effective_date": "2023-01-01",
                "policy_or_document_identifier": "POL-SEC-2023",
                "referenced_parent_or_previous_policy_identifier": "POL-SEC-2021",
                "appears_amendment_or_replacement": True,
                "geographic_or_organizational_scope": "Global",
            },
            raw_text="Security Standard 2023. This policy supersedes POL-SEC-2021. Requires AES-128.",
        )
        # Node C: 2025 Policy (supersedes B)
        self.tpcg.add_document_node(
            saved_filename="03_policy_c.txt",
            original_filename="policy_c.txt",
            metadata={
                "document_title": "Security Standard 2025",
                "version_number": "3.0",
                "effective_date": "2025-01-01",
                "policy_or_document_identifier": "POL-SEC-2025",
                "referenced_parent_or_previous_policy_identifier": "POL-SEC-2023",
                "appears_amendment_or_replacement": True,
                "geographic_or_organizational_scope": "Global",
            },
            raw_text="Security Standard 2025. This policy supersedes POL-SEC-2023. Requires AES-256.",
        )

        self.tpcg.infer_relationships()

        # Check edge directions: C -> B, B -> A
        self.assertTrue(self.tpcg.graph.has_edge("03_policy_c.txt", "02_policy_b.txt"))
        self.assertTrue(self.tpcg.graph.has_edge("02_policy_b.txt", "01_policy_a.txt"))

        # Test multi-hop lineage for Policy A
        lineage_a = self.tpcg.get_multihop_lineage("01_policy_a.txt")
        self.assertTrue(lineage_a["is_superseded"])
        self.assertEqual(lineage_a["status"], "SUPERSEDED")
        self.assertIn("POL-SEC-2025", lineage_a["superseded_by"])

        # Test multi-hop precedence between C and A
        prec = self.tpcg.find_authoritative_precedence("03_policy_c.txt", "01_policy_a.txt")
        self.assertIsNotNone(prec)
        self.assertTrue(prec["has_precedence"])
        self.assertEqual(prec["winner"], "03_policy_c.txt")
        self.assertEqual(prec["loser"], "01_policy_a.txt")
        self.assertTrue(prec["is_full_supersession"])
        self.assertIn("03_policy_c.txt", prec["path"])
        self.assertIn("01_policy_a.txt", prec["path"])
        print("[PASS] Multi-hop supersession verified (C -> B -> A)")

    def test_02_partial_amendment(self):
        """
        Verify: AMENDS does not render the entire base policy obsolete.
        Base policy remains active (status: AMENDED, is_superseded: False).
        """
        self.tpcg.add_document_node(
            saved_filename="base_policy.txt",
            original_filename="base_policy.txt",
            metadata={
                "document_title": "Corporate Code of Conduct",
                "version_number": "1.0",
                "policy_or_document_identifier": "CODE-COND-001",
                "geographic_or_organizational_scope": "Global",
            },
            raw_text="Corporate Code of Conduct. Section 1: Integrity. Section 2: Gifts up to $50 allowed.",
        )
        self.tpcg.add_document_node(
            saved_filename="amendment_gifts.txt",
            original_filename="amendment_gifts.txt",
            metadata={
                "document_title": "Gift Policy Amendment",
                "version_number": "1.1",
                "policy_or_document_identifier": "AMEND-GIFT-001",
                "referenced_parent_or_previous_policy_identifier": "CODE-COND-001",
                "appears_amendment_or_replacement": True,
                "geographic_or_organizational_scope": "Global",
            },
            raw_text="Gift Policy Amendment. This policy amends CODE-COND-001. Gifts up to $100 allowed.",
        )

        self.tpcg.infer_relationships()

        # Check edge: amendment_gifts -> base_policy (AMENDS)
        self.assertTrue(self.tpcg.graph.has_edge("amendment_gifts.txt", "base_policy.txt"))
        edge_data = self.tpcg.graph.get_edge_data("amendment_gifts.txt", "base_policy.txt")
        self.assertEqual(edge_data["relationship"], "AMENDS")

        # Multi-hop lineage on base policy
        lineage_base = self.tpcg.get_multihop_lineage("base_policy.txt")
        # MUST NOT be marked obsolete/superseded!
        self.assertFalse(lineage_base["is_superseded"], "Base policy must NOT be marked superseded by an amendment!")
        self.assertTrue(lineage_base["is_amended"])
        self.assertEqual(lineage_base["status"], "AMENDED")
        self.assertIn("AMEND-GIFT-001", lineage_base["amended_by"])

        # Precedence check
        prec = self.tpcg.find_authoritative_precedence("amendment_gifts.txt", "base_policy.txt")
        self.assertIsNotNone(prec)
        self.assertFalse(prec["is_full_supersession"], "Amendment must not be marked as full supersession!")
        self.assertEqual(prec["relationship_type"], "AMENDS")
        print("[PASS] Partial amendment safeguards verified (Base policy retains active clauses)")

    def test_03_cyclic_graph_resilience(self):
        """
        Verify: Circular references (A -> B -> A) do not cause infinite loops.
        Cycles are detected, and arbitration returns CONFLICT rather than false resolution.
        """
        # Create intentional cycle
        self.tpcg.graph.add_node("node_x.txt", document_identifier="DOC-X", scope="Global", original_filename="node_x.txt")
        self.tpcg.graph.add_node("node_y.txt", document_identifier="DOC-Y", scope="Global", original_filename="node_y.txt")

        # Edge X -> Y (SUPERSEDES) and Y -> X (SUPERSEDES)
        self.tpcg.graph.add_edge("node_x.txt", "node_y.txt", relationship="SUPERSEDES")
        self.tpcg.graph.add_edge("node_y.txt", "node_x.txt", relationship="SUPERSEDES")

        # Must terminate without infinite recursion
        lineage_x = self.tpcg.get_multihop_lineage("node_x.txt")
        self.assertTrue(len(lineage_x["cycles_detected"]) > 0, "Cycle should be detected")

        # find_authoritative_precedence must recognize cycle
        prec = self.tpcg.find_authoritative_precedence("node_x.txt", "node_y.txt")
        self.assertIsNotNone(prec)
        self.assertEqual(prec["outcome"], "CYCLE")
        self.assertFalse(prec["has_precedence"])
        self.assertTrue(prec["conflict"])
        print("[PASS] Cycle detection and infinite recursion prevention verified")

    def test_04_conflicting_scopes(self):
        """
        Verify: Regional amendment cannot supersede Global base policy globally.
        """
        self.tpcg.add_document_node(
            saved_filename="global_sec.txt",
            original_filename="global_sec.txt",
            metadata={
                "document_title": "Global Security Policy",
                "policy_or_document_identifier": "SEC-GLOBAL",
                "geographic_or_organizational_scope": "Global",
            },
            raw_text="Global Security Policy. Requires AES-256 globally.",
        )
        self.tpcg.add_document_node(
            saved_filename="apac_addendum.txt",
            original_filename="apac_addendum.txt",
            metadata={
                "document_title": "APAC Security Addendum",
                "policy_or_document_identifier": "SEC-APAC",
                "referenced_parent_or_previous_policy_identifier": "SEC-GLOBAL",
                "appears_amendment_or_replacement": True,
                "geographic_or_organizational_scope": "Regional (APAC)",
            },
            raw_text="APAC Security Addendum. This policy amends SEC-GLOBAL for APAC. Allows 3DES in legacy branches.",
        )
        self.tpcg.infer_relationships()

        # Query asking for global policy: global baseline policy governs outside APAC regional scope
        prec = self.tpcg.find_authoritative_precedence("apac_addendum.txt", "global_sec.txt", query_context="What is the global requirement?")
        self.assertIsNotNone(prec)
        self.assertEqual(prec["outcome"], "RESOLVED")
        self.assertEqual(prec["winner"], "global_sec.txt")
        self.assertFalse(prec["conflict"])

        # Query asking for regional APAC policy: regional addendum amends base for APAC scope
        prec_apac = self.tpcg.find_authoritative_precedence("apac_addendum.txt", "global_sec.txt", query_context="What is the requirement in APAC?")
        self.assertIsNotNone(prec_apac)
        self.assertEqual(prec_apac["outcome"], "RESOLVED")
        self.assertEqual(prec_apac["winner"], "apac_addendum.txt")
        self.assertFalse(prec_apac["is_full_supersession"])
        print("[PASS] Regional vs Global scope isolation verified")

    def test_05_branching_lineage(self):
        """
        Verify: Document A amended along two separate branches B1 and B2.
        Both paths are tracked independently without branch pollution.
        """
        self.tpcg.add_document_node(
            saved_filename="parent_base.txt",
            original_filename="parent_base.txt",
            metadata={
                "policy_or_document_identifier": "PARENT-BASE",
                "geographic_or_organizational_scope": "Global",
            },
            raw_text="Parent Base Policy for HR and Travel.",
        )
        self.tpcg.add_document_node(
            saved_filename="branch_hr.txt",
            original_filename="branch_hr.txt",
            metadata={
                "policy_or_document_identifier": "BRANCH-HR",
                "referenced_parent_or_previous_policy_identifier": "PARENT-BASE",
                "appears_amendment_or_replacement": True,
            },
            raw_text="HR Amendment. This policy amends PARENT-BASE for remote work.",
        )
        self.tpcg.add_document_node(
            saved_filename="branch_travel.txt",
            original_filename="branch_travel.txt",
            metadata={
                "policy_or_document_identifier": "BRANCH-TRAVEL",
                "referenced_parent_or_previous_policy_identifier": "PARENT-BASE",
                "appears_amendment_or_replacement": True,
            },
            raw_text="Travel Amendment. This policy amends PARENT-BASE for train travel.",
        )
        self.tpcg.infer_relationships()

        lineage_base = self.tpcg.get_multihop_lineage("parent_base.txt")
        self.assertIn("BRANCH-HR", lineage_base["amended_by"])
        self.assertIn("BRANCH-TRAVEL", lineage_base["amended_by"])
        self.assertEqual(len(lineage_base["incoming_chains"]), 2)

        # Cross-branch check: Branch HR does NOT supersede Branch Travel
        prec_branches = self.tpcg.find_authoritative_precedence("branch_hr.txt", "branch_travel.txt")
        self.assertIsNone(prec_branches, "Parallel branches must not have precedence over each other!")
        print("[PASS] Branching lineage verified (Independent branches do not pollute each other)")

    def test_06_related_to_no_precedence(self):
        """
        Verify: RELATED_TO edges never establish precedence or supersession.
        """
        self.tpcg.add_document_node(
            saved_filename="doc_alpha.txt",
            original_filename="doc_alpha.txt",
            metadata={"policy_or_document_identifier": "DOC-ALPHA"},
            raw_text="Document Alpha on security.",
        )
        self.tpcg.add_document_node(
            saved_filename="doc_beta.txt",
            original_filename="doc_beta.txt",
            metadata={
                "policy_or_document_identifier": "DOC-BETA",
                "referenced_parent_or_previous_policy_identifier": "DOC-ALPHA",
                "appears_amendment_or_replacement": False,  # Not amendment or replacement
            },
            raw_text="Document Beta references DOC-ALPHA for further reading.",
        )
        self.tpcg.infer_relationships()

        self.assertTrue(self.tpcg.graph.has_edge("doc_beta.txt", "doc_alpha.txt"))
        edge_data = self.tpcg.graph.get_edge_data("doc_beta.txt", "doc_alpha.txt")
        self.assertEqual(edge_data["relationship"], "RELATED_TO")

        # Must return None for precedence
        prec = self.tpcg.find_authoritative_precedence("doc_beta.txt", "doc_alpha.txt")
        self.assertIsNone(prec, "RELATED_TO must NEVER establish precedence!")

        lineage_alpha = self.tpcg.get_multihop_lineage("doc_alpha.txt")
        self.assertFalse(lineage_alpha["is_superseded"])
        self.assertFalse(lineage_alpha["is_amended"])
        self.assertEqual(lineage_alpha["status"], "ACTIVE")
        print("[PASS] RELATED_TO non-precedence verified")

    def test_07_1hop_backwards_compatibility(self):
        """
        Verify: get_policy_lineage preserves existing keys (node, predecessors, successors)
        while providing multihop data.
        """
        self.tpcg.add_document_node(
            saved_filename="doc_one.txt",
            original_filename="doc_one.txt",
            metadata={"policy_or_document_identifier": "DOC-001"},
            raw_text="Doc One text.",
        )
        self.tpcg.add_document_node(
            saved_filename="doc_two.txt",
            original_filename="doc_two.txt",
            metadata={
                "policy_or_document_identifier": "DOC-002",
                "referenced_parent_or_previous_policy_identifier": "DOC-001",
                "appears_amendment_or_replacement": True,
            },
            raw_text="Doc Two supersedes DOC-001.",
        )
        self.tpcg.infer_relationships()

        res = self.tpcg.get_policy_lineage("doc_one.txt")
        self.assertIn("node", res)
        self.assertIn("predecessors", res)
        self.assertIn("successors", res)
        self.assertIn("multihop", res)
        self.assertEqual(len(res["predecessors"]), 1)
        print("[PASS] 1-hop backwards compatibility verified")

    def test_08_chrono_annotator_multihop(self):
        """
        Verify: Chrono-Annotator uses multi-hop lineage to flag passages from transitively superseded docs.
        """
        # Chain: Doc 3 -> Doc 2 -> Doc 1
        self.tpcg.add_document_node(
            saved_filename="p1.txt",
            original_filename="p1.txt",
            metadata={"policy_or_document_identifier": "P1", "document_title": "P1 Title"},
            raw_text="Baseline policy P1 text.",
        )
        self.tpcg.add_document_node(
            saved_filename="p2.txt",
            original_filename="p2.txt",
            metadata={"policy_or_document_identifier": "P2", "referenced_parent_or_previous_policy_identifier": "P1", "appears_amendment_or_replacement": True},
            raw_text="P2 supersedes P1.",
        )
        self.tpcg.add_document_node(
            saved_filename="p3.txt",
            original_filename="p3.txt",
            metadata={"policy_or_document_identifier": "P3", "referenced_parent_or_previous_policy_identifier": "P2", "appears_amendment_or_replacement": True},
            raw_text="P3 supersedes P2.",
        )
        self.tpcg.infer_relationships()

        annotator = RetrieverChronoAnnotatorAgent(tpcg=self.tpcg)
        raw_passages = [
            {
                "passage_id": 1,
                "text": "Baseline policy P1 text.",
                "saved_filename": "p1.txt",
                "original_filename": "p1.txt",
                "metadata": {"document_identifier": "P1", "filename": "p1.txt", "saved_filename": "p1.txt"},
            }
        ]
        annotated = annotator._chrono_annotate_node({"retrieved_passages": raw_passages, "raw_passages": raw_passages})
        p1_annotated = annotated["retrieved_passages"][0]
        prov = p1_annotated["provenance"]

        self.assertTrue(prov["is_superseded_warning"], "Passage from P1 must be flagged as superseded via multi-hop chain P3 -> P2 -> P1")
        self.assertIn("P3", prov["superseded_by"])
        print("[PASS] Chrono-Annotator multi-hop passage annotation verified")

    def test_09_arbitrator_multihop_resolution(self):
        """
        Verify: Arbitrator resolves conflict between P3 and P1 using multi-hop provenance chain.
        """
        self.tpcg.add_document_node(
            saved_filename="p1.txt",
            original_filename="p1.txt",
            metadata={"policy_or_document_identifier": "P1"},
            raw_text="P1 requires 8 character passwords.",
        )
        self.tpcg.add_document_node(
            saved_filename="p2.txt",
            original_filename="p2.txt",
            metadata={"policy_or_document_identifier": "P2", "referenced_parent_or_previous_policy_identifier": "P1", "appears_amendment_or_replacement": True},
            raw_text="P2 supersedes P1.",
        )
        self.tpcg.add_document_node(
            saved_filename="p3.txt",
            original_filename="p3.txt",
            metadata={"policy_or_document_identifier": "P3", "referenced_parent_or_previous_policy_identifier": "P2", "appears_amendment_or_replacement": True},
            raw_text="P3 supersedes P2. P3 requires 16 character passwords.",
        )
        self.tpcg.infer_relationships()

        arbitrator = ArbitrationAgent(tpcg=self.tpcg)
        passages = [
            {
                "passage_id": 1,
                "text": "P1 requires 8 character passwords.",
                "saved_filename": "p1.txt",
                "original_filename": "p1.txt",
                "provenance": {"is_superseded_warning": True, "superseded_by": ["P3"]},
                "metadata": {"filename": "p1.txt", "saved_filename": "p1.txt"},
            },
            {
                "passage_id": 2,
                "text": "P3 requires 16 character passwords.",
                "saved_filename": "p3.txt",
                "original_filename": "p3.txt",
                "provenance": {"is_superseded_warning": False, "supersedes": ["P2"]},
                "metadata": {"filename": "p3.txt", "saved_filename": "p3.txt"},
            },
        ]
        issues = [
            {
                "issue_type": "conflicting_rules",
                "description": "Conflict: P1 specifies 8 chars while P3 specifies 16 chars.",
                "evidence": "8 vs 16",
                "severity": "HIGH",
            }
        ]
        state = {
            "draft_answer": "Employees must use 16 character passwords according to the governing policy.",
            "retrieved_passages": passages,
            "citations": [{"citation_number": 1, "source_document": "p3.txt", "text": "16 chars"}],
            "critic_status": "FLAG",
            "critic_issues": issues,
            "adversarial_detected": False,
            "is_sufficiently_supported": True,
        }
        res = arbitrator._arbitrate_node(state)
        self.assertEqual(res["outcome"], "RESOLVED")
        self.assertIn("supersede", res["resolution_basis"].lower())
        print("[PASS] Arbitrator multi-hop resolution verified")


if __name__ == "__main__":
    suite = unittest.TestLoader().loadTestsFromTestCase(TestMultiHopTPCG)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    if not result.wasSuccessful():
        sys.exit(1)
