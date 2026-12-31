import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sex_dispatch as dispatch


class PlayerBody(unittest.TestCase):
    def test_same_install(self):
        a, b = (dispatch.scenario("check", sex)["steps"] for sex in dispatch.EXPECTED)
        self.assertEqual(len(a) + 1, len(b))
        self.assertEqual(b[12]["args"]["request"]["action"], "set-sex")
        self.assertEqual(a[:12], b[:12])
        self.assertEqual(a[13:17], b[14:18])
        self.assertEqual(a[-12:-1], b[-12:-1])
        for rows in (a, b):
            self.assertEqual(sum(x["name"].endswith(" inventory") for x in rows), 5)
            self.assertEqual(sum(x["name"] == "cast-vanilla-beast-form-once" for x in rows), 1)
            self.assertEqual(rows[-1]["name"], "returned sex")

    def test_reject_incomplete_or_foreign_body(self):
        for sex in dispatch.EXPECTED:
            with self.assertRaises(ValueError):
                dispatch.inventory([], sex)
            row = {"name": "body", "skinned": True}
            with self.assertRaises(ValueError):
                dispatch.inventory([row, dict(row, name="BODY")], sex)
            with self.assertRaises(ValueError):
                dispatch.inventory([dict(row, skinned=False)], sex)


if __name__ == "__main__":
    unittest.main()
