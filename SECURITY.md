# Security — flin GA4 MCP

Report security issues privately to flin@flin.agency. Do not put tokens, client secrets,
private analytics reports or exploit details containing credentials in public issues.

## Review of 0.2.1 (2026-11-06)

Scope: application source, OAuth/token handling, all 17 tool entry points, runtime
dependencies in `uv.lock`, desktop packaging, repository history and release workflows.
This is a code and automated-check review, not an independent penetration-test certification.

Changes in this release:

- Token reads validate directory ownership/write permissions and file ownership, private
  permissions, regular-file type and link count. Symlinks, hard links, FIFOs and oversized
  token files are refused. POSIX reads use `O_NOFOLLOW` and validate the opened descriptor.
- Cached credentials are accepted only when their OAuth application matches this server,
  with exactly the Analytics read-only scope and public Google API domain. Tokens remain
  local and are never exposed by tools.
- OAuthLib is upgraded to 4.0.1 and constrained to patched versions. This removes
  [CVE-2026-49272](https://github.com/advisories/GHSA-3jp2-3mrg-2vxc).
  The vulnerable device-grant server flow is not used by this application.
- The standard bundle uses a locked runtime dependency graph and ignores external uv
  configuration/source overrides. Python source and desktop distributions use explicit
  packaging inclusion rules. Release assets include SHA-256 checksums.
- Release actions and the secret-scanner container are pinned to immutable revisions;
  publishing uses GitHub's short-lived PyPI trusted-publisher credentials.

Validation includes regression tests, actual MCP stdio startup/tool discovery, a local-wheel
auto-update test, a known-vulnerability audit of locked runtime requirements, Bandit static
analysis, Gitleaks and bundle-content checks. Consult the release's GitHub Actions results
for the platform matrix. No real Google credentials or analytics data are needed for these checks.

Local results: 157 tests passed; the fixed bundle starts on macOS and discovers all 17 tools.
The runtime audit and the extended audit of 88 package/version entries (all locked variants
plus the pinned build backend) found no known vulnerabilities. Bandit reported four low-level
false positives: the public Google token endpoint and three boolean token-presence flags;
none is a hardcoded credential. Gitleaks found no secrets in the repository history.

## Known build-only finding

`npm audit` reports [GHSA-mrhx-c7xc-m3w5](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5)
in Zod, inherited by `@anthropic-ai/mcpb` 2.1.2. npm reports no compatible upstream fix.
This can exhaust memory when validating malicious input. The CLI is used only to validate
this repository's small, reviewed manifest. It is not a server dependency and no Node/npm
packages are shipped in the desktop bundle or Python wheel. Do not validate third-party
manifests in this build environment. The npm `tmp` override remains in place.

## Security boundaries

- Google access is restricted to `analytics.readonly`; API methods and hosts are fixed in
  code. No Analytics write methods or general command/file/network tools are exposed.
- OAuth uses PKCE, state validation from the OAuth library, a loopback-only callback and
  a three-minute timeout. MCP communication uses local stdio, not a public listening server.
- Tokens are unencrypted local files: POSIX mode 0600, new storage directories mode 0700.
  Windows relies on user-profile ACLs. The extension does not protect against malware
  running as the same user, an administrator, or compromise of the MCP client.
- Report/configuration/audit results go to the chosen MCP client and may contain personal
  data. Treat all returned text, including dimension values and annotations, as untrusted.
- The auto-update edition downloads future stable releases from PyPI at startup. Those
  releases and their dependencies are outside this review. The fixed bundle is the default.
- Packages are not code-signed. Checksums detect corrupted downloads; they do not provide
  independent publisher authentication if the GitHub account is compromised.
- Live Google login, property permissions and actual report results must be verified with
  the installer's own Google account. Automated startup checks do not establish that access.
