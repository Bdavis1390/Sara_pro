import copy
import unittest

from tools.research_validation.receipts import (
    create_receipt,
    not_executed_observations,
    validate_receipts,
)


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        self.module = {
            "id": "builtin.permutation_test",
            "version": "1.0.0",
            "source_ref": "1.0.0",
            "parameters": {
                "comparison_id": "comparison-1",
                "alternative": "two-sided",
                "permutations": 500,
            },
            "random_seed": 11,
        }
        self.pending = {
            "run_id": "run-1",
            "attempt_id": "attempt-1",
            "module": self.module,
        }
        self.worker = {
            "status": "PASS",
            "observations": {
                "comparison_id": {"status": "DESCRIPTIVE", "effective_value": "comparison-1"},
                "permutations": {"status": "APPLIED", "effective_value": 500},
                "alternative": {"status": "APPLIED", "effective_value": "two-sided"},
                "seed": {"status": "APPLIED", "effective_value": 11},
            },
        }

    def test_valid_matching_receipt_is_accepted(self):
        receipt = create_receipt(self.pending, self.worker)
        status, accepted, error = validate_receipts([receipt], self.pending, "PASS")
        self.assertEqual(status, "VERIFIED_CONSUMPTION")
        self.assertEqual(accepted, receipt)
        self.assertIsNone(error)

    def test_missing_receipt_is_rejected(self):
        status, accepted, error = validate_receipts([], self.pending, "PASS")
        self.assertEqual(status, "MISSING_RECEIPT")
        self.assertIsNone(accepted)
        self.assertIn("no worker receipt", error)

    def test_duplicate_receipt_is_rejected(self):
        receipt = create_receipt(self.pending, self.worker)
        status, accepted, error = validate_receipts([receipt, receipt], self.pending, "PASS")
        self.assertEqual(status, "DUPLICATE_RECEIPT")
        self.assertIsNone(accepted)
        self.assertIn("more than one", error)

    def test_foreign_receipt_is_rejected(self):
        receipt = create_receipt(self.pending, self.worker)
        foreign = copy.deepcopy(self.pending)
        foreign["run_id"] = "run-foreign"
        status, accepted, error = validate_receipts([receipt], foreign, "PASS")
        self.assertEqual(status, "FOREIGN_RECEIPT")
        self.assertIsNone(accepted)
        self.assertIn("run identity", error)

    def test_altered_settings_binding_is_rejected(self):
        receipt = create_receipt(self.pending, self.worker)
        receipt["declared_settings"]["parameters"]["permutations"] = 499
        status, accepted, error = validate_receipts([receipt], self.pending, "PASS")
        self.assertEqual(status, "MISBOUND_RECEIPT")
        self.assertIsNone(accepted)
        self.assertIn("declared settings", error)

    def test_stale_and_attempt_a_receipts_are_rejected(self):
        receipt = create_receipt(self.pending, self.worker)
        stale = copy.deepcopy(self.pending)
        stale["attempt_id"] = "attempt-2"
        status, accepted, error = validate_receipts([receipt], stale, "PASS")
        self.assertEqual(status, "STALE_OR_FOREIGN_RECEIPT")
        self.assertIsNone(accepted)
        self.assertIn("attempt identity", error)

    def test_fresh_attempt_b_receipt_is_accepted_independently(self):
        pending_b = copy.deepcopy(self.pending)
        pending_b["attempt_id"] = "attempt-b"
        receipt_b = create_receipt(pending_b, self.worker)
        status, accepted, error = validate_receipts([receipt_b], pending_b, "PASS")
        self.assertEqual(status, "VERIFIED_CONSUMPTION")
        self.assertEqual(accepted["attempt_id"], "attempt-b")
        self.assertIsNone(error)

    def test_worker_failure_and_timeout_cannot_earn_applied(self):
        for outcome in ("FAIL", "INTERRUPTED"):
            observations = not_executed_observations(self.module)
            pending_receipt = create_receipt(
                self.pending,
                {"status": outcome, "observations": observations},
            )
            status, accepted, error = validate_receipts([pending_receipt], self.pending, outcome)
            self.assertEqual(status, "VERIFIED_CONSUMPTION")
            self.assertEqual(accepted["worker_outcome"], outcome)
            for observation in accepted["setting_observations"].values():
                self.assertEqual(observation["status"], "NOT_EXECUTED")
            self.assertIsNone(error)

    def test_outcome_conflict_is_rejected(self):
        receipt = create_receipt(self.pending, self.worker)
        status, accepted, error = validate_receipts([receipt], self.pending, "FAIL")
        self.assertEqual(status, "OUTCOME_CONFLICT")
        self.assertIsNone(accepted)
        self.assertIn("conflicts", error)


if __name__ == "__main__":
    unittest.main()
