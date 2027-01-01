"""Offline roster selection, import checks, and the two different examples."""

import contextlib
import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hbr import workbench
from hbr.__main__ import EXAMPLES, parser, run
from hbr.account import review_account
from hbr.files import load, pretty, write


class PublishedInputs(unittest.TestCase):
    def test_starter_is_the_full_game_snapshot(self):
        data = load(EXAMPLES / "account.json")
        self.assertEqual(
            set(data),
            {"styles", "characters", "skill_state", "orb_activation", "squad_sync", "equipment"},
        )
        self.assertEqual(len(data["characters"]), 61)
        self.assertEqual(len(data["styles"]), 374)
        self.assertEqual(sum(s["owned"] for s in data["styles"].values()), 367)
        self.assertEqual(len(data["orb_activation"]), 1159)
        self.assertEqual(sum(map(len, data["equipment"].values())), 466)
        self.assertEqual(sum(review_account(data).values()), 535)
        self.assertTrue(any(s.get("latent_nodes") for s in data["styles"].values()))
        self.assertTrue(any(row.get("options") for row in data["equipment"]["ring"]))

    def test_demo_remains_separate(self):
        demo = load(EXAMPLES / "demo-account.json")
        self.assertEqual(len(demo["styles"]), 6)
        self.assertFalse(demo["styles"].keys() & load(EXAMPLES / "account.json")["styles"].keys())
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "demo"
            run(parser().parse_args(["demo", "--out", str(dest)]))
            self.assertEqual((dest / "axis.html").read_bytes(), (EXAMPLES / "preview.html").read_bytes())

    def test_editor_requires_one_explicit_origin(self):
        for args in ([], ["--blank", "--starter"], ["--starter", "--account", "anything"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parser().parse_args(["workbench", "--data", "db", "--out", "page.html", *args])


class LocalRoster(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.project = Path(root.name).resolve()
        self.examples = self.project / "examples"
        self.local = self.project / "local"
        self.data = self.local / "jp"
        self.src = self.examples / "account.json"
        self.card = dict(
            label="Hero01", chara_label="Hero", team="Demo", name="Hero", tier="SS", skills=[]
        )
        self.save = dict(
            styles={"Hero01": {"owned": True, "breakthrough": 1}},
            characters={"Hero": {"level": 130}},
            equipment={
                "earring": [
                    {"item_id": "Acc.EarringDemo", "quantity": 1, "rolls": [0]},
                    {"item_id": "Acc.EarringDemo", "quantity": 0, "rolls": [0]},
                ],
                "module": [{"item_id": "Chip", "quantity": 3}],
            },
            skill_state={"Hero|master": True, "Hero01|slots": 3},
            squad_sync={"Demo": 1},
            orb_activation={"Hero|Acc.OrbDemo": True},
        )
        write(self.project / "index.html", (EXAMPLES.parent / "index.html").read_bytes())
        write(self.src, pretty(self.save))
        write(self.data / "styles.json", pretty([self.card]))
        option = dict(type="PassiveSkill", skill={"desc": "Example", "extra": "not needed"})
        write(self.data / "accessories.json", pretty([
            dict(label="Acc.EarringDemo", name="Test", rng_eff=[[option]]),
            dict(label="Acc.OrbDemo", name="Orb"),
        ]))
        write(self.data / "chips.json", pretty([dict(label="Chip")]))
        for target, value in [
            ("hbr.workbench.PROJECT", self.project), ("hbr.__main__.EXAMPLES", self.examples)
        ]:
            handle = patch(target, value)
            handle.start()
            self.addCleanup(handle.stop)

    def editor(self, *flags):
        out = self.local / "start.html"
        report = run(parser().parse_args([
            "workbench", "--data", str(self.data), "--out", str(out), *flags,
        ]))
        html = out.read_text(encoding="utf-8")
        state = json.loads(html.split('id="initial">')[1].split("</script>")[0])
        self.assertEqual(state["mode"], report["mode"])
        self.assertEqual(load(self.src), self.save)
        return state

    def test_starter_includes_inventory_and_visible_roll_labels_only(self):
        state = self.editor("--starter")
        self.assertEqual(state["mode"], "starter")
        self.assertEqual(state["account"], self.save)
        choice = state["tables"]["accessories"][0]["rng_eff"][0][0]
        self.assertEqual(choice["skill"], {"desc": "Example"})
        with self.assertRaises(FileExistsError):
            self.editor("--blank")

    def test_blank_does_not_read_or_copy_example(self):
        self.src.unlink()
        out = self.local / "blank.html"
        workbench.workbench(self.data, None, out)
        state = json.loads(out.read_text(encoding="utf-8").split('id="initial">')[1].split("</script>")[0])
        self.assertEqual(state["mode"], "blank")
        self.assertEqual(state["account"], {"styles": {}})

    def test_existing_save_never_inherits_omitted_sections(self):
        path = self.local / "mine.json"
        mine = {"styles": {"Hero01": {"owned": False}}}
        write(path, pretty(mine))
        state = self.editor("--account", str(path))
        self.assertEqual(state["mode"], "personal")
        self.assertEqual(state["account"], mine)
        self.assertEqual(load(path), mine)

    def test_example_symlink_is_not_loaded(self):
        self.src.rename(self.local / "private.json")
        self.src.symlink_to(self.local / "private.json")
        with self.assertRaises(ValueError):
            self.editor("--starter")
        self.assertFalse((self.local / "start.html").exists())

    def test_summary_matches_copy_ignoring_format_but_respects_item_order(self):
        file = self.local / "copy.json"
        write(file, json.dumps(self.save, sort_keys=True))
        report = run(parser().parse_args([
            "check-account", "--account", str(file), "--data", str(self.data),
        ]))
        self.assertTrue(report["matches_example"])
        self.assertEqual(report["characters_owned"], 1)
        self.assertEqual(report["equipment_rows"], 3)
        self.assertEqual(report["equipment_minimum"], 4)
        self.assertEqual(report["orb_skills_learned"], 1)
        self.assertNotIn("Hero", pretty(report))
        self.assertNotIn("Acc.", pretty(report))
        changed = load(file)
        changed["equipment"]["earring"].reverse()
        other = self.local / "other.json"
        write(other, pretty(changed))
        self.assertFalse(workbench.check_account(self.data, other)["matches_example"])

    def test_unknown_rolls_are_distinct_from_invalid_rolls(self):
        account = copy.deepcopy(self.save)
        account["equipment"]["earring"][0].pop("rolls")
        file = self.local / "unknown.json"
        write(file, pretty(account))
        self.assertEqual(workbench.check_account(self.data, file)["items_missing_rolls"], 1)

    def test_missing_ids_bad_rolls_and_wrong_item_type_stop_validation(self):
        for n, changes in enumerate([
            {"characters": {"Missing": {}}},
            {"skill_state": {"Hero|slots": 2}},
            {"skill_state": {"Hero01|master": True}},
            {"orb_activation": {"Hero|Unknown": True}},
            {"squad_sync": {"Other": 2}},
            {"equipment": {"earring": [{"item_id": "Acc.EarringDemo", "quantity": 1, "rolls": [4]}]}},
            {"equipment": {"earring": [{"item_id": "Acc.EarringDemo@9", "quantity": 1}]}},
            {"equipment": {"ring": [{"item_id": "Acc.EarringDemo", "quantity": 1}]}},
            {"equipment": {"ring": [{"item_id": "Missing", "quantity": 1}]}},
        ]):
            file = self.local / f"invalid-{n}.json"
            write(file, pretty({**self.save, **changes}))
            with self.subTest(n=n), self.assertRaises(ValueError):
                workbench.check_account(self.data, file)
