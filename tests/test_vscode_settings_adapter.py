import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from vanguard.app_adapters import VSCodeSettingsAdapter
from vanguard.app_transactions import AppTransactionJournal


class AdapterBehaviorTests(unittest.TestCase):
    def make_profile(self, root):
        user = root / "User"
        user.mkdir()
        settings = user / "settings.json"
        settings.write_text('{"editor.tabSize":2,"editor.detectIndentation":false}\n', encoding="utf-8")
        return settings, VSCodeSettingsAdapter(root)

    def test_journal_apply_and_rollback_preserve_other_values(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            settings, adapter = self.make_profile(root)
            journal = AppTransactionJournal(root / "journal.json")
            target = "User/settings.json"
            applied = journal.apply(operation_id="tab-1", adapter=adapter, target=target, value=4)
            self.assertEqual((applied["status"], adapter.read(target)), ("applied", 4))
            rolled_back = journal.rollback(operation_id="tab-1", adapter=adapter, target=target)
            self.assertEqual((rolled_back["status"], adapter.read(target)), ("rolled_back", 2))
            values = json.loads(settings.read_text(encoding="utf-8"))
            self.assertIs(values["editor.detectIndentation"], False)

    def test_apply_preserves_an_unrelated_value_changed_after_plan(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            settings, adapter = self.make_profile(root)
            journal = AppTransactionJournal(root / "journal.json")
            target = "User/settings.json"
            journal.plan(operation_id="tab-2a", adapter=adapter, target=target, value=4)
            values = json.loads(settings.read_text(encoding="utf-8"))
            values["editor.detectIndentation"] = True
            settings.write_text(json.dumps(values), encoding="utf-8")

            result = journal.apply(operation_id="tab-2a", adapter=adapter, target=target, value=4)
            self.assertEqual(result["status"], "applied")
            saved = json.loads(settings.read_text(encoding="utf-8"))
            self.assertEqual(saved["editor.tabSize"], 4)
            self.assertIs(saved["editor.detectIndentation"], True)

    def test_rollback_does_not_overwrite_external_tab_size(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            settings, adapter = self.make_profile(root)
            journal = AppTransactionJournal(root / "journal.json")
            target = "User/settings.json"
            journal.apply(operation_id="tab-3", adapter=adapter, target=target, value=4)
            value = json.loads(settings.read_text(encoding="utf-8"))
            value["editor.tabSize"] = 8
            settings.write_text(json.dumps(value), encoding="utf-8")
            result = journal.rollback(operation_id="tab-3", adapter=adapter, target=target)
            self.assertEqual(result["status"], "conflict")
            self.assertEqual(adapter.read(target), 8)

    def test_rejects_outside_main_profile_and_jsonc_targets(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            settings, adapter = self.make_profile(root)
            outside = root.parent / "outside-settings.json"
            main_profile = Path(os.environ.get("APPDATA", temporary)) / "Code" / "User" / "settings.json"
            with self.assertRaises(ValueError):
                adapter.read(outside)
            with self.assertRaises(ValueError):
                adapter.read(main_profile)
            settings.write_text('{"editor.tabSize":2, // comment\n}', encoding="utf-8")
            with self.assertRaises(ValueError):
                adapter.read(settings)

    def test_rejects_invalid_tab_size_values(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            _, adapter = self.make_profile(root)
            for value in (0, 9, True, 4.0, "4"):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    adapter.write("User/settings.json", value, expected=2)

    def test_rejects_symlink_alias_and_symlinked_user_directory(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            settings, adapter = self.make_profile(root)
            alias = root / "settings-alias.json"
            try:
                os.symlink(settings, alias)
            except OSError as error:
                self.skipTest(f"symlink creation unavailable: {error}")
            with self.assertRaises(ValueError):
                adapter.read(alias)

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            settings, adapter = self.make_profile(root)
            values = settings.read_text(encoding="utf-8")
            settings.unlink()
            (root / "User").rmdir()
            real_user = root / "real-user"
            real_user.mkdir()
            (real_user / "settings.json").write_text(values, encoding="utf-8")
            try:
                os.symlink(real_user, root / "User", target_is_directory=True)
            except OSError as error:
                self.skipTest(f"directory symlink creation unavailable: {error}")
            with self.assertRaises(ValueError):
                adapter.read(root / "User" / "settings.json")


if __name__ == "__main__":
    unittest.main()