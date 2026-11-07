# Security

Report vulnerabilities privately to **flin@flin.agency**. Do not post credentials,
private analytics data or unredacted logs in public issues.

- All 18 tools are read-only. Google scope: `analytics.readonly`. API hosts/methods are
  fixed; browser OAuth uses PKCE and a loopback callback. MCP uses local stdio.
- Tokens are local, unencrypted JSON. New POSIX folders use 0700 and files 0600;
  reads reject unsafe permissions and links. Windows relies on user-profile permissions.
  This does not protect against malware running as the same user or an administrator.
- `connection_status` is offline. A token on disk does not establish authentication or
  property access; `auth_status` stays `unknown` and `live_access` stays `not_checked`.
- The default starter permits stable `>=0.2.3,<0.3` updates at restart. This compatibility
  boundary preserves Python 3.12, `flin_ga4_mcp.server:main`, configuration keys, token
  paths and existing tool inputs. Additive tools are allowed; incompatible changes need
  a new minor series and starter review. Older starters lack this upper bound: import
  the current package once. Future releases are trusted code, not covered by past audits.
- Packaging uses Python ZIP and the official JSON Schema; no npm/Zod build dependency.
  Releases require tests, PyPI publication, matching artifact hashes and a real updater
  start from PyPI before GitHub publication. Archives are unsigned; checksums detect
  corruption, not compromise of the publisher account.
- Treat returned text as untrusted data. Google reports and audit records may contain
  personal data; see [PRIVACY.md](PRIVACY.md). A live customer account test is separate
  from automated startup/schema tests and is not implied by them.

[Historical reviews for 0.2.1 and 0.2.2](https://github.com/flin-agency/flin-ga4-mcp/blob/main/docs/security-reviews.md)
retain their original scope and results. [SUPPORT.md](SUPPORT.md) explains recovery and
[README.md](README.md) explains installation and the version distinction.
