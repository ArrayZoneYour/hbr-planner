"""Tiny synthetic JP fixtures, not a bundled game database."""

import copy
import tempfile
import unittest
from pathlib import Path

from hbr.catalog import Catalog, prepare, skill_index
from hbr.fetch import TABLES, fetch
from hbr.files import load, pretty
from hbr.mechanics import buff, incoming, skill_power
from hbr.panel import (
    derived_panel,
    ensure_stock,
    equipment_from_catalog,
    support_contribution,
    title_bonus,
    white_panel,
)
from hbr.replay import replay
from hbr.score import calculator, encounter, find_event
from hbr.teams import shortlist, squad_missions

DAY = "2026-12-26T09:00:00+09:00"
NIGHT = "2027-01-01T11:00:00+09:00"
END = "2027-01-08T11:00:00+09:00"
EARLY = "2027-01-01T10:59:59+09:00"
FIGHT = dict(d=40, b=["Training"], ds=700000, nbb=150000, db=8708709, dbnc=1, tl=30)
NORMAL = dict(calc_ver=2, btcfr=10, max_tr=13000, btr=12000, min_tr=10000, tmdc=0.029)
EX = dict(rtl=[5, 8, 30], tsbl=[20000, 19700, 13500], csb=120000, db=1309309309, dbnc=10000, tmdc=1)
EX_FIGHT = dict(
    b=["Training"], od=dict(no_stock=False, per_hit=[25] * 5, per_status=[1200] * 5, per_hit_taken=None)
)


def fixture():
    first = dict(name="one", in_date=DAY, out_date=EARLY, type="Other", grade=35)
    second = dict(name="two", in_date=NIGHT, out_date=END, type="LimitTurnCount", grade=35, arg=8)
    plain = dict(
        label="scoreAttack9",
        in_date=DAY,
        out_date=END,
        battles=[FIGHT],
        rules=[first, second],
        bonus=[],
        highscore=[{"loop": 1, "score": 200}, {"loop": 0, "score": 150}],
        score_calc=NORMAL,
    )
    plain["ex"] = dict(
        in_date=DAY,
        out_date=END,
        battle=EX_FIGHT,
        rules=[dict(first, grade=200), dict(second, grade=200)],
        bonus=[],
        highscore=[{"loop": 0, "score": 1800000}],
        score_calc=EX,
        unlock=3000000,
    )
    return copy.deepcopy(plain)


class ScoreCase(unittest.TestCase):
    def test_ex_boundary(self):
        for t, d in [(1800000, 1972238902), (2000000, 2553935856)]:
            result = calculator(encounter(fixture(), "ex", DAY), 8, "A").threshold(t)
            self.assertEqual(result["damage"], d)
            self.assertLess(result["previous"], t)
            self.assertGreaterEqual(result["score"], t)

    def test_normal_boundary(self):
        facts = encounter(fixture(), "normal", DAY)
        self.assertEqual(facts["highest_single"], 150)
        self.assertEqual(calculator(facts, 1, "A", True).threshold(3000000)["damage"], 96272960)
        self.assertEqual(calculator(facts, 30, "none").factor, 10000)
        self.assertGreater(calculator(facts, 10, "A", True).base, calculator(facts, 10, "A").base)

    def test_timezones_and_effective_rules(self):
        self.assertEqual(encounter(fixture(), "ex", EARLY)["rules"]["A"]["name"], "one")
        facts = encounter(fixture(), "normal", "2027-01-01T02:00+00:00")
        self.assertEqual(facts["rules"]["A"]["name"], "two")
        with self.assertRaises(ValueError):
            calculator(facts, 9, "A")
        with self.assertRaises(ValueError):
            calculator(facts, 1, "D")
        with self.assertRaises(ValueError):
            encounter(fixture(), "normal", DAY.split("T")[0])
        with self.assertRaises(ValueError):
            encounter(fixture(), "normal", "2027-01-09T01:00:00+00:00")

    def test_unusual_boundaries(self):
        score = calculator(encounter(fixture(), "ex", DAY), 1, "none")
        self.assertIsNone(score.threshold(1)["previous"])
        self.assertEqual(score.evaluate(0)["score"], 240000)
        for x in (0, 100, score.cap - 1, score.cap, score.cap + 1):
            self.assertLessEqual(score.evaluate(x)["score"], score.evaluate(x + 1)["score"])
        with self.assertRaises(ValueError):
            calculator(encounter(fixture(), "ex", DAY), 1, "none", True)
        with self.assertRaises(ValueError):
            calculator(encounter(fixture(), "ex", DAY), 31, "A")
        with self.assertRaises(ValueError):
            find_event([fixture(), fixture()], 9)
        with self.assertRaises(ValueError):
            score.threshold(10**13)


