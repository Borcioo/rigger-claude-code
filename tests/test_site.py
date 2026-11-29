"""The website: every plugin has a README, and site/scripts/sync-docs.mjs turns them into pages."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "site" / "scripts" / "sync-docs.mjs"
NODE = shutil.which("node")
# The oldest Node these tests run on (a WSL distribution may ship an older one).
MIN_NODE_MAJOR = 18


def node_major():
    if not NODE:
        return 0
    try:
        result = subprocess.run([NODE, "--version"], stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=60)
        return int(result.stdout.strip().lstrip("v").split(".")[0])
    except (OSError, ValueError):
        return 0
REPO = "https://github.com/Borcioo/rigger-claude-code"

README = """# demo

The demo plugin does "one thing": it shows
a [guide](docs/guide.md). A second sentence.

## Links

A [file](docs/guide.md#part), a [folder](docs/), a [root file](../../LICENSE), an [anchor](#links),
an [outside link](https://example.com/page) and ![a picture](docs/pic.png).
A [wrapped
label](docs/guide.md "title") and a [`code` label](docs/guide.md).
Code keeps its text: `[no](missing-in-span.md)`.

```md
[no](missing-in-fence.md)
```

~~~

[no](missing-in-tilde-fence.md)
~~~

<img src="docs/pic.png" width="10">

[ref]: docs/guide.md

An [encoded name](docs/a%23b.md#part).
"""


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


class PluginReadmeTests(unittest.TestCase):
    def test_every_plugin_has_a_readme(self):
        plugins = [path for path in (ROOT / "plugins").iterdir() if path.is_dir()]
        self.assertTrue(plugins)
        self.assertEqual([path.name for path in plugins if not (path / "README.md").is_file()], [])


@unittest.skipUnless(node_major() >= MIN_NODE_MAJOR, "needs node %d or newer on PATH" % MIN_NODE_MAJOR)
class SyncDocsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="site-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        (self.tmp / "site" / "scripts").mkdir(parents=True)
        shutil.copy(SCRIPT, self.tmp / "site" / "scripts" / SCRIPT.name)
        self.plugin = self.tmp / "plugins" / "demo"
        # As a Windows editor may save it: a byte order mark and CRLF.
        write(self.plugin / "README.md", chr(0xFEFF) + README.replace("\n", "\r\n"))
        write(self.plugin / "docs" / "guide.md", "# Guide\n")
        write(self.plugin / "docs" / "a#b.md", "# Hash in the name\n")
        write(self.plugin / "docs" / "pic.png", "not really a picture")
        write(self.tmp / "LICENSE", "text\n")
        write(self.tmp / "CHANGELOG.md", "# Changelog\n\nSee the [demo](plugins/demo/README.md).\n")
        write(self.tmp / "assets" / "rigger-logo.webp", "logo")
        self.docs = self.tmp / "site" / "src" / "content" / "docs"

    def sync(self):
        return subprocess.run(
            [NODE, str(self.tmp / "site" / "scripts" / SCRIPT.name)],
            cwd=str(self.tmp),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )

    def test_pages_get_frontmatter_absolute_links_and_no_title(self):
        stale = self.docs / "plugins" / "gone.md"
        write(stale, "old\n")
        result = self.sync()
        self.assertEqual(result.returncode, 0, result.stderr)
        page = (self.docs / "plugins" / "demo.md").read_text(encoding="utf-8")
        self.assertTrue(
            page.startswith(
                '---\ntitle: "demo"\n'
                'description: "The demo plugin does \\"one thing\\": it shows a guide."\n---\n\n'
                "The demo plugin"
            ),
            page,
        )
        self.assertNotIn("# demo", page)
        blob = REPO + "/blob/main/plugins/demo/docs/"
        for expected in (
            "[file](%sguide.md#part)" % blob,
            "[folder](%s/tree/main/plugins/demo/docs)" % REPO,
            "[root file](%s/blob/main/LICENSE)" % REPO,
            "[anchor](#links)",
            "[outside link](https://example.com/page)",
            "![a picture](%spic.png?raw=true)" % blob,
            'label](%sguide.md "title")' % blob,
            "[`code` label](%sguide.md)" % blob,
            "`[no](missing-in-span.md)`",
            "\n[no](missing-in-fence.md)\n",
            "\n[no](missing-in-tilde-fence.md)\n",
            '<img src="%spic.png?raw=true" width="10">' % blob,
            "[ref]: %sguide.md" % blob,
            "[encoded name](%sa%%23b.md#part)" % blob,
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, page)
        changelog = (self.docs / "changelog.md").read_text(encoding="utf-8")
        self.assertIn("[demo](%s/blob/main/plugins/demo/README.md)" % REPO, changelog)
        self.assertNotIn("# Changelog", changelog)
        self.assertFalse(stale.exists())
        self.assertTrue((self.tmp / "site" / "src" / "assets" / "rigger-logo.webp").is_file())

    def test_a_leading_opt_in_sentence_is_not_the_description(self):
        for first_paragraph, description in (
            ("Opt-in. It does a thing. And more.", "It does a thing."),
            ("Opt-in, for testers.\nIt does a thing. And more.", "It does a thing."),
            ("opt-in. Lower case is ordinary text.", "opt-in."),
        ):
            with self.subTest(first_paragraph=first_paragraph):
                write(self.plugin / "README.md", "# demo\n\n%s\n" % first_paragraph)
                result = self.sync()
                self.assertEqual(result.returncode, 0, result.stderr)
                page = (self.docs / "plugins" / "demo.md").read_text(encoding="utf-8")
                self.assertIn('description: "%s"\n' % description, page)

    def assert_refused(self, message):
        result = self.sync()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(message, result.stderr)
        self.assertFalse((self.docs / "plugins" / "demo.md").exists())

    def test_a_link_to_a_missing_target_fails(self):
        # The wrong letter case passes on Windows and macOS but is a broken link on GitHub.
        for target in ("docs/absent.md", "docs/Guide.md", "../../../outside.md"):
            with self.subTest(target=target):
                write(self.plugin / "README.md", "# demo\n\nA [bad link](%s).\n" % target)
                self.assert_refused("link target not found in the repository: " + target)

    def test_a_plugin_without_a_readme_fails(self):
        (self.tmp / "plugins" / "bare").mkdir()
        self.assert_refused("plugins/bare/README.md: missing")


if __name__ == "__main__":
    unittest.main()
