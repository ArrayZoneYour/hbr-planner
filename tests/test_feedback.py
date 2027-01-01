"""Issue diagnostics and explicit, independent private inventory bundles."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
import warnings
import zipfile
from pathlib import Path
from unittest.mock import patch

from hbr import feedback
from hbr.__main__ import main, parser
from hbr.files import digest, load, pretty

DATE = "2027-01-01T14:00+09:00"


class Feedback(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.data = self.root / "db"
        self.data.mkdir()
        self.account = self.root / "do-not-include-original-name.json"
        self.save = {
            "styles": {"CardA": {"owned": True, "breakthrough": 0}},
            "characters": {"Hero": {"level": 2}},
            "skill_state": {"Hero|master": False},
        }
        self.account.write_text(pretty(self.save), encoding="utf-8")
        cards = [dict(label="CardA", chara_label="Hero", tier="SS", team="Group", skills=[])]
        (self.data / "styles.json").write_text(pretty(cards), encoding="utf-8")
        (self.data / "private-notes.json").write_text("DO_NOT_SEND", encoding="utf-8")
        self.params = [
            "--data", str(self.data), "--account", str(self.account),
            "--task", "solve-ex", "--client", "plugin",
            "--event", "108", "--at", DATE, "--rule", "D", "--target", "1800000",
            "--exit-code", "2",
        ]
        self.zip = self.root / "package" / "private.zip"
        self.out = self.root / "copy"

    def call(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["hbr", *map(str, args)]), patch("socket.socket") as net:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = main()
            net.assert_not_called()
        output = json.loads(stdout.getvalue()) if stdout.getvalue() else {}
        self.assertNotIn(str(self.account), stdout.getvalue())
        return code, output, stderr.getvalue()

    def send(self, folder="package"):
        return self.call(
            "feedback", *self.params, "--include-account", "--out", self.root / folder,
        )

    def receive(self, archive=None):
        return self.call(
            "check-feedback", archive or self.zip, "--data", self.data, "--out", self.out,
        )

    def test_source_list_covers_runtime(self):
        folder = feedback.PROJECT
        runtime = {
            "hbr/" + f.name for f in (folder / "hbr").iterdir()
            if f.suffix in (".py", ".css", ".js")
        }
        self.assertEqual(runtime, {p for p in feedback.FILES if p.startswith("hbr/")})
        self.assertEqual(len(feedback.version()), 64)

    def test_public_report_is_minimal_and_unchanged_by_private_opt_in(self):
        out = self.root / "public"
        code, result, err = self.call("feedback", *self.params, "--out", out)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(result["inventory"], "valid")
        self.assertIsNone(result["private_bundle"])
        self.assertEqual(list(out.iterdir()), [out / "issue.md"])
        self.assertEqual(self.send()[0], 0)
        issue = (out / "issue.md").read_text(encoding="utf-8")
        self.assertEqual(issue, (self.zip.parent / "issue.md").read_text(encoding="utf-8"))
        for omitted in (str(self.root), self.account.name, "CardA", "Hero", "DO_NOT_SEND",
                        "private-notes", digest(self.account.read_bytes())):
            self.assertNotIn(omitted, issue)
        self.assertIn('"exit_code": 2', issue)
        self.assertIn('"client": "plugin"', issue)

    def test_explicit_roundtrip_uses_two_known_files_and_preserves_order(self):
        self.save["squad_sync"] = {"Group": 1}
        original = json.dumps(self.save).encode()
        self.account.write_bytes(original)
        self.assertEqual(self.send()[0], 0)
        with zipfile.ZipFile(self.zip) as z:
            self.assertEqual(z.namelist(), ["report.json", "account.json"])
            self.assertEqual(z.read("account.json"), pretty(self.save).encode())
            manifest = json.loads(z.read("report.json"))
            self.assertEqual(manifest["inputs"]["at"], DATE)
            self.assertEqual(set(manifest["tables"]), {"styles"})
        self.assertEqual(self.account.read_bytes(), original)
        self.assertEqual(self.send("repeat")[0], 0)
        self.assertEqual(self.zip.read_bytes(), (self.root / "repeat/private.zip").read_bytes())
        self.assertEqual(self.call("check-feedback", self.zip, "--data", self.data)[0], 0)
        self.assertFalse(self.out.exists())
        code, result, _ = self.receive()
        self.assertEqual(code, 0)
        self.assertTrue(result["matches"])
        self.assertFalse(result["matches_example"])
        self.assertEqual(load(self.out / "account.json"), self.save)
        self.assertEqual(self.receive()[0], 2)
        self.assertEqual(self.send()[0], 2)
        self.assertEqual(load(self.out / "account.json"), self.save)

    def test_issue_still_works_before_account_setup(self):
        code, info, _ = self.call("feedback", "--out", self.root / "issue")
        self.assertEqual((code, info["inventory"]), (0, "omitted"))
        self.assertEqual(
            self.call("feedback", "--include-account", "--out", self.root / "bad")[0], 2,
        )
        self.assertFalse((self.root / "bad").exists())

    def test_unreadable_or_unrecognized_data_never_exports(self):
        cases = [
            ('{"styles":{},"styles":{},"DO_NOT_SEND":5}', "parse"),
            (pretty(dict(self.save, note="DO_NOT_SEND")), "schema"),
            (pretty(dict(self.save, orb_activation={"Hero|DO_NOT_SEND": True})), "tables"),
            (pretty(dict(self.save, characters={"DO_NOT_SEND": {}})), "tables"),
            (pretty(dict(self.save, equipment={"ring": [
                dict(item_id="Test", quantity=0, rolls={}),
            ]})), "schema"),
            (pretty(dict(self.save, styles={"DO_NOT_SEND": {"owned": True}})), "tables"),
        ]
        for index, (raw, expected) in enumerate(cases):
            self.account.write_text(raw, encoding="utf-8")
            key = "case" + str(index)
            code, info, err = self.send(key)
            self.assertEqual((code, info["inventory"]), (2, expected))
            self.assertFalse((self.root / key / "private.zip").exists())
            issue = (self.root / key / "issue.md").read_text(encoding="utf-8")
            self.assertNotIn("DO_NOT_SEND", str(info) + issue + err)
        self.account.unlink()
        self.assertEqual(self.send()[1]["inventory"], "unreadable")

    def test_exact_explicit_opt_in_only(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            parser().parse_args(["feedback", "--out", "test", "--include"])
        for option, value in [("--at", DATE + "private"), ("--rule", "unknown"), ("--event", "0")]:
            key = self.root / option
            self.assertEqual(self.call("feedback", *self.params, option, value, "--out", key)[0], 2)
            self.assertFalse(key.exists())

    def test_mismatched_tool_or_table_never_extracts(self):
        self.assertEqual(self.send()[0], 0)
        with patch("hbr.feedback.version", return_value="a" * 64):
            code, info, _ = self.receive()
            self.assertEqual((code, info["code_matches"]), (2, False))
            self.assertFalse(self.out.exists())
        (self.data / "skills.json").write_text("[]", encoding="utf-8")
        code, info, _ = self.receive()
        self.assertEqual((code, info["different_tables"]), (2, ["skills"]))
        self.assertFalse(self.out.exists())

    def test_malformed_or_extra_files_never_extract(self):
        self.assertEqual(self.send()[0], 0)
        with zipfile.ZipFile(self.zip) as z:
            meta = z.read("report.json")
            save = z.read("account.json")
        for name, data in [("../other", save), ("more", b""), ("report.json", b"{}")]:
            with zipfile.ZipFile(self.zip, "w") as z:
                z.writestr("report.json", meta)
                z.writestr("account.json", save)
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", UserWarning)
                    z.writestr(name, data)
            self.assertEqual(self.receive()[0], 2)
            self.assertFalse(self.out.exists())
            self.assertFalse((self.root / "other").exists())
        for b in [b"bad archive", b"PK", bytes(1024)]:
            self.zip.write_bytes(b)
            self.assertEqual(self.receive()[0], 2)

    def test_even_a_repacked_file_needs_known_ids_and_fixed_metadata(self):
        self.assertEqual(self.send()[0], 0)
        report, _, raw = feedback.unpack(self.zip.read_bytes())
        changed = pretty(dict(self.save, characters={"DO_NOT_SEND": {}})).encode()
        self.zip.write_bytes(feedback.bundle(report, changed))
        code, _, err = self.receive()
        self.assertEqual(code, 2)
        self.assertNotIn("DO_NOT_SEND", err)
        report["inputs"]["at"] = "DO_NOT_SEND"
        self.zip.write_bytes(feedback.bundle(report, raw))
        code, _, err = self.receive()
        self.assertEqual(code, 2)
        self.assertNotIn("DO_NOT_SEND", err)
        self.assertFalse(self.out.exists())

    def test_large_inputs_and_damaged_zip_stay_out_of_replay(self):
        self.assertEqual(self.send()[0], 0)
        archive = self.zip.read_bytes()
        for raw in (
            archive + b"trailing", archive[:-2], archive.replace(b"CardA", b"CardB"),
            bytes(feedback.MAX_SAVE + feedback.MAX_META + 1025),
        ):
            self.zip.write_bytes(raw)
            self.assertEqual(self.receive()[0], 2)
            self.assertFalse(self.out.exists())
        self.account.write_bytes(b" " * (feedback.MAX_SAVE + 1))
        code, info, _ = self.send("large")
        self.assertEqual((code, info["inventory"]), (2, "unreadable"))
        self.assertEqual({f.name for f in (self.root / "large").iterdir()}, {"issue.md"})

    def test_unreadable_table_and_misplaced_account_do_not_disclose_save_digest(self):
        table = self.data / "skills.json"
        table.mkdir()
        code, info, _ = self.send("directory")
        self.assertEqual((code, info["inventory"]), (2, "tables"))
        self.assertFalse((self.root / "directory/private.zip").exists())
        table.rmdir()
        self.account.rename(table)
        out = self.root / "misplaced"
        code, info, _ = self.call(
            "feedback", "--data", self.data, "--account", table, "--include-account", "--out", out,
        )
        self.assertEqual((code, info["inventory"]), (2, "tables"))
        self.assertNotIn(digest(table.read_bytes()), (out / "issue.md").read_text(encoding="utf-8"))
        self.assertFalse((out / "private.zip").exists())

    def test_public_inventory_state_is_independent_of_original_file_format(self):
        self.account.write_bytes(b"\xef\xbb\xbf" + json.dumps(self.save).encode())
        self.assertEqual(self.send()[0], 0)
        self.assertEqual(self.receive()[0], 0)
        self.assertEqual((self.out / "account.json").read_bytes(), pretty(self.save).encode())
        public = self.zip.with_name("issue.md").read_text(encoding="utf-8")
        info = json.loads(public.split("```json\n")[1].split("```")[0])
        self.assertEqual(
            set(info), {"format", "python", "code", "platform", "inputs", "tables", "inventory"},
        )
        self.assertEqual(info["format"], "hbr-feedback-v1")
        self.assertEqual(info["inventory"], "valid")
        self.assertEqual(info["inputs"]["target"], 1800000)
        self.assertEqual(public.count("<details>"), public.count("</details>"))

    def test_receiving_invalid_fields_never_prints_payload(self):
        self.assertEqual(self.send()[0], 0)
        report, _, raw = feedback.unpack(self.zip.read_bytes())
        for fields in (
            {"inputs": dict(report["inputs"], exit_code=True)},
            {"inputs": dict(report["inputs"], no_break="DO_NOT_SEND")},
            {"inputs": dict(report["inputs"], extra="DO_NOT_SEND")},
            {"tables": {"unknown": "DO_NOT_SEND"}},
            {"tables": {"styles": None}},
            {"platform": "DO_NOT_SEND"},
            {"code": "DO_NOT_SEND"},
            {"path": "DO_NOT_SEND"},
        ):
            self.zip.write_bytes(feedback.bundle(dict(report, **fields), raw))
            code, info, err = self.receive()
            self.assertEqual((code, info), (2, {}))
            self.assertNotIn("DO_NOT_SEND", err)
            self.assertFalse(self.out.exists())

    def test_normal_mode_parameters_are_local_and_no_task_runs(self):
        out = self.root / "score"
        with patch("hbr.__main__.calculator") as calc:
            code, info, _ = self.call(
                "feedback", "--task", "score", "--client", "cli", "--rule", "none",
                "--mode", "normal", "--turn", 10, "--damage", 123456, "--no-break", "--out", out,
            )
            calc.assert_not_called()
        self.assertEqual((code, info["inventory"]), (0, "omitted"))
        public = (out / "issue.md").read_text(encoding="utf-8")
        for field in ('"no_break": true', '"damage": 123456', '"turn": 10', '"mode": "normal"'):
            self.assertIn(field, public)
