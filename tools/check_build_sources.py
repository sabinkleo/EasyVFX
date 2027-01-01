"""Compare the committed Roblox build's script sources with the Rojo source tree.

This read-only check covers script names, classes and source text. It does not
verify other Roblox properties or replace a full Rojo build.
"""

import argparse
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


SCRIPT_CLASSES = {"Script", "LocalScript", "ModuleScript"}
SUFFIXES = (
    (".server.luau", "Script"), (".client.luau", "LocalScript"),
    (".server.lua", "Script"), (".client.lua", "LocalScript"),
    (".luau", "ModuleScript"), (".lua", "ModuleScript"),
)


def source_index(source_root):
    """Map Rojo instance paths to (class, text, source path)."""
    result = {}
    for path in sorted(source_root.rglob("*")):
        if not path.is_file():
            continue
        for suffix, class_name in SUFFIXES:
            if not path.name.endswith(suffix):
                continue
            relative = path.relative_to(source_root)
            stem = path.name[:-len(suffix)]
            key = relative.parts[:-1] + (() if stem == "init" else (stem,))
            if key in result:
                raise ValueError(f"Multiple source files map to {'/'.join(key) or '<root>'}")
            result[key] = (class_name, path.read_text(encoding="utf-8"), path)
            break
    return result


def build_index(build_path, project_name):
    """Map script instances in the XML build to (class, source text)."""
    root = ET.parse(build_path).getroot()
    items = root.findall("Item")
    if root.tag != "roblox" or len(items) != 1:
        raise ValueError("Expected one root Item in a Roblox XML build")
    result = {}

    def visit(item, parent):
        properties = item.find("Properties")
        values = {} if properties is None else {
            prop.get("name"): prop.text for prop in properties
        }
        name = values.get("Name")
        if not name:
            raise ValueError("Build Item is missing its Name property")
        if parent is None and name != project_name:
            raise ValueError(f"Build root {name!r} does not match project {project_name!r}")
        key = () if parent is None else parent + (name,)
        class_name = item.get("class")
        if class_name in SCRIPT_CLASSES:
            if "Source" not in values:
                raise ValueError(f"Build script {'/'.join(key) or '<root>'} has no Source")
            if key in result:
                raise ValueError(f"Duplicate build script {'/'.join(key) or '<root>'}")
            result[key] = (class_name, values["Source"] or "")
        for child in item.findall("Item"):
            visit(child, key)

    visit(items[0], None)
    return result


def check_build_sources(root):
    root = Path(root).resolve()
    project = json.loads((root / "default.project.json").read_text(encoding="utf-8"))
    if not isinstance(project, dict):
        raise ValueError("Project must be a JSON object")
    tree = project.get("tree")
    if not isinstance(tree, dict) or set(tree) != {"$path"}:
        raise ValueError("Only a project tree with a single $path is supported")
    name, relative = project.get("name"), tree["$path"]
    if not isinstance(name, str) or not name or not isinstance(relative, str):
        raise ValueError("Project name and $path must be strings")
    source_root = (root / relative).resolve()
    if not source_root.is_relative_to(root) or not source_root.is_dir():
        raise ValueError("Project $path must be a directory inside the repository")

    sources = source_index(source_root)
    built = build_index(root / "build" / "EasyVFX.rbxmx", name)
    errors = []
    for key in sorted(sources.keys() | built.keys()):
        label = "/".join(key) or "<root>"
        if key not in sources:
            errors.append(f"{label}: build script has no source file")
        elif key not in built:
            errors.append(f"{label}: source file is missing from build")
        elif sources[key][0] != built[key][0]:
            errors.append(f"{label}: script class differs")
        elif sources[key][1] != built[key][1]:
            errors.append(f"{label}: source text differs")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        errors = check_build_sources(args.root)
    except (OSError, UnicodeError, ValueError, ET.ParseError) as error:
        print(f"Build source check failed: {error}", file=sys.stderr)
        return 1
    if errors:
        for error in errors:
            print(error, file=sys.stderr)
        return 1
    print("Build script sources match the Rojo source tree.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
