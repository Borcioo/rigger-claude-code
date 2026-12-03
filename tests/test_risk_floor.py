"""The `## Risk floor` list in CLAUDE.md against every hook handler and every tracked file, both ways."""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

from test_repo import tracked_files  # noqa: E402

HEADING = "## Risk floor"
TOKEN_RE = re.compile(r"\$\{CLAUDE_PLUGIN_ROOT\}/([^\s\"'\\;|&)]+)")


def floor_patterns(text):
    """The backticked pattern that opens each bullet of the `## Risk floor` section."""
    patterns = []
    in_section = False
    for line in text.splitlines():
        if line.startswith("## "):
            in_section = line.strip() == HEADING
        elif in_section:
            match = re.match(r"- `([^`]+)`", line)
            if match:
                patterns.append(match.group(1))
    return patterns


def handler_paths(plugins_dir):
    """Every `${CLAUDE_PLUGIN_ROOT}/<path>` token of every hook command, as `plugins/<plugin>/<path>`."""
    paths = set()
    for manifest in sorted(Path(plugins_dir).glob("*/.claude-plugin/plugin.json")):
        if "hooks" in json.loads(manifest.read_text(encoding="utf-8")):
            raise AssertionError("%s declares hooks; the floor reads only hooks/hooks.json" % manifest)
    for hooks_json in sorted(Path(plugins_dir).glob("*/hooks/hooks.json")):
        data = json.loads(hooks_json.read_text(encoding="utf-8"))
        plugin = hooks_json.parent.parent.name
        for groups in data.get("hooks", {}).values():
            for group in groups:
                for hook in group.get("hooks", []):
                    command = hook.get("command", "")
                    tokens = TOKEN_RE.findall(command)
                    if command.count("CLAUDE_PLUGIN_ROOT") != len(tokens):
                        raise AssertionError("hook command with a plugin-root form the parser does not read: %s"
                                             % command)
                    for token in tokens:
                        paths.add("plugins/%s/%s" % (plugin, token))
    return sorted(paths)


def on_floor(path, patterns):
    """True when a pattern matches `path`: a trailing `/` covers everything under it, `*` is one path segment."""
    for pattern in patterns:
        if pattern.endswith("/"):
            regex = re.escape(pattern).replace(r"\*", "[^/]*") + ".*"
        else:
            regex = re.escape(pattern).replace(r"\*", "[^/]*")
        if re.fullmatch(regex, path):
            return True
    return False


def handlers_off_the_floor(text, plugins_dir):
    """Handlers no pattern covers; an empty section or no handler at all is a failure, never a pass."""
    patterns = floor_patterns(text)
    handlers = handler_paths(plugins_dir)
    if not patterns:
        raise AssertionError("no `## Risk floor` patterns found")
    if not handlers:
        raise AssertionError("no hook handlers found under %s" % plugins_dir)
    return [path for path in handlers if not on_floor(path, patterns)]


def patterns_without_a_file(text, tracked):
    """Patterns that match no tracked file; an empty section or no tracked file is a failure."""
    patterns = floor_patterns(text)
    if not patterns:
        raise AssertionError("no `## Risk floor` patterns found")
    if not tracked:
        raise AssertionError("no tracked files listed")
    return [pattern for pattern in patterns if not any(on_floor(path, [pattern]) for path in tracked)]


def write_hooks(plugins_dir, plugin, commands):
    folder = Path(plugins_dir) / plugin / "hooks"
    folder.mkdir(parents=True)
    hooks = [{"type": "command", "command": command} for command in commands]
    (folder / "hooks.json").write_text(json.dumps({"hooks": {"Stop": [{"hooks": hooks}]}}), encoding="utf-8")


class RiskFloorTests(unittest.TestCase):
    def setUp(self):
        self.text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")

    def test_every_hook_handler_is_on_the_floor(self):
        missing = handlers_off_the_floor(self.text, ROOT / "plugins")
        print("# risk floor: handlers %d, patterns %d" % (len(handler_paths(ROOT / "plugins")),
                                                          len(floor_patterns(self.text))))
        self.assertEqual(missing, [], "hook handlers on no risk-floor pattern: %s" % missing)

    def test_every_floor_pattern_matches_a_tracked_file(self):
        self.assertEqual(patterns_without_a_file(self.text, tracked_files(ROOT)), [])

    def test_no_patterns_or_no_handlers_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(AssertionError):
                handlers_off_the_floor("# Rigger\n\n## Other\n\n- `plugins/a/`\n", ROOT / "plugins")
            with self.assertRaises(AssertionError):
                handlers_off_the_floor(self.text, tmp)
            with self.assertRaises(AssertionError):
                patterns_without_a_file("## Risk floor\n\n", ["x"])

    def test_a_new_handler_in_a_fixture_is_caught(self):
        text = "## Risk floor\n\n- `plugins/demo/tools/known/`\n- `plugins/*/bin/py.sh`\n"
        with tempfile.TemporaryDirectory() as tmp:
            write_hooks(tmp, "demo", ['sh "${CLAUDE_PLUGIN_ROOT}/bin/py.sh" "${CLAUDE_PLUGIN_ROOT}/tools/known/a.py"',
                                      'python "${CLAUDE_PLUGIN_ROOT}/tools/new/b.py"'])
            self.assertEqual(handlers_off_the_floor(text, tmp), ["plugins/demo/tools/new/b.py"])

    def test_a_command_in_an_unread_form_is_refused(self):
        for command in ('sh $CLAUDE_PLUGIN_ROOT/bin/py.sh -S x.py',
                        'cd "${CLAUDE_PLUGIN_ROOT}" && sh tools/x.py',
                        'sh "${CLAUDE_PLUGIN_ROOT}"/tools/x.py'):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as tmp:
                write_hooks(tmp, "demo", [command])
                with self.assertRaises(AssertionError) as caught:
                    handler_paths(tmp)
                self.assertIn(command, str(caught.exception))

    def test_a_partly_parsed_command_is_refused(self):
        command = 'sh "${CLAUDE_PLUGIN_ROOT}/bin/py.sh" -S "$CLAUDE_PLUGIN_ROOT/tools/new/g.py"'
        with tempfile.TemporaryDirectory() as tmp:
            write_hooks(tmp, "demo", [command])
            with self.assertRaises(AssertionError) as caught:
                handler_paths(tmp)
            self.assertIn(command, str(caught.exception))

    def test_hooks_declared_in_plugin_json_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "demo" / ".claude-plugin"
            folder.mkdir(parents=True)
            (folder / "plugin.json").write_text(json.dumps({"name": "demo", "hooks": {}}), encoding="utf-8")
            with self.assertRaises(AssertionError) as caught:
                handler_paths(tmp)
            self.assertIn("plugin.json", str(caught.exception))

    def test_a_star_is_one_path_segment(self):
        text = "## Risk floor\n\n- `plugins/*/py.sh`\n"
        self.assertEqual(patterns_without_a_file(text, ["plugins/a/bin/py.sh"]), ["plugins/*/py.sh"])

    def test_the_section_ends_at_the_next_heading(self):
        self.assertEqual(floor_patterns("## Risk floor\n\n- `a/`\n\n## Other\n\n- `b/`\n"), ["a/"])

    def test_a_renamed_path_is_caught(self):
        text = "## Risk floor\n\n- `plugins/a/old/`\n- `plugins/a/kept.py`\n"
        self.assertEqual(patterns_without_a_file(text, ["plugins/a/kept.py", "plugins/a/new/x.py"]),
                         ["plugins/a/old/"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
