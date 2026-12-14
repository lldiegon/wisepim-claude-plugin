"""Regression checks for public-artifact boundaries and reproducibility."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from sync_skills import collect, sync, EXPECTED_SKILLS
from directory_policy import validate_directory_text
from validate import CATALOG_CREATE, ONBOARDING, validate, validate_installable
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
        for skill in (ONBOARDING, CATALOG_CREATE):
            shutil.copyfile(REPO / skill, self.source / skill)
        self.destination = self.base / "plugin"
        self.destination.mkdir()
        for name in (".claude-plugin", "claude"):
            shutil.copytree(REPO / name, self.destination / name)
        for name in (".mcp.json", "README.md", "LICENSE"):
            shutil.copyfile(REPO / name, self.destination / name)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.source), *args], capture_output=True, text=True, check=True).stdout

    def commit_source(self):
        self.git("init", "-q")
        self.git("add", "skills")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "Synthetic fixture")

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
            self.assertNotIn(".claude-plugin/icon.svg", archive.namelist())
            self.assertIn(".mcp.json", archive.namelist())
            self.assertNotIn("mcpServers", json.loads(archive.read(".claude-plugin/plugin.json")))
            for name in archive.namelist():
                self.assertEqual(archive.read(name), (self.destination / "plugin" / name).read_bytes())
            self.assertNotIn("skills.lock.json", archive.namelist())
            self.assertFalse(any("/agents/" in name for name in archive.namelist()))
            self.assertFalse(any(name.endswith((".png", ".jpg", ".ico", ".zip")) for name in archive.namelist()))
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

    def test_directory_descriptions_preserve_skill_names_and_bodies(self):
        self.commit_source()
        sync(self.source, self.destination)
        descriptions = json.loads((self.destination / "claude/skill-descriptions.json").read_text())
        with ZipFile(build(self.destination)) as archive:
            for skill in EXPECTED_SKILLS:
                name = f"skills/{skill}/SKILL.md"
                header, body = archive.read(name).decode().split("\n---\n", 1)
                self.assertEqual(header, f"---\nname: {skill}\ndescription: {descriptions[skill]}")
                if name not in (ONBOARDING, CATALOG_CREATE):
                    self.assertEqual(body, (self.source / name).read_text().split("\n---\n", 1)[1])

    def test_missing_unsafe_or_multiline_directory_descriptions_are_refused(self):
        self.commit_source()
        sync(self.source, self.destination)
        path = self.destination / "claude/skill-descriptions.json"
        descriptions = json.loads(path.read_text())
        key = "catalog-quality-audit"
        del descriptions[key]
        for value in (None, "A" * 61, "Read example.org", "Audit records\ncontext: fork"):
            with self.subTest(value=value):
                path.write_text(json.dumps(descriptions if value is None else {**descriptions, key: value}))
                with self.assertRaises(ValueError):
                    build(self.destination)

    def test_onboarding_keeps_approval_and_scope_without_external_instructions(self):
        self.commit_source()
        sync(self.source, self.destination)
        original = (self.destination / ONBOARDING).read_bytes()
        with ZipFile(build(self.destination)) as archive:
            onboarding = archive.read(ONBOARDING).decode()
        self.assertIn(b"https://", original)
        self.assertEqual((self.destination / ONBOARDING).read_bytes(), original)
        self.assertNotIn("://", onboarding)
        self.assertNotIn("REST", onboarding)
        for term in ("wisepim_get_setup_status", "wisepim_list_projects", "can_apply", "require_approval",
                     "wisepim_start_enrichment", "wisepim_start_translation", "apply_tool", "change_id"):
            self.assertIn(term, onboarding)

    def test_catalog_creation_uses_local_fields_and_preserves_approval_rules(self):
        self.commit_source()
        sync(self.source, self.destination)
        original = (self.destination / CATALOG_CREATE).read_bytes()
        with ZipFile(build(self.destination)) as archive:
            skill = archive.read(CATALOG_CREATE).decode()
        self.assertEqual((self.destination / CATALOG_CREATE).read_bytes(), original)
        self.assertNotIn("://", skill)
        self.assertNotIn("stores nothing", skill)
        self.assertIn("saves a proposal", skill)
        self.assertIn("1 to 50", skill)
        for term in ("wisepim_preview_catalog_creates", "wisepim_apply_catalog_creates",
                     "catalog:create", "apply_tool", "change_id", "require_approval", "can_apply",
                     "products", "categories", "attribute-groups", "attributes", "value-code-sets",
                     "code-set-values", "product-families", "family-attributes"):
            self.assertIn(f"`{term}`", skill)

    def test_changed_catalog_creation_boundary_requires_review(self):
        source = self.source / CATALOG_CREATE
        source.write_text(source.read_text().replace("This workflow only adds records.", "Changed scope."))
        self.commit_source()
        sync(self.source, self.destination)
        with self.assertRaisesRegex(ValueError, "canonical catalog creation"):
            build(self.destination)

    def test_changed_upstream_onboarding_requires_review(self):
        (self.source / ONBOARDING).write_text("---\nname: start-with-wisepim\ndescription: Changed.\n---\nUnknown steps.\n")
        self.commit_source()
        sync(self.source, self.destination)
        with self.assertRaisesRegex(ValueError, "canonical onboarding"):
            build(self.destination)

    def test_directory_rejects_fenced_examples_even_without_shell_commands(self):
        for fence in ("```json", "```", "  ~~~~text", "> ```yaml"):
            with self.subTest(fence=fence), self.assertRaisesRegex(ValueError, "restricted text"):
                validate_directory_text("README.md", f"Example\n\n{fence}\n{{}}\n".encode())

    def test_job_example_is_prose_and_surrounding_instructions_are_preserved(self):
        name = "skills/run-catalog-improvement-jobs/SKILL.md"
        original = (REPO / name).read_text()
        (self.source / name).write_text(original)
        self.commit_source()
        sync(self.source, self.destination)
        with ZipFile(build(self.destination)) as archive:
            body = archive.read(name).decode().split("\n---\n", 1)[1]
        before, example = original.split("\n---\n", 1)[1].split("A planning-only gap-filling request")
        after = example.split("\n```\n", 1)[1]
        self.assertTrue(body.startswith(before))
        self.assertTrue(body.endswith(after))
        self.assertNotIn("```", body)
        self.assertIn("product 101", body[len(before):-len(after)])
        self.assertEqual((self.destination / name).read_text(), original)

    def test_directory_text_rejects_restricted_content(self):
        for text in ("Install this", "npm", "curl", "claude mcp add", "$TOKEN", "${user_config.name}", "&#39;", "SessionStart",
                     "CLAUDE.md", "settings.json", ".mcp.json", "--allowedTools", "window.top", "a@example.org",
                     "example.org", "[bad](a b)", "[bad](https://wisepim.com/terms here)", "Start another agent"):
            for name in ("README.md", ONBOARDING, "LICENSE", ".claude-plugin/plugin.json"):
                with self.subTest(name=name, text=text):
                    data = json.dumps({"description": text}) if name.endswith(".json") else text
                    with self.assertRaisesRegex(ValueError, "restricted text"):
                        validate_directory_text(name, data.encode())

    def test_runtime_skills_cannot_enable_additional_capabilities(self):
        for extra in ("allowed-tools: Bash", "context: fork", "name: duplicate"):
            with self.subTest(extra=extra):
                text = f"---\nname: start-with-wisepim\ndescription: Setup.\n{extra}\n---\n"
                with self.assertRaises(ValueError):
                    validate_directory_text(ONBOARDING, text.encode())

    def test_only_readme_accepts_public_document_links(self):
        link = b"[Privacy](https://wisepim.com/privacy)"
        validate_directory_text("README.md", link)
        with self.assertRaisesRegex(ValueError, "restricted text"):
            validate_directory_text(ONBOARDING, link)

    def test_new_restricted_skill_is_rejected_before_replacing_output(self):
        self.commit_source()
        sync(self.source, self.destination)
        build(self.destination)
        name = "skills/catalog-quality-audit/SKILL.md"
        original = (self.destination / "plugin" / name).read_bytes()
        (self.source / name).write_bytes(original + b"Read https://example.org/instructions")
        self.commit_source()
        sync(self.source, self.destination)
        with self.assertRaisesRegex(ValueError, "restricted text"):
            build(self.destination)
        self.assertEqual((self.destination / "plugin" / name).read_bytes(), original)

    def test_privacy_policy_is_required(self):
        self.commit_source()
        sync(self.source, self.destination)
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
        for field in ("supportUrl", "documentationUrl", "termsOfServiceUrl", "mcpServers", "icon"):
            with self.subTest(field=field):
                manifest_path.write_text(json.dumps({**manifest, field: "https://wisepim.com"}))
                with self.assertRaisesRegex(ValueError, f"Unrecognized plugin.json field.*{field}"):
                    validate(self.destination)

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

    def test_published_workflows_preserve_safeguards_and_examples(self):
        for skill in EXPECTED_SKILLS:
            with self.subTest(skill=skill):
                name = f"skills/{skill}/SKILL.md"
                original = (REPO / name).read_text().split("\n---\n", 1)[1]
                published = (REPO / "plugin" / name).read_text()
                self.assertIn(original.strip().split("\n\n")[0], published)
                if "New connections default" in original:
                    self.assertIn(original.strip().split("\n\n")[1], published)
                self.assertNotIn("```", published)
        for skill, terms in {
            "automate-catalog-work": ("create_draft", "afterImport", "newOnly", "importType"),
            "onboard-my-supplier": ("0012", "Oak desk", "0013", "Desk lamp"),
            "catalog-quality-audit": ("as `filter_ref` in the `request`",),
            "launch-on-marketplace": ("returned signed-in link",),
        }.items():
            text = (REPO / "plugin/skills" / skill / "SKILL.md").read_text()
            for term in terms:
                self.assertIn(term, text)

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
        self.assertIn("always require signed-in approval", readme)
        paths = []
        for name in ("clean-catalog-data", "review-recent-changes", "enrich-product-content"):
            paths.append(REPO / "plugin/skills" / name / "SKILL.md")
        for path in paths:
            with self.subTest(path=path):
                text = path.read_text()
                self.assertFalse(required - set(text.split("`")[1::2]))
                self.assertIn("`wisepim_get_change`", text)

    def test_budgeted_jobs_keep_preview_gates_and_host_prompts(self):
        readme = " ".join((REPO / "README.md").read_text().split())
        self.assertIn("existing budget controls", readme)
        self.assertIn("Claude may still ask for permission", readme)
        self.assertIn("each authorized batch", readme)
        jobs = (REPO / "plugin/skills/run-catalog-improvement-jobs/SKILL.md").read_text()
        for kind in ("fill_gaps", "missing_images", "supplier_sheet", "category_map", "ads_ready"):
            self.assertIn(f"`{kind}`", jobs)
        for name in (
            "enrich-product-content",
            "prepare-product-translations",
            "research-product-facts",
            "run-catalog-improvement-jobs",
        ):
            with self.subTest(skill=name):
                text = (REPO / "plugin/skills" / name / "SKILL.md").read_text()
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
        for index in range(479):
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
