"""Synthetic style mapping and editor regressions. No image assets or game data."""

import base64
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from hbr import portraits, workbench
from hbr.__main__ import EXAMPLES
from hbr.files import load, pretty, write
from hbr.render import render
from hbr.replay import replay
from hbr.view import guide

FIRST = "HeroScout_R3_Thumbnail.webp"
SECOND = "HeroSupport_R3a_Thumbnail.webp"


def container(width=16):
    """A minimal synthetic fixture header, not a decodable portrait."""
    size = width.to_bytes(2, "little")
    header = b"VP8 " + (10).to_bytes(4, "little") + bytes(3) + bytes([157, 1, 42]) + size * 2
    return b"RIFF" + (4 + len(header)).to_bytes(4, "little") + b"WEBP" + header


class LocalIcons(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve()
        for mod in (portraits, workbench):
            p = patch.object(mod, "PROJECT", self.project)
            p.start()
            self.addCleanup(p.stop)
        self.local = self.project / "local"
        self.icons = self.local / "icons"
        self.icons.mkdir(parents=True)
        self.data = self.local / "jp"
        self.card = {"image": FIRST, "label": "Samplea", "tier": "SS", "skills": []}
        self.account = {"styles": {"Samplea": {"owned": True}}}

    def test_strict_filenames(self):
        for s in (FIRST, SECOND):
            self.assertEqual(portraits.thumbnail_name({"image": s}), s)
        for s in (
            "",
            False,
            1,
            {},
            "../" + FIRST,
            "..\\" + FIRST,
            "//example.invalid/" + FIRST,
            "https://example.invalid/" + FIRST,
            "file:" + FIRST,
            FIRST + "#x",
            FIRST + "\n",
            SECOND + ".svg",
            "Card.png",
            "a" * 150 + FIRST,
            FIRST + "?token",
            "%2e%2e" + FIRST,
        ):
            self.assertIsNone(portraits.thumbnail_name({"image": s}))

    def test_no_guess_by_character_or_title(self):
        self.assertIsNone(portraits.read_thumbnail(self.card))
        write(self.icons / SECOND, container(12))
        self.assertIsNone(portraits.read_thumbnail(self.card))
        write(self.icons / FIRST, container())
        self.assertEqual(portraits.read_thumbnail(self.card), container())

    def test_invalid_container(self):
        for data in (
            b"",
            b"<svg/>",
            container()[:-1],
            container(0),
            container(900),
            bytes(160000),
            container()[:12] + b"VP8X" + container()[16:],
        ):
            self.assertFalse(portraits.webp(data))
        write(self.icons / FIRST, b"not a webp")
        self.assertEqual(portraits.portrait(self.card, "title"), "")

    def test_symlinks_are_not_embedded(self):
        other = self.project / FIRST
        write(other, container())
        try:
            (self.icons / FIRST).symlink_to(other)
        except (NotImplementedError, OSError):
            self.skipTest("Symlinks unavailable")
        self.assertIsNone(portraits.read_thumbnail(self.card))
        self.icons.rename(self.local / "saved")
        self.icons.symlink_to(self.project, target_is_directory=True)
        self.assertIsNone(portraits.read_thumbnail(self.card))

    def test_style_bound_to_character_and_seat(self):
        plan = load(EXAMPLES / "plan.json")
        ledger = replay(plan, load(EXAMPLES / "demo-account.json"))
        layout = guide(plan, ledger)
        catalog = SimpleNamespace(styles={"Samplea": self.card, "Other": {"image": SECOND}})
        old = render(layout, catalog)
        self.assertNotIn("<img ", old)
        write(self.icons / FIRST, container(16))
        write(self.icons / SECOND, container(32))
        m = layout["members"][0]
        m.update(support_id="Other", support_label='"><script>bad()</script>')
        new = render(layout, catalog)
        n = sum("a" in row["actions"] for row in plan["rows"])
        self.assertGreater(n, 0)
        self.assertEqual(new.count("<img "), 2 + n + 1)
        self.assertEqual(new.count(base64.b64encode(container(16)).decode()), n + 2)
        self.assertEqual(new.count(base64.b64encode(container(32)).decode()), 1)
        self.assertNotIn("<script>bad()", new)
        for term in ("http:", "https:", "file:", FIRST, SECOND):
            self.assertNotIn(term, new)
        self.assertIn("img-src data:", new)
        (self.icons / FIRST).unlink()
        (self.icons / SECOND).unlink()
        self.assertEqual(render(layout, catalog), old)

    def test_roster_portrait_dimensions_share_one_size(self):
        sheet = (EXAMPLES.parent / "hbr" / "axis.css").read_text(encoding="utf-8")
        self.assertIn("width:var(--portrait);height:var(--portrait)", sheet)
        for rule in sheet.split("}"):
            head, _, body = rule.rpartition("{")
            if head.strip().endswith((".identity img", ".partner img")):
                self.assertIn("--portrait:", body)
                self.assertNotIn("width:", body)
                self.assertNotIn("height:", body)

    def test_private_editor(self):
        write(self.project / "index.html", (EXAMPLES.parent / "index.html").read_bytes())
        text = "</script><script>bad()</script>"
        write(
            self.data / "styles.json", pretty([dict(self.card, name=text, ignored="unused-data")])
        )
        src = self.local / "original.json"
        write(src, pretty(self.account))
        out = self.local / "edit.html"
        workbench.workbench(self.data, src, out)
        html = out.read_text(encoding="utf-8")
        self.assertNotIn(text, html)
        self.assertNotIn("unused-data", html)
        self.assertIn('src="../workbench.js"', html)
        state = json.loads(html.split('id="initial">')[1].split("</script>")[0])
        self.assertEqual(state["tables"]["styles"][0]["name"], text)
        self.assertEqual(state["account"], self.account)
        self.assertEqual(src.read_text(encoding="utf-8"), pretty(self.account))
        with self.assertRaises(FileExistsError):
            workbench.workbench(self.data, src, out)
        for invalid in (
            self.project / "index.html",
            self.local / "ref.json",
            self.local / "../other.html",
        ):
            with self.assertRaises(ValueError):
                workbench.workbench(self.data, src, invalid)

    def test_gear_preserves_order_without_embedding_skills(self):
        write(self.data / "styles.json", pretty([self.card]))
        effect = dict(type="Power", value=[7], value_type="Addition", condition="")
        item = dict(
            label="Acc.Ring.Fixture",
            name="Example",
            effects=[dict(effect, ignored=1)],
            rng_eff=[[effect, dict(effect, value=[8])]],
            skill=[{"label": "excluded"}],
        )
        write(self.data / "accessories.json", pretty([item]))
        kept = workbench.tables(self.data)["accessories"][0]
        self.assertEqual(kept["effects"], [effect])
        self.assertEqual(kept["rng_eff"], item["rng_eff"])
        self.assertNotIn("skill", kept)

    def test_unmatched_account_does_not_create_page(self):
        write(self.data / "styles.json", pretty([dict(self.card, label="Other")]))
        src, out = self.local / "input.json", self.local / "edit.html"
        write(src, pretty(self.account))
        with self.assertRaises(ValueError):
            workbench.workbench(self.data, src, out)
        self.assertFalse(out.exists())
