"""Validate package structure and source integrity without contacting WISEPIM."""

import argparse
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from directory_policy import validate_directory_text

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_SKILLS = {
    'start-with-wisepim',
    'add-catalog-records',
    'analyze-commerce-performance',
    'assess-product-images',
    'catalog-quality-audit',
    'channel-readiness-review',
    'clean-catalog-data',
    'enrich-from-research',
    'enrich-from-supplier-documents',
    'enrich-product-content',
    'manage-enrichment-prompts',
    'optimize-seo-performance',
    'organize-product-taxonomy',
    'prepare-product-translations',
    'prioritize-catalog-opportunities',
    'remediate-channel-issues',
    'research-product-facts',
    'run-catalog-improvement-jobs',
}

# Claude discovers the default MCP configuration at the package root.
ALLOWED_MANIFEST_KEYS = {
    "name",
    "version",
    "description",
    "displayName",
    "author",
    "homepage",
    "repository",
    "license",
    "keywords",
    "privacyPolicyUrl",
}


ONBOARDING = "skills/start-with-wisepim/SKILL.md"
CATALOG_CREATE = "skills/add-catalog-records/SKILL.md"
CATALOG_JOBS = "skills/run-catalog-improvement-jobs/SKILL.md"


def runtime_payload(root):
    """Package only the public runtime files and the expected skill entry points."""
    names = [".claude-plugin/plugin.json", ".mcp.json", "LICENSE", "README.md"]
    names.extend(f"skills/{skill}/SKILL.md" for skill in EXPECTED_SKILLS)
    payload = {name: contained_file(root, name).read_bytes() for name in sorted(names)}

    # The upstream introduction covers multiple hosts and standalone REST.
    # Keep the shared first-action rules and fail if that boundary changes.
    intro = contained_file(root, "claude/onboarding.md").read_text()
    _, marker, remainder = payload[ONBOARDING].decode().partition("For the first content improvement through MCP,")
    if not marker:
        raise ValueError("Review updated canonical onboarding instructions before packaging")
    action = (marker + remainder).replace(
        "`execution_policy.require_approval` in setup status",
        "the `require_approval` field of the setup status `execution_policy`",
    )
    payload[ONBOARDING] = (intro.rstrip() + "\n\n" + action).encode()

    # Keep the canonical scope and approval rules around a self-contained field guide.
    before, start, rest = payload[CATALOG_CREATE].decode().partition("\n2. Build one ordered proposal for ")
    _, end, after = rest.partition("\n\nThis workflow only adds records.")
    if not start or not end:
        raise ValueError("Review updated canonical catalog creation instructions before packaging")
    steps = contained_file(root, "claude/catalog-creation.md").read_text().strip()
    payload[CATALOG_CREATE] = (before + "\n" + steps + end + after).encode()

    # Only adapt the known synthetic example. Any new code fences fail validation below.
    example = """A planning-only gap-filling request has this shape (synthetic product ID):

```json
{"request":{"product_ids":[101],"summary":"Estimate missing-field completion for this selected product","max_credits":5}}
```"""
    payload[CATALOG_JOBS] = payload[CATALOG_JOBS].replace(
        example.encode(),
        b"For example, to estimate gap filling for fictional product 101, include only that ID in "
        b"`product_ids`, describe the missing fields in `summary` and set `max_credits` to 5. "
        b"Use the estimate tool only.",
        1,
    )

    # Directory cards use the skill frontmatter. Keep the cross-host sources intact.
    descriptions = json.loads(contained_file(root, "claude/skill-descriptions.json").read_text())
    if not isinstance(descriptions, dict) or set(descriptions) != EXPECTED_SKILLS:
        raise ValueError("Expected one directory description per skill")
    for skill, description in descriptions.items():
        name = f"skills/{skill}/SKILL.md"
        if not isinstance(description, str) or not re.fullmatch(r"[A-Z][^\r\n]+", description) or ": " in description:
            raise ValueError(f"Expected a single plain-text description for {skill}")
        header, separator, body = payload[name].decode().partition("\n---\n")
        if not separator or not re.fullmatch(rf"---\nname: {re.escape(skill)}\ndescription: [^\n]+", header):
            raise ValueError(f"Unexpected skill metadata in {name}")
        payload[name] = f"---\nname: {skill}\ndescription: {description}{separator}{body}".encode()

    for name, data in payload.items():
        validate_directory_text(name, data)
    return payload


def contained_file(root, name):
    """Reject symlinked files and parents before opening distributable content."""
    base = root.resolve()
    path = base / name
    if not path.resolve().is_relative_to(base):
        raise ValueError(f"Package path escapes its root: {name}")
    if not path.is_file():
        raise ValueError(f"Package file is missing: {name}")
    current = path
    while current != base:
        if current.is_symlink():
            raise ValueError(f"Package path contains a symlink: {name}")
        current = current.parent
    return path


