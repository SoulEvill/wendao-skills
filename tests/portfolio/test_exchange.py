"""Synthetic control cases. No provider credentials or real deployment involved."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "wd-portfolio"))
import wd, exchange

PIN = "abc1" * 10
ITEM = dict(id="KIT-1", state="Waiting", held=False, revision=3, tags=["release-"+PIN])

class Exchange(unittest.TestCase):
    def test_round_trip(self):
        for status in exchange.STATES:
            line = exchange.prepare(PIN, 1, status)
            change = exchange.update(ITEM, line)
            self.assertEqual(change["revision"], 3)
            self.assertEqual(change["op"], "edit")
            self.assertNotIn("state", change["patch"])
            self.assertIn(status, change["patch"]["next"])
            applied = {**ITEM, **change["patch"], "revision":4}
            self.assertIsNone(exchange.update(applied,line))

    def test_out_of_order_and_conflicting(self):
        item = dict(ITEM,tags=ITEM["tags"]+["receipt-2-blocked"])
        for line in [f"WD1 {PIN} 1 testing",f"WD1 {PIN} 2 adopted",
                     f"WD1 {'d'*40} 3 adopted",f"WD1 {PIN} 4 verified extra",
                     f"WD1 {PIN} 3 verified\nprivate detail",f"WD1 {PIN} 0 verified",
                     f"WD1 {PIN} 4 close",f"WD1 {PIN} 04 testing"]:
            with self.subTest(line=line), self.assertRaises(ValueError):
                exchange.update(item,line)
        msg=exchange.prepare(PIN,4,"verified")
        for overrides in [dict(state="Done"),dict(held=True),dict(tags=[]),
                          dict(tags=["release-"+PIN,"release-"+"1"*40])]:
            with self.assertRaises(ValueError):
                exchange.update(dict(item,**overrides),msg)
        self.assertEqual(exchange.update(item,msg)["patch"]["tags"],["release-"+PIN,"receipt-4-verified"])

    def test_explicit_home_and_clean_overrides(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ,{},clear=True):
            root=Path(temp).resolve()
            home=root/"server"
            home.mkdir()
            os.environ.update(T3CODE_URL="other",GIT_DIR="/other",T3CODE_THREAD_ID="expected")
            wd.select_home({"home":str(home)})
            self.assertEqual(os.environ["T3CODE_HOME"],str(home))
            self.assertEqual(os.environ["T3CODE_THREAD_ID"],"expected")
            for key in ["T3CODE_URL","GIT_DIR"]:
                self.assertNotIn(key,os.environ)
            with self.assertRaises(ValueError):
                wd.select_home({"home":str(root)})
            with self.assertRaises(ValueError):
                wd.select_home({"home":"."})
