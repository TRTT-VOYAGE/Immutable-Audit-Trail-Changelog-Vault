import json
import tempfile
import unittest
from pathlib import Path
from vault import VaultError, append_event, export_vault, verify_vault, event_digest

class VaultTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.vault = self.root / "audit.jsonl"
    def tearDown(self):
        self.temp.cleanup()
    def append(self, action="created", details=None):
        return append_event(self.vault, actor="test-user", source="unit-test",
                            action=action, details=details or {"item": "sample"})
    def test_append_and_verify_multiple_events(self):
        first = self.append()
        second = self.append("updated", {"version": 2})
        state = verify_vault(self.vault)
        self.assertEqual((first["sequence"], second["sequence"]), (1, 2))
        self.assertTrue(state["valid"])
        self.assertEqual(state["event_count"], 2)
        self.assertEqual(second["previous_hash"], first["event_hash"])
    def test_tampering_is_detected(self):
        self.append()
        event = json.loads(self.vault.read_text().splitlines()[0])
        event["details"]["item"] = "altered"
        self.vault.write_text(json.dumps(event) + "\n")
        with self.assertRaisesRegex(VaultError, "Event hash mismatch"):
            verify_vault(self.vault)
    def test_deletion_or_reordering_is_detected(self):
        self.append("one"); self.append("two")
        rows = self.vault.read_text().splitlines()
        self.vault.write_text(rows[1] + "\n")
        with self.assertRaises(VaultError):
            verify_vault(self.vault)
    def test_invalid_event_id_type_is_rejected(self):
        self.append()
        event = json.loads(self.vault.read_text().splitlines()[0])
        event["event_id"] = []
        event["event_hash"] = event_digest(event)
        self.vault.write_text(json.dumps(event) + "\n")
        with self.assertRaisesRegex(VaultError, "event_id must be a non-empty string"):
            verify_vault(self.vault)
    def test_duplicate_event_id_is_detected(self):
        self.append(); self.append("second")
        rows = [json.loads(line) for line in self.vault.read_text().splitlines()]
        rows[1]["event_id"] = rows[0]["event_id"]
        rows[1]["event_hash"] = event_digest(rows[1])
        self.vault.write_text("".join(json.dumps(row) + "\n" for row in rows))
        with self.assertRaisesRegex(VaultError, "Duplicate event_id"):
            verify_vault(self.vault)
    def test_export_verifies_and_copies(self):
        self.append()
        destination = self.root / "exports" / "audit-copy.jsonl"
        result = export_vault(self.vault, destination)
        self.assertTrue(result["exported"])
        self.assertEqual(self.vault.read_bytes(), destination.read_bytes())
        self.assertEqual(verify_vault(destination)["event_count"], 1)
    def test_invalid_details_rejected(self):
        with self.assertRaisesRegex(VaultError, "details must be a JSON object"):
            append_event(self.vault, actor="a", source="s", action="x", details=[])

    def test_append_rejects_non_string_and_blank_text_fields(self):
        for field, value in (("actor", None), ("source", 7), ("action", "   ")):
            with self.subTest(field=field, value=value):
                kwargs = {"actor": "test-user", "source": "unit-test", "action": "created"}
                kwargs[field] = value
                with self.assertRaisesRegex(VaultError, rf"{field} must be a non-empty string"):
                    append_event(self.vault, **kwargs, details={})

    def test_verify_rejects_non_string_and_blank_text_fields_even_with_valid_hash(self):
        for field, value in (("actor", None), ("source", 7), ("action", "   ")):
            with self.subTest(field=field, value=value):
                vault = self.root / f"{field}.jsonl"
                append_event(vault, actor="test-user", source="unit-test",
                             action="created", details={})
                event = json.loads(vault.read_text(encoding="utf-8").splitlines()[0])
                event[field] = value
                event["event_hash"] = event_digest(event)
                vault.write_text(json.dumps(event) + "\n", encoding="utf-8")
                with self.assertRaisesRegex(VaultError, rf"{field} must be a non-empty string"):
                    verify_vault(vault)

if __name__ == "__main__":
    unittest.main()
