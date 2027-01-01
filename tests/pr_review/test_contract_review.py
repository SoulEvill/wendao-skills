"""Exercise the reviewer boundary on one PR as its external contract changes."""
import json
import tempfile
import unittest
from pathlib import Path

from contract_review import ContractReview, run


class ContractReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="order review ")
        cls.addClassCleanup(tmp.cleanup)
        cls.review = ContractReview(Path(tmp.name).resolve())
        cls.packets = cls.review.packets()

    def test_same_change_different_pinned_contract(self):
        checkout, flat, nested = self.packets
        self.assertNotIn("evidence", checkout)
        for packet, selector in ((flat, "items"), (nested, "data.items")):
            self.assertEqual({k: v for k, v in packet.items() if k != "evidence"}, checkout)
            doc, = packet["evidence"]["documents"]
            self.assertEqual(doc["path"], "packs/orders.md")
            self.assertIn(f"required at {selector}.", doc["text"])
        self.assertNotEqual(flat["evidence"]["revision"], nested["evidence"]["revision"])
        self.assertEqual(self.review.packets(), self.packets)
        for forbidden in ("WRITER_ONLY", "OTHER_AREA", "work/plan.md", "packs/display.md"):
            self.assertNotIn(forbidden, json.dumps(self.packets))

    def refuse(self, packet, reason):
        result = run(self.review.app, *self.review.gate(0), data=packet)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn(reason, result.stderr)

    def test_verifier_rejects_cross_revision_and_relabelled_contract(self):
        previous, latest = [p["evidence"] for p in self.packets[1:]]
        self.refuse(latest, "Review evidence does not match scope")
        forged = dict(previous, documents=latest["documents"])
        self.refuse(forged, "Knowledge text mismatch")

    def test_verifier_rejects_writer_packet_even_at_correct_revision(self):
        writer = self.review.read(0, "--resume")
        self.assertIn("WRITER_ONLY", json.dumps(writer))
        self.refuse(writer, "Review evidence does not match scope")
