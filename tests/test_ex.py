"""No game assets or user data. Exercise EX validation with small synthetic inputs."""

import unittest
from collections import Counter
from types import SimpleNamespace as Obj
from unittest.mock import patch

from hbr.__main__ import parser
from hbr.account import review_account
from hbr.ex import FORMAT, Problem
from hbr.ex_damage import Combat, Target, decay, Scenario
from hbr.ex_flow import Flow, Threat, bind_attack, check_attack_up, enemy_actions
from hbr.ex_gear import Armory, effects
from hbr.ex_report import skill_source, training_hint
from hbr.ex_roles import JOBS
from hbr.ex_search import advance, available, find, scenario_grid, varied
from hbr.ex_turns import Move, decode_move, simulate
from hbr.panel import STATS, estimate, zero


class LoadoutView(unittest.TestCase):
    def hints(self, tag, parts, *, actor="field", picks=1, attack=None, **kw):
        raw = dict(max_level=10, use_count=-1, parts=parts) | kw
        bound = {} if attack is None else {(actor, tag): Obj(skill=attack)}
        return training_hint(Obj(skills={actor: {tag: raw}}, attacks=bound), actor, tag, picks)

    def test_innate_command_has_no_training_level(self):
        self.assertEqual(
            self.hints("order", [dict(growth=[0, 0.01])]), {"source": "替代普攻 · 固定指令"}
        )
        self.assertEqual(self.hints("guard", [dict(growth=[0, 0])]), {})

    def test_fixed_debuff_and_damage_only_growth_need_no_level(self):
        damage = dict(skill_type="AttackSkill", growth=[0.05, 0.02])
        for tag, kind in [("shred", "DefenseDown"), ("expose", "Fragile"), ("focus", "AttackUp")]:
            self.assertEqual(self.hints(tag, [damage, dict(skill_type=kind, growth=[0, 0])]), {})
        self.assertEqual(
            self.hints("focus", [damage, dict(skill_type="MindEye", growth=[0, 0.02])]),
            {"estimate_level": 10},
        )

    def test_estimate_uses_the_bound_branch_and_base_training_only(self):
        growing = dict(parts=[dict(growth=[0.1, 0.2])], max_level=9)
        fixed = dict(parts=[dict(growth=[0, 0])], max_level=9)
        switch = [dict(skill_type="SkillSwitch", strval=[fixed, growing])]
        self.assertEqual(self.hints("execute", switch, attack=fixed), {})
        self.assertEqual(self.hints("execute", switch, attack=growing), {"estimate_level": 9})
        self.assertEqual(self.hints("blast", growing["parts"]), {"estimate_level": 9})
        self.assertEqual(self.hints("blast", growing["parts"], max_level=1), {})
        self.assertEqual(self.hints("blast", growing["parts"], max_level=2), {})

    def test_unreached_buff_and_unused_part_of_heal_curve_are_ignored(self):
        growth = dict(skill_type="AttackUp", growth=[0.05, 0.02])
        path = [dict(skill_type="SkillCondition", strval=[dict(parts=[]), dict(parts=[growth])])]
        self.assertEqual(self.hints("flare", path), {})
        self.assertEqual(self.hints("flare", path, picks=2), {"estimate_level": 10})
        heal = [dict(skill_type="ReviveDp", growth=[0.1, 0])]
        self.assertEqual(self.hints("recover", heal), {})
        heal[0]["growth"][1] = 0.02
        self.assertEqual(self.hints("recover", heal), {"estimate_level": 10})

    def test_charges_and_button_presses_are_separate(self):
        fixed = dict(skill_type="Funnel", growth=[0, 0])
        limited = dict(actor="rush", picks=2, use_count=[4, 5, 6])
        self.assertEqual(
            self.hints("barrage", [fixed], **limited),
            {"usage": "预留 4 次", "repeat": "选 2 次，满盾自动连发"},
        )
        self.assertEqual(self.hints("warm", [], **limited), {"usage": "预留 2 次"})
        self.assertEqual(self.hints("warm", [], use_count=[-2]), {"usage": "预留 1 次"})
        self.assertEqual(self.hints("zone", [], use_count=-1), {})

    def test_only_a_proven_full_morale_waiver_is_free(self):
        for tag, condition, expected in [
            ("zone", "MoraleLevel() >= 10", "士气 10 不扣次数"),
            ("zone", "OtherCondition()", "选 1 次"),
            ("guard", "MoraleLevel()>=10", "选 1 次"),
            ("zone", "", "预留 1 次"),
        ]:
            self.assertEqual(
                self.hints(tag, [], use_count=[4, 5], iuc_cond=condition), {"usage": expected}
            )

    def test_equipped_and_learned_orbs_are_distinct(self):
        source = Obj(
            origins={"learn": ["OrbA"], "gear": ["OrbB"], "unknown": ["OrbC"]},
            items={"OrbA": {"name": "守护"}, "OrbB": {"name": "奋起"}},
            account={"orb_activation": {"person|OrbA": True}, "styles": {"own": {"owned": True}}},
        )
        catalog = Obj(
            title=lambda group, item: item["name"],
            owners={"hand": ["main"], "known": ["own"], "maybe": ["own", "other"]},
            styles={"own": {"chara_label": "person"}},
            style=lambda row: {"style": "另一个风格"},
        )
        build = Obj(profile=Obj(style="main", card={"chara_label": "person"}), loadout=["OrbB"])
        def origin(key):
            return skill_source(catalog, source, build, key)
        self.assertEqual(origin("learn"), "已习得 · 守护")
        self.assertEqual(origin("gear"), "装备 奋起")
        self.assertEqual(origin("unknown"), "")
        self.assertEqual(origin("hand"), "本风格")
        self.assertEqual(origin("known"), "来自 另一个风格")
        self.assertEqual(origin("maybe"), "")
        self.assertEqual(origin("personMasterlyPassive"), "大师技能")


