# WISEPIM for Claude development

## Development and releases

The canonical skills are maintained separately and copied here as ordinary
files for the Claude directory. Do not edit the generated `skills/` copies.
Clone the skills repository beside this one, commit its reviewed changes, then:

```sh
python3 scripts/sync_skills.py --source ../wisepim-skills
python3 -m unittest discover -s tests -v
python3 scripts/build.py
python3 scripts/validate.py --installable
claude plugin validate ./plugin
```

`skills.lock.json` pins the canonical Git revision and each copied file's SHA256.
The sync command rejects a dirty source, symlinks and unexpected file types.
Use `--allow-uncommitted` only for local previews. Release validation requires a clean source revision.

The directory reads the committed `plugin/` folder. The builder also produces
`dist/wisepim-claude-plugin.zip` with the same files. Keep the source lock, other
hosts’ metadata and development files outside the package. Claude discovers the
root MCP configuration automatically. The listing icon is managed separately.

The Claude version of the onboarding skill uses `claude/onboarding.md` for account
and connection guidance and retains the canonical first-action and verification
instructions. For catalog creation, `claude/catalog-creation.md` supplies the
proposal steps and field guide in place of external schema lookup. The project,
duplicate checks and approval policy come from the pinned skill. The catalog job,
supplier onboarding and automation examples use prose. The audit and launch
guides spell out the selection field and signed-in file link in plain text. Fenced code blocks,
including JSON examples, can block directory updates. Review these adaptations
when syncing. The directory uses the descriptions in
`claude/skill-descriptions.json` for all skills. Keep each description on one
line within 60 characters and put the primary action first. Other skill bodies ship verbatim.
Rebuild and include the generated folder with each release.

Run `claude plugin validate ./plugin --profile directory` with a current Claude
Code release. Local validation cannot establish live OAuth or directory approval.

## Service configuration

### Claude Code

The bundled remote server declares this public client configuration:

```json
"oauth": {
  "clientId": "wisepim-claude-code",
  "callbackPort": 8765
}
```

Before it can connect, the service operator must register that client ID with
exactly `http://localhost:8765/callback` as its redirect URI. It has no client
secret; the selected project and permissions still require the user's consent.
Only this registered callback is accepted, with no wildcard host, path or port.
Keep port 8765 available while signing in. This loopback callback does not change
the HTTPS MCP endpoint or issuer.

For a direct connection without installing the bundle, the equivalent setup is:

```sh
claude mcp add --transport http --client-id wisepim-claude-code --callback-port 8765 wisepim https://wisepim.com/mcp
```

Then authenticate through `/mcp`. Use Claude Code 2.1.231 or later for the
`localhost` callback form. Configuration in this repository does not create the
server-side client or establish that it is deployed. See the official
[preconfigured OAuth reference](https://code.claude.com/docs/en/mcp#use-pre-configured-oauth-credentials).

### Hosted Claude apps

The web, Desktop, mobile and Cowork connector uses a separate OAuth client and
the exact redirect `https://claude.ai/api/mcp/auth_callback`. For a directory
connector without automatic registration, the publisher configures an
Anthropic-held confidential client through the developer portal's authentication
settings. Its secret belongs only in secure service configuration and the
portal, never this package. A custom connector can instead use **Use your own
OAuth client**, with the actual client registered for that hosted callback.
The Claude Code loopback client above is not the hosted connector's client.
See [Claude connector authentication](https://claude.com/docs/connectors/building/authentication).