def dataset():
    styles = []
    skills = []
    for i, key in enumerate("ABCDEFGH"):
        skill = dict(
            id=100 + i,
            label="s" + key,
            sp_cost=2,
            parts=[{"skill_type": "AttackSkill"}],
            name="Skill " + key,
            use_count=-1,
            hit_count=2,
            consume_type="Sp",
            target_type="Single",
            interval_turn=0,
            is_restricted=1,
        )
        skills.append(skill)
        styles.append(
            dict(
                label=key,
                chara=key,
                chara_label="A" if key == "G" else key,
                team="31C",
                tier="SS",
                role="Attacker" if key in "AG" else "Defender",
                name="Style " + key,
                elements=["Dark"],
                skills=[skill],
                ability_tree=[],
                generalize=False,
                limit_break={"bonus_per_level": []},
            )
        )
    return {
        "styles": styles,
        "skills": skills,
        "event": fixture(),
        "Training": {"label": "Training", "pattern": {}},
        "battle_config": {
            "asset": dict(
                sp_recovery_per_turn=2,
                sp_max=20,
                over_drive_point_per_hit=250,
                over_drive_bonus_turn_level5=[1, 2, 3, 3, 3],
                over_drive_recovery_sp_level5=[5, 12, 20, 20, 20],
                over_drive_bonus_turn=[1, 2, 3],
                over_drive_recovery_sp=[5, 12, 20],
            )
        },
        "accessories": [],
        "chips": [],
        "boosters": [],
    }


class CatalogCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        data = dataset()
        for k, v in data.items():
            (self.root / (k + ".json")).write_text(pretty(v), encoding="utf-8")
        self.c = Catalog(self.root)
        self.account = {
            "styles": {v["label"]: dict(owned=True, breakthrough=0) for v in data["styles"]}
        }
        self.roster = list("ABCDEF")
        members = {
            k: dict(
                name=k,
                style=k,
                sp=3,
                skills={"s" + k: dict(name=k, kind="attack", cost=2, hits=2, target="enemy")},
            )
            for k in self.roster
        }
        self.plan = dict(
            title="Example",
            edition=9,
            at=DAY,
            rule="A",
            mode="ex",
            initial_od=0,
            members=members,
            assumptions=["training example"],
            rows=[
                dict(phase="natural", turn=1, seats=self.roster, actions={k: "s" + k for k in "ABC"})
            ],
        )

    def test_resolve(self):
        self.assertEqual(len(self.c.search("31C")), 8)
        self.assertEqual(self.c.skill("sA")["owners"], ["A"])
        self.assertEqual(self.c.event(9)["label"], "scoreAttack9")

    def test_prepare(self):
        out = self.root / "sample"
        prepare(self.c, self.account, 9, DAY, 40, out)
        self.assertNotIn(str(self.root), (out / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(set(load(out / "fights.json")), {"normal", "ex"})
        with self.assertRaises(ValueError):
            prepare(self.c, self.account, 9, DAY, 40, out)

    def test_too_few_actors(self):
        del self.account["styles"]["H"], self.account["styles"]["F"]
        with self.assertRaises(ValueError):
            self.c.facts(self.account, 9, DAY)

    def test_multiple_choices(self):
        query = dict(
            slots=[{"styles": ["A", "G", "H"]}, {"styles": ["A"]}] + [{"styles": [k]} for k in "BCDE"],
            prefer={"G": 100, "H": 1},
        )
        result = shortlist(self.c, self.account, query)
        self.assertEqual(result["teams"][0]["preference"], 1)
        self.assertEqual(result["teams"][0]["seats"][0]["id"], "H")
        self.account["styles"]["H"]["owned"] = False
        self.assertEqual(shortlist(self.c, self.account, query)["teams"], [])

    def test_top_k(self):
        result = shortlist(
            self.c, self.account, {"slots": [{}] * 6, "prefer": {"G": 10, "H": 5}, "limit": 4}
        )
        self.assertEqual([v["preference"] for v in result["teams"]], [15] * 4)
        for team in result["teams"]:
            self.assertEqual(len({s["character"] for s in team["seats"]}), 6)

    def test_ct_counts_intervening_turns_even_after_rotating_out(self):
        self.c.skills["sA"]["interval_turn"] = 3
        self.plan["members"]["A"]["skills"]["sA"]["cooldown"] = 3
        rows = self.plan["rows"]
        for turn in range(2, 10):
            rows[-1]["enemy"] = dict(name="wait")
            seats = list("DEFABC" if turn == 2 else "ABCDEF")
            actions = dict.fromkeys(seats[:3], "normal")
            if turn in (5, 9):
                actions["A"] = "sA"
            rows.append(dict(phase="natural", turn=turn, seats=seats, actions=actions))
        result = replay(self.plan, self.account, self.c)
        self.assertEqual(len(result["history"]), 9)
        for bad in (3, 4, 8):
            with self.subTest(turn=bad):
                rows[bad - 1]["actions"]["A"] = "sA"
                next_turn = 5 if bad < 5 else 9
                with self.assertRaisesRegex(ValueError, f"T{bad} .*冷却未结束.*最早 T{next_turn}"):
                    replay(self.plan, self.account, self.c)
                rows[bad - 1]["actions"]["A"] = "normal"

    def test_table_cooldown_is_a_lower_bound(self):
        self.c.skills["sA"]["interval_turn"] = 3
        skill = self.plan["members"]["A"]["skills"]["sA"]
        for value in (None, 0, 2):
            if value is not None:
                skill["cooldown"] = value
            with self.assertRaisesRegex(ValueError, "原表 CT 3"):
                replay(self.plan, self.account, self.c)
        skill["cooldown"] = 4
        replay(self.plan, self.account, self.c)

    def test_invalid_table_ct_never_means_no_wait(self):
        for invalid in (-1, True, 0.0, None, "0", 100):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "原表冷却"):
                self.c.skills["sA"]["interval_turn"] = invalid
                replay(self.plan, self.account, self.c)

    def test_conditional(self):
        result = replay(self.plan, self.account, self.c)
        self.assertEqual(result["history"][0]["od_end"], 150)
        self.assertEqual(result["kind"], "conditional")
        self.plan["mode"] = "normal"
        self.assertEqual(replay(self.plan, self.account, self.c)["history"][0]["od_end"], 1500)

    def charms(self, items, group="charm"):
        def entry(stat, amount):
            return dict(type=stat, value_type="RealNumber", value=[amount, 0])

        data = [
            dict(label="Acc.Charm01.A", effects=[], rng_eff=[[entry("Power", 9), entry("Power", 15)]]),
            dict(label="Acc.Charm01.B", effects=[entry("Wisdom", 12)], rng_eff=[]),
            dict(label="Acc.Charm_High.C", effects=[entry("Power", 18)], rng_eff=[]),
            dict(label="Acc.RingExample.X", effects=[], rng_eff=[]),
        ]
        (self.root / "accessories.json").write_text(pretty(data), encoding="utf-8")
        self.account["equipment"] = {group: [dict(item_id=k, quantity=1) for k in items]}
        self.plan["members"]["A"]["gear"] = items

    def test_charm_different_stats(self):
        ids = ["Acc.Charm01.A@15", "Acc.Charm01.B@12"]
        self.charms(ids)
        self.assertEqual(replay(self.plan, self.account, self.c)["gear"], dict.fromkeys(ids, 1))
        self.charms(["Acc.Charm01.A", "Acc.Charm01.B"])
        replay(self.plan, self.account, self.c)

    def test_charm_same_stat_two_grades(self):
        self.charms(["Acc.Charm01.A@15", "Acc.Charm_High.C@18"])
        with self.assertRaisesRegex(ValueError, "装备槽重复"):
            replay(self.plan, self.account, self.c)

    def test_charm_roll_identity(self):
        self.charms(["Acc.Charm01.A@4"])
        with self.assertRaisesRegex(ValueError, "实际属性值"):
            replay(self.plan, self.account, self.c)
        self.charms(["Acc.Charm01.A@9"])
        self.plan["members"]["A"]["gear"] = ["Acc.Charm01.A@15"]
        with self.assertRaisesRegex(ValueError, "仅有 0"):
            replay(self.plan, self.account, self.c)

    def test_no_gear_instance_suffix(self):
        self.charms(["Acc.RingExample.X@1"], "ring")
        with self.assertRaisesRegex(ValueError, "仅吊饰"):
            replay(self.plan, self.account, self.c)

    def test_ev_in_name(self):
        raw = self.c.styles["A"]["skills"][0]
        raw["label"] = "EvergreenSkill01"
        self.c.skills[raw["label"]] = self.c.skills.pop("sA")
        skills = self.plan["members"]["A"]["skills"]
        skills[raw["label"]] = skills.pop("sA")
        self.plan["rows"][0]["actions"]["A"] = raw["label"]
        replay(self.plan, self.account, self.c)

    def test_wrong_cost(self):
        self.plan["members"]["A"]["skills"]["sA"]["cost"] = 1
        with self.assertRaisesRegex(ValueError, "原始 SP"):
            replay(self.plan, self.account, self.c)

    def test_wrong_target(self):
        self.plan["members"]["A"]["skills"]["sA"]["target"] = "self"
        with self.assertRaisesRegex(ValueError, "目标"):
            replay(self.plan, self.account, self.c)

    def test_illegal_transfer(self):
        self.plan["members"]["A"]["style"] = "G"
        with self.assertRaisesRegex(ValueError, "技能来源"):
            replay(self.plan, self.account, self.c)

    def test_wrong_od(self):
        data = fixture()
        data["ex"]["battle"]["od"]["per_hit"] = [25, 15]
        (self.root / "event.json").write_text(pretty(data))
        with self.assertRaisesRegex(ValueError, "OD"):
            replay(self.plan, self.account, self.c)

    def test_nested_facts(self):
        direct = dataset()["skills"][0]
        ref = dict(direct, is_strval=True, sp_cost=99)
        self.assertEqual(skill_index([{"data": [ref]}], [direct])["sA"]["sp_cost"], 2)
        with self.assertRaises(ValueError):
            skill_index([{"data": [dict(direct, sp_cost=9)]}], [direct])

    def test_evolved_choice_is_selectable_but_not_its_outcomes(self):
        data = dataset()
        base = data["skills"][0]
        child = dict(base, label="sAEv1a", id=300, is_strval=True)
        evolved = dict(
            base,
            label="sAEv1",
            id=200,
            parts=[
                dict(
                    skill_type="SkillCondition",
                    strval=[child, dict(child, id=301, label="sAEv1b")],
                )
            ],
        )
        style = data["styles"][0]
        style["skills"].append(evolved)
        data["skills"].append(evolved)
        style["ability_tree"] = [dict(ability_list=[dict(type="SkillEvolution", skill=100)])]
        for key in ("styles", "skills"):
            (self.root / (key + ".json")).write_text(pretty(data[key]), encoding="utf-8")
        catalog = Catalog(self.root)
        member = self.plan["members"]["A"]
        command = member["skills"].pop("sA")
        for label in ("sAEv1", "sAEv1a", "sAEv1b"):
            with self.subTest(skill=label):
                self.assertEqual(catalog.skill(label)["id"], label)
                member["skills"] = {label: command}
                self.plan["rows"][0]["actions"]["A"] = label
                if label == "sAEv1":
                    result = replay(self.plan, self.account, catalog)
                    self.assertEqual(result["history"][0]["costs"]["A"], 2)
                else:
                    with self.assertRaisesRegex(ValueError, "内部分支"):
                        replay(self.plan, self.account, catalog)

    def test_master_or_orb_unlock_cannot_select_a_nested_outcome(self):
        from hbr.loadout import _check_source

        member = self.plan["members"]["A"]
        self.account["skill_state"] = {"A|master": True}
        self.account["orb_activation"] = {"A|Acc.Orb1": True}
        for label in ("AMasterlySkill01a", "OrbChild"):
            with self.subTest(skill=label):
                row = dict(self.c.skills["sA"], label=label)
                self.c.skills[label] = row
                orbs = {"OrbChild": {"Acc.Orb1"}}
                args = (self.c, self.account, member, label, {}, orbs)
                self.assertIs(_check_source(*args), row)
                row["is_strval"] = True
                with self.assertRaisesRegex(ValueError, "内部分支"):
                    _check_source(*args)

    def test_nested_master_is_not_a_standalone_ex_candidate(self):
        from hbr.ex_roles import identify

        row = dict(
            consume_type="Sp",
            sp_cost=0,
            target_type="None",
            passive={"timing": "OnBattleStart"},
            parts=[{"skill_type": "MemorySpirit"}],
        )
        self.assertEqual(identify(row, "Dark"), "master")
        self.assertIsNone(identify(dict(row, is_strval=True), "Dark"))

    def test_canonical_skill_overrides_nested_namesake_for_loadout(self):
        direct = self.c.skills["sA"]
        nested = dict(direct, is_strval=True, sp_cost=90)
        self.c.skills["sA"] = skill_index([{"child": nested}], [direct])["sA"]
        result = replay(self.plan, self.account, self.c)
        self.assertEqual(result["history"][0]["costs"]["A"], 2)

    def test_airgapped_fetch(self):
        requests = []

        def reader(k):
            requests.append(k)
            value = {"score_attack": [fixture()], "enemies/Training": {"label": "Training"}}.get(
                k, {"mock": True}
            )
            return pretty(value).encode()

        result = fetch(9, self.root / "fresh", reader=reader, pause=lambda _: None)
        self.assertEqual(requests, ["score_attack", "enemies/Training", *TABLES])
        self.assertEqual(result["downloaded"], len(TABLES) + 2)

    def test_bad_download(self):
        bad = fixture()
        bad["battles"][0]["b"] = ["../bad"]
        out = self.root / "bad"
        with self.assertRaises(ValueError):
            fetch(9, out, reader=lambda k: pretty([bad]).encode(), pause=lambda _: None)
        self.assertFalse(out.exists())

    def test_pay_ep_not_sp(self):
        self.c.skills["sA"].update(consume_type="Ep", sp_cost=7)
        member = self.plan["members"]["A"]
        member.update(sp=0, reduction=2, ep={"start": 7, "cap": 10})
        member["skills"]["sA"].update(resource="ep", cost=7)
        r = replay(self.plan, self.account, self.c)["history"][0]
        self.assertEqual(
            (r["after"]["A"], r["ep_before"]["A"], r["ep_costs"]["A"], r["ep_after"]["A"]), (0, 7, 7, 0)
        )
        member["ep"]["start"] = 6
        with self.assertRaisesRegex(ValueError, "需 7 EP"):
            replay(self.plan, self.account, self.c)
        del member["ep"]
        with self.assertRaisesRegex(ValueError, "缺少开场 EP"):
            replay(self.plan, self.account, self.c)

    def test_cannot_substitute_ep_or_invent_recovery(self):
        member = self.plan["members"]["A"]
        member["ep"] = {"start": 5, "cap": 10}
        skill = member["skills"]["sA"]
        skill["resource"] = "ep"
        with self.assertRaisesRegex(ValueError, "资源类型"):
            replay(self.plan, self.account, self.c)
        skill.update(resource="sp", gain_ep=3)
        raw = self.c.skills["sA"]
        raw["parts"] = [dict(skill_type="HealEp", target_type="Self", power=[3, 0], cond="IsFront()")]
        with self.assertRaisesRegex(ValueError, "回复与原表"):
            replay(self.plan, self.account, self.c)
        raw["parts"][0]["cond"] = ""
        self.assertEqual(replay(self.plan, self.account, self.c)["history"][0]["ep_after"]["A"], 8)

    def test_ep_and_sp_source_checks(self):
        member = self.plan["members"]["A"]
        member["ep"] = {"start": 0, "cap": 10}
        for key, value in [("turn", 1), ("od", 5), ("od_cap", 20)]:
            with self.subTest(key=key):
                member["ep"][key] = value
                with self.assertRaisesRegex(ValueError, "被动"):
                    replay(self.plan, self.account, self.c)
                del member["ep"][key]
        member.update(sp_cap=30)
        with self.assertRaisesRegex(ValueError, "常驻被动"):
            replay(self.plan, self.account, self.c)

    def attach_boost(self, extra=0):
        (self.root / "define_values.json").write_text(
            pretty({"HIGH_BOOST_INCREASE_SP": extra}), encoding="utf-8"
        )
        raw = dict(
            label="teamBoost",
            id=400,
            is_restricted=1,
            passive=dict(timing="OnFirstBattleStart", condition="", activ_rate=0, limit=0),
            parts=[
                dict(
                    skill_type=k,
                    target_type="AllyAll",
                    effect={"exitCond": "Eternal"},
                    power=[v, 0],
                    cond="",
                    hit_condition="",
                    target_condition="",
                )
                for k, v in (("HighBoost", 1.8), ("SpLimitOverwrite", 30.0))
            ],
        )
        self.c.skills["teamBoost"] = raw
        self.c.styles["F"]["skills"].append(raw)
        self.plan["members"]["F"]["passive"] = ["teamBoost"]
        return raw

    def test_team_boost_zero_fee_and_caps(self):
        self.attach_boost()
        members = self.plan["members"]
        members["A"].update(reduction=1, highboost=True, sp=1)
        members["B"].update(sp=29, sp_cap=30)
        self.plan["rows"][0]["before"] = [dict(reason="Opening", sp={"B": 3, "F": 20})]
        saved = copy.deepcopy(self.plan)
        first = replay(self.plan, self.account, self.c)["history"][0]
        self.assertEqual(first["costs"], {"A": 1, "B": 2, "C": 2})
        self.assertEqual((first["before"]["B"], first["before"]["F"]), (30, 23))
        self.assertIn("define_values", self.c.hashes)
        self.assertEqual(saved, self.plan)
        members["A"]["sp"] = 0
        with self.assertRaisesRegex(ValueError, "需 1 SP"):
            replay(self.plan, self.account, self.c)

    def test_team_cap_applies_to_refunds_and_turns_not_od(self):
        self.attach_boost()
        members = self.plan["members"]
        members["D"]["sp"] = 29
        members["F"]["sp"] = 19
        members["B"]["skills"]["sB"]["refund"] = dict(to="all", value=3)
        self.plan["rows"][0]["enemy"] = {"name": "Wait"}
        row = dict(turn=2, seats=self.roster, actions={k: "normal" for k in "ABC"})
        self.plan["initial_od"] = 10000
        self.plan["rows"].extend([dict(row, phase="od", open=1), dict(row, phase="natural")])
        t1, od, t2 = replay(self.plan, self.account, self.c)["history"]
        self.assertEqual((t1["after"]["D"], t1["after"]["F"]), (30, 22))
        self.assertEqual((od["before"]["D"], od["before"]["F"]), (35, 29))
        self.assertEqual(t2["before"]["D"], 35)

    def test_team_boost_old_fee_is_not_a_refund(self):
        self.attach_boost(2)
        row = self.plan["rows"][0]
        with self.assertRaisesRegex(ValueError, "需 4 SP"):
            replay(self.plan, self.account, self.c)
        row["actions"]["A"] = {"skill": "sA", "resolved": 1, "reason": "Choice"}
        row["actions"]["B"] = {"skill": "sB", "resolved": 0, "reason": "Free"}
        row["actions"]["C"] = "normal"
        self.plan["members"]["B"]["reduction"] = 1
        self.plan["members"]["C"]["reduction"] = 1
        costs = replay(self.plan, self.account, self.c)["history"][0]["costs"]
        self.assertEqual(costs, {"A": 3, "B": 0, "C": 0})
        self.plan["members"]["A"]["reduction"] = 1
        with self.assertRaisesRegex(ValueError, "先后"):
            replay(self.plan, self.account, self.c)

    def test_team_boost_ep_and_total_sp_unaffected(self):
        self.attach_boost(2)
        members = self.plan["members"]
        members["A"].update(ep=dict(start=2, cap=5), sp=1)
        members["A"]["skills"]["sA"]["resource"] = "ep"
        self.c.skills["sA"]["consume_type"] = "Ep"
        members["B"]["skills"]["sB"]["cost"] = "all"
        self.c.skills["sB"].update(sp_cost=-1, parts=[dict(skill_type="AttackBySp")])
        members["C"]["skills"]["sC"]["cost"] = 0
        self.c.skills["sC"]["sp_cost"] = 0
        row = replay(self.plan, self.account, self.c)["history"][0]
        self.assertEqual(row["costs"], {"A": 0, "B": 3, "C": 0})
        self.assertEqual((row["after"]["A"], row["ep_after"]["A"]), (1, 0))

    def test_team_boost_source_and_explicit_assertions(self):
        self.attach_boost()
        members = self.plan["members"]
        for field, value in (("highboost", False), ("sp_cap", 20), ("sp_cap", 31)):
            members["A"][field] = value
            with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, "常驻被动"):
                replay(self.plan, self.account, self.c)
            del members["A"][field]
        del members["F"]["passive"]
        (self.root / "define_values.json").unlink()
        self.plan["rows"][0]["before"] = [dict(reason="Opening", sp={"A": 25})]
        self.assertEqual(replay(self.plan, self.account, self.c)["history"][0]["before"]["A"], 20)
        members["A"]["highboost"] = True
        with self.assertRaisesRegex(ValueError, "实际携带"):
            replay(self.plan, self.account, self.c)
        members["A"]["passive"] = ["teamBoost"]
        with self.assertRaisesRegex(ValueError, "技能来源"):
            replay(self.plan, self.account, self.c)

    def test_team_boost_slot_and_personal_passive(self):
        self.attach_boost()
        self.account["skill_state"] = {"F|slots": 1}
        with self.assertRaisesRegex(ValueError, "技能格"):
            replay(self.plan, self.account, self.c)
        del self.account["skill_state"]
        del self.plan["members"]["F"]["passive"]
        self.c.styles["A"]["passives"] = [
            dict(
                timing="OnFirstBattleStart",
                parts=[
                    dict(
                        skill_type="SpLimitOverwrite",
                        target_type="Self",
                        effect={"exitCond": "Eternal"},
                        power=[30, 0],
                    )
                ],
            )
        ]
        self.plan["rows"][0]["before"] = [dict(reason="Opening", sp={"A": 29, "B": 29})]
        row = replay(self.plan, self.account, self.c)["history"][0]
        self.assertEqual((row["before"]["A"], row["before"]["B"]), (30, 20))

    def test_team_boost_rejects_unknown_rules(self):
        self.attach_boost()
        path = self.root / "define_values.json"
        path.unlink()
        unknown = [{"HIGH_BOOST_INCREASE_SP": v} for v in (1, False, "0", 2.0, -2, None)]
        for data in (None, {}, [], *unknown):
            if data is not None:
                path.write_text(pretty(data), encoding="utf-8")
            with self.subTest(data=data), self.assertRaisesRegex(ValueError, "define_values|HIGH_BOOST"):
                replay(self.plan, self.account, self.c)

    def test_team_boost_rejects_partial_effects(self):
        raw = self.attach_boost()
        a, b = raw["parts"]
        for target, key, val in (
            (raw["passive"], "timing", "OnEveryTurn"),
            (raw["passive"], "condition", "IsFront()"),
            (raw["passive"], "activ_rate", 50),
            (raw["passive"], "limit", 1),
            (a["effect"], "exitCond", "OverDriveEnd"),
            (b, "target_type", "Self"),
            (b, "power", [40, 0]),
            (a, "target_condition", "IsFront()"),
            (b, "cond", "IsFront()"),
            (raw, "parts", [a, b, b]),
            (raw, "parts", [b]),
            (raw, "parts", [a]),
        ):
            old, target[key] = target[key], val
            with self.subTest(key=key, value=val), self.assertRaisesRegex(ValueError, "高阶增强"):
                replay(self.plan, self.account, self.c)
            target[key] = old

    def conditional_all_sp(self):
        raw = self.c.skills["sA"]
        raw["use_count"] = [1, 2]
        raw["sp_cost"] = -1
        self.plan["members"]["A"]["skills"]["sA"].update(cost="all", uses=2)
        branches = [
            dict(
                raw,
                id=200 + i,
                label=f"branch{i}",
                is_strval=True,
                parts=[dict(skill_type="AttackBySp", target_type="Single", power=[i + 1, i + 2])],
            )
            for i in range(2)
        ]
        raw["parts"] = [
            dict(
                skill_type="SkillCondition", cond="IsCharging()", target_type="Single", strval=branches
            )
        ]
        return raw["parts"][0]

    def test_both_branches_spend_execution_balance(self):
        self.conditional_all_sp()
        self.plan["members"]["A"].update(sp=1, reduction=1)
        self.plan["members"]["B"]["skills"]["sB"].update(hits=0, refund=dict(to="all", value=3))
        history = replay(self.plan, self.account, self.c)["history"]
        self.assertEqual(history[0]["before"]["A"], 1)
        self.assertEqual(history[0]["costs"]["A"], 4)
        self.assertEqual(history[0]["after"]["A"], 0)
        self.plan["members"]["A"]["sp"] = 0
        with self.assertRaisesRegex(ValueError, "正余额"):
            replay(self.plan, self.account, self.c)
        self.plan["members"]["A"]["sp"] = 1
        self.plan["rows"][0]["actions"]["A"] = dict(skill="sA", resolved=0, reason="Free")
        with self.assertRaisesRegex(ValueError, "不能改费"):
            replay(self.plan, self.account, self.c)

    def test_conditional_all_sp_requires_both_branches(self):
        part = self.conditional_all_sp()
        a, b = part["strval"]
        for target, key, value in (
            (part, "strval", [a]),
            (part, "strval", [a, a]),
            (part, "strval", [a, b, b]),
            (part, "strval", [a, -1]),
            (part, "cond", ""),
            (part, "skill_type", "Other"),
            (part, "target_type", "All"),
            (a, "consume_type", "Ep"),
            (b, "consume_type", "Token"),
            (a, "sp_cost", 0),
            (b, "sp_cost", 8),
            (a, "parts", []),
            (b, "parts", [dict(skill_type="AttackSkill")]),
            (b, "parts", [*b["parts"], dict(skill_type="SkillCondition")]),
            (b, "target_type", "All"),
            (a, "hit_count", 3),
            (a, "use_count", 1),
            (b, "interval_turn", 5),
            (a, "is_strval", False),
            (a["parts"][0], "target_type", "Self"),
        ):
            previous, target[key] = target[key], value
            with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, "全 SP"):
                replay(self.plan, self.account, self.c)
            target[key] = previous

    def test_conditional_all_sp_does_not_override_training_or_style(self):
        self.conditional_all_sp()
        member = self.plan["members"]["A"]
        member["skills"]["sA"]["uses"] = 3
        with self.assertRaisesRegex(ValueError, "次数上限"):
            replay(self.plan, self.account, self.c)
        member["skills"]["sA"]["uses"] = 1
        member["style"] = "G"
        with self.assertRaisesRegex(ValueError, "技能来源"):
            replay(self.plan, self.account, self.c)

    def test_all_sp_raw_and_ordinary_restrictions(self):
        self.plan["members"]["A"]["skills"]["sA"]["cost"] = "all"
        with self.assertRaisesRegex(ValueError, "全 SP"):
            replay(self.plan, self.account, self.c)
        self.c.skills["sA"].update(sp_cost=-1, parts=[dict(skill_type="AttackBySp")])
        self.assertEqual(replay(self.plan, self.account, self.c)["history"][0]["after"]["A"], 0)
        self.c.styles["B"]["role"] = "Admiral"
        self.plan["rows"][0]["actions"]["B"] = "normal"
        with self.assertRaisesRegex(ValueError, "不能普攻"):
            replay(self.plan, self.account, self.c)


