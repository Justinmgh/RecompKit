import importlib.util
import pathlib
import unittest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "audit-cmake-link.py"
spec = importlib.util.spec_from_file_location("audit_cmake_link", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def target(*fragments):
    return {"name": "Sample", "type": "EXECUTABLE",
            "link": {"language": "CXX", "commandFragments": [
                {"fragment": text, "role": "libraries"} for text in fragments]},
            "dependencies": [{"id": "Core::id"}, {"id": "Util::id"}]}


class AuditTests(unittest.TestCase):
    def kinds(self, *fragments):
        return [r["kind"] for r in module.audit(target(*fragments))["ordered_inputs"]]

    def test_archive_order_and_spaces(self):
        result = module.audit(target('"lib/first file.a" lib/second.a lib/first.a'))
        self.assertEqual([x["value"] for x in result["ordered_inputs"]],
                         ["lib/first file.a", "lib/second.a", "lib/first.a"])
        self.assertEqual(result["dependency_ids"], ["Core::id", "Util::id"])

    def test_framework_pair_across_fragments(self):
        self.assertEqual(self.kinds("-framework", "UIKit", "-weak_framework Metal"),
                         ["framework", "weak_framework"])

    def test_system_and_unknown_libraries(self):
        result = module.audit(target("-lSystem -l objc -lc++ -lz"))
        self.assertEqual([x["kind"] for x in result["ordered_inputs"]],
                         ["system_library"] * 3 + ["named_library"])
        self.assertEqual(result["review_items"][0]["input_index"], 3)

    def test_paths(self):
        self.assertEqual(self.kinds('-L"lib space" -F Frameworks'), ["library_search_path", "framework_search_path"])

    def test_embedded_framework_and_dylib(self):
        self.assertEqual(self.kinds("Foo.framework/Foo libbar.dylib libz.tbd"), ["framework_path","dynamic_library","dynamic_library"])

    def test_unknown_flags_remain_visible(self):
        self.assertEqual(self.kinds("-Wl,-dead_strip -Xlinker -rpath @args.rsp"),
                         ["unmapped", "unmapped", "unmapped", "response_file"])

    def test_not_compatibility_claim(self):
        self.assertEqual(module.audit(target("-lc++"))["compatibility"], "not_established")

    def test_missing_operand(self):
        for arg in ("-framework", "-L", "-l", "-F -lz"):
            with self.subTest(arg=arg), self.assertRaises(ValueError):
                module.audit(target(arg))

    def test_invalid_framework(self):
        with self.assertRaises(ValueError):
            module.audit(target("-framework ../Bad"))

    def test_wrong_target_type(self):
        bad = target()
        bad["type"] = "STATIC_LIBRARY"
        with self.assertRaises(ValueError):
            module.audit(bad)

    def test_invalid_fragments(self):
        bad = target()
        bad["link"]["commandFragments"] = [{"fragment": 12}]
        with self.assertRaises(ValueError):
            module.audit(bad)

    def test_shell_metacharacters_not_executed(self):
        self.assertEqual(self.kinds("$(touch sentinel) ; echo"), ["unmapped"] * 4)

    def test_invalid_dependencies(self):
        bad = target()
        bad["dependencies"] = [{}]
        with self.assertRaises(ValueError):
            module.audit(bad)


if __name__ == "__main__":
    unittest.main()
