import copy
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import gen_deliverables
import upgrade_review
import verify_deliverables
from ui_acceptance.engine import compare
from ui_acceptance.metrics import measurable_total

SAMPLE = ROOT / "examples/web-smoke"


def snapshots():
    design = {"schema_version": 1, "coordinate_unit": "logical_px", "version": "v1",
              "viewport": {"width": 360, "height": 640},
              "instructions": {k: {"status": "empty"} for k in ("comments", "annotations", "measurements")},
              "elements": [{"id": "card", "name": "card",
                            "bbox": {"x": 16, "y": 100, "width": 328, "height": 180},
                            "style": {"padding_left": 16, "color": "#000000ff"}}]}
    actual = copy.deepcopy(design)
    actual.update(platform="web", environment={"browser": "test", "dpr": 1})
    case = {"id": "home", "state": "default", "mappings": {"card": {"actual_id": "card", "confirmed": True}}}
    return case, design, actual


class MetricsTests(unittest.TestCase):
    def test_denominator_counts_presence_geometry_and_non_null_style(self):
        _, design, actual = snapshots()
        total, per = measurable_total(design, actual["viewport"])
        self.assertEqual(total, 7)
        self.assertEqual(per, {"card": 7})

    def test_out_of_view_elements_are_not_measurable(self):
        _, design, actual = snapshots()
        design["elements"].append({"id": "below", "bbox": {"x": 0, "y": 640, "width": 10, "height": 10}, "style": {}})
        total, per = measurable_total(design, actual["viewport"])
        self.assertEqual(total, 7)
        self.assertNotIn("below", per)

    def test_null_style_values_are_skipped(self):
        _, design, actual = snapshots()
        design["elements"][0]["style"]["color"] = None
        total, _ = measurable_total(design, actual["viewport"])
        self.assertEqual(total, 6)


class EngineCoverageTests(unittest.TestCase):
    def test_declared_properties_are_not_the_page_total(self):
        case, design, actual = snapshots()
        case["mappings"]["card"]["properties"] = ["x"]
        result = compare(case, design, actual)
        self.assertEqual(result["coverage"]["checks"], 2)
        self.assertEqual(result["coverage"]["denominator"], 7)
        self.assertEqual(result["coverage"]["rate"], "28.6%")
        self.assertTrue(result["coverage"]["complete_declared"])
        self.assertNotIn("complete", result["coverage"])

    def test_unmeasured_element_keeps_complete_declared_false(self):
        case, design, actual = snapshots()
        actual["elements"][0]["style"] = {}
        result = compare(case, design, actual)
        self.assertFalse(result["coverage"]["complete_declared"])


class UpgradeTests(unittest.TestCase):
    def test_adds_denominator_and_renames_complete(self):
        _, design, actual = snapshots()
        old = {"coverage": {"elements": 1, "checks": 6, "out_of_scope": 0, "verified_checks": 6,
                            "pass": 6, "fail": 0, "unknown": 0, "complete": True}}
        upgraded = upgrade_review.upgrade(old, design, actual)
        self.assertEqual(upgraded["coverage"]["denominator"], 7)
        self.assertEqual(upgraded["coverage"]["rate"], "85.7%")
        self.assertTrue(upgraded["coverage"]["complete_declared"])
        self.assertNotIn("complete", upgraded["coverage"])


class DeliverableTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "reports"

    def tearDown(self):
        self.tmp.cleanup()

    def generate(self, out=None):
        return gen_deliverables.main([
            "--review", str(SAMPLE / "review.json"),
            "--design", str(SAMPLE / "design.snapshot.json"),
            "--actual", str(SAMPLE / "actual.snapshot.json"),
            "--before", str(SAMPLE / "review.json"),
            "--after", str(SAMPLE / "after-review.json"),
            "--out", str(out or self.out),
        ])

    def verify(self, out=None):
        return verify_deliverables.main([
            "--review", str(SAMPLE / "review.json"),
            "--report-dir", str(out or self.out),
            "--design", str(SAMPLE / "design.snapshot.json"),
            "--actual", str(SAMPLE / "actual.snapshot.json"),
        ])

    def test_generated_docs_pass_verification(self):
        self.assertEqual(self.generate(), 0)
        self.assertEqual(self.verify(), 0)
        doc1 = (self.out / "01-逐元素比对.md").read_text(encoding="utf-8")
        self.assertIn("14 / 33 = 42.4%", doc1)
        self.assertEqual(doc1.count("| 未修复（已确认） |"), 2)
        self.assertEqual(doc1.count("| 通过 |"), 12)
        self.assertIn("evidence/UI-35efb8f01e42.png", doc1)

    def test_doc2_records_resolved_fixes_and_real_images(self):
        self.generate()
        doc2 = (self.out / "02-修复记录.md").read_text(encoding="utf-8")
        self.assertIn("FIX-001", doc2)
        self.assertIn("+8 → 0", doc2)
        self.assertEqual(doc2.count("| resolved |"), 2)
        for name in ("design.png", "actual.png", "after-actual.png"):
            self.assertTrue((SAMPLE / name).exists())

    def test_deleted_row_fails_verification(self):
        self.generate()
        path = self.out / "01-逐元素比对.md"
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        kept = [line for line in lines if "UI-be87b0c6f386" not in line]
        self.assertEqual(len(kept), len(lines) - 1)
        path.write_text("".join(kept), encoding="utf-8")
        with redirect_stderr(io.StringIO()):
            self.assertEqual(self.verify(), 1)

    def test_inflated_coverage_fails_verification(self):
        self.generate()
        path = self.out / "01-逐元素比对.md"
        text = path.read_text(encoding="utf-8").replace("14 / 33 = 42.4%", "14 / 14 = 100.0%")
        path.write_text(text, encoding="utf-8")
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(self.verify(), 1)
        self.assertIn("覆盖率", err.getvalue())

    def test_missing_evidence_image_fails_verification(self):
        self.generate()
        path = self.out / "01-逐元素比对.md"
        text = path.read_text(encoding="utf-8").replace(
            "UI-35efb8f01e42.png", "not-there.png")
        path.write_text(text, encoding="utf-8")
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(self.verify(), 1)
        self.assertIn("不存在", err.getvalue())


class StateTests(unittest.TestCase):
    def test_fail_without_confirmed_mapping_is_candidate(self):
        check = {"result": "fail", "mapping_confirmed": False, "basis_complete": True}
        self.assertEqual(gen_deliverables.state_of(check), "候选（待确认）")

    def test_unknown_is_unmeasured(self):
        self.assertEqual(gen_deliverables.state_of({"result": "unknown"}), "未测")


class ProvenanceTests(unittest.TestCase):
    def test_provenance_covers_every_in_scope_check(self):
        review = json.loads((SAMPLE / "review.json").read_text(encoding="utf-8"))
        active = [c for c in review["checks"] if c.get("reason") != "本轮范围外"]
        with tempfile.TemporaryDirectory() as tmp:
            gen_deliverables.main([
                "--review", str(SAMPLE / "review.json"),
                "--design", str(SAMPLE / "design.snapshot.json"),
                "--actual", str(SAMPLE / "actual.snapshot.json"),
                "--out", tmp,
            ])
            rows = json.loads((Path(tmp) / "provenance.json").read_text(encoding="utf-8"))["rows"]
        self.assertEqual(sorted(r["check_id"] for r in rows if r["doc"] == "01"),
                         sorted(c["id"] for c in active))


if __name__ == "__main__":
    unittest.main()
