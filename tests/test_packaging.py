"""Regression checks for public-artifact boundaries and reproducibility."""

import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from sync_skills import collect, sync, EXPECTED_SKILLS
from validate import validate, validate_installable
from build import build

REPO = SCRIPTS.parent


class PackagingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.source = self.base / "source"
        self.source.mkdir()
        for name in EXPECTED_SKILLS:
            folder = self.source / "skills" / name
            folder.mkdir(parents=True)
            (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Test workflow.\n---\nSynthetic data only.\n")
        self.destination = self.base / "plugin"
        self.destination.mkdir()
        for name in (".claude-plugin",):
            shutil.copytree(REPO / name, self.destination / name)
        for name in (".mcp.json", "README.md", "LICENSE"):
            shutil.copyfile(REPO / name, self.destination / name)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.source), *args], capture_output=True, text=True, check=True).stdout

    def commit_source(self):
        self.git("init", "-q")
        self.git("add", "skills")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "Synthetic fixture")

    def test_rejects_misrouted_or_empty_workflow(self):
        path = self.source / "skills/what-should-i-improve/SKILL.md"
        source = path.read_text()
        for invalid in (
            source.replace("what-should-i-improve", "weekly-catalog-review") + "\nname: what-should-i-improve\n",
            source.partition("\n---\n")[0] + "\n---\n",
        ):
            with self.subTest(invalid=invalid):
                path.write_text(invalid)
                with self.assertRaisesRegex(ValueError, "instructions or invalid skill frontmatter"):
                    collect(self.source)

    def test_release_requires_committed_source(self):
        with self.assertRaisesRegex(ValueError, "clean reviewed Git commit"):
            sync(self.source, self.destination)
        sync(self.source, self.destination, allow_uncommitted=True)
        validate(self.destination, preview=True)
        with self.assertRaisesRegex(ValueError, "clean canonical Git commit"):
            validate(self.destination)

    def test_reproducible_archive_excludes_private_files(self):
        self.commit_source()
        sync(self.source, self.destination)
        (self.destination / ".env").write_text("PRIVATE_SYNTHETIC_SENTINEL=not-a-real-secret")
        first = build(self.destination)
        digest = hashlib.sha256(first.read_bytes()).hexdigest()
        self.assertEqual(digest, hashlib.sha256(build(self.destination).read_bytes()).hexdigest())
        with ZipFile(first) as archive:
            self.assertNotIn(".env", archive.namelist())
            self.assertFalse(any(name.startswith("scripts/") for name in archive.namelist()))
            self.assertIn(".claude-plugin/plugin.json", archive.namelist())
            self.assertIn(".claude-plugin/icon.png", archive.namelist())
            self.assertEqual(len([name for name in archive.namelist() if name.endswith("SKILL.md")]), len(EXPECTED_SKILLS))

    def test_modified_or_extra_vendored_skill_fails(self):
        self.commit_source()
        sync(self.source, self.destination)
        skill = next((self.destination / "skills").rglob("SKILL.md"))
        skill.write_text(skill.read_text() + "Modified after sync\n")
        with self.assertRaisesRegex(ValueError, "differ from source lock"):
            validate(self.destination)

    def test_generated_directory_contains_only_runtime_payload_and_exact_copies(self):
        self.commit_source()
        sync(self.source, self.destination)
        build(self.destination)
        generated = self.destination / "plugin"
        validate_installable(self.destination)
        self.assertFalse((generated / "scripts").exists())
        self.assertFalse((generated / "tests").exists())
        self.assertFalse((generated / ".github").exists())
        self.assertFalse((generated / "AGENTS.md").exists())
        (generated / "unexpected.py").write_text("Never execute developer code")
        with self.assertRaisesRegex(ValueError, "payload differs"):
            validate_installable(self.destination)
        (generated / "unexpected.py").unlink()
        (generated / "README.md").write_text("Stale generated document")
        with self.assertRaisesRegex(ValueError, "payload differs"):
            validate_installable(self.destination)

    def test_symlinked_build_output_is_refused(self):
        self.commit_source()
        sync(self.source, self.destination)
        outside = self.base / "output-target"
        outside.mkdir()
        (self.destination / "dist").symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "outputs must not be symlinks"):
            build(self.destination)
        self.assertEqual(list(outside.iterdir()), [])

    def test_symlink_source_refused_before_replacing_vendor(self):
        self.commit_source()
        sync(self.source, self.destination)
        existing_lock = (self.destination / "skills.lock.json").read_bytes()
        (self.source / "skills" / "linked.md").symlink_to(self.source / "skills" / next(iter(EXPECTED_SKILLS)) / "SKILL.md")
        with self.assertRaisesRegex(ValueError, "Symlinks"):
            sync(self.source, self.destination)
        self.assertEqual(existing_lock, (self.destination / "skills.lock.json").read_bytes())

    def test_arbitrary_script_in_source_refused(self):
        (self.source / "skills" / next(iter(EXPECTED_SKILLS)) / "surprise.py").write_text("raise RuntimeError('never execute')")
        with self.assertRaisesRegex(ValueError, "Unsupported skill file"):
            collect(self.source)

    def test_ignored_source_file_cannot_hide_outside_commit(self):
        self.commit_source()
        (self.source / ".git" / "info" / "exclude").write_text("hidden.md\n")
        (self.source / "skills" / next(iter(EXPECTED_SKILLS)) / "hidden.md").write_text("Ignored synthetic file")
        with self.assertRaisesRegex(ValueError, "not present verbatim"):
            sync(self.source, self.destination)

    def test_overlapping_repositories_never_replace_canonical_source(self):
        nested = self.destination / "skills" / "canonical"
        shutil.copytree(self.source, nested)
        original = {p.relative_to(nested): p.read_bytes() for p in nested.rglob("*") if p.is_file()}
        for source, destination in ((nested, self.destination), (self.source, self.source), (self.base, self.destination)):
            with self.subTest(source=source, destination=destination):
                with self.assertRaisesRegex(ValueError, "separate repositories"):
                    sync(source, destination, allow_uncommitted=True)
        self.assertEqual(original, {p.relative_to(nested): p.read_bytes() for p in nested.rglob("*") if p.is_file()})

    def test_symlinked_manifest_parent_is_rejected(self):
        self.commit_source()
        sync(self.source, self.destination)
        outside = self.base / "external-manifest"
        shutil.move(str(self.destination / ".claude-plugin"), outside)
        (self.destination / ".claude-plugin").symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "escapes its root|symlink"):
            validate(self.destination)

    def test_internal_manifest_parent_symlink_is_rejected(self):
        self.commit_source()
        sync(self.source, self.destination)
        shutil.move(str(self.destination / ".claude-plugin"), self.destination / "hidden-manifest")
        (self.destination / ".claude-plugin").symlink_to("hidden-manifest", target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            validate(self.destination)

    def test_listing_icon_dimensions_and_privacy_policy_are_required(self):
        self.commit_source()
        sync(self.source, self.destination)
        icon_path = self.destination / ".claude-plugin/icon.png"
        original_icon = icon_path.read_bytes()
        icon_path.write_bytes(original_icon[:16] + struct.pack(">II", 500, 500) + original_icon[24:])
        with self.assertRaisesRegex(ValueError, "512 to 2048"):
            validate(self.destination)
        icon_path.write_bytes(original_icon)
        manifest_path = self.destination / ".claude-plugin/plugin.json"
        manifest = json.loads(manifest_path.read_text())
        del manifest["privacyPolicyUrl"]
        manifest_path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "privacy policy URL"):
            validate(self.destination)

    def test_unrecognized_manifest_fields_are_refused(self):
        self.commit_source()
        sync(self.source, self.destination)
        manifest_path = self.destination / ".claude-plugin/plugin.json"
        manifest = json.loads(manifest_path.read_text())
        for field in ("supportUrl", "documentationUrl", "termsOfServiceUrl"):
            with self.subTest(field=field):
                manifest_path.write_text(json.dumps({**manifest, field: "https://wisepim.com"}))
                with self.assertRaisesRegex(ValueError, f"Unrecognized plugin.json field.*{field}"):
                    validate(self.destination)

    def test_public_approval_guidance_matches_bundled_edit_and_rollback_skills(self):
        required = {
            "require_approval: false",
            "can_apply: true",
            "kind: edit",
            "apply_tool: wisepim_apply_product_edits",
            "credits: 0",
            "recoverable_edit: true",
        }
        readme = (REPO / "README.md").read_text()
        self.assertIn("Restorations always require signed-in approval", readme)
        paths = [REPO / "README.md"]
        for name in ("clean-catalog-data", "review-recent-changes", "enrich-product-content"):
            paths.append(REPO / "skills" / name / "SKILL.md")
        for path in paths:
            with self.subTest(path=path):
                text = path.read_text()
                self.assertFalse(required - set(text.split("`")[1::2]))
                self.assertIn("`wisepim_get_change`", text)

    def test_budgeted_jobs_keep_preview_gates_and_host_prompts(self):
        readme = " ".join((REPO / "README.md").read_text().split())
        self.assertIn("`budget_controlled: true`", readme)
        self.assertIn("Respect all host prompts", readme)
        self.assertIn("each authorized batch", readme)
        jobs = (REPO / "skills/run-catalog-improvement-jobs/SKILL.md").read_text()
        for kind in ("fill_gaps", "missing_images", "supplier_sheet", "category_map", "ads_ready"):
            self.assertIn(f"`{kind}`", jobs)
            self.assertIn(f"`{kind}`", readme)
        for name in (
            "enrich-product-content",
            "prepare-product-translations",
            "research-product-facts",
            "run-catalog-improvement-jobs",
        ):
            with self.subTest(skill=name):
                text = (REPO / "skills" / name / "SKILL.md").read_text()
                self.assertIn("`require_approval: false`", text)
                self.assertIn("`can_apply: true`", text)
                self.assertIn("`budget_controlled: true`", text)
                self.assertIn("each authorized batch", text)
                self.assertIn("host prompts", text)

    def test_directory_readme_counts_only_prose(self):
        sync(self.source, self.destination, allow_uncommitted=True)
        readme = self.destination / "README.md"
        for code in ("~~~sh\n" + "word " * 60 + "\n~~~", "```\n" + "word " * 60, "    " + "word " * 60):
            with self.subTest(code=code[:5]):
                readme.write_text("word " * 39 + "\n\n" + code)
                with self.assertRaisesRegex(ValueError, "Directory README"):
                    validate(self.destination, preview=True)
        readme.write_text("word " * 40)
        validate(self.destination, preview=True)

    def test_review_size_thresholds_include_non_skill_files(self):
        sync(self.source, self.destination, allow_uncommitted=True)
        (self.destination / "LICENSE").write_text("a" * (256 * 1024))
        with self.assertRaisesRegex(ValueError, "review threshold"):
            validate(self.destination, preview=True)
        folder = self.source / "skills/add-catalog-records"
        for index in range(477):
            (folder / f"note{index}.md").write_text("Example")
        with self.assertRaisesRegex(ValueError, "512 files"):
            sync(self.source, self.destination, allow_uncommitted=True)

    def test_static_destination_must_be_verbatim(self):
        sync(self.source, self.destination, allow_uncommitted=True)
        path = self.destination / ".mcp.json"
        config = json.loads(path.read_text())
        for suffix in ("?", "#", "\n"):
            config["mcpServers"]["wisepim"]["url"] = "https://wisepim.com/mcp" + suffix
            path.write_text(json.dumps(config))
            with self.assertRaisesRegex(ValueError, "MCP URL"):
                validate(self.destination, preview=True)

    def test_mcp_headers_or_destination_changes_refused(self):
        self.commit_source()
        sync(self.source, self.destination)
        config = json.loads((self.destination / ".mcp.json").read_text())
        config["mcpServers"]["wisepim"]["headers"] = {"Authorization": "synthetic"}
        (self.destination / ".mcp.json").write_text(json.dumps(config))
        with self.assertRaisesRegex(ValueError, "embedded headers"):
            validate(self.destination)

    def test_native_oauth_config_preserves_the_predefined_public_client(self):
        self.commit_source()
        sync(self.source, self.destination)
        path = self.destination / ".mcp.json"
        config = json.loads(path.read_text())
        validate(self.destination)
        for invalid in (
            {},
            {"clientId": "unregistered", "callbackPort": 8765},
            {"clientId": "wisepim-claude-code", "callbackPort": 8766},
            {"clientId": "wisepim-claude-code", "callbackPort": 8765.0},
            {"clientId": "wisepim-claude-code", "callbackPort": 8765, "clientSecret": "synthetic-denied"},
        ):
            with self.subTest(oauth=invalid):
                config["mcpServers"]["wisepim"]["oauth"] = invalid
                path.write_text(json.dumps(config))
                with self.assertRaisesRegex(ValueError, "predefined Claude Code OAuth"):
                    validate(self.destination)

    def test_private_planning_files_are_excluded_from_public_artifacts(self):
        self.commit_source()
        sync(self.source, self.destination)
        folder = self.destination / "submission"
        folder.mkdir()
        (folder / "plan.md").write_text("PRIVATE_SYNTHETIC_PLAN")
        (self.destination / "listing-strategy.md").write_text("PRIVATE_SYNTHETIC_STRATEGY")
        archive = build(self.destination)
        with ZipFile(archive) as zipped:
            self.assertFalse(any("submission" in name or "listing-strategy" in name for name in zipped.namelist()))
            self.assertNotIn(b"PRIVATE_SYNTHETIC", b"".join(zipped.read(name) for name in zipped.namelist()))
        self.assertFalse((self.destination / "plugin/submission").exists())
        self.assertFalse((self.destination / "plugin/listing-strategy.md").exists())

    def test_public_manifest_rejects_private_review_metadata(self):
        self.commit_source()
        sync(self.source, self.destination)
        path = self.destination / ".claude-plugin/plugin.json"
        manifest = json.loads(path.read_text())
        manifest["review"] = {"test_cases": "Synthetic private overlay"}
        path.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "Public source must not contain"):
            validate(self.destination)
