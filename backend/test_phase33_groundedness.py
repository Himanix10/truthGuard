"""
Phase 3.3 Unit Tests: General Grounded Responsiveness and Query-Scoped Arbitration

Tests:
1. Unrelated cycle does not block a valid answer.
2. Relevant cycle is still detected and produces CONFLICT.
3. Entity match without requested attribute leads to ABSTAIN.
4. Broadly related but off-topic evidence does not lead to a RESOLVED answer (ABSTAIN).
5. Relevant evidence supports a valid answer despite unrelated retrieved documents.
"""

import sys
import unittest
from pathlib import Path

# Add backend directory to sys.path
backend_dir = Path(__file__).resolve().parent
sys.path.insert(0, str(backend_dir))
sys.path.insert(0, str(backend_dir / "app"))

from app.graph.tpcg import TemporalProvenanceConflictGraph
from app.agents.synthesizer import SynthesizerAgent
from app.agents.critic_agent import CriticAgent
from app.agents.arbitration_agent import ArbitrationAgent


class TestPhase33Groundedness(unittest.TestCase):

    def setUp(self):
        self.tpcg = TemporalProvenanceConflictGraph()

    def test_01_unrelated_cycle_does_not_block_valid_answer(self):
        """Unrelated cycle between dummy documents should not block resolution of a valid answer."""
        # Setup graph with a valid doc and two unrelated cyclic docs
        self.tpcg.add_document_node("doc_travel.txt", metadata={
            "document_title": "Travel Guidelines",
            "policy_or_document_identifier": "TRAVEL-2025",
            "effective_date": "2025-01-01",
        })
        self.tpcg.add_document_node("dummy_c1.txt", metadata={
            "document_title": "Adversarial Doc 1",
            "policy_or_document_identifier": "DUMMY-1",
        })
        self.tpcg.add_document_node("dummy_c2.txt", metadata={
            "document_title": "Adversarial Doc 2",
            "policy_or_document_identifier": "DUMMY-2",
        })
        # Create cycle between dummy_c1 and dummy_c2 in the graph
        self.tpcg.graph.add_edge("dummy_c1.txt", "dummy_c2.txt", relationship="SUPERSEDES", type="SUPERSEDES", evidence="Cycle 1")
        self.tpcg.graph.add_edge("dummy_c2.txt", "dummy_c1.txt", relationship="SUPERSEDES", type="SUPERSEDES", evidence="Cycle 2")

        arbitrator = ArbitrationAgent(tpcg=self.tpcg)

        # State contains a draft answer grounded in doc_travel.txt,
        # but retrieval included dummy_c1.txt in the background
        state = {
            "question": "What is the travel allowance per diem rate?",
            "draft_answer": "Under TRAVEL-2025, daily travel allowance per diem is 800 rupees.",
            "citations": [{"citation_id": 1, "document": "doc_travel.txt", "text": "Daily allowance is 800 rupees."}],
            "retrieved_passages": [
                {
                    "text": "Daily travel allowance per diem is 800 rupees.",
                    "saved_filename": "doc_travel.txt",
                    "original_filename": "doc_travel.txt",
                    "relevance_score": 0.95,
                    "metadata": {"filename": "doc_travel.txt", "saved_filename": "doc_travel.txt"},
                },
                {
                    "text": "Dummy policy text stating rule 1.",
                    "saved_filename": "dummy_c1.txt",
                    "original_filename": "dummy_c1.txt",
                    "relevance_score": 0.30,
                    "metadata": {"filename": "dummy_c1.txt", "saved_filename": "dummy_c1.txt"},
                },
            ],
            "critic_status": "PASS",
            "critic_issues": [],
            "is_sufficiently_supported": True,
        }

        res = arbitrator._arbitrate_node(state)
        self.assertEqual(res["outcome"], "RESOLVED", f"Expected RESOLVED but got {res.get('outcome')}")
        self.assertIn("TRAVEL-2025", res["final_answer"])

    def test_02_relevant_cycle_is_detected_as_conflict(self):
        """When the question directly asks about cyclic documents, the cycle must be detected and result in CONFLICT."""
        self.tpcg.add_document_node("pol_alpha.txt", metadata={
            "document_title": "Policy Alpha",
            "policy_or_document_identifier": "POL-ALPHA",
        })
        self.tpcg.add_document_node("pol_beta.txt", metadata={
            "document_title": "Policy Beta",
            "policy_or_document_identifier": "POL-BETA",
        })
        self.tpcg.graph.add_edge("pol_alpha.txt", "pol_beta.txt", relationship="SUPERSEDES", type="SUPERSEDES", evidence="Alpha supersedes Beta")
        self.tpcg.graph.add_edge("pol_beta.txt", "pol_alpha.txt", relationship="SUPERSEDES", type="SUPERSEDES", evidence="Beta supersedes Alpha")

        arbitrator = ArbitrationAgent(tpcg=self.tpcg)

        state = {
            "question": "Which policy takes precedence: Policy Alpha or Policy Beta?",
            "draft_answer": "Policy Alpha supersedes Policy Beta, but Policy Beta also supersedes Policy Alpha.",
            "citations": [
                {"citation_id": 1, "document": "pol_alpha.txt", "text": "This policy supersedes POL-BETA."},
                {"citation_id": 2, "document": "pol_beta.txt", "text": "This policy supersedes POL-ALPHA."},
            ],
            "retrieved_passages": [
                {
                    "text": "Policy Alpha supersedes POL-BETA.",
                    "saved_filename": "pol_alpha.txt",
                    "original_filename": "pol_alpha.txt",
                    "metadata": {"filename": "pol_alpha.txt", "saved_filename": "pol_alpha.txt"},
                },
                {
                    "text": "Policy Beta supersedes POL-ALPHA.",
                    "saved_filename": "pol_beta.txt",
                    "original_filename": "pol_beta.txt",
                    "metadata": {"filename": "pol_beta.txt", "saved_filename": "pol_beta.txt"},
                },
            ],
            "critic_status": "FLAG",
            "critic_issues": [{"issue_type": "conflicting_rules", "description": "Cycle between Alpha and Beta", "severity": "HIGH", "evidence": ""}],
            "is_sufficiently_supported": True,
        }

        res = arbitrator._arbitrate_node(state)
        self.assertEqual(res["outcome"], "CONFLICT", f"Expected CONFLICT for cyclic policy clash, got {res.get('outcome')}")

    def test_03_entity_match_without_requested_attribute_leads_to_abstain(self):
        """Entity mention in query (e.g. POL-SEC-2025-009) without the requested attribute (e.g. retinal scanner) must ABSTAIN."""
        self.tpcg.add_document_node("pol_sec.txt", metadata={
            "document_title": "Global Information Security Policy",
            "policy_or_document_identifier": "POL-SEC-2025-009",
        })

        passages = [
            {
                "passage_id": "p1",
                "text": "Global Information Security Policy\nPolicy ID: POL-SEC-2025-009\nEffective Date: 2025-02-01\nAES-256 encryption is strictly mandatory for all data at rest.",
                "relevance_score": 0.85,
                "matched_terms": ["pol-sec-2025-009", "security"],
                "metadata": {"filename": "pol_sec.txt", "saved_filename": "pol_sec.txt"},
            }
        ]

        synthesizer = SynthesizerAgent(tpcg=self.tpcg)
        synth_state = {
            "question": "What is the mandatory retinal scanner calibration frequency under POL-SEC-2025-009?",
            "retrieved_passages": passages,
        }

        synth_res = synthesizer._evaluate_and_synthesize_node(synth_state)
        self.assertFalse(synth_res["is_sufficiently_supported"], "Expected synthesizer to indicate insufficient support for absent attribute.")
        self.assertIn("sufficient evidence", synth_res["draft_answer"].lower())

        # Critic should also rule ABSTAIN
        critic = CriticAgent(tpcg=self.tpcg)
        critic_state = {
            "question": synth_state["question"],
            "draft_answer": synth_res["draft_answer"],
            "retrieved_passages": passages,
            "conflict_signals": [],
        }
        draft_analysis = critic._analyze_draft_node(critic_state)
        critic_state.update(draft_analysis)
        verdict = critic._compile_verdict_node(critic_state)
        self.assertEqual(verdict["critic_status"], "ABSTAIN", f"Expected ABSTAIN from critic, got {verdict['critic_status']}")

    def test_04_broadly_related_but_off_topic_evidence_leads_to_abstain(self):
        """When retrieved passages relate to general travel rules but lack requested medical facts, system must ABSTAIN."""
        self.tpcg.add_document_node("travel_circular.txt", metadata={
            "document_title": "Office Memorandum on Travel Entitlements",
            "policy_or_document_identifier": "19030/1/2017-E.IV",
        })

        passages = [
            {
                "passage_id": "p1",
                "text": "Office Memorandum 19030/1/2017-E.IV: Travelling Allowance Rules. Entitlements for travel by train, air, and hotel accommodation rates are revised.",
                "relevance_score": 0.80,
                "matched_terms": ["travel", "allowance", "order"],
                "metadata": {"filename": "travel_circular.txt", "saved_filename": "travel_circular.txt"},
            }
        ]

        synthesizer = SynthesizerAgent(tpcg=self.tpcg)
        synth_state = {
            "question": "What is the reimbursement limit for dental surgery implants under the official travel circular?",
            "retrieved_passages": passages,
        }

        synth_res = synthesizer._evaluate_and_synthesize_node(synth_state)
        self.assertFalse(synth_res["is_sufficiently_supported"])
        self.assertIn("sufficient evidence", synth_res["draft_answer"].lower())

    def test_05_relevant_evidence_supports_valid_answer_despite_unrelated_retrieved_docs(self):
        """Valid query is answered accurately even if unrelated documents are present in retrieved passages."""
        self.tpcg.add_document_node("travel_order.txt", metadata={
            "document_title": "Travel Entitlements 2025",
            "policy_or_document_identifier": "TRAVEL-2025",
        })
        self.tpcg.add_document_node("sec_policy.txt", metadata={
            "document_title": "Security Policy",
            "policy_or_document_identifier": "SEC-2025",
        })

        passages = [
            {
                "passage_id": "p1",
                "text": "Travel Entitlements 2025. Officers of Pay Level 6 to 8 are entitled to travel in Executive Class on Vande Bharat Express.",
                "relevance_score": 0.92,
                "matched_terms": ["vande", "bharat", "level", "travel"],
                "metadata": {"filename": "travel_order.txt", "saved_filename": "travel_order.txt"},
            },
            {
                "passage_id": "p2",
                "text": "Security Policy 2025. Firewalls must restrict port 22 access strictly to internal corporate networks.",
                "relevance_score": 0.35,
                "matched_terms": [],
                "metadata": {"filename": "sec_policy.txt", "saved_filename": "sec_policy.txt"},
            },
        ]

        synthesizer = SynthesizerAgent(tpcg=self.tpcg)
        synth_state = {
            "question": "What is the travel entitlement for Level 6 to 8 officers regarding Vande Bharat Express?",
            "retrieved_passages": passages,
        }

        synth_res = synthesizer._evaluate_and_synthesize_node(synth_state)
        self.assertTrue(synth_res["is_sufficiently_supported"])
        self.assertIn("Executive Class", synth_res["draft_answer"])


if __name__ == "__main__":
    unittest.main()
