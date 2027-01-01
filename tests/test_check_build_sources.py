"""Tests for the read-only build source check."""

import json
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from tools.check_build_sources import check_build_sources


def add_item(parent, class_name, name, source=None):
    item = ET.SubElement(parent, "Item", {"class": class_name})
    properties = ET.SubElement(item, "Properties")
    ET.SubElement(properties, "string", {"name": "Name"}).text = name
    if source is not None:
        ET.SubElement(properties, "string", {"name": "Source"}).text = source
    return item


class BuildSourceCheckTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "src" / "Plugin" / "Shared").mkdir(parents=True)
        (self.root / "build").mkdir()
        (self.root / "default.project.json").write_text(
            json.dumps({"name": "Example", "tree": {"$path": "src/Plugin"}}),
            encoding="utf-8",
        )
        (self.root / "src/Plugin/init.server.luau").write_text("print('<&>')\n", encoding="utf-8")
        (self.root / "src/Plugin/Shared/Util.luau").write_text("return {}\n", encoding="utf-8")
        self.xml = ET.Element("roblox")
        self.script = add_item(self.xml, "Script", "Example", "print('<&>')\n")
        self.folder = add_item(self.script, "Folder", "Shared")
        self.module = add_item(self.folder, "ModuleScript", "Util", "return {}\n")

    def write_build(self):
        ET.ElementTree(self.xml).write(self.root / "build/EasyVFX.rbxmx", encoding="utf-8")

    def test_matching_sources_and_xml_escaping(self):
        self.write_build()
        self.assertEqual(check_build_sources(self.root), [])

    def test_changed_missing_and_extra_scripts(self):
        self.module.find("./Properties/string[@name='Source']").text = "return false"
        add_item(self.folder, "LocalScript", "Extra", "print(1)")
        (self.root / "src/Plugin/Other.server.luau").write_text("print(2)", encoding="utf-8")
        self.write_build()
        self.assertEqual(check_build_sources(self.root), [
            "Other: source file is missing from build",
            "Shared/Extra: build script has no source file",
            "Shared/Util: source text differs",
        ])

    def test_class_mismatch(self):
        self.module.set("class", "LocalScript")
        self.write_build()
        self.assertEqual(check_build_sources(self.root), ["Shared/Util: script class differs"])

    def test_duplicate_source_mapping_is_rejected(self):
        (self.root / "src/Plugin/Shared/Util.server.luau").write_text("return", encoding="utf-8")
        self.write_build()
        with self.assertRaisesRegex(ValueError, "Multiple source files"):
            check_build_sources(self.root)

    def test_invalid_build_root_and_project_path_are_rejected(self):
        self.script.find("./Properties/string[@name='Name']").text = "Wrong"
        self.write_build()
        with self.assertRaisesRegex(ValueError, "Build root"):
            check_build_sources(self.root)
        (self.root / "default.project.json").write_text(
            json.dumps({"name": "Example", "tree": {"$path": ".."}}), encoding="utf-8",
        )
        with self.assertRaisesRegex(ValueError, "inside the repository"):
            check_build_sources(self.root)

    def test_script_without_source_is_rejected(self):
        add_item(self.folder, "Script", "Empty")
        self.write_build()
        with self.assertRaisesRegex(ValueError, "has no Source"):
            check_build_sources(self.root)


if __name__ == "__main__":
    unittest.main()
