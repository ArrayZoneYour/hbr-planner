"""Small invented rosters. No assets, network, or bundled answers."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from hbr.__main__ import main
from hbr.catalog import Catalog
from hbr.ex import MissingSimulationTables, NoRoute, Problem
from hbr.ex_candidates import propose
from hbr.files import load, pretty
from hbr.score import calculator, encounter

AT = "2027-01-01T03:00+09:00"
WHEN = dict(in_date="2026-12-31T00:00+09:00", out_date="2027-01-03T00:00+09:00")


class Teams(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = root = Path(folder.name)
        self.src = root / "db"
        self.src.mkdir()
        self.out = root / "answer"
        self.account = root / "inventory.json"
        self.save = dict(styles={})
        self.cards = []
        self.skills = []
        self.battle = dict(b=["foe"], bn=[{"r": [["Ice", -100], ["Fire", 50]]}])
        self.section = dict(
            **WHEN,
            battle=self.battle,
            highscore=[dict(loop=0, score=500)],
            rules=[dict(**WHEN, type="LimitTurnCount", arg=6, grade=20)],
            score_calc=dict(
                csb=100, db=0, tmdc=1, dbnc=10000, rtl=[5, 7], tsbl=[20000, 10000]
            ),
        )
        self.event = dict(**WHEN, label="scoreAttack1", ex=self.section)
        for i in range(6):
            self.add(i)

    def add(self, number, element="Ice", owner=None, **flags):
        sid = "Card" + str(number)
        sk = "Skill" + str(number)
        actor = owner or "Hero" + str(number)
        part = dict(
            skill_type="AttackSkill", target_type="Single", type="Stab",
            elements=[element], power=[100, 200],
        )
        row = dict(
            label=sk, id=number, name=sk, target_type="Single", consume_type="Sp",
            sp_cost=4, hit_count=1, use_count=[4], parts=[part], is_restricted=True,
        )
        row.update(flags)
        self.cards.append(dict(
            label=sid, name=sid, tier="SS", role="Attacker", elements=[element], team="Squad",
            chara_label=actor, chara=actor, skills=[dict(label=sk, id=number)],
        ))
        self.skills.append(row)
        self.save["styles"][sid] = dict(owned=True, breakthrough=1)
        return row

    def fixtures(self):
        for key, value in [("event", self.event), ("styles", self.cards), ("skills", self.skills)]:
            (self.src / (key + ".json")).write_text(pretty(value), encoding="utf-8")
        self.account.write_text(pretty(self.save), encoding="utf-8")
        return Catalog(self.src)

    def plan(self):
        return propose(self.fixtures(), self.save, 1, AT, "A")

    def call(self, *extra):
        args = [
            "hbr", "solve-ex", "--account", str(self.account), "--data", str(self.src),
            "--event", "1", "--at", AT, "--out", str(self.out), *extra,
        ]
        self.fixtures()
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", args), contextlib.redirect_stderr(stderr):
            with contextlib.redirect_stdout(stdout):
                code = main()
        return code, stdout.getvalue(), stderr.getvalue()

    def test_original_cli_leaves_candidates_without_claiming_a_score(self):
        code, raw, err = self.call("--rule", "A")
        self.assertEqual(code, 2)
        self.assertIn("候选", err)
        self.assertNotIn("暗", err)
        self.assertIsNone(json.loads(raw)["meets_target"])
        self.assertEqual({p.name for p in self.out.iterdir()}, {"teams.txt", "candidates.json"})
        result = load(self.out / "candidates.json")
        self.assertFalse(result["verified"])
        self.assertEqual(result["teams"][0]["focus"], "Ice")
        self.assertTrue(result["teams"][0]["same_element"])
        self.assertEqual(len(result["teams"][0]["members"]), 6)
        self.assertEqual(self.call("--teams-only")[0], 2)
        self.assertEqual(load(self.out / "candidates.json"), result)

    def test_only_teams_can_succeed_without_damage_or_equipment_tables(self):
        code, raw, err = self.call("--teams-only")
        self.assertEqual((code, err), (0, ""))
        self.assertFalse(json.loads(raw)["simulated"])
        self.assertEqual(load(self.out / "candidates.json")["rule"], "none")

    def test_one_missing_element_still_permits_mixed_support(self):
        self.cards[1]["elements"] = []
        self.skills[1]["parts"] = [dict(
            skill_type="AttackUp", target_type="AllyAll", elements=[],
        )]
        q = self.plan()
        first = q["teams"][0]
        self.assertFalse(first["same_element"])
        self.assertEqual(first["focus"], "Ice")
        self.assertEqual(first["members"][1]["style"], "Card1")
        self.assertNotIn("Fire", [v["focus"] for v in q["teams"]])

    def supported(self):
        self.battle["bn"] = [{"r": [["Ice", -100], ["Dark", -100]]}]
        self.section["rules"][0].update(type="RefParamUp")
        for c in self.cards:
            c.update(tier="SSR", elements=["Dark"])
        self.skills[1]["parts"].append(dict(
            skill_type="BIYamawakiServant", target_type="AllySingle",
        ))

    def test_supported_model_still_runs_after_general_selection(self):
        self.supported()
        db = self.fixtures()
        report = propose(db, self.save, 1, AT)
        self.assertTrue(Problem.applicable(db, self.save, report))
        self.assertIn("Ice", [team["focus"] for team in report["teams"]])

        def init(problem, *args):
            problem.bind = dict(tables=report["tables"])

        with patch.object(Problem, "__init__", init), patch.object(Problem, "solve") as simulate:
            simulate.side_effect = NoRoute("test")
            code, raw, _ = self.call()
            simulate.assert_called_once()
            self.assertEqual(code, 2)
            self.assertFalse(json.loads(raw)["simulated"])
        self.save["styles"]["Card0"]["breakthrough"] = None
        self.assertFalse(Problem.applicable(db, self.save, report))

    def test_no_assumed_weakness_on_second_foe(self):
        self.battle["b"].append("second")
        self.battle["bn"].append({"r": [["Stab", -100], ["Ice", 25]]})
        q = self.plan()
        self.assertEqual(q["weaknesses"], [{"Ice": -100}, {"Stab": -100}])
        self.assertEqual([v["focus"] for v in q["teams"]], ["Ice", "Stab", None])

    def test_without_a_weakness_free_selection_is_still_available(self):
        self.battle["bn"] = [{"r": []}]
        self.assertEqual([team["focus"] for team in self.plan()["teams"]], [None])

    def test_a_second_style_is_not_a_seventh_person(self):
        self.add(9, owner="Hero1")
        self.save["styles"]["Card0"]["breakthrough"] = None
        with self.assertRaisesRegex(ValueError, "5 名不同角色"):
            self.plan()
        self.save["styles"]["Card0"].update(owned=False, breakthrough=4)
        with self.assertRaisesRegex(ValueError, "5 名不同角色"):
            self.plan()

    def test_carry_only_confirmed_transferable_root_skills(self):
        self.save["skill_state"] = {"Card0|slots": 1}
        other = self.add(7, owner="Hero0")
        other["parts"] = [dict(skill_type="HealDp", target_type="AllyAll", elements=[])]
        self.skills[0]["parts"][0]["power"] = [800, 800]

        def skills():
            team = self.plan()["teams"][0]["members"]
            self.assertEqual(len({member["character"] for member in team}), 6)
            self.assertEqual(team[0]["style"], "Card0")
            return [s["source"] for s in team[0]["skills"]]

        self.assertEqual(skills(), ["Card0"])
        self.save["skill_state"]["Card0|slots"] = 2
        self.assertEqual(skills(), ["Card0"])
        other["is_restricted"] = False
        self.assertEqual(skills(), ["Card0", "Card7"])
        self.save["styles"]["Card7"]["owned"] = False
        self.assertEqual(skills(), ["Card0"])

    def test_conditional_internal_or_self_inflicted_effects_are_not_assumed(self):
        row = self.skills[1]
        for key in ("is_strval", "passive", "cond", "overwrite_cond", "card_form", "iuc_cond"):
            with self.subTest(field=key):
                row[key] = True
                self.assertEqual(self.plan()["teams"], [])
                del row[key]
        row["parts"] = [dict(skill_type="DefenseDown", target_type="Self")]
        self.assertEqual(self.plan()["teams"], [])
        row["parts"][0].update(target_type="Single", target_condition="test")
        self.assertEqual(self.plan()["teams"], [])
        row["parts"][0].update(target_condition="", skill_type="SkillCondition")
        self.assertEqual(self.call("--teams-only")[0], 2)

    def test_score_thresholds_use_the_selected_rule_and_are_minimal(self):
        q = self.plan()
        points = encounter(self.event, "ex", AT)
        self.assertEqual([r["through_turn"] for r in q["thresholds"]], [5, 6])
        for r in q["thresholds"]:
            d = r["required_damage"]
            calc = calculator(points, r["through_turn"], "A")
            self.assertGreaterEqual(calc.evaluate(d)["score"], q["target"])
            self.assertLess(calc.evaluate(d - 1)["score"], q["target"])

    def test_bad_arguments_do_not_fall_back_to_another_rule_or_save(self):
        for args in (["--width", "0"], ["--optimize", "--teams-only"], ["--rule", "D"]):
            self.assertEqual(self.call(*args)[0], 2)
            self.assertFalse(self.out.exists())
        self.save["styles"]["unknown"] = dict(owned=True)
        self.assertEqual(self.call("--teams-only")[0], 2)
        self.assertFalse(self.out.exists())

    def test_missing_simulation_files_keep_same_candidates_and_list_all_shortages(self):
        self.supported()
        expected = self.plan()
        code, raw, err = self.call("--rule", "A", "--optimize")
        self.assertEqual(code, 2)
        result = json.loads(raw)
        self.assertFalse(result["simulated"])
        self.assertIsNone(result["meets_target"])
        self.assertEqual(set(result["missing_tables"]), {
            "accessories.json", "boosters.json", "chips.json", "characters.json",
            "support_skills.json", "battle_config.json", "define_values.json", "foe.json",
        })
        for name in result["missing_tables"]:
            self.assertIn(name, err)
        self.assertEqual({p.name for p in self.out.iterdir()}, {"teams.txt", "candidates.json"})
        self.assertEqual(load(self.out / "candidates.json"), expected)
        self.assertNotIn("proposal", result)

    def test_only_missing_enemy_table_can_preserve_results(self):
        self.supported()
        for name in (
            "accessories", "boosters", "chips", "characters", "support_skills",
            "battle_config", "define_values",
        ):
            (self.src / (name + ".json")).write_text("[]", encoding="utf-8")
        code, raw, _ = self.call()
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(raw)["missing_tables"], ["foe.json"])

    def test_missing_data_cannot_hide_other_path_errors_or_an_invalid_enemy_label(self):
        self.supported()
        (self.src / "chips.json").mkdir()
        code, raw, err = self.call()
        self.assertEqual((code, raw), (2, ""))
        self.assertIn("chips.json", err)
        self.assertFalse(self.out.exists())
        (self.src / "chips.json").rmdir()
        self.battle["b"] = ["../private"]
        self.assertEqual(self.call()[0:2], (2, ""))
        self.assertFalse(self.out.exists())

    def test_read_and_integrity_failures_never_become_candidates(self):
        self.supported()
        for exc in (ValueError("bad table"), PermissionError("read error")):
            with patch.object(Problem, "__init__", side_effect=exc):
                self.assertEqual(self.call()[0:2], (2, ""))
                self.assertFalse(self.out.exists())

        def changed(problem, catalog, *args):
            catalog.hashes["event"] = "other"
            raise MissingSimulationTables(["foe.json"])

        with patch.object(Problem, "__init__", changed):
            code, raw, err = self.call()
            self.assertEqual((code, raw), (2, ""))
            self.assertIn("资料发生变化", err)
            self.assertFalse(self.out.exists())

    def test_verify_does_not_fall_back_to_candidates(self):
        self.supported()
        self.fixtures()
        args = [
            "hbr", "verify-ex", "unused.json", "--account", str(self.account),
            "--data", str(self.src), "--event", "1", "--at", AT, "--out", str(self.out),
        ]
        err = io.StringIO()
        with patch.object(sys, "argv", args), contextlib.redirect_stderr(err):
            with contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(main(), 2)
        self.assertIn("foe.json", err.getvalue())
        self.assertEqual(stdout.getvalue(), "")
        self.assertFalse(self.out.exists())

    def test_event_fallback_change_between_selection_and_simulation_is_rejected(self):
        self.supported()
        event = Catalog.event

        def switch(db, edition):
            result = event(db, edition)
            (self.src / "score_attack.json").write_text(pretty([result]), encoding="utf-8")
            return result

        with patch.object(Catalog, "event", switch):
            code, raw, err = self.call()
        self.assertEqual((code, raw), (2, ""))
        self.assertIn("资料发生变化", err)
        self.assertFalse(self.out.exists())