class ScoreSearch(unittest.TestCase):
    def choose(self, samples, *, target=100, optimize=True, approve=None, fits=None):
        counts = Counter()
        trails = [(name, [scores]) for name, scores in samples]

        def combat(_, scenario):
            def run(rows):
                score = rows[0][scenario]
                if isinstance(score, ValueError):
                    raise score
                return dict(score=score, last_row=1, windows=[dict(casts=[1, 2])])

            return Obj(run=run)

        with (
            patch("hbr.ex_search.candidates", return_value=trails),
            patch("hbr.ex_search.scenario_grid", return_value=(0, 1)),
            patch("hbr.ex_search.Combat", side_effect=combat),
        ):
            return find(
                None, target, 1, counts, optimize=optimize, approve=approve, fits=fits
            ), counts

    def test_default_stops_on_first_pass(self):
        first, counts = self.choose([("A", (100, 120)), ("B", (140, 150))], optimize=False)
        self.assertEqual(first, "A")
        self.assertEqual(counts["simulations"], 2)

    def test_maximize_minimum_not_highest_peak(self):
        best, counts = self.choose(
            [("A", (100, 100)), ("B", (140, 110)), ("C", (190, 101)), ("D", (109, 999))]
        )
        self.assertEqual(best, "B")
        self.assertEqual(counts["simulations"], 7)

    def test_ties_keep_first_and_failure_keeps_best_effort(self):
        scores = [("A", (81, 93)), ("B", (82, 91)), ("C", (83, 82))]
        self.assertEqual(self.choose(scores, target=80)[0], "B")
        self.assertEqual(self.choose(scores, target=500)[0], "B")

    def test_invalid_upgrade_never_sets_pruning_threshold(self):
        scores = [("A", (101, 101)), ("X", (400, 400)), ("B", (110, 120))]
        best, counts = self.choose(scores, approve=lambda name: name != "X")
        self.assertEqual(best, "B")
        self.assertEqual(counts["rejected_proposals"], 1)
        self.assertEqual(self.choose(scores[:2], approve=lambda name: name != "X")[0], "A")

    def test_short_on_slots_does_not_simulate_damage(self):
        best, counts = self.choose([("X", (200, 300))], fits=lambda _: False)
        self.assertIsNone(best)
        self.assertEqual(counts["simulations"], 0)
        self.assertEqual(counts["insufficient_slots"], 1)

    def test_bad_later_roll_does_not_displace_legal_plan(self):
        scores = [("A", (100, 100)), ("X", (400, ValueError("unsupported")))]
        best, counts = self.choose(scores)
        self.assertEqual(best, "A")
        self.assertEqual(counts["unsafe"], 1)

    def test_missing_strategy_is_not_a_roster_requirement(self):
        p = Problem.__new__(Problem)
        p.c = Obj(styles={str(i): {"chara_label": str(i // 2)} for i in range(12)})
        p.a = dict(styles={k: dict(owned=True) for k in p.c.styles})
        p.groups = {k: [object()] if k == "field" else [] for k in JOBS}
        for optimize in (False, True):
            with self.assertRaisesRegex(ValueError, "6 名角色、12 个持有风格") as failure:
                p.solve(36, optimize=optimize)
            message = str(failure.exception)
            self.assertIn("尚未模拟得分", message)
            self.assertIn("prepare", message)
            self.assertNotIn("招募", message)
            for key in JOBS:
                self.assertNotIn(key, message)
        for k in ("0", "1"):
            p.a["styles"][k]["owned"] = False
        with self.assertRaisesRegex(ValueError, "5 名不同角色"):
            p.solve(36)

    def test_compare_more_than_one_party(self):
        p = Problem.__new__(Problem)
        p.groups = {k: [Obj(job=k, card={"chara_label": k})] for k in JOBS}
        for char in ("later", "x"):
            p.groups["rush"].append(Obj(job="rush", card={"chara_label": char}))
        p.arm = Obj(errors=[])
        low = ("first", (None, {"summary": {"meets_target": True, "minimum": 100}}, None))
        high = ("better", (None, {"summary": {"meets_target": True, "minimum": 105}}, None))
        with patch.object(p, "search_party", side_effect=[low, high, ValueError("invalid")]):
            name, _, record = p.solve(4, optimize=True)
            self.assertEqual(name, "better")
            self.assertEqual(record["counts"]["parties"], 3)
            self.assertEqual(record["rejected"], ["invalid"])
            self.assertFalse(record["exhaustive"])
        with patch.object(p, "search_party", side_effect=[low, high]) as search:
            self.assertEqual(p.solve(4)[0], "first")
            search.assert_called_once()

    def test_cli_opt_in(self):
        args = [
            "solve-ex", "--account", "a", "--data", "b", "--out", "c",
            "--event", "1", "--at", "2027-01-01T10:00+09:00",
        ]
        self.assertFalse(parser().parse_args(args).optimize)
        self.assertTrue(parser().parse_args(args + ["--optimize"]).optimize)


class Latent(unittest.TestCase):
    def setUp(self):
        self.a = dict(
            styles=dict(X=dict(owned=True, breakthrough=0, style_level=0)),
            characters=dict(H=dict(level=1, reincarnation=0, title_rank=1)),
        )
        self.styles = dict(
            X=dict(
                tier="SSR",
                chara_label="H",
                base_param=dict(zero(), str=50),
                limit_break=dict(stat_up_per_level=0),
            )
        )
        base = {k: [100, 300] for k in STATS if k != "sp"}
        self.people = dict(H=dict(base_param=dict(base, level=[1, 200])))

    def calc(self, **kw):
        self.a["styles"]["X"].update(kw)
        review_account(self.a, self.styles)
        return estimate("X", self.a, self.styles, self.people)["panel"]

    def test_level_added_before_style_bonus(self):
        self.assertEqual(self.calc(latent_nodes=dict(str=10, dex=15))["str"], 180)
        self.assertEqual(self.calc()["dex"], 130)

    def test_legacy_values_unchanged(self):
        self.assertEqual(self.calc(latent_levels=dict(str=10))["str"], 165)

    def test_missing_no_bonus(self):
        self.assertEqual(self.calc()["str"], 150)

    def test_mixed_units_rejected(self):
        with self.assertRaises(ValueError):
            self.calc(latent_nodes={}, latent_levels={})

    def test_range_types(self):
        for bad in (True, -1, 16, 1.0, "7", None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.calc(latent_nodes=dict(str=bad))

    def test_stat_whitelist(self):
        with self.assertRaises(ValueError):
            self.calc(latent_nodes={"dp": 4})


def fake_skill(label, cost=0, **kwargs):
    return dict(label=label, sp_cost=cost, use_count=-1, interval_turn=0, parts=[], **kwargs)


def synthetic():
    f = Flow.__new__(Flow)
    f.skills = {j: {"order": fake_skill("hold")} for j in JOBS}
    f.skills["recruit"]["dance"] = fake_skill("grant", 6)
    f.skills["recruit"]["blast"] = dict(
        fake_skill("all"), hit_count=4, parts=[dict(skill_type="Funnel", power=[3])]
    )
    f.skills["tempo"]["cheer"] = fake_skill("again", 8)
    f.skills["finish"]["execute"] = fake_skill("single", 14, hit_count=10)
    f.skills["rush"]["expose"] = fake_skill("claw", 6, hit_count=3)
    f.skills["field"]["zone"] = dict(
        fake_skill("field", 16, hit_count=1),
        overwrite=8,
        overwrite_cond="CountBC(MoraleLevel() >= 6)>0",
    )
    f.refunds = {"dance": dict(value=4, cap=20, to="target")}
    f.config = dict(asset=dict(random_revision=0.1))
    f.supply = 1
    f.flash = {j: 0 for j in JOBS}
    f.maxdp = {j: 20000 for j in JOBS}
    f.kits = {
        j: Obj(
            half_dp=j == "tempo",
            panel=dict(con=500, spr=500, wis=500, sp=3),
            initial_dp=20000,
            resonance=Counter(),
            profile=Obj(power=lambda k: 0),
        )
        for j in JOBS
    }
    f.actions = [1, 2, 3, 3, 3]
    f.refill = [5, 12, 20, 20, 20]
    f.rally = 10000
    f.ride_hits = 12
    f.point = 25
    f.status = 1200
    f.reduction = 0
    f.border = 600
    f.rate = 1
    f.border_guard = 0
    f.armor = dict.fromkeys(JOBS, [])
    f.enemy = [Threat("lock", False, 80, 1, 1, 0, 0)]
    return f


class Resource(unittest.TestCase):
    def setUp(self):
        self.f = synthetic()
        self.s = self.f.initial()
        self.front = JOBS[:3]
        self.cmd = dict.fromkeys(self.front, ("order", None))
        self.full = Move(self.front, self.cmd)

    def test_search_and_execution_agree_on_ct_boundary(self):
        actor = self.front[0]
        self.f.skills[actor]["order"]["interval_turn"] = 3
        self.f.skills[actor]["wait"] = fake_skill("wait")
        waiting = Move(self.front, {**self.cmd, actor: ("wait", None)})
        self.f.enemy = [Threat("one", True, 1, 1, 0, 0, 0)] * 9
        for turn in range(1, 10):
            self.assertEqual(self.s.turn, turn)
            ok = turn in (1, 5, 9)
            self.assertEqual(available(self.f, self.s, actor, "order"), ok)
            if not ok:
                next_turn = 5 if turn < 5 else 9
                with self.assertRaisesRegex(ValueError, f"冷却未结束.*最早 T{next_turn}"):
                    self.full.play(self.f, self.s.copy())
            (self.full if ok else waiting).play(self.f, self.s)
            self.f.receive(self.s)

    def test_cooldowns_follow_the_actor_across_windows(self):
        a, b, c = self.front
        for j in self.front:
            self.f.skills[j]["order"]["interval_turn"] = 3
            self.f.skills[j]["wait"] = fake_skill("wait")
        trigger = {a: ("dance", b), b: ("order", None), c: ("order", None)}
        self.s.sp[a] = 10
        self.s.od = 30000
        Move(self.front, trigger, "od", 3).play(self.f, self.s)
        self.assertEqual(self.s.cooldowns[b, "order"], 3)
        Move(self.front, {a: ("wait", None)}, "extra").play(self.f, self.s)
        self.assertEqual(self.s.cooldowns[b, "order"], 3)
        waiting = dict.fromkeys(self.front, ("wait", None))
        for n in (2, 1):
            Move(self.front, waiting, "od").play(self.f, self.s)
            self.assertEqual(self.s.cooldowns[b, "order"], n)
        with self.assertRaisesRegex(ValueError, "冷却未结束"):
            self.full.play(self.f, self.s.copy())
        self.f.skills[b]["cheer"] = fake_skill("again")
        Move(self.front, {**waiting, b: ("cheer", None)}).play(self.f, self.s)
        self.assertEqual(self.s.cooldowns, {})
        self.assertTrue(available(self.f, self.s, b, "order"))
        Move(self.front, self.cmd, "extra").play(self.f, self.s)
        self.assertEqual(self.s.cooldowns[b, "order"], 3)

    def test_only_the_actors_own_extra_can_bring_a_recast_forward(self):
        a, b, c = self.front
        self.f.skills[c]["order"]["interval_turn"] = 3
        self.f.skills[c]["wait"] = fake_skill("wait")
        self.f.skills[a]["cheer"] = fake_skill("again")
        self.f.enemy = [Threat("one", True, 1, 1, 0, 0, 0)] * 4
        for personal in (True, False):
            state = self.s.copy()
            state.sp[a] = 10
            trigger = ("cheer", None) if personal else ("dance", b)
            Move(self.front, {**self.cmd, a: trigger}).play(self.f, state)
            self.assertEqual(state.cooldowns[c, "order"], 3)
            extra = {j: ("wait" if j == c else "order", None) for j in state.pending}
            Move(self.front, extra, "extra").play(self.f, state)
            self.f.receive(state)
            reserve = JOBS[3:]
            Move(reserve, dict.fromkeys(reserve, ("order", None))).play(self.f, state)
            self.f.receive(state)
            self.assertEqual(state.cooldowns[c, "order"], 1 if personal else 2)
            Move(self.front, {**self.cmd, c: ("wait", None)}).play(self.f, state)
            self.f.receive(state)
            self.assertEqual(available(self.f, state, c, "order"), personal)
            if personal:
                self.full.play(self.f, state)
            else:
                with self.assertRaisesRegex(ValueError, "冷却未结束.*最早 T5"):
                    self.full.play(self.f, state)

    def test_ex_search_keeps_distinct_ct_histories(self):
        j, other = self.front[:2]
        self.f.skills[j]["order"]["interval_turn"] = 3
        self.full.play(self.f, self.s)
        self.assertNotIn((other, "order"), self.s.cooldowns)
        later = self.s.copy()
        later.cooldowns[j, "order"] = 2
        self.assertEqual(self.s.cooldowns[j, "order"], 3)
        self.assertFalse(available(self.f, later, j, "order"))
        self.assertTrue(available(self.f, later, other, "order"))
        pool = [(1, self.s, []), (1, later, []), (1, later.copy(), [])]
        self.assertEqual(len(varied(pool, 3)), 2)

    def test_order_of_income(self):
        self.s.front = JOBS[3:]
        self.s.turn = 2
        self.s.servants = frozenset(JOBS)
        self.f.begin(self.s, self.front)
        self.assertEqual(self.s.sp["recruit"], 8)
        self.assertEqual(self.s.sp["finish"], 9)
        self.assertEqual(self.s.od, 10000)
        self.s.turn += 1
        self.f.begin(self.s, self.front)
        self.assertEqual(self.s.od, 10000)

    def test_initial_front_and_one_time_gauge(self):
        self.f.begin(self.s, self.front)
        self.assertEqual(self.s.sp["recruit"], 6)
        self.full.play(self.f, self.s)
        self.assertEqual((self.s.gauge, self.s.od), (100, 10000))
        self.f.receive(self.s)
        Move(JOBS[3:], dict.fromkeys(JOBS[3:], ("order", None))).play(self.f, self.s)
        self.assertEqual(self.s.od, 10000)

    def test_paralysis(self):
        self.full.play(self.f, self.s)
        self.f.receive(self.s)
        with self.assertRaisesRegex(ValueError, "麻痹"):
            self.full.play(self.f, self.s)

    def test_taunt_targets_only_user(self):
        self.f.enemy = [Threat("one", True, 80, 1, 0, 0, 0)]
        self.full.play(self.f, self.s)
        self.s.protection = (("field", "taunt", 0.5),)
        self.assertEqual(set(self.f.receive(self.s)), {"field"})

    def test_cannot_spend_promised_sp(self):
        front = ("recruit", "finish", "critical")
        self.s.sp.update(recruit=6, finish=11)
        with self.assertRaisesRegex(ValueError, "11 SP"):
            Move(
                front,
                dict(
                    recruit=("dance", "finish"), finish=("execute", None), critical=("order", None)
                ),
            ).play(self.f, self.s)

    def test_paid_extra_and_no_swap(self):
        self.f.begin(self.s, self.front)
        self.cmd["recruit"] = ("dance", "tempo")
        self.full.play(self.f, self.s)
        self.assertEqual(self.s.sp["tempo"], 9)
        self.assertEqual(self.s.pending, ("recruit",))
        with self.assertRaises(ValueError):
            self.f.receive(self.s)
        with self.assertRaises(ValueError):
            Move(self.front[::-1], {"recruit": ("order", None)}, "extra").play(self.f, self.s)
        Move(self.front, {"recruit": ("order", None)}, "extra").play(self.f, self.s)
        self.assertFalse(self.s.pending)

    def test_full_morale_price(self):
        with self.assertRaisesRegex(ValueError, "士气"):
            self.f.fee("field", "zone", 9)
        self.assertEqual(self.f.fee("field", "zone", 10), (8, 8))

    def test_no_automatic_charge(self):
        with self.assertRaisesRegex(ValueError, "不足"):
            Move(self.front, self.cmd, "od", 5, True).play(self.f, self.s)

    def test_rejected_preparation_does_not_mask_valid_sibling(self):
        front = ("recruit", "critical", "tempo")
        self.s.locked = frozenset(set(JOBS) - set(front))
        self.s.dp["tempo"] = 9000
        self.s.sp["tempo"] = 12
        cmd = dict.fromkeys(front, ("order", None))
        good = Move(front, cmd)
        low_dp = Move(front, dict(cmd, tempo=("cheer", None)))
        counts = Counter()
        with patch("hbr.ex_search.choices", return_value=[low_dp, good]):
            found = list(advance(self.f, self.s, [], counts))
        self.assertEqual(counts["unsafe"], 1)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][1][0].commands, cmd)
        self.assertEqual(self.s.dp["tempo"], 9000)

    def test_insert_needs_gauge_before_selection(self):
        with self.assertRaisesRegex(ValueError, "尚未充满"):
            simulate(self.f, [self.full, Move(self.front, self.cmd, "od", 1)])

    def test_insert_needs_an_attack_window(self):
        self.s.od = 10000
        self.f.initial = lambda: self.s
        with self.assertRaisesRegex(ValueError, "需要有攻击动作"):
            simulate(self.f, [self.full, Move(self.front, self.cmd, "od", 1)])

    def test_od_stock(self):
        self.s.od = 50000
        self.s.budget = 4
        with self.assertRaisesRegex(ValueError, "不足"):
            Move(self.front, self.cmd, "od", 5).play(self.f, self.s)

    def test_od_sequence(self):
        self.s.od = 50000
        receipt = Move(self.front, self.cmd, "od", 5, True).play(self.f, self.s)
        self.assertEqual(receipt["od_ready"], 300)
        self.assertEqual(self.s.left, 2)
        self.assertEqual(self.s.budget, 4)
        self.assertEqual(self.s.sp["finish"], 25)
        with self.assertRaises(ValueError):
            self.full.play(self.f, self.s)
        with self.assertRaises(ValueError):
            Move(self.front, self.cmd, "od", 1).play(self.f, self.s)

    def test_rush_requires_full_shield(self):
        self.s.dp["rush"] -= 1
        with self.assertRaisesRegex(ValueError, "满值"):
            Move(
                JOBS[3:], dict(finish=("order", None), rush=("expose", None), tempo=("order", None))
            ).play(self.f, self.s)

    def test_half_dp_checked_at_selection(self):
        front = JOBS[3:]
        self.s.sp["tempo"] = 20
        move = Move(
            front, dict(finish=("order", None), tempo=("cheer", None), rush=("order", None))
        )
        self.s.dp["tempo"] = 9999
        with self.assertRaisesRegex(ValueError, "不足一半"):
            move.play(self.f, self.s.copy())
        self.s.dp["tempo"] = 10000
        move.play(self.f, self.s)

    def test_prerequisites(self):
        self.cmd["recruit"] = ("blast", None)
        with self.assertRaisesRegex(ValueError, "六人.*手下状态"):
            self.full.play(self.f, self.s)

    def test_cannot_end_on_charge(self):
        with self.assertRaisesRegex(ValueError, "末行"):
            simulate(self.f, [self.full])

    def test_shielded_prefix(self):
        self.cmd["recruit"] = ("blast", None)
        for kit in self.f.kits.values():
            kit.profile.power = lambda k: 1
        with self.assertRaisesRegex(ValueError, "同一自然回合"):
            simulate(self.f, [Move(self.front, self.cmd, enemy=True)])

    def test_no_double_selection(self):
        with self.assertRaisesRegex(ValueError, "选招角色"):
            Move(self.front, {}).play(self.f, self.s)

    def test_grid_covers_spread(self):
        grid = scenario_grid(self.f)
        self.assertEqual(len(set(grid)), 144)
        self.assertIn(Scenario(1.1, 0.9, True, setup_crits=True), grid)
        self.assertTrue(any(sc.mastery for sc in grid))


class Proposal(unittest.TestCase):
    def setUp(self):
        self.flow = synthetic()
        self.op = Move(JOBS[:3], dict.fromkeys(JOBS[:3], ("order", None)))
        self.raw = self.op.export(self.flow)

    def test_round_trip(self):
        self.assertEqual(decode_move(self.flow, self.raw), self.op)

    def test_no_derived_state(self):
        for field in (
            "damage",
            "after",
            "before",
            "od",
            "level",
            "roll",
            "verified",
            "score",
            "turn",
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                decode_move(self.flow, {**self.raw, field: 1})

    def test_unknown_and_derived_cost(self):
        for move in [
            dict(skill="missing"),
            dict(skill="hold", resolved=0),
            dict(skill="hold", target="finish"),
            dict(skill="grant"),
        ]:
            self.raw["actions"]["recruit"] = move
            with self.assertRaises(ValueError):
                decode_move(self.flow, self.raw)

    def test_type_and_range(self):
        for field, v in (
            ("open", True),
            ("open", 6),
            ("open", -1),
            ("special", 1),
            ("enemy", "yes"),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                decode_move(self.flow, {**self.raw, field: v})

    def test_wrong_problem(self):
        p = Problem.__new__(Problem)
        p.bind = dict(edition=8, at="today", target=500, tables={"table": "original"})
        for field, v in (("edition", 9), ("at", "yesterday"), ("target", 0), ("tables", {})):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "不一致"):
                p.verify(dict(format=FORMAT, inputs={**p.bind, field: v}, party={}, moves=[]))

    def test_condition_does_not_give_free_bonus(self):
        item = dict(
            parts=[dict(elements=[], skill_type="AttackUp", power=[0.2], cond="OnlySometimes")]
        )
        self.assertFalse(effects([item], "Dark"))
        part = dict(elements=[], skill_type="AttackUp", power=[0.2])
        for row in (dict(parts=[part], activ_rate=50), dict(parts=[dict(part, hit_condition="x")])):
            self.assertFalse(effects([row], "Dark"))
        self.assertEqual(effects([dict(parts=[part])], "Dark")["AttackUp"], 0.2)


class Equipment(unittest.TestCase):
    def test_half_dp_is_not_free_gear(self):
        p = dict(skill_type="GiveAttackBuffUp", power=[0.1])
        row = dict(condition="DpRate()>=0.5", parts=[p])
        self.assertFalse(effects([row], "Dark"))
        self.assertEqual(effects([row], "Dark", allow_half_dp=True), {"GiveAttackBuffUp": 0.1})
        row["parts"] = [dict(p, skill_type="AttackUp")]
        self.assertFalse(effects([row], "Dark"))
        with self.assertRaises(ValueError):
            effects([row], "Dark", allow_half_dp=True)

    def test_malformed_loadouts_are_refused_before_indexing(self):
        arm = Armory.__new__(Armory)
        team = {j: Obj(style=j, card=dict(chara_label=j)) for j in JOBS}
        picks = {j: dict(style=j, support="valid", items=[]) for j in JOBS}
        for value in ({}, [], True, 0, None, ""):
            for field in ("support", "style", "items"):
                first = dict(picks[JOBS[0]])
                first[field] = [value] if field == "items" else value
                with self.subTest(value=value, field=field), self.assertRaises(ValueError):
                    arm.build(team, "Dark", {**picks, JOBS[0]: first})

    def test_separate_dp_and_hp_earrings(self):
        def bonus(**scale):
            part = dict(skill_type="AttackUpRangeByHit", power=[0.05, 0.15], multipliers=scale)
            return effects([dict(parts=[part])], "Dark")

        self.assertEqual(bonus(dp=1, hp=0), {"attack_dp": 0.05})
        self.assertEqual(bonus(dp=0, hp=1), {"attack_hp": 0.05})
        for scale in ({}, dict(dp=1, hp=1), dict(dp=0, hp=0)):
            with self.assertRaisesRegex(ValueError, "耳环"):
                bonus(**scale)

    def test_distinguish_rings_with_the_same_name_and_gems(self):
        arm = Armory.__new__(Armory)
        arm.samples, arm.items, arm.slots = {}, {}, {}
        arm.cat = Obj(title=lambda group, item: "戒指")
        for k, stat in [("a", "Power"), ("b", "Dexterity")]:
            spec = dict(id=k, soul_level=0, gems=[dict(stat="dex", value=3)])
            arm.samples[k] = dict(item_id=k), spec
            arm.items[k] = dict(kind="accessories", effects=[dict(type=stat, value=[11])])
            arm.slots[k] = "ring"
        self.assertEqual(arm.describe("a"), "戒指（力11，词条巧+3）")
        self.assertEqual(arm.describe("b"), "戒指（巧11，词条巧+3）")


class Timing(unittest.TestCase):
    def setUp(self):
        f = synthetic()
        f.attacks = {}
        f.element = "Dark"
        f.rule = "D"
        f.fight = dict(battle=dict(dl=[40], hl=[100], bn=[dict(d=[8, 200], r=[["Dark", -50]])]))
        f.defines = dict(ELEMENT_GAUGE_FULL_DAMAGE_RATE_LIMIT_UP=100)
        f.config["constants"] = dict(initial_damage_rate=100)
        f.exceed_bonus = dict(MAX_DEBUFF_UP=0)
        self.f = f
        self.combat = Combat(f, Scenario(jewels=False))

    def sample(self, tag):
        base = dict(skill_type="AttackSkill", elements=["Dark"], hits=[])
        op = "Fragile" if tag == "expose" else "DefenseDown"
        lower = dict(skill_type=op, power=[0.25], elements=[], effect=dict(exitCond="EnemyTurnEnd"))
        secondary = [lower]
        if tag == "zone":
            secondary = [
                lower,
                lower,
                dict(skill_type="Zone", power=[1.5], elements=["Dark"]),
                lower,
                lower,
            ]
        delayed = tag in ("expose", "shred")
        parts = [base] + [
            dict(p, hits=[dict(type="Main", id=99) if delayed else dict(type="Before", id=i)])
            for i, p in enumerate(secondary, 1)
        ]
        branch = dict(parts=parts, hit_count=2, hits=[dict(type="Main", id=i) for i in (1, 2)])
        if tag == "execute":
            return dict(hit_count=2, parts=[dict(skill_type="SkillSwitch", strval=[branch])])
        if tag == "zone":
            return dict(hit_count=2, parts=[dict(skill_type="SkillCondition", strval=[branch] * 6)])
        return branch

    def observe_casts(self, actor, tag):
        raw = self.sample(tag)
        self.f.skills[actor][tag] = raw
        self.f.attacks[actor, tag] = bind_attack(raw, tag, "Dark")
        trace = []

        def hit(*args):
            trace.append((self.combat.zone, sum(map(sum, self.combat.debuff.values()))))
            return dict(damage=1)

        row = dict(
            idx=1,
            turn=1,
            phase="natural",
            special=False,
            enemy=False,
            moves=[(actor, tag, None, 0)],
            morale={actor: 10},
        )
        with patch.object(self.combat, "hit", side_effect=hit), patch("hbr.ex_damage.calculator"):
            self.combat.run([row])
        return trace

    def test_before_zone_applies_to_own_hit(self):
        self.assertEqual(self.observe_casts("field", "zone"), [(0.5, 0.5)])

    def test_before_defense_down_applies_to_own_hit(self):
        self.assertEqual(self.observe_casts("finish", "execute"), [(0, 0.25)])

    def test_main99_after_each_cast(self):
        for tag in ("shred", "expose"):
            self.combat.debuff.clear()
            self.assertEqual(self.observe_casts("rush", tag), [(0, 0), (0, 0.25)])

    def test_debuff_event_required(self):
        for events in (
            None,
            [],
            [dict(type="After", id=1)],
            [dict(type="Main", id=2)],
            [dict(type="Main", id=99)] * 2,
            [dict(type="Before", id=1)],
        ):
            raw = self.sample("expose")
            raw["parts"][1]["hits"] = events
            with self.subTest(events=events), self.assertRaisesRegex(ValueError, "时机"):
                bind_attack(raw, "expose", "Dark")

    def test_mixed_branch_or_main_order_rejected(self):
        raw = self.sample("zone")
        branch = raw["parts"][0]["strval"][-1]
        branch["parts"][4]["hits"] = [dict(type="Main", id=99)]
        with self.assertRaisesRegex(ValueError, "时机"):
            bind_attack(raw, "zone", "Dark")
        raw = self.sample("shred")
        raw["hits"].reverse()
        with self.assertRaisesRegex(ValueError, "段序"):
            bind_attack(raw, "shred", "Dark")

    def test_attack_sources(self):
        p = dict(
            skill_type="AttackUp",
            elements=["Dark"],
            target_type="AllyAll",
            effect=dict(limitType="Only", exitCond="PlayerTurnEnd", exitVal=[3, 0]),
        )
        check_attack_up(dict(parts=[p]), "flare", "Dark")
        for update in (
            dict(elements=[]),
            dict(target_type="AllyFront"),
            dict(effect=dict(p["effect"], limitType="Default")),
            dict(effect=dict(p["effect"], exitVal=[5, 0])),
        ):
            with self.subTest(update=update), self.assertRaisesRegex(ValueError, "攻击增益"):
                check_attack_up(dict(parts=[dict(p, **update)]), "flare", "Dark")

    def test_attack_maximum_uses_independent_lifetimes(self):
        front = JOBS[:3]
        key = "attack"
        for long, short in ((0.4, 0.2), (0.2, 0.4)):
            for order in (((long, 3), (short, 1)), ((short, 1), (long, 3))):
                for value, duration in order:
                    p = dict(
                        skill_type="AttackUp",
                        target_type="AllyFront",
                        effect=dict(exitCond="PlayerTurnEnd", exitVal=[duration, 0]),
                    )
                    self.combat.give(dict(front=front), p, key, value)
                self.assertEqual(self.combat.get(front[0], key), 0.4)
                self.assertEqual(self.combat.get(JOBS[-1], key), 0)
                self.combat.tick([front[0]])
                self.assertEqual(self.combat.get(front[0], key), long)
                self.assertEqual(self.combat.get(front[1], key), 0.4)
                for _ in range(3):
                    self.combat.tick(front)
                self.assertFalse(self.combat.get(front[0], key))


class Damage(unittest.TestCase):
    def setUp(self):
        self.values = dict(
            initial_damage_rate=100,
            damage_decay_threshold=10**9,
            damage_decay_parameter_a=2 * 10**9,
            damage_decay_parameter_b=2013752707,
            damage_decay_parameter_c=7e-10,
        )
        self.battle = dict(dl=[25], hl=[100], bn=[dict(d=[8, 200])])
        self.skill = dict(
            label="test", hit_count=2, hits=[], parts=[dict(multipliers=dict(dp=1, hp=1, dr=1))]
        )
        self.target = Target(self.battle, self.values, 100)

    def hit(self, power=100):
        return self.target.strike(1, "a", self.skill, power, 1, 0, 0, [], exceeded=True)

    def test_break_hit_no_spill_or_dr(self):
        rec = self.hit()
        self.assertEqual((rec["dp"], rec["hp"], rec["dr"]), (0, 50, 104))
        self.assertEqual(self.target.broken, dict(row=1, actor="a", hit=1))

    def test_attack_bonus_changes_at_the_breaking_hit(self):
        # A shield-only bonus enables the break but never buffs a following HP hit.
        rec = self.target.strike(
            1, "a", self.skill, 40, 1, 0.1, 0, [], exceeded=True, dp_bonus=0.25
        )
        self.assertEqual((rec["dp"], rec["hp"], rec["damage"]), (0, 78, 47))

    def test_shield_does_not_gain_destruction(self):
        rec = self.hit(20)
        self.assertEqual((rec["dp"], rec["hp"], rec["dr"]), (5, 100, 100))

    def test_untrusted_weights(self):
        self.skill["hits"] = [dict(type="Main", power_ratio=0.9)]
        with self.assertRaisesRegex(ValueError, "分配"):
            self.hit()

    def test_decay_per_cast(self):
        self.assertEqual(decay(10**9, self.values), 10**9)
        self.assertLess(decay(2 * 10**9, self.values), 2 * 10**9)
        self.assertGreater(decay(2 * 10**9, self.values), 10**9)
        self.assertNotEqual(decay(2 * 10**9, self.values), 2 * decay(10**9, self.values))

    def test_unknown_enemy(self):
        with self.assertRaisesRegex(ValueError, "倒地"):
            enemy_actions(dict(base_param=dict(break_down_turn=1)))
