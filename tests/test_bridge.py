# SPDX-License-Identifier: GPL-3.0-or-later
"""No GPU, no network, no model: settings, patches and simulated updates.  python3 -m unittest discover -s tests
With STRATA_SRC=<a clone of the official repository> the patches are also applied to every version they claim to fit."""
import importlib.util, json, os, re, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock
R = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("shb", R / "shb.py"); shb = importlib.util.module_from_spec(spec); spec.loader.exec_module(shb)
PUBLIC = json.loads((R / "dual.json").read_text()); MANIFEST = json.loads((R / "patches/manifest.json").read_text())


def git(d, *a): return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], cwd=d, check=True, capture_output=True, text=True).stdout
def named(p): return sorted(set(re.findall(r"^\+\+\+ b/(.+)$", p.read_text(), re.M)))


class Settings(unittest.TestCase):
    def test_local_file_changes_only_what_it_names(self):
        m = shb.merge({"a": 1, "f": {"x": {"p": 1, "q": 2}}}, {"f": {"x": {"q": 3}}}); self.assertEqual(m, {"a": 1, "f": {"x": {"p": 1, "q": 3}}})

    def test_profiles_are_portable_and_complete(self):
        for name, f in PUBLIC["families"].items():
            c = json.loads((R / f["base_profile"]).read_text())
            with mock.patch.dict(os.environ, SHB_MODELS="/m"): a = [os.path.expandvars(x) for x in c["args"]]
            self.assertFalse([x for x in a if "$" in x], name); self.assertIn("{port}", a)
            self.assertIn("262144", a, "the context the project promises")

    def test_nothing_personal_is_published(self):
        bad = re.compile(r"/home/(?!user\b|\*)[a-z]|/mnt/|hf_[A-Za-z0-9]{20}|gh[pousr]_[A-Za-z0-9]{20}|[\w.]+@(?:gmail|hotmail|outlook)\.")
        for f in subprocess.run(["git", "ls-files"], cwd=R, capture_output=True, text=True).stdout.split("\n"):
            p = R / f
            if f and p.is_file() and p != Path(__file__): self.assertIsNone(bad.search(p.read_text(errors="replace")), f); self.assertLess(p.stat().st_size, 300_000, f)


class Patches(unittest.TestCase):
    def test_manifest_matches_the_files(self):
        for fam, L in MANIFEST.items():
            self.assertEqual([x["id"] for x in L], [p.stem for p in sorted((R / "patches" / fam).glob("*.patch"))])
            for x in L:
                self.assertEqual(sorted(x["files"]), named(R / "patches" / fam / f"{x['id']}.patch"), x["id"])
                for k in ("purpose", "acceptance", "remove_when", "upstream_alternative", "applies_to"): self.assertTrue(x[k], (x["id"], k))

    @unittest.skipUnless(os.environ.get("STRATA_SRC"), "STRATA_SRC is not set")
    def test_they_fit_the_official_source(self):
        src = os.environ["STRATA_SRC"]
        for fam, L in MANIFEST.items():
            for tag in sorted(set.intersection(*[set(x["applies_to"]) for x in L])):
                with tempfile.TemporaryDirectory() as t:
                    tar = subprocess.run(["git", "archive", tag, "engine/src/nemochonk"], cwd=src, check=True, capture_output=True).stdout
                    subprocess.run(["tar", "x", "-C", t], input=tar, check=True); git(t, "init", "-q")
                    for x in L: r = subprocess.run(["git", "apply", str(R / "patches" / fam / f"{x['id']}.patch")], cwd=t, capture_output=True, text=True); self.assertEqual(r.returncode, 0, f"{x['id']} on {tag}: {r.stderr[:300]}")

    @unittest.skipUnless(os.environ.get("STRATA_SRC"), "STRATA_SRC is not set")
    def test_the_ncx_extension_fits(self):
        with tempfile.TemporaryDirectory() as t:
            tar = subprocess.run(["git", "archive", "v0.2.44", "engine/src/nemochonk"], cwd=os.environ["STRATA_SRC"], check=True, capture_output=True).stdout
            subprocess.run(["tar", "x", "-C", t], input=tar, check=True); git(t, "init", "-q")
            r = subprocess.run(["git", "apply", "--check", str(R / "extensions/ncx-peer/strata-v0.2.44.patch")], cwd=t, capture_output=True, text=True); self.assertEqual(r.returncode, 0, r.stderr)