class Numbers(unittest.TestCase):
    def test_growth_rounding(self):
        row = {k: [100, 299] for k in ("str", "dex", "con", "spr", "wis", "luk", "dp", "hp")}
        result = white_panel({"base_param": dict(row, level=[1, 200])}, 101, 1)
        self.assertEqual((result["str"], result["dp"]), (201, 200))
        self.assertEqual(support_contribution(result)["str"], 21)
        self.assertEqual(title_bonus(5)["dp"], 50)
        self.assertEqual(
            derived_panel({"str": 5}, {"str": 4}, {"str": 3}, {"str": 2})["battle"]["str"], 14
        )

    def test_gear(self):
        with self.assertRaises(ValueError):
            ensure_stock([[dict(id="x", instance="y")]] * 2, {"x": 2})
        gear = {"chip": dict(kind="chips", label="chip")}
        with self.assertRaisesRegex(ValueError, "chips"):
            equipment_from_catalog("A", [dict(id="chip")], styles={"A": {}}, catalog=gear)

    def test_curves(self):
        curve = dict(diff_for_max=100, power=[10, 20], growth=[0, 0], parameters=dict(wis=1))
        self.assertEqual(skill_power(curve, 1, 150, 0, 100), 15)
        self.assertEqual(buff(curve, 1, 50), 15)
        self.assertEqual(
            incoming(
                con=500, spr=500, morale=0, single=True, enemy_power=100, border=500, rate=1, roll=1
            ),
            100,
        )


class SquadTaskCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        data = dataset()
        data["styles"][-1]["team"] = "Other"
        for name in ("styles", "skills", "event"):
            self.put(name, data[name])
        self.c = Catalog(self.folder)
        self.user = {
            "styles": {s: {"owned": True} for s in "ABCDEFGH"},
            "characters": {s: {"title_rank": 6} for s in "ABCDEF"},
        }
        self.rows = []
        for i, (kind, amount, extra) in enumerate(
            [
                ("ScoreAttackHighScore", 1300000, ""),
                ("DimensionCentralClearDifficulty", 5, "X"),
                ("TotalTitleBadgeRank", 45, ""),
            ], 1
        ):
            self.rows.append(dict(
                label=f"mission.synchro.team31C.Lv3.{i}", category="Synchro",
                type="SpecifiedTeam" + kind, in_date=DAY, out_date="",
                conditions=[{"label": "31C", "value": amount}, {"label": extra, "value": 0}],
            ))
        self.x = dict(label="Center", dn="X", d=5, b=["Core"])
        self.fight = dict(
            label="Season", in_date=DAY, out_date=END, central=[self.x],
            ex_mode=[dict(self.x, label="NotNormal")],
            satellites=[{"enchant": {"desc": "example"}}],
        )
        self.put("missions", self.rows)
        self.put("dimension_battle", [self.fight])

    def put(self, key, obj):
        (self.folder / (key + ".json")).write_text(pretty(obj), encoding="utf-8")

    def run_case(self, **kw):
        args = dict(team="31C", event=9, level=3, at=DAY, styles=list("ABCDEF"))
        return squad_missions(self.c, self.user, **(args | kw))

    def test_one_total_per_character_and_no_preborrowed_bonus(self):
        source = copy.deepcopy(self.user)
        info = self.run_case(rule="A", turn=4, no_break=True)
        self.assertTrue(info["can_field_six"])
        self.assertEqual(info["titles"]["total"], 36)
        self.assertEqual(info["titles"]["shortfall"], 9)
        self.assertEqual(info["normal"]["threshold"]["target"], 1300000)
        self.assertEqual(info["normal"]["rule_positions"], {"A": 1})
        self.assertEqual(info["central"]["battle"], "Center")
        self.assertEqual(info["central"]["planet_effects"], ["example"])
        self.assertIsNone(info["recorded_level"])
        self.assertFalse(info["synchronization_used"])
        self.assertEqual(source, self.user)
        self.user["squad_sync"] = {"31C": 2}
        self.assertEqual(self.run_case()["recorded_level"], 2)
        self.assertFalse(self.run_case()["synchronization_used"])

    def test_check_styles_exactly_and_allow_substitution(self):
        self.assertEqual(self.run_case(styles=list("GBCDEF"))["checked_lineup"][0], "G")
        for ids in ["ABCDEG", "ABCDEH", "ABCDE", "ABCDEZ"]:
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                self.run_case(styles=list(ids))
        self.user["styles"]["F"]["owned"] = False
        with self.assertRaises(ValueError):
            self.run_case()
        self.assertFalse(self.run_case(styles=None)["can_field_six"])
        self.assertIsNone(self.run_case(styles=None)["checked_lineup"])

    def test_missing_title_is_unknown(self):
        del self.user["characters"]["A"]
        t = self.run_case()["titles"]
        self.assertEqual(t["missing"], ["A"])
        self.assertIsNone(t["total"])
        self.assertIsNone(t["shortfall"])
        self.user["characters"]["A"] = {"title_rank": 15}
        self.assertEqual(self.run_case()["titles"]["shortfall"], 0)

    def test_alternate_team_and_level_from_tables(self):
        for row in self.c.styles.values():
            if row["team"] == "31C":
                row["team"] = "Test"
        for row in self.rows:
            row["label"] = row["label"].replace("31C.Lv3", "Test.Lv2")
            row["conditions"][0]["label"] = "Test"
        self.rows[-1]["conditions"][0]["value"] = 50
        self.rows[1]["conditions"] = [{"label": "Test", "value": 4}, {"label": "S", "value": 0}]
        self.put("missions", list(reversed(self.rows)))
        self.x.update(d=4, dn="S")
        self.put("dimension_battle", [self.fight])
        out = self.run_case(team="Test", level=2)
        self.assertEqual(out["titles"]["shortfall"], 14)
        self.assertEqual(out["requirements"]["class"], "S")
        with self.assertRaises(ValueError):
            self.run_case(team="Test", level=3)

    def test_reject_ambiguous_or_malformed_terms(self):
        for bad in [
            self.rows + [self.rows[0]], self.rows[1:],
            [dict(self.rows[0], type="Unknown"), *self.rows[1:]],
            [dict(self.rows[0], in_date=NIGHT), *self.rows[1:]],
            [dict(self.rows[0], out_date="2026-01-01T00:00Z"), *self.rows[1:]],
        ]:
            self.put("missions", bad)
            with self.assertRaises(ValueError):
                self.run_case()
        for wrong in [dict(label="Other", value=7), dict(label="31C", value=True)]:
            self.rows[0]["conditions"][0] = wrong
            self.put("missions", self.rows)
            with self.assertRaises(ValueError):
                self.run_case()

    def test_central_rank_and_name_must_agree(self):
        for bad in [
            [], [dict(self.x, dn="EX")], [dict(self.x, d=4)], [self.x, self.x],
            [dict(self.x, b=[])], [dict(self.x, b="Core")],
        ]:
            self.put("dimension_battle", [dict(self.fight, central=bad)])
            with self.assertRaises(ValueError):
                self.run_case()
        self.put("dimension_battle", [self.fight, self.fight])
        with self.assertRaises(ValueError):
            self.run_case()

    def test_battles_are_independent_and_half_changes(self):
        self.put("dimension_battle", [dict(self.fight, in_date=NIGHT)])
        self.assertIsNone(self.run_case()["central"])
        self.assertIsNotNone(self.run_case()["normal"])
        self.assertEqual(self.run_case(at=NIGHT)["normal"]["rule_positions"], {"A": 2})
        self.assertIsNotNone(self.run_case(at=END)["central"])
        self.put("dimension_battle", [dict(self.fight, out_date="2028-01-01T00:00Z")])
        after = self.run_case(at="2027-01-15T13:00+09:00")
        self.assertIsNone(after["normal"])
        self.assertIsNotNone(after["central"])
        for kw in [dict(at="2026-12-27"), dict(no_break=True), dict(turn=9, at=NIGHT, rule="A")]:
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.run_case(**kw)

    def test_fetch_mission_tables_only_on_request(self):
        requests = []
        data = fixture()
        data["battles"].append(dict(FIGHT, d=19, b=["Variant"]))

        def reader(k):
            requests.append(k)
            if k.startswith("enemies/"):
                return pretty({"label": k.split("/")[1]}).encode()
            return pretty({"score_attack": [data], "missions": self.rows,
                           "dimension_battle": [self.fight]}.get(k, ["mock"])).encode()

        path = self.folder / "new"
        fetch(9, path, missions=True, difficulty=19, reader=reader, pause=lambda _: None)
        self.assertIn("enemies/Variant", requests)
        self.assertEqual(requests[-2:], ["missions", "dimension_battle"])
        self.assertEqual(load(path / "missions.json"), self.rows)
        self.assertNotIn("account", requests)
        with self.assertRaises(ValueError):
            fetch(9, self.folder / "bad", difficulty=30, reader=reader, pause=lambda _: None)
