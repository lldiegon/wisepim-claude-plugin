"""Conservative local checks for this text-only Claude directory package."""

import json
import re

# Keep these checks scoped to the distributed files. The repository also
# contains development instructions and unmodified cross-host source material.
RESTRICTED = re.compile(
    r"\b(?:install(?:s|ed|ing|ation)?|download\w*|npm|npx|yarn|pnpm|pip3?|brew|apt-get|"
    r"curl|wget|bash|zsh|powershell|sudo|chmod|git|python3?|node|docker|sh|"
    r"deno|bun|pipx|poetry|apt|yum|gem|cargo|composer|Invoke-WebRequest|"
    r"SessionStart|SessionEnd|PreToolUse|PostToolUse|UserPromptSubmit|SubagentStart|"
    r"SubagentStop|hooks?|subagents?|agents?)\b"
    r"|\bclaude\s+(?:mcp|plugin)\s+(?:add|remove|enable|disable)\b"
    r"|(?:\.mcp|settings(?:\.local)?|\.?credentials|plugin|marketplace)\.json\b"
    r"|\b(?:CLAUDE|AGENTS)\.md\b|\.env\b|--[a-z]|\$|&#|\x00|<!--|<script\b|^```(?:shell|console|cmd|ps1)",
    re.IGNORECASE | re.MULTILINE,
)
ADDRESS = re.compile(
    r"://|@|\b[\w-]+\.[a-z][\w-]*\b|\b(?:\d{1,3}\.){3}\d{1,3}\b|\]\s*\(",
    re.IGNORECASE,
)
README_LINK = re.compile(r"(?<!!)\[([^\[\]\n]+)\]\(https://wisepim\.com/(?:onboarding|privacy|contact|terms)\)")


def validate_directory_text(name, data):
    text = data.decode("utf-8")
    if name == ".claude-plugin/plugin.json":
        # Exempt only the exact public listing destinations, never prose.
        manifest = json.loads(text)
        for obj, key, expected in (
            (manifest, "homepage", "https://wisepim.com"),
            (manifest.get("author", {}), "url", "https://wisepim.com"),
            (manifest, "repository", "https://github.com/lldiegon/wisepim-claude-plugin"),
            (manifest, "privacyPolicyUrl", "https://wisepim.com/privacy"),
        ):
            if key in obj and obj.pop(key) != expected:
                raise ValueError(f"Unexpected listing destination in {name}: {key}")
        text = json.dumps(manifest, ensure_ascii=False)
    elif name == ".mcp.json":
        # The complete connection schema and URL are checked in validate.py.
        text = text.replace('"https://wisepim.com/mcp"', '""')
    elif name == "README.md":
        text = README_LINK.sub(r"\1", text)
    if RESTRICTED.search(text) or ADDRESS.search(text):
        raise ValueError(f"Review restricted text or link in {name}")
    if name.endswith("/SKILL.md"):
        expected = name.split("/")[1]
        if not re.match(rf"---\nname: {re.escape(expected)}\ndescription: [^\n]+\n---\n", text):
            raise ValueError(f"Unexpected skill metadata in {name}")