class Updates(unittest.TestCase):
    """A small official repository with two versions; the compiler and the start check are simulated."""
    def setUp(s):
        s.t = tempfile.TemporaryDirectory(); s.addCleanup(s.t.cleanup); t = Path(s.t.name); up = t / "up"; (up / "engine/src/nemochonk").mkdir(parents=True); git(up, "init", "-q")
        (up / "engine/CMakeLists.txt").write_text("project(strata VERSION 0.1.1\n"); s.f = up / "engine/src/nemochonk/a.cu"; s.f.write_text("one\ntwo\nthree\n"); (up / "README").write_text("x\n")
        git(up, "add", "."); git(up, "commit", "-qm", "1"); git(up, "tag", "v0.1.1"); s.up = up
        off = t / "off"; (off / "engine/0.1.1-rx9070").mkdir(parents=True); (off / "engine/0.1.1-rx9070/libamdhip64.so.7").touch()
        b = t / "bridge"; (b / "patches/nemochonk").mkdir(parents=True); (b / "patches/nemochonk/0001-x.patch").write_text("--- a/engine/src/nemochonk/a.cu\n+++ b/engine/src/nemochonk/a.cu\n@@ -1,3 +1,3 @@\n one\n-two\n+TWO\n three\n")
        for d in ("engines", "state", "work"): (b / d).mkdir()
        s.seen = []
        def comp(conf, bd, name, log): s.seen.append((b / "work/src/engine/src/nemochonk/a.cu").read_text()); bd.mkdir(parents=True, exist_ok=True); v = re.search(r"VERSION ([\d.]+)", (b / "work/src/engine/CMakeLists.txt").read_text())[1]; e = bd / name; e.write_text(f"#!/bin/sh\necho {v}\n"); e.chmod(0o755)
        for k, v in {"B": b, "SRC": b / "work/src", "ENG": b / "engines", "STATE": b / "state", "OFF": off, "compile_": comp, "starts": lambda e: "" if e.exists() else "no binary"}.items():
            m = mock.patch.object(shb, k, v); m.start(); s.addCleanup(m.stop)
        m = mock.patch.dict(shb.S, upstream=str(up)); m.start(); s.addCleanup(m.stop); s.b = b

    def release(s, tag, version, **files):
        (s.up / "engine/CMakeLists.txt").write_text(f"project(strata VERSION {version}\n")
        for k, v in files.items(): (s.f if k == "source" else s.up / k).write_text(v)
        git(s.up, "add", "."); git(s.up, "commit", "-qm", tag); git(s.up, "tag", tag)

    def activate(s, i): shb.set_link("current", i)

    def test_build_applies_the_patches_and_leaves_the_source_clean(s):
        i = shb.build("v0.1.1"); s.assertIn("-p", i); s.assertEqual(s.seen, ["one\nTWO\nthree\n"]); s.assertEqual(git(s.b / "work/src", "status", "--porcelain"), "")
        s.assertEqual(shb.meta(i)["patches"], ["0001-x.patch"]); s.assertEqual(shb.build("v0.1.1"), i); s.assertEqual(len(s.seen), 1, "built once")

    def test_a_release_that_does_not_touch_the_engine_is_not_built(s):
        s.activate(shb.build("v0.1.1")); s.release("v0.1.2", "0.1.2", README="y\n"); s.assertEqual(shb.newest_tag(), "v0.1.2"); s.assertFalse(shb.changed("v0.1.2"))
        s.release("v0.1.10", "0.1.10", source="one\ntwo\nthree\nfour\n"); s.assertEqual(shb.newest_tag(), "v0.1.10"); s.assertTrue(shb.changed("v0.1.10"))

    def test_a_patch_that_no_longer_fits_stops_and_keeps_the_current_build(s):
        i = shb.build("v0.1.1"); s.activate(i); s.release("v0.1.2", "0.1.2", source="rewritten\n")
        with s.assertRaises(SystemExit) as e: shb.build("v0.1.2")
        s.assertIn("does not fit", str(e.exception)); s.assertEqual(shb.link("current"), i); s.assertEqual(git(s.b / "work/src", "status", "--porcelain"), "")

    def test_an_unvalidated_build_is_never_activated(s):
        i = shb.build("v0.1.1")
        with mock.patch.object(shb, "settings_id", return_value="x"), s.assertRaises(SystemExit): shb.promote(i)
        s.assertIsNone(shb.link("current"))

    def test_promote_and_rollback(s):
        a = shb.build("v0.1.1"); s.release("v0.1.2", "0.1.2", source="one\ntwo\nthree\nfour\n"); b = shb.build("v0.1.2")
        with mock.patch.object(shb, "settings_id", return_value="x"):
            for i in (a, b):
                for n in ("validation", "validation-long", "soak"): (shb.ENG / i / f"{shb.fam(n)}.json").write_text(json.dumps({"passed": True, "settings": "x", "minutes": 10}))
                shb.promote(i)
            s.assertEqual((shb.link("current"), shb.link("previous")), (b, a)); shb.rollback(); s.assertEqual((shb.link("current"), shb.link("previous")), (a, b))


if __name__ == "__main__": unittest.main()
