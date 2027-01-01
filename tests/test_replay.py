import copy
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

from hbr.__main__ import EXAMPLES, compare, export, parser, run
from hbr.account import review_account
from hbr.cost import effective_cost
from hbr.files import decode, load
from hbr.loadout import extra_unlock
from hbr.mechanics import hit_points
from hbr.render import model_credit
from hbr.replay import replay
from hbr.view import page


class Cells(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.cells = []
        self.scripts = 0
        self.feed(markup)

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.scripts += 1
        if tag == "td" and "data-seat" in dict(attrs):
            self.cells.append(dict(attrs))


class Demo(unittest.TestCase):
    def setUp(self):
        self.plan = load(EXAMPLES / "plan.json")
        self.user = load(EXAMPLES / "account.json")
        self.rows = self.plan["rows"]
        self.actors = self.plan["members"]

    def run_plan(self):
        return replay(self.plan, self.user)

    def fails(self, message):
        with self.assertRaisesRegex(ValueError, message):
            self.run_plan()

    def test_model_is_explicit_for_all_three_commands(self):
        common = ["--account", "a", "--data", "d", "--out", "out"]
        when = ["--at", "2027-01-01T14:00+09:00", "--event", "108"]
        for cmd in [["check", "p"], ["solve-ex", *when], ["verify-ex", "p", *when]]:
            with self.subTest(command=cmd[0]):
                args = parser().parse_args(cmd + common + ["--model", "Demo", "--model-version", "2"])
                self.assertEqual(model_credit(args.model, args.model_version), "Demo · 2")
                args = parser().parse_args(cmd + common + ["--model-version", "2"])
                with self.assertRaisesRegex(ValueError, "--model"):
                    run(args)

    def test_model_name_without_version_is_not_a_version_claim(self):
        self.assertEqual(model_credit("  例子  ", None), "例子 · 版本未确认")
        html = page(self.plan, self.run_plan(), credit=model_credit(None, None))
        self.assertNotIn('class="planner"', html)
        self.assertEqual(html, (EXAMPLES / "preview.html").read_text(encoding="utf-8"))

    def test_model_fields_are_short_printable_text(self):
        for bad in ["", "   ", "a" * 49, "a\nb", "a\u202eb", "a\x00", False, {}, 1]:
            with self.subTest(value=bad):
                with self.assertRaises(ValueError):
                    model_credit(bad, None)
                with self.assertRaises(ValueError):
                    model_credit("Demo", bad)

    def test_credit_is_text_in_title_and_shared_header(self):
        credit = model_credit('</title><script>x</script>', '4 & "test"')
        html = page(self.plan, self.run_plan(), credit=credit)
        self.assertNotIn(credit, html)
        self.assertIn("<title>&lt;/title&gt;", html)
        self.assertIn("&lt;/script&gt; · 4 &amp; &quot;test&quot;</bdi>", html)
        self.assertEqual(Cells(html).scripts, 1)
        self.assertEqual(html.count('class="planner"'), 1)
        self.assertLess(html.index('class="planner"'), html.index("</header>"))

    def test_model_label_cannot_change_the_plan_or_ledger(self):
        original = copy.deepcopy(self.plan)
        with tempfile.TemporaryDirectory() as tmp:
            plain, signed = Path(tmp) / "plain", Path(tmp) / "signed"
            export(self.plan, self.user, plain)
            export(self.plan, self.user, signed, credit=model_credit("Example", "v1"))
            self.assertEqual(
                (plain / "ledger.json").read_bytes(), (signed / "ledger.json").read_bytes()
            )
            self.assertIn("Example · v1", (signed / "axis.html").read_text(encoding="utf-8"))
        self.assertEqual(self.plan, original)

    def test_replay_and_real_difference(self):
        report = self.run_plan()
        h = report["history"]
        self.assertEqual(h[0]["before"]["b"], 13)
        self.assertEqual([x["od_end"] for x in h], [3675, 3675, 3900, 5425])
        self.assertEqual(h[1]["after"]["b"], 0)
        self.assertEqual(h[-1]["before"]["f"], 16)
        self.assertEqual(h[-1]["dp"]["b"], 1800)
        difference = compare(report, load(EXAMPLES / "observations.json"))
        self.assertEqual(
            difference["first_difference"],
            dict(row=2, field="before", actor="b", planned=7, observed=6, difference=-1),
        )

    def test_order_and_first_difference(self):
        report = self.run_plan()
        self.assertEqual(
            compare(
                report,
                [
                    dict(row=2, field="before", actor="b", actual=3),
                    dict(row=1, field="od_end", actual=0),
                ],
            )["first_difference"]["row"],
            1,
        )
        self.assertIsNone(
            compare(report, [dict(row=1, field="od_end", actual=3675)])["first_difference"]
        )

    def test_early_credit(self):
        self.actors["a"]["skills"]["guard"]["refund"] = {"to": "front", "value": 10}
        self.actors["b"]["sp"] = 0
        self.fails("仅 5")

    def test_refund_must_respect_intermediate_cap(self):
        self.actors["a"]["skills"]["guard"]["refund"] = {"to": "front", "value": 9}
        self.actors["c"]["sp"] = 14
        self.assertEqual(self.run_plan()["history"][0]["after"]["c"], 14)

    def test_sp_short_by_one(self):
        self.actors["b"]["sp"] -= 1
        self.fails("第 2 行.*需 7 SP.*仅 6")

    def test_locked_or_extra(self):
        self.rows[1]["seats"][0], self.rows[1]["seats"][5] = (
            self.rows[1]["seats"][5],
            self.rows[1]["seats"][0],
        )
        self.fails("追加不能换位")

    def test_extra_actor(self):
        self.rows[1]["actions"]["a"] = "normal"
        self.fails("应操作")

    def test_unknown_actor(self):
        self.rows[0]["seats"][4] = "z"
        self.fails("六个座位")

    def test_order_insertion(self):
        self.rows[1]["phase"] = "natural"
        self.fails("追加回合")

    def test_illegal_position(self):
        self.rows[0]["actions"]["d"] = "normal"
        self.fails("应操作")

    def test_insufficient_od(self):
        self.plan["initial_od"] = 9999
        self.fails("OD1")

    def test_budget(self):
        self.plan["budget"] = 0
        self.fails("余 0 格")

    def test_extra_does_not_spend_od_turn(self):
        self.plan["initial_od"] = 20000
        self.rows[0]["open"] = 2
        self.fails("OD 未结束")

    def test_no_false_override(self):
        self.rows[0]["od_end"] = 50000
        self.fails("不支持的字段")

    def test_cost_evidence(self):
        self.rows[0]["actions"]["b"] = {"skill": "rally", "resolved": 0}
        self.fails("费用依据")

    def test_target_is_front(self):
        self.rows[-1]["actions"]["d"]["target"] = "b"
        self.fails("有效目标")

    def test_missing_equipment(self):
        self.actors["d"]["gear"] = ["SpPendant"]
        self.fails("仅有 1 件")

    def test_unknown_stock(self):
        self.user["equipment"]["necklace"][0]["count_status"] = "unknown"
        self.fails("仅有 0 件")

    def test_unowned_style(self):
        self.user["styles"]["Sampleb"]["owned"] = False
        self.fails("未持有")

    def test_wrong_turn(self):
        self.rows[-1]["turn"] = 3
        self.fails("应为 T2")

    def test_no_swap(self):
        self.rows[2]["enemy"]["status"][0]["kind"] = "no_swap"
        self.fails("限制切换")

    def test_paralysis_and_confusion(self):
        self.rows[-1].update(
            seats=list("abc def".replace(" ", "")), actions={a: "normal" for a in "abc"}
        )
        for k in ("paralysis", "confusion"):
            self.rows[2]["enemy"]["status"][0]["kind"] = k
            self.fails(k)

    def test_seal(self):
        self.rows[2]["enemy"]["status"] = [dict(kind="seal", targets=["d"], turns=1)]
        self.fails("seal")
        self.rows[-1]["actions"]["d"] = "normal"
        self.run_plan()

    def test_break_rejected(self):
        self.rows[2]["enemy"]["damage"]["a"] = 5000
        self.fails("耗尽")

    def test_cooldown(self):
        self.actors["a"]["skills"]["guard"]["cooldown"] = 1
        self.rows[2]["actions"]["a"] = "guard"
        self.fails("冷却")

    def test_use_cap(self):
        self.actors["a"]["skills"]["guard"]["uses"] = 1
        self.rows[2]["actions"]["a"] = "guard"
        self.fails("次数不足")

    def test_gauge_only_once(self):
        self.plan["exceed"] = "Dark"
        h = self.run_plan()["history"]
        self.assertEqual([x["od_end"] for x in h], [13675, 13675, 13900, 15425])
        self.assertEqual(h[0]["exceed"], 100)
        self.plan["squad"] = "31C"
        self.user["squad_sync"] = {"31C": 3}
        self.fails("不能同时")

    def test_full_sync_and_loss(self):
        self.plan["squad"] = "31C"
        self.user["squad_sync"] = {"31C": 3}
        self.plan["mode"] = "normal"
        self.actors["a"]["skills"]["guard"].update(hits=300)
        self.rows[2]["actions"].update({k: "normal" for k in "def"})
        self.rows[2]["enemy"]["gauge_hits"] = 2
        h = self.run_plan()["history"]
        self.assertEqual(h[0]["sync"], 1000)
        self.assertEqual(h[0]["costs"]["b"], 5)
        self.assertEqual(h[1]["costs"], {"b": 6})
        self.assertEqual(h[2]["sync"], 940)
        self.assertEqual(h[3]["od_nominal"], 3250)
        del self.rows[2]["actions"]["d"]
        self.fails("应操作")

    def test_replay_has_no_side_effect(self):
        before = copy.deepcopy(self.plan)
        self.assertEqual(self.run_plan(), self.run_plan())
        self.assertEqual(before, self.plan)

    def test_html_and_seats(self):
        html = page(self.plan, self.run_plan())
        self.assertEqual(html, (EXAMPLES / "preview.html").read_text(encoding="utf-8"))
        parser = Cells(html)
        self.assertEqual(len(parser.cells), 24)
        self.assertEqual([c["data-seat"] for c in parser.cells], list("012345") * 4)
        self.assertEqual(
            [x["data-person"] for x in parser.cells[-6:]], ["小凛", "陆", "雪", "阿澄", "铃音", "千夏"]
        )
        self.assertEqual(len([x for x in parser.cells[6:12] if x["class"] != "bench"]), 1)
        self.assertNotIn("https://", html)

    def test_title_is_text(self):
        self.plan["title"] = "</title><script>bad()</script>"
        self.actors["b"]["name"] = '"><script>bad()</script>'
        html = page(self.plan, self.run_plan())
        self.assertEqual(Cells(html).scripts, 1)
        self.assertIn("&lt;script&gt;", html)

    def test_writes_new_files_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "output"
            export(self.plan, self.user, dst)
            self.assertEqual(set(x.name for x in dst.iterdir()), {"axis.html", "ledger.json"})
            with self.assertRaises(ValueError):
                export(self.plan, self.user, dst)

    def test_positive_unlock(self):
        parts = [
            dict(skill_type="AdditionalHitOnSpecifiedSkill", sv="p", strval=[-1, {"label": "Flash"}]),
            dict(skill_type="AdditionalTurn", target_type="Self", label="p"),
        ]
        card = {"limit_break": {"bonus_per_level": [dict(step=4, bonus=[{"parts": parts}])]}}
        self.assertEqual(extra_unlock(card, "Flash"), 4)
        self.assertIsNone(extra_unlock(card, "Other"))

    def test_ep_windows(self):
        b = self.actors["b"]
        b["ep"] = dict(start=9, cap=10, od=5, od_cap=20, turn=1)
        b["skills"]["rally"]["gain_ep"] = 3
        b["skills"]["boost"].update(resource="ep")
        ledger = self.run_plan()
        h = ledger["history"]
        self.assertEqual([r["ep_before"]["b"] for r in h], [14, 17, 10, 10])
        self.assertEqual(h[1]["ep_after"]["b"], 10)
        self.assertEqual(h[1]["costs"]["b"], 0)
        self.assertIn("铃音 17→10", page(self.plan, ledger))
        self.assertEqual(
            compare(ledger, [dict(row=2, actor="b", field="ep_before", actual=16)])["first_difference"][
                "difference"
            ],
            -1,
        )
        b["ep"]["start"] = 0
        self.assertEqual(
            [r["ep_before"] for r in self.run_plan()["history"]],
            [{"b": 5}, {"b": 8}, {"b": 1}, {"b": 2}],
        )

    def test_ep_no_cross_payment(self):
        b = self.actors["b"]
        b["ep"] = dict(start=7, cap=10)
        b["skills"]["boost"]["resource"] = "ep"
        self.rows[1]["actions"]["b"].update(resolved=0, reason="not allowed")
        self.fails("EP 技不能")

    def test_all_sp_execution(self):
        self.actors["c"].update(sp=20, sp_cap=30, reduction=1)
        self.actors["a"]["skills"]["guard"]["refund"] = dict(to="front", value=7)
        self.actors["c"]["skills"]["shatter"]["cost"] = "all"
        r = self.run_plan()["history"][0]
        self.assertEqual((r["before"]["c"], r["costs"]["c"], r["after"]["c"]), (25, 30, 0))
        self.rows[0]["actions"]["c"] = dict(skill="shatter", resolved=2, reason="not allowed")
        self.fails("不能改费")

    def test_all_sp_no_early_credit(self):
        self.actors["f"]["sp"] = 0
        self.actors["f"]["skills"]["final"]["cost"] = "all"
        self.rows[:] = [
            dict(
                phase="natural",
                turn=1,
                seats=list("fabcde"),
                actions={"f": "final", "a": "guard", "b": "rally"},
            )
        ]
        self.actors["a"]["skills"]["guard"]["refund"] = dict(to="front", value=5)
        self.fails("需要正余额")


class Arithmetic(unittest.TestCase):
    def test_flat_reduction(self):
        self.assertEqual(effective_cost(5, reduction=7), 0)
        with self.assertRaises(ValueError):
            effective_cost(2, highboost=True, reduction=1)

    def test_drive_rounding(self):
        self.assertEqual(hit_points(250, 3, native=1, drive=(0.06, 0.12, 1, 10)), 795)
        self.assertEqual(hit_points(25, 3, native=1, drive=(0.06, 0.12, 1, 10)), 78)

    def test_json(self):
        for raw in [b'{"a":1,"a":2}', b"[NaN]", b"[1e500]", b"[Infinity]"]:
            with self.assertRaises(ValueError):
                decode(raw)
        with self.assertRaises(ValueError):
            review_account(dict(styles={}, profile="not gameplay data"))
        with self.assertRaises(ValueError):
            review_account(dict(styles={"Hero": {"owned": True, "breakthrough": True}}))