def validate_installable(root=ROOT):
    """Require exact byte parity with the allowlisted runtime payload."""
    generated = root / "plugin"
    if generated.is_symlink() or not generated.is_dir():
        raise ValueError("Generated plugin/ must be a real directory; run scripts/build.py")
    expected = runtime_payload(root)
    actual = set()
    for path in generated.rglob("*"):
        if path.is_symlink():
            raise ValueError("Generated plugin/ must not contain symlinks")
        if path.is_file():
            name = path.relative_to(generated).as_posix()
            actual.add(name)
            if name not in expected or contained_file(generated, name).read_bytes() != expected[name]:
                raise ValueError(f"Generated plugin/ payload differs from its source: {name}")
    if actual != expected.keys():
        raise ValueError("Generated plugin/ is incomplete; run scripts/build.py")
    return len(actual)


def has_private_review_metadata(value):
    if isinstance(value, dict):
        return bool({"review", "test_cases", "test_credentials", "reviewer_instructions"} & value.keys()) or any(
            has_private_review_metadata(item) for item in value.values()
        )
    if isinstance(value, list):
        return any(has_private_review_metadata(item) for item in value)
    return False


def validate(root=ROOT, preview=False, check_installable=True):
    root = root.resolve()
    for name in (".claude-plugin/plugin.json", ".mcp.json", "README.md", "LICENSE", "skills.lock.json"):
        contained_file(root, name)
    manifest = json.loads((root / ".claude-plugin/plugin.json").read_text())
    if has_private_review_metadata(manifest):
        raise ValueError("Public source must not contain private review metadata")
    unknown = sorted(set(manifest) - ALLOWED_MANIFEST_KEYS)
    if unknown:
        raise ValueError(f"Unrecognized plugin.json field(s) block directory publishing: {', '.join(unknown)}")
    if manifest.get("name") != "wisepim" or not re.fullmatch(r"\d+\.\d+\.\d+", manifest.get("version", "")):
        raise ValueError("Expected wisepim identity and explicit semantic version")
    if manifest.get("license") != "MIT" or not (root / "LICENSE").is_file():
        raise ValueError("Public package needs its MIT license")
    if manifest.get("privacyPolicyUrl") != "https://wisepim.com/privacy":
        raise ValueError("Directory privacy policy URL is required")
    config = json.loads((root / ".mcp.json").read_text())
    if set(config) != {"mcpServers"} or set(config["mcpServers"]) != {"wisepim"}:
        raise ValueError("Exactly one declared WISEPIM destination is allowed")
    server = config["mcpServers"]["wisepim"]
    if set(server) != {"type", "url", "oauth"} or server["type"] != "http":
        raise ValueError("Remote OAuth-only HTTP transport required; no embedded headers or local execution")
    oauth = server["oauth"]
    if (
        not isinstance(oauth, dict)
        or oauth != {"clientId": "wisepim-claude-code", "callbackPort": 8765}
        or type(oauth.get("callbackPort")) is not int
    ):
        raise ValueError("Expected predefined Claude Code OAuth client and fixed callback port; no secrets")
    url = urlsplit(server["url"])
    if url.scheme != "https" or url.netloc != "wisepim.com" or url.path != "/mcp" or url.query or url.fragment:
        raise ValueError("MCP URL must exactly match the frontend resource audience https://wisepim.com/mcp")
    lock = json.loads((root / "skills.lock.json").read_text())
    if lock.get("formatVersion") != 1 or lock.get("repository") != "https://github.com/lldiegon/wisepim-skills":
        raise ValueError("Unrecognized canonical skills provenance")
    if not preview and (lock.get("sourceDirty") is not False or not re.fullmatch(r"[a-f0-9]{40,64}", lock.get("commit") or "")):
        raise ValueError("Release skills must come from a clean canonical Git commit")
    actual = {}
    found = set()
    for path in sorted((root / "skills").rglob("*")):
        if path.is_symlink():
            raise ValueError("Skill symlinks are forbidden")
        if not path.is_file():
            continue
        name = path.relative_to(root).as_posix()
        contained_file(root, name)
        actual[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        if path.name == "SKILL.md":
            skill = path.parent.name
            found.add(skill)
            body = path.read_text()
            if not body.startswith("---\n") or "\ndescription:" not in body.split("\n---", 1)[0]:
                raise ValueError(f"Missing skill frontmatter in {name}")
    if found != EXPECTED_SKILLS or actual != lock.get("files"):
        raise ValueError("Copied skills differ from source lock or expected skill set")
    if (root / "skills").is_symlink():
        raise ValueError("Root skills directory must not be a symlink")
    if any(key in manifest for key in ("hooks", "settings", "agents", "commands")):
        raise ValueError("Unexpected runtime component requires explicit review")
    if len((root / "README.md").read_text().split()) < 40:
        raise ValueError("Directory README is too short")
    if check_installable and (root / "plugin").exists():
        validate_installable(root)
    else:
        runtime_payload(root)
    return len(actual)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--installable", action="store_true", help="Require the generated directory payload and exact parity")
    args = parser.parse_args()
    try:
        count = validate(preview=args.preview)
        if args.installable:
            validate_installable()
    except (OSError, ValueError, KeyError) as exc:
        parser.exit(1, f"Validation failed: {exc}\n")
    print(f"Package structure and {count} locked skill files validated; live OAuth and directory review are separate gates")
