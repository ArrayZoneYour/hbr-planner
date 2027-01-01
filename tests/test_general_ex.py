"""Invented skills, panels and boss. No strategy is selected by a character or a specific event."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from hbr import general_ex
from hbr.__main__ import main
from hbr.abilities import bind, match_style
from hbr.battle import Roll
from hbr.battle_report import measure, simulate
from hbr.catalog import Catalog
from hbr.combat_effects import Effect, consume, tick, vulnerabilities
from hbr.files import load, pretty
from hbr.panel import SIX, zero

AT = "2026-06-03T01:00+09:00"
WHEN = dict(in_date="2026-06-01T00:00+09:00", out_date="2026-06-05T00:00+09:00")


def part(
    kind="AttackSkill",
    scope="Single",
    *,
    attr=None,
    power=10,
    param="str",
    limit=50,
    end="None",
    turns=0,
    mode="None",
    timing=None,
    **extra,
):
    p = dict(
        skill_type=kind,
        target_type=scope,
        type="Slash",
        elements=[attr] if attr else [],
        cond="",
        hit_condition="",
        target_condition="",
        power=[power, power * 2],
        growth=[0, 0],
        value=[0, 0],
        parameters={k: int(k == param) for k in SIX},
        diff_for_max=limit,
        multipliers=dict(dp=1, hp=1, dr=1),
        hits=[],
        effect=dict(ir=False, category="None", exitCond=end, exitVal=[turns, 0], limitType=mode),
    )
    if timing:
        p["hits"] = [dict(id=99 if timing == "Main" else 1, type=timing, power_ratio=0)]
    return p | extra


def skill(key, *parts, **kwargs):
    data = dict(
        label=key,
        id=10,
        name=key,
        target_type=parts[0]["target_type"],
        consume_type="Sp",
        sp_cost=1,
        hit_count=2,
        use_count=[4],
        hits=[],
        max_level=9,
        parts=list(parts),
        is_restricted=True,
    )
    return data | kwargs


def attack(attr):
    return part(attr=attr, power=100)


def strike():
    p = part(scope="All", limit=1000, power=4, parameters={"con": 1, "spr": 2})
    p["power"][1] = 20
    return skill("FoeAttack", p, hit_count=1)


def campaign(attr="Ice", mixed=False):
    cards, characters, skills = [], [], []
    save = dict(styles={}, characters={})
    for i in range(6):
        cid, sid, key = f"Hero{i}", f"Card{i}", f"Cast{i}"
        affinity = "Fire" if mixed and i == 5 else attr
        skills.append(skill(key, attack(affinity), id=i))
        c = dict(
            label=sid,
            chara_label=cid,
            chara=cid,
            name=sid,
            tier="SS",
            team="Squad",
            role="Attacker",
            type="Slash",
            elements=[affinity],
            skills=[dict(label=key, id=i)],
            passives=[],
            base_param=zero(),
            ability_tree=[],
            limit_break=dict(stat_up_per_level=0, bonus_per_level=[]),
        )
        cards.append(c)
        param = {k: [200, 200] for k in SIX}
        param.update(level=[1, 200], dp=[4000, 4000], hp=[500, 500])
        characters.append(dict(label=cid, base_param=param))
        save["characters"][cid] = dict(level=20, reincarnation=0, title_rank=1)
        save["styles"][sid] = dict(owned=True, breakthrough=1, style_level=1, orb_complete=False)
    od = dict(no_stock=False, per_hit=[25] * 5, per_status=[1200] * 5, per_hit_taken=None)
    battle = dict(
        b=["Foe"],
        bn=[dict(r=[[attr, -50]], d=[5, 500])],
        rdl=[0],
        eg=[],
        dl=[100],
        hl=[350],
        al=[1.0],
        rbl=[200],
        od=od,
    )
    calc = dict(csb=1000, db=0, tmdc=10000, dbnc=10000, rtl=[3, 6], tsbl=[20000, 10000])
    section = dict(
        **WHEN, battle=battle, highscore=[dict(loop=0, score=2000)], rules=[], score_calc=calc
    )
    event = dict(**WHEN, label="scoreAttack9", ex=section)
    moves = [
        dict(
            order=i,
            is_preemptive=False,
            condition="",
            weight=100,
            target_weight=None,
            skill_list=[10],
        )
        for i in (1, 2)
    ]
    foe = dict(
        label="Foe",
        flags=dict(is_invincible=False),
        extra_gauge=None,
        bars={
            "main": [dict(kind="dp", inh=False)],
            "break": [dict(kind="hp", inh=False)],
            "esp": 0,
        },
        base_param=dict(break_down_turn=0),
        skills=[strike()],
        pattern=dict(dp=dict(p=moves), hp=dict(p=deepcopy(moves))),
    )
    settings = dict(
        sp_recovery_per_turn=2,
        sp_max=20,
        over_drive_bonus_turn_level5=[1, 2, 3, 3, 3],
        over_drive_damage_up_rate_level5=[5000, 15000, 20000, 25000, 30000],
        over_drive_recovery_sp_level5=[5, 12, 20, 20, 20],
        random_revision=0.1,
        critical_damage_rate=1.5,
        critical_ref_param_down=50,
    )
    constants = dict(
        initial_damage_rate=100, zero_damage_ref_param_diff=-1000, damage_decay_threshold=1000000000
    )
    cfg = dict(asset=settings, constants=constants)
    defines = dict(MORALE_MAX_LEVEL=10, MORALE_REF_PARAM_UP=5, MORALE_ATTACK_UP=500)
    return save, dict(
        styles=cards,
        characters=characters,
        skills=skills,
        event=event,
        Foe=foe,
        battle_config=cfg,
        define_values=defines,
        support_skills=[],
        accessories=[],
        chips=[],
        boosters=[],
    )


class GeneralTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.db = self.path / "db"
        self.db.mkdir()
        self.save, self.tables = campaign()
        self.account = self.path / "roster.json"

    def write(self):
        for k, v in self.tables.items():
            (self.db / (k + ".json")).write_text(pretty(v), encoding="utf-8")
        self.account.write_text(pretty(self.save), encoding="utf-8")

    def problem(self):
        self.write()
        return general_ex.General(Catalog(self.db), self.save, 9, AT)

    def call(self, name, *opts, verify=None, code=0):
        self.write()
        out = self.path / name
        command = ["verify-ex", str(verify)] if verify else ["solve-ex", "--width", "4"]
        args = [
            "hbr",
            *command,
            "--data",
            str(self.db),
            "--account",
            str(self.account),
            "--event",
            "9",
            "--at",
            AT,
            "--out",
            str(out),
            *opts,
        ]
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", args), contextlib.redirect_stdout(
            stdout
        ), contextlib.redirect_stderr(stderr):
            status = main()
        self.assertEqual(status, code, stderr.getvalue() + stdout.getvalue())
        return out, json.loads(stdout.getvalue()) if stdout.getvalue() else {}

    def test_cli_solves_and_rechecks_without_a_gauge(self):
        for i, (element, mixed) in enumerate([("Fire", False), ("Ice", False), ("Thunder", True)]):
            self.save, self.tables = campaign(element, mixed)
            args = ["--element", element]
            if mixed:
                args.append("--mixed")
            out, result = self.call("run" + str(i), *args)
            self.assertTrue(result["meets_target"])
            self.assertTrue(result["killed"])
            self.assertEqual(result["passed"], result["cases"])
            proposal = out / "proposal.json"
            moves = load(proposal)
            self.assertIsNone(moves["exceed"])
            self.assertEqual(moves["format"], "hbr-ex-actions-v2")
            self.assertEqual(len(moves["party"]), 6)
            again, _ = self.call("verified" + str(i), verify=proposal)
            for f in ["ledger.json", "proposal.json", "simulation.json", "axis.html"]:
                self.assertEqual((out / f).read_bytes(), (again / f).read_bytes())
            self.assertIn("模拟过线", (out / "axis.html").read_text(encoding="utf-8"))

    def solved(self):
        problem = self.problem()
        proposal, (ledger, result, _), _ = problem.solve(4)
        return problem, proposal, ledger, result

    def test_early_lethal_selection_is_not_payment_or_overkill(self):
        _, prop, book, result = self.solved()
        windows = result["nominal"]["windows"]
        self.assertEqual(len(windows), 2)
        self.assertEqual([len(w["casts"]) for w in windows], [3, 1])
        self.assertEqual(result["nominal"]["break_at"]["hit"], 2)
        self.assertEqual(windows[0]["casts"][0]["hp"], 350)
        self.assertEqual(windows[0]["casts"][0]["dr"], 100)
        self.assertEqual(result["summary"]["peak"], 459)
        self.assertEqual(result["summary"]["nominal"], 2918)
        self.assertEqual(len(prop["moves"][-1]["actions"]), 3)
        last = book["history"][-1]
        self.assertEqual(list(last["costs"]), windows[-1]["executed"])
        self.assertEqual(last["od_end"] - last["od_ready"], 50)
        self.assertEqual(sum(last["before"].values()) - sum(last["after"].values()), 1)

    def test_early_kill_in_a_high_roll_does_not_reach_the_planned_final(self):
        self.tables["event"]["ex"]["battle"]["hl"] = [325]
        _, prop, _, result = self.solved()
        self.assertEqual(len(prop["moves"]), 2)
        self.assertTrue(result["summary"]["killed"])
        self.assertFalse(result["summary"]["all_reached"])
        self.assertFalse(result["summary"]["meets_target"])
        self.assertTrue(any(x["last_row"] == 1 for x in result["scenarios"]))
        _, _, html = self.problem().verify(prop)
        self.assertIn("分数达标 · 部分提前击杀", html)

    def test_page_distinguishes_partial_results_from_a_clear(self):
        path, summary = self.call("near", "--target", "2900", code=3)
        self.assertEqual(summary["passed"], 3)
        html = (path / "axis.html").read_text(encoding="utf-8")
        self.assertIn("仅部分模拟过线", html)
        self.assertIn("3/5 组达到 2,900 分", html)
        self.assertIn("资源账独立核对", html)

    def test_unfinished_outputs_keep_the_actual_remaining_hp(self):
        self.tables["event"]["ex"]["battle"]["hl"] = [999999]
        path, result = self.call("unfinished", code=3)
        self.assertFalse(result["meets_target"])
        self.assertEqual(result["nominal"], 0)
        self.assertGreater(result["remaining_hp"], 0)
        self.assertLess(result["remaining_hp"], 999999)
        self.assertIn("仅供复盘", (path / "axis.html").read_text(encoding="utf-8"))
        self.assertEqual(load(path / "simulation.json")["nominal"]["score"], 0)
        _, checked = self.call("second", verify=path / "proposal.json", code=3)
        self.assertEqual(checked["remaining_hp"], result["remaining_hp"])

    def test_threshold_is_not_a_score(self):
        path, result = self.call("too-high", "--target", "9000", code=3)
        self.assertTrue(result["killed"])
        self.assertFalse(result["meets_target"])
        self.assertLess(result["maximum"], 9000)
        html = (path / "axis.html").read_text(encoding="utf-8")
        self.assertIn("模拟击杀 · 分数未达标", html)
        self.assertIn("0/5 组达到 9,000 分", html)

    def test_unreachable_inverse_threshold_does_not_discard_a_real_kill(self):
        self.tables["event"]["ex"]["score_calc"]["db"] = 1000
        args = ("--target", "90000000")
        path, summary = self.call("beyond", *args, code=3)
        self.assertTrue(summary["killed"])
        self.assertGreater(summary["minimum"], 0)
        self.assertFalse(summary["meets_target"])
        self.assertNotIn("threshold", load(path / "ledger.json")["score"])
        self.assertIn("超出可反推的伤害范围", (path / "axis.html").read_text(encoding="utf-8"))
        _, check = self.call("beyond-2", *args, verify=path / "proposal.json", code=3)
        self.assertEqual(check["nominal"], summary["nominal"])

    def test_unknown_parts_and_random_actions_do_not_supply_damage(self):
        for skill in self.tables["skills"]:
            skill["parts"].append(part("SkillRandom", timing="Main"))
        out, result = self.call("no-actions", code=2)
        self.assertFalse(result["simulated"])
        self.assertFalse((out / "ledger.json").exists())
        self.assertTrue((out / "candidates.json").exists())

    def test_the_candidate_only_command_stays_offline_and_shallow(self):
        del self.tables["Foe"]
        out, result = self.call("only", "--teams-only")
        self.assertFalse(result["simulated"])
        self.assertNotIn("missing_tables", result)
        self.assertFalse((out / "proposal.json").exists())
        out, result = self.call("missing", code=2)
        self.assertEqual(result["missing_tables"], ["Foe.json"])
        self.assertFalse((out / "axis.html").exists())

    def test_incompatible_cli_options(self):
        for flag in (("--mixed",), ("--strategy", "general"), ("--element", "Ice")):
            out, _ = self.call("invalid", "--teams-only", *flag, code=2)
            self.assertFalse(out.exists())

    def test_proposal_cannot_supply_resources_damage_or_unowned_styles(self):
        problem, data, _, _ = self.solved()

        def corrupt(copy, index):
            first = copy["moves"][0]
            if index == 0:
                copy["score"] = 2000000
            if index == 1:
                first["damage"] = 50000
            if index == 2:
                first["open"] = 1
            if index == 3:
                copy["exceed"] = "Ice"
            if index == 4:
                copy["party"][2]["style"] = "Fake"
            if index == 5:
                copy["party"][2]["style"] = copy["party"][0]["style"]
            if index == 6:
                copy["party"][3]["support"] = "Card2"
            if index == 7:
                copy["party"][1]["items"] = ["ring/1"]
            actor = first["front"][0]
            if index == 8:
                first["actions"][actor]["skill"] = "Cast5"
            if index == 9:
                first["actions"][actor]["resolved"] = 0
            if index == 10:
                copy["moves"].append(deepcopy(first))
            if index == 11:
                copy["inputs"]["at"] = "2026-06-03T01:05+09:00"
            if index == 12:
                copy["inputs"]["tables"]["skills"] = "foo"
            if index == 13:
                copy["moves"][-1]["enemy"] = True
            if index == 14:
                first["open"] = False
            if index == 15:
                copy["party"][0]["panel"] = {"str": 9000}

        for i in range(16):
            bad = deepcopy(data)
            corrupt(bad, i)
            with self.subTest(i=i), self.assertRaises(ValueError):
                problem.verify(bad)

    def test_saved_decisions_need_the_original_save_and_tables(self):
        path, result = self.call("original")
        self.save["styles"]["Card0"]["breakthrough"] = 2
        out, _ = self.call("changed", verify=path / "proposal.json", code=2)
        self.assertFalse(out.exists())
        self.save["styles"]["Card0"]["breakthrough"] = 1
        self.tables["Foe"]["skills"][0]["parts"][0]["power"] = [2, 10]
        out, _ = self.call("new-tables", verify=path / "proposal.json", code=2)
        self.assertFalse(out.exists())

    def test_unsupported_foe_stops_without_an_action_file(self):
        for i in range(5):
            self.save, self.tables = campaign()
            foe = self.tables["Foe"]
            if i == 0:
                foe["flags"]["is_invincible"] = True
            if i == 1:
                foe["skills"][0]["parts"][0]["elements"] = ["Fire"]
            if i == 2:
                foe["skills"][0]["parts"][0]["diff_for_max"] = 200
            if i == 3:
                foe["skills"][0]["parts"].append(part("Poison", scope="All", timing="Main"))
            if i == 4:
                self.tables["event"]["ex"]["battle"]["od"]["per_hit"][0] = 100
            out, result = self.call(f"unsupported{i}", code=2)
            self.assertFalse(result["simulated"])
            self.assertFalse((out / "proposal.json").exists())

    def test_paralysis_changes_the_available_front(self):
        self.tables["Foe"]["skills"][0]["parts"].append(
            part("GrowlDebuff", "All", limit=0, end="EnemyTurnStart", turns=1, timing="Main")
        )
        _, prop, _, result = self.solved()
        first, second = prop["moves"]
        self.assertTrue(set(first["front"]).isdisjoint(second["front"]))
        self.assertTrue(result["summary"]["meets_target"])

    def test_a_new_unknown_enemy_turn_does_not_repeat_the_first(self):
        self.tables["event"]["ex"]["battle"]["hl"] = [3000]
        self.tables["Foe"]["pattern"]["hp"]["p"][0]["condition"] = "unknown"
        _, prop, _, res = self.solved()
        self.assertEqual(len(prop["moves"]), 1)
        self.assertEqual(res["summary"]["nominal"], 0)

    def test_incoming_maximum_prevents_a_false_second_turn(self):
        self.tables["Foe"]["skills"][0]["parts"][0]["power"] = [3900, 19500]
        _, prop, _, res = self.solved()
        self.assertEqual(len(prop["moves"]), 1)
        self.assertFalse(res["summary"]["killed"])

    def test_non_elemental_weakness_does_not_require_the_element_on_the_style(self):
        self.tables["event"]["ex"]["battle"]["bn"][0]["r"] = [["Slash", -50]]
        _, res = self.call("weapon")
        self.assertTrue(res["meets_target"])

    def test_challenge_is_applied_to_current_combat_stats(self):
        self.tables["event"]["ex"]["rules"] = [
            dict(**WHEN, type="RefParamUp", target="Enemy", grade=2, arg=150, extra=[], parts=[])
        ]
        _, res = self.call("hard", code=3)
        self.assertFalse(res["killed"])
        _, res = self.call("normal", "--rule", "none")
        self.assertTrue(res["killed"])

    def test_off_element_fallback_is_only_for_unconstrained_search(self):
        self.save, self.tables = campaign("Fire")
        self.tables["event"]["ex"]["battle"]["bn"][0]["r"] = [["Light", -100]]
        self.tables["styles"][0]["elements"].append("Light")
        out, result = self.call("fallback")
        self.assertTrue(result["simulated"])
        self.assertEqual(load(out / "search.json")["attempts"][0]["focus"], "Fire")
        out, result = self.call("strict", "--element", "Light", code=2)
        self.assertFalse(result["simulated"])
        self.assertFalse((out / "axis.html").exists())
        _, result = self.call("strict-mixed", "--mixed", code=2)
        self.assertFalse(result["simulated"])

    def test_table_change_during_search_cannot_be_hidden_by_a_previous_success(self):
        original = general_ex.Search.run

        def race(engine):
            final = original(engine)
            path = self.db / "skills.json"
            path.write_bytes(path.read_bytes() + b"\n")
            return final

        with patch.object(general_ex.Search, "run", race):
            out, result = self.call("race", code=2)
            self.assertFalse(result)
            self.assertFalse(out.exists())

    def inject(self, i, sk):
        sk["id"] = len(self.tables["skills"])
        self.tables["skills"].append(sk)
        self.tables["styles"][i]["skills"].append(dict(id=sk["id"], label=sk["label"]))

    def arena(self, **settings):
        self.tables["event"]["ex"]["battle"].update(dict(hl=[100000]) | settings)
        c = self.problem()
        picks = [dict(style=f"Card{i}", support=None, items=[]) for i in range(6)]
        return c, c.battle(picks, None), picks

    def move(self, *choices, indices=(0, 1, 2), phase="natural", opening=0, enemy=False):
        front = [f"Card{i}" for i in indices]
        actions = {
            k: dict(skill=(choices[j] if j < len(choices) and choices[j] else f"Cast{indices[j]}"))
            for j, k in enumerate(front)
        }
        return dict(front=front, actions=actions, phase=phase, open=opening, enemy=enemy)

    def test_independent_ep_and_od_accounts(self):
        card = self.tables["styles"][1]
        card["passives"] = [
            dict(
                timing="OnOverdriveStart",
                condition="",
                parts=[
                    part("HealEp", "Self", power=12, limit=0),
                    part("EpLimitOverwrite", "Self", power=20, limit=0, end="OverDriveEnd"),
                ],
            )
        ]
        self.inject(0, skill("GetOd", part("OverDrivePointUp", "Self", power=1, limit=0)))
        self.inject(1, skill("UseEp", attack("Ice"), consume_type="Ep", sp_cost=2))
        case, b, picks = self.arena()
        s = b.initial()
        with self.assertRaisesRegex(ValueError, "EP"):
            b.play(s.fork(), self.move(None, "UseEp"))
        first = self.move("GetOd", enemy=True)
        second = self.move(None, "UseEp", phase="od", opening=1)
        b.play(s, first)
        self.assertEqual(s.od, 10100)
        r = b.play(s, second)
        self.assertEqual(r["ep_before"], {"Card1": 12})
        self.assertEqual(r["ep_after"], {"Card1": 10})
        self.assertEqual(r["costs"]["Card1"], 0)
        self.assertEqual(r["stock"], 8)
        data = dict(
            format=general_ex.FORMAT,
            inputs=case.bind,
            party=picks,
            exceed=None,
            moves=[first, second],
        )
        book, result, html = case.verify(data)
        self.assertIn("<em>EP 2</em>", html)
        self.assertEqual(book["history"][-1]["ep_after"], r["ep_after"])
        self.assertFalse(result["summary"]["killed"])
        from hbr.replay import replay

        def changed(*a, **kw):
            receipt = replay(*a, **kw)
            receipt["history"][-1]["ep_after"]["Card1"] = 999
            return receipt

        with patch("hbr.battle_report.replay", changed), self.assertRaisesRegex(
            ValueError, "ep_after"
        ):
            case.verify(data)

    def test_same_turn_refund_and_attack_cannot_fund_early_selection_or_insertion(self):
        self.inject(
            0,
            skill(
                "Restore",
                part("HealSp", "AllyAll", limit=0, power=3),
                part("OverDrivePointUp", "Self", limit=0, power=1, timing="Main"),
            ),
        )
        self.tables["skills"][1]["sp_cost"] = 3
        _, b, _ = self.arena()
        s = b.initial()
        with self.assertRaisesRegex(ValueError, "SP"):
            b.play(s.fork(), self.move("Restore"))
        s.sp["Card1"] = 3
        b.play(s, self.move("Restore"))
        self.assertEqual(s.sp["Card1"], 3)
        self.assertEqual(s.od, 10100)
        with self.assertRaisesRegex(ValueError, "插入"):
            b.play(s, self.move(phase="od", opening=1))

    def test_extra_window_has_no_new_turn_income_or_swap(self):
        self.inject(0, skill("Call", part("AdditionalTurn", "AllyFront", limit=0, power=1)))
        _, b, _ = self.arena()
        s = b.initial()
        b.play(s, self.move("Call"))
        self.assertEqual(s.pending, s.front)
        with self.assertRaisesRegex(ValueError, "追加"):
            b.play(s.fork(), self.move(indices=(3, 4, 5), phase="extra"))
        just_before = s.sp.copy()
        r = b.play(s, self.move("Call", phase="extra"))
        self.assertEqual(r["before"], just_before)
        self.assertFalse(s.pending)
        self.assertFalse(s.fresh)
        self.assertEqual(s.turn, 1)

    def test_charge_branch_preserves_cost_ct_and_heals_only_an_already_charged_actor(self):
        scope = "AllyAll"
        shared = [
            part("BuffCharge", scope, power=0.3, limit=0, end="Count", turns=1),
            part("HealSp", scope, limit=0, power=3, timing="Main"),
        ]
        charged = skill(
            "Charged",
            *shared,
            part("HealDp", scope, power=300, limit=0, timing="After"),
            is_strval=True,
        )
        base = skill("First", *deepcopy(shared), is_strval=True)
        root = skill(
            "Select",
            part("SkillCondition", scope, cond="IsCharging()", strval=[charged, base]),
            interval_turn=3,
        )
        self.inject(0, root)
        steps = self.tables["Foe"]["pattern"]["hp"]["p"]
        steps.extend([steps[0] | dict(order=i) for i in (3, 4)])
        _, b, _ = self.arena()
        s = b.initial()
        s.dp["Card4"] -= 400
        r = b.play(s, self.move("Select", enemy=True))
        self.assertFalse(r["recover"])
        self.assertEqual(s.sp["Card0"], 4)
        self.assertEqual(s.cooldowns["Card0", "Select"], 3)
        for turn in (2, 3, 4):
            with self.assertRaisesRegex(ValueError, "冷却"):
                b.play(s.fork(), self.move("Select"))
            # Run three eligible natural windows without spending the caster's charge.
            b.play(s, self.move(indices=(1, 3, 5), enemy=True))
        self.assertEqual(s.turn, 5)
        again = b.play(s, self.move("Select", indices=(0, 2, 3)))
        self.assertEqual(len(again["recover"]), 6)
        self.assertEqual(s.dp["Card4"], b.maxdp["Card4"] - 100)
        for key, new in [("interval_turn", 1), ("sp_cost", 5), ("use_count", [2])]:
            bad = deepcopy(root)
            bad["parts"][0]["strval"][0][key] = new
            with self.assertRaisesRegex(ValueError, "分支"):
                bind(bad)
        s.used["Card0", "Select"] = 4
        s.cooldowns.clear()
        with self.assertRaisesRegex(ValueError, "次数"):
            b.ready(s, "Card0", b.kits["Card0"].skills["Select"], "natural")

    def test_unknown_cost_target_and_hidden_condition_never_turn_into_attacks(self):
        for raw in (
            skill("Odd", attack("Ice"), target_type="Reserve"),
            skill("Odd", attack("Ice"), consume_type="Unknown"),
            skill("Odd", attack("Ice"), cond="IsCharging()"),
            skill("Odd", part(cond="NeedsGrant()")),
            skill("Odd", part(strval=[dict(triggers=True)])),
            skill("Odd", attack("Ice"), part("HealSp", "Remote", timing="After")),
            skill("Odd", part(hit_condition="Crit()")),
        ):
            with self.assertRaises(ValueError):
                bind(raw)
        self.tables["styles"][2]["passives"] = [dict(parts=[])]
        case = self.problem()
        self.assertNotIn("Card2", case.members)

    def test_weakness_dependent_damage_and_destruction(self):
        self.inject(
            0,
            skill(
                "Change",
                part(
                    "DamageRateChangeAttackSkill",
                    attr="Ice",
                    cond="IsHitWeak()",
                    power=100,
                    value=[5, 1.5],
                ),
            ),
        )
        _, b, _ = self.arena()
        result = b.play(b.initial(), self.move("Change"))
        cast = result["window"]["casts"][0]
        self.assertEqual(cast["weakness"], 1.5)
        self.assertEqual(cast["base"], 150)
        self.assertEqual(cast["dr"], 112.5)
        _, b, _ = self.arena(bn=[dict(r=[], d=[5, 500])])
        neutral = b.play(b.initial(), self.move("Change"))["window"]["casts"][0]
        self.assertEqual(neutral["base"], 100)
        self.assertEqual(neutral["dr"], 100)

    def test_only_pre_hit_debuff_changes_its_own_damage(self):
        for tag, timing in [("Early", "Before"), ("Late", "After")]:
            self.inject(
                0,
                skill(
                    tag,
                    attack("Ice"),
                    part(
                        "DefenseDown",
                        "Single",
                        end="EnemyTurnEnd",
                        mode="Default",
                        turns=1,
                        limit=0,
                        power=0.4,
                        timing=timing,
                        multipliers=dict(dp=1, hp=0, dr=1),
                    ),
                ),
            )
        _, b, _ = self.arena(dl=[3000])
        for tag, first in [("Early", 1.4), ("Late", 1)]:
            s = b.initial()
            casts = b.play(s, self.move(tag, enemy=True))["window"]["casts"]
            self.assertEqual([x["defense_dp"] for x in casts], [first, 1.4, 1.4])
            self.assertEqual([x["defense_hp"] for x in casts], [1, 1, 1])
            self.assertFalse(s.debuff)

    def test_stack_weakness_and_consumption(self):
        def bonus(n, only=False, kind="AttackUp", attr=None):
            return Effect(kind, attr, n, "PlayerTurnEnd" if only else "Count", 1, only)

        ordinary = (bonus(0.8), bonus(0.3), bonus(0.5))
        values, _, pending = consume((*ordinary, bonus(1.2, True)), "Ice", True)
        self.assertAlmostEqual(values["AttackUp"], 1.3)
        self.assertEqual(tick(pending, "PlayerTurnEnd"), (ordinary[1],))
        values, _, pending = consume((*ordinary, bonus(1.4, True)), "Ice", True)
        self.assertAlmostEqual(values["AttackUp"], 1.4)
        self.assertEqual(tick(pending, "PlayerTurnEnd"), ordinary)
        hidden = (bonus(0.5, kind="MindEye"), bonus(0.4, attr="Fire"))
        values, _, pending = consume(hidden, "Ice", False)
        self.assertFalse(values)
        self.assertEqual(pending, hidden)
        self.assertEqual(vulnerabilities((bonus(0.8, kind="Fragile"),), "Ice", False), (1, 1))

    def test_only_the_actual_style_receives_its_funnel(self):
        self.tables["styles"][2]["elements"] = ["Fire"]

        def funnel(n, bit, timing):
            return part(
                "Funnel",
                "AllyFront",
                power=n,
                limit=0,
                end="Count",
                mode="Default",
                turns=1,
                timing=timing,
                value=[0.15, 0],
                target_condition=f"IsNatureElement(Ice)=={bit}",
            )

        self.inject(0, skill("Echo", funnel(3, 1, None), funnel(1, 0, "Main")))
        _, b, _ = self.arena()
        r = b.play(b.initial(), self.move("Echo"))
        self.assertEqual([x["hits"] for x in r["window"]["casts"]], [5, 3])
        self.assertEqual(r["od_end"], 1200 + 4 * 25)
        with self.assertRaises(ValueError):
            match_style({"target_condition": "IsNatureElement(Fire)>=0"}, ["Fire"])

    def test_feedback_rejects_unknown_switches(self):
        from hbr.feedback import settings

        values = dict(
            client="cli",
            task="solve-ex",
            teams_only=False,
            optimize=True,
            strategy="general",
            element="Light",
            mixed=True,
        )
        self.assertEqual(settings(values), values)
        for k, v in (("mixed", 1), ("element", "all"), ("strategy", "custom")):
            with self.assertRaises(ValueError):
                settings(values | {k: v})

    def test_incidental_debuff_damage_does_not_require_max_training(self):
        p = attack("Ice")
        p["growth"] = [0.04, 0.02]
        weaken = part(
            "DefenseDown",
            "Single",
            end="EnemyTurnEnd",
            mode="Default",
            turns=1,
            limit=0,
            power=0.5,
            timing="Before",
        )
        self.assertEqual(bind(skill("Lower", p, weaken)).rank, 1)
        self.assertEqual(bind(skill("Attack", p)).rank, 9)
        execute = p | dict(multipliers=dict(dp=1, hp=1.5, dr=1))
        self.assertEqual(bind(skill("Both", execute, weaken)).rank, 9)

    def test_invalid_extra_defenses_and_data_mismatch_do_not_produce_scores(self):
        for k in ["passives", "bars", "source", "rate", "od", "stale"]:
            self.save, self.tables = campaign()
            foe = self.tables["Foe"]
            if k == "passives":
                foe["passives"] = [{"name": "Other"}]
            if k == "bars":
                foe["bars"]["main"][0]["v"] = 12345
            if k == "source":
                foe["resistances"] = dict(element=dict(ice=100))
            if k == "rate":
                foe["base_param"]["ini_d_rate"] = 100
            if k == "od":
                foe["base_param"]["od_rate"] = 70
            if k == "stale":
                foe["base_param"]["hp"] = 1234
            out, result = self.call(k, code=2)
            self.assertFalse(result["simulated"])
            self.assertFalse((out / "simulation.json").exists())

    def test_weakness_sensitivity_is_separate_from_target_checks(self):
        self.inject(
            0,
            skill(
                "Expose",
                attack("Ice"),
                part(
                    "Fragile",
                    "Single",
                    end="EnemyTurnEnd",
                    mode="Default",
                    turns=1,
                    limit=0,
                    power=0.4,
                    timing="Before",
                ),
            ),
        )
        case, _, picks = self.arena()
        data = dict(
            format=general_ex.FORMAT,
            inputs=case.bind,
            party=picks,
            exceed=None,
            moves=[self.move("Expose")],
        )
        _, result, html = case.verify(data)
        extra = result["sensitivity"]
        self.assertGreater(result["nominal"]["peak"], extra["without_fragile"]["peak"])
        self.assertIn("without_jewels", extra)
        self.assertIn("all_critical", extra)
        self.assertEqual(len(result["scenarios"]), result["summary"]["cases"])
        self.assertEqual(result["summary"]["cases"], 5)
        self.assertIn("脆弱未生效", html)

    def test_admiral_command_and_gauge_must_have_sources(self):
        c = self.tables["styles"][0]
        c["role"] = "Admiral"
        c["roleabi"] = True
        c["passives"] = [
            dict(
                timing="OnEnemyTurnStart",
                condition="",
                parts=[
                    part(
                        "BorderRefPDownByAdmiral",
                        "All",
                        end="EnemyTurnEnd",
                        turns=1,
                        target_condition="IsWeakElement(Ice)",
                        dv=30,
                    )
                ],
            )
        ]
        self.tables["define_values"].update(
            ELEMENT_GAUGE_UP_VALUE_ON_BATTLE_START=1500,
            ELEMENT_GAUGE_UP_VALUE_SKILL=400,
            ELEMENT_GAUGE_FULL_OVER_DRIVE_POINT_UP=10000,
            ELEMENT_GAUGE_UP_RATE_ADDITIONAL_TURN=10000,
            ELEMENT_GAUGE_MAX_ATTACK_UP=1000,
            ELEMENT_GAUGE_MAX_DAMAGE_RATE_UP=1000,
            ELEMENT_GAUGE_FULL_CRITICAL_DAMAGE_UP=10000,
            ELEMENT_GAUGE_MAX_BUFF_UP=1000,
            ELEMENT_GAUGE_MAX_DEBUFF_UP=1000,
            ELEMENT_GAUGE_FULL_DAMAGE_RATE_LIMIT_UP=300,
            ELEMENT_GAUGE_UP_VALUE_ADMIRAL_NORMAL_SKILL=100,
        )
        self.inject(
            0,
            skill(
                "Command",
                part(
                    "AttackUpIncludeNormal",
                    "AllyFront",
                    power=0.1,
                    end="PlayerTurnEnd",
                    turns=1,
                    limit=0,
                ),
                sp_cost=0,
            ),
        )
        case, _, picks = self.arena()
        with self.assertRaises(ValueError):
            case.battle(picks, "Light")
        b = case.battle(picks, "Ice")
        self.assertEqual(b.guard, 30)
        moves = [self.move("Command", enemy=True), self.move("Command")]
        data = dict(
            format=general_ex.FORMAT, inputs=case.bind, party=picks, exceed="Ice", moves=moves
        )
        ledger, _, html = case.verify(data)
        first, second = ledger["history"]
        self.assertEqual(first["exceed"], 99)
        self.assertEqual(first["od_end"], 100)
        self.assertEqual(second["exceed"], 100)
        self.assertEqual(second["od_end"], 10200)
        self.assertIn("固定指令", html)
        self.tables["styles"][5]["elements"] = ["Fire"]
        other = self.problem()
        with self.assertRaisesRegex(ValueError, "同属性"):
            other.battle(picks, "Ice")

    def test_guide_shows_the_actual_selection_cost_after_reduction(self):
        card = self.tables["styles"][0]
        card.update(role="Admiral", roleabi=True)
        card["passives"] = [
            dict(
                timing="OnEnemyTurnStart",
                condition="",
                parts=[
                    part(
                        "BorderRefPDownByAdmiral",
                        "All",
                        end="EnemyTurnEnd",
                        turns=1,
                        target_condition="IsWeakElement(Ice)",
                        dv=30,
                    )
                ],
            ),
            dict(
                timing="OnFirstBattleStart",
                condition="",
                parts=[
                    part(
                        "ReduceSp",
                        "AllyAll",
                        end="Eternal",
                        power=1,
                        target_condition="IsNatureElement(Ice)",
                    )
                ],
            ),
        ]
        self.tables["styles"][2]["elements"] = ["Fire"]
        self.tables["skills"][1]["sp_cost"] = 3
        case, _, picks = self.arena()
        data = dict(
            format=general_ex.FORMAT,
            inputs=case.bind,
            party=picks,
            exceed=None,
            moves=[self.move()],
        )
        book, _, html = case.verify(data)
        self.assertEqual(book["history"][0]["costs"], {"Card0": 0, "Card1": 2, "Card2": 1})
        for cost in (0, 1, 2):
            self.assertIn(f"<em>SP {cost}</em>", html)
        self.assertNotIn("<em>SP 3</em>", html)
        self.assertIn("队伍减耗", html)

    def test_temporary_armor_only_protects_its_target(self):
        self.inject(
            0,
            skill(
                "Protect",
                part(
                    "DefenseUp",
                    "Self",
                    power=0.4,
                    limit=0,
                    mode="Default",
                    turns=1,
                    end="EnemyTurnEnd",
                ),
            ),
        )
        _, b, _ = self.arena()
        s = b.initial()
        r = b.play(s, self.move("Protect", enemy=True))
        harm = r["enemy"]["damage"]
        self.assertLess(harm["Card0"], harm["Card1"])
        self.assertEqual(harm["Card1"], harm["Card2"])
        self.assertFalse(s.buff["Card0"])

    def test_reserve_refinement_replays_a_longer_prefix_and_reports_what_was_tried(self):
        for layer in ("dp", "hp"):
            turns = self.tables["Foe"]["pattern"][layer]["p"]
            turns.extend([turns[0] | dict(order=n) for n in (3, 4, 5)])
        self.tables["event"]["ex"]["battle"]["hl"] = [4000]
        self.tables["event"]["ex"]["battle"]["od"]["per_hit"] = [2500] * 5
        for sk in self.tables["skills"]:
            sk["use_count"] = -1
        self.inject(0, skill("Choice", attack("Ice"), sp_cost=2))
        out, meta = self.call(
            "search", "--strategy", "general", "--optimize", "--target", "9999999", code=3
        )
        self.assertFalse(meta["meets_target"])
        counts = load(out / "search.json")["counts"]
        self.assertEqual(counts["reserve_parties"], 1)
        self.assertGreater(counts["refinements"], 0)
        _, recomputed = self.call(
            "recheck", "--target", "9999999", verify=out / "proposal.json", code=3
        )
        self.assertEqual(meta["minimum"], recomputed["minimum"])

    def test_bench_eligibility_and_duplicates(self):
        from hbr.combat_party import build

        outsider = deepcopy(self.tables["styles"][0])
        outsider.update(label="Reserve", chara_label="Ally")
        self.tables["styles"].append(outsider)
        self.tables["characters"].append(self.tables["characters"][0] | dict(label="Ally"))
        self.save["characters"]["Ally"] = deepcopy(self.save["characters"]["Hero0"])
        self.save["styles"]["Reserve"] = deepcopy(self.save["styles"]["Card0"])
        c, _, picks = self.arena()
        picks[0]["support"] = "Reserve"
        self.assertEqual(build(c.arm, c.members, picks, None)["Card0"].support, "Reserve")
        picks[1]["support"] = "Reserve"
        with self.assertRaisesRegex(ValueError, "重复"):
            build(c.arm, c.members, picks, None)
        picks[1]["support"] = None
        outsider["elements"] = ["Fire"]
        c = self.problem()
        with self.assertRaisesRegex(ValueError, "support"):
            build(c.arm, c.members, picks, None)
