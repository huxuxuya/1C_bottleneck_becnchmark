from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import ci_bsl_overlay as mod


class TestCiBslOverlay(unittest.TestCase):
    def test_map_edt_bsl_to_xml_variants(self):
        cases = [
            (
                "edt/benchmark/src/CommonModules/БенчмаркЯдро/Module.bsl",
                ("cf", "CommonModules/БенчмаркЯдро/Ext/Module.bsl"),
            ),
            (
                "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/Forms/Форма/Module.bsl",
                ("cf", "DataProcessors/ЗапускБенчмарка/Forms/Форма/Ext/Form/Module.bsl"),
            ),
            (
                "edt/benchmark/src/DataProcessors/ЗапускБенчмарка/ObjectModule.bsl",
                ("cf", "DataProcessors/ЗапускБенчмарка/Ext/ObjectModule.bsl"),
            ),
            (
                "edt/benchmark/src/Configuration/ManagedApplicationModule.bsl",
                ("cf", "Ext/ManagedApplicationModule.bsl"),
            ),
            (
                "edt/BenchmarkTests/src/CommonModules/Тест_Проба078/Module.bsl",
                ("cfe", "CommonModules/Тест_Проба078/Ext/Module.bsl"),
            ),
            (
                "edt/benchmark/src/Documents/Замер/Commands/Выполнить/CommandModule.bsl",
                ("cf", "Documents/Замер/Commands/Выполнить/Ext/CommandModule.bsl"),
            ),
        ]
        for src, expected in cases:
            self.assertEqual(mod.map_edt_bsl_to_xml(src), expected, src)

    def test_plan_and_apply_pure_bsl(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "edt/benchmark/src/CommonModules/ModA/Module.bsl"
            src.parent.mkdir(parents=True)
            src.write_bytes(b"\xef\xbb\xbf// new code\n")

            base_cf = root / "base-cf"
            base_cfe = root / "base-cfe"
            target = base_cf / "CommonModules/ModA/Ext/Module.bsl"
            target.parent.mkdir(parents=True)
            target.write_bytes(b"// old code\n")

            plan = mod.plan_overlay(
                root,
                ["README.md", "edt/benchmark/src/CommonModules/ModA/Module.bsl"],
                base_cf,
                base_cfe,
            )
            self.assertTrue(plan["eligible"])
            self.assertEqual(len(plan["cf_files"]), 1)
            self.assertEqual(len(plan["cfe_files"]), 0)

            dst_cf = root / "overlay-cf"
            res = mod.apply_overlay(root, plan, dst_cf, None)
            self.assertEqual(res, {"copied_cf": 1, "copied_cfe": 0})
            self.assertEqual(
                (dst_cf / "CommonModules/ModA/Ext/Module.bsl").read_bytes(),
                b"\xef\xbb\xbf// new code\n",
            )

    def test_plan_rejects_form_and_missing_target(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            base_cf = root / "base-cf"
            base_cfe = root / "base-cfe"
            form = root / "edt/benchmark/src/DataProcessors/A/Forms/F/Form.form"
            form.parent.mkdir(parents=True)
            form.write_text("<form/>", encoding="utf-8")

            p1 = mod.plan_overlay(
                root,
                ["edt/benchmark/src/DataProcessors/A/Forms/F/Form.form"],
                base_cf,
                base_cfe,
            )
            self.assertFalse(p1["eligible"])
            self.assertTrue(p1["reason"].startswith("non-bsl-change:"))

            bsl = root / "edt/benchmark/src/CommonModules/NewMod/Module.bsl"
            bsl.parent.mkdir(parents=True)
            bsl.write_text("// brand new\n", encoding="utf-8")
            p2 = mod.plan_overlay(
                root,
                ["edt/benchmark/src/CommonModules/NewMod/Module.bsl"],
                base_cf,
                base_cfe,
            )
            self.assertFalse(p2["eligible"])
            self.assertTrue(p2["reason"].startswith("missing-baseline-xml:"))


if __name__ == "__main__":
    unittest.main()
