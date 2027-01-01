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
                "comparison_id": {"status": "DESCRIPTIVE", "effective_value": None},
                "permutations": {"status": "APPLIED", "effective_value": 500},
                "alternative": {"status": "APPLIED", "effective_value": "two-sided"},
                "seed": {"status": "APPLIED", "effective_value": 11},
            },
        }

    def test_valid_matching_receipt_is_accepted(self):
        receipt = create_receipt(self.pending, self.worker)
        status, accepted, error = validate_receipts([receipt], self.pending, "PASS")
        self.assertEqual(status, "VERIFIED_RECEIPT")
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
        self.assertEqual(status, "VERIFIED_RECEIPT")
        self.assertEqual(accepted["attempt_id"], "attempt-b")
        self.assertIsNone(error)

    def test_all_applied_observations_earn_consumption_status(self):
        worker = copy.deepcopy(self.worker)
        worker["observations"]["comparison_id"] = {
            "status": "APPLIED",
            "effective_value": "comparison-1",
        }
        receipt = create_receipt(self.pending, worker)
        status, accepted, error = validate_receipts([receipt], self.pending, "PASS")
        self.assertEqual(status, "VERIFIED_CONSUMPTION")
        self.assertEqual(accepted, receipt)
        self.assertIsNone(error)

    def test_empty_declared_settings_do_not_earn_consumption_status(self):
        pending = copy.deepcopy(self.pending)
        pending["module"]["parameters"] = {}
        pending["module"]["random_seed"] = None
        receipt = create_receipt(pending, {"status": "PASS", "observations": {}})
        status, accepted, error = validate_receipts([receipt], pending, "PASS")
        self.assertEqual(status, "VERIFIED_RECEIPT")
        self.assertEqual(accepted["setting_observations"], {})
        self.assertIsNone(error)

    def test_worker_failure_and_timeout_cannot_earn_applied(self):
        for outcome in ("FAIL", "INTERRUPTED"):
            observations = not_executed_observations(self.module)
            pending_receipt = create_receipt(
                self.pending,
                {"status": outcome, "observations": observations},
            )
            status, accepted, error = validate_receipts([pending_receipt], self.pending, outcome)
            self.assertEqual(status, "VERIFIED_RECEIPT")
            self.assertEqual(accepted["worker_outcome"], outcome)
            for observation in accepted["setting_observations"].values():
                self.assertEqual(observation["status"], "NOT_EXECUTED")
            self.assertIsNone(error)

    def test_declared_parameter_observation_removed(self):
        receipt = create_receipt(self.pending, self.worker)
        del receipt["setting_observations"]["permutations"]
        status, accepted, error = validate_receipts([receipt], self.pending, "PASS")
        self.assertEqual(status, "MALFORMED_RECEIPT")
        self.assertIsNone(accepted)
        self.assertIn("missing required", error)

    def test_declared_seed_observation_removed(self):
        receipt = create_receipt(self.pending, self.worker)
        del receipt["setting_observations"]["seed"]
        status, accepted, error = validate_receipts([receipt], self.pending, "PASS")
        self.assertEqual(status, "MALFORMED_RECEIPT")
        self.assertIsNone(accepted)
        self.assertIn("missing required", error)

    def test_all_observations_removed(self):
        receipt = create_receipt(self.pending, self.worker)
        receipt["setting_observations"] = {}
        status, accepted, error = validate_receipts([receipt], self.pending, "PASS")
        self.assertEqual(status, "MALFORMED_RECEIPT")
        self.assertIsNone(accepted)
        self.assertIn("missing required", error)

    def test_undeclared_observation_injected(self):
        receipt = create_receipt(self.pending, self.worker)
        receipt["setting_observations"]["extra"] = {"status": "APPLIED", "effective_value": 1}
        status, accepted, error = validate_receipts([receipt], self.pending, "PASS")
        self.assertEqual(status, "MALFORMED_RECEIPT")
        self.assertIsNone(accepted)
        self.assertIn("undeclared", error)

    def test_not_declared_rejected_for_declared_setting(self):
        receipt = create_receipt(self.pending, self.worker)
        receipt["setting_observations"]["permutations"] = {
            "status": "NOT_DECLARED",
            "effective_value": None,
        }
        status, accepted, error = validate_receipts([receipt], self.pending, "PASS")
        self.assertEqual(status, "MALFORMED_RECEIPT")
        self.assertIsNone(accepted)
        self.assertIn("declared setting", error)

    def test_worker_unused_claim_without_discard_evidence_is_rejected(self):
        receipt = create_receipt(self.pending, self.worker)
        receipt["setting_observations"]["permutations"] = {
            "status": "UNUSED",
            "effective_value": None,
        }
        status, accepted, error = validate_receipts([receipt], self.pending, "PASS")
        self.assertEqual(status, "MALFORMED_RECEIPT")
        self.assertIsNone(accepted)
        self.assertIn("explicit discard evidence", error)

    def test_applied_requires_exact_consistent_effective_value(self):
        for name, bad_value in (("permutations", 499), ("alternative", "bad"), ("seed", 12)):
            with self.subTest(name=name):
                receipt = create_receipt(self.pending, self.worker)
                receipt["setting_observations"][name] = {
                    "status": "APPLIED",
                    "effective_value": bad_value,
                }
                status, accepted, error = validate_receipts([receipt], self.pending, "PASS")
                self.assertEqual(status, "MALFORMED_RECEIPT")
                self.assertIsNone(accepted)
                self.assertIn("effective value", error)

    def test_non_applied_status_must_not_carry_effective_value(self):
        receipt = create_receipt(self.pending, self.worker)
        receipt["setting_observations"]["permutations"]["status"] = "UNKNOWN"
        receipt["setting_observations"]["permutations"]["effective_value"] = 500
        status, accepted, error = validate_receipts([receipt], self.pending, "PASS")
        self.assertEqual(status, "MALFORMED_RECEIPT")
        self.assertIsNone(accepted)
        self.assertIn("effective value", error)

    def test_partial_failure_observations_are_not_applied_credit(self):
        for outcome in ("FAIL", "INTERRUPTED"):
            receipt = create_receipt(self.pending, {
                "status": outcome,
                "observations": self.worker["observations"],
            })
            status, accepted, error = validate_receipts([receipt], self.pending, outcome)
            self.assertEqual(status, "VERIFIED_RECEIPT")
            self.assertTrue(all(
                observation["status"] == "NOT_EXECUTED"
                for observation in accepted["setting_observations"].values()
            ))

    def test_outcome_conflict_is_rejected(self):
        receipt = create_receipt(self.pending, self.worker)
        status, accepted, error = validate_receipts([receipt], self.pending, "FAIL")
        self.assertEqual(status, "OUTCOME_CONFLICT")
        self.assertIsNone(accepted)
        self.assertIn("conflicts", error)


if __name__ == "__main__":
    unittest.main()
