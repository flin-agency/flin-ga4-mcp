# Claude Desktop for Mac

Download **flin-ga4-mcp-0.2.1.mcpb** below for the fixed-version installer, compatible with
Apple Silicon and Intel Macs. In current Claude Desktop, open Settings → Desktop app →
Extensions → Manage → Advanced settings → Install Extension… and select the file.

Enter your own Google Desktop OAuth client ID and secret; the numeric GA4 property ID is
optional. Enable the Analytics Admin and Data APIs in your Google Cloud project. Ask Claude
to run `health_check`, then `list_properties`, and complete the Google sign-in in your browser.
Python and dependencies are managed by Claude's UV runtime.

**Security changes:** private token-file validation on reads, protection against symlinks,
hard links and special files, OAuth-client/scope checks, and the patched OAuthLib 4.0.1.
All 17 tools remain read-only. Runtime dependencies are locked in the standard installer.
See [SECURITY.md](https://github.com/flin-agency/flin-ga4-mcp/blob/v0.2.1/SECURITY.md)
for review scope, checks and the remaining build-only npm advisory (not shipped).

**Optional:** `flin-ga4-mcp-0.2.1-auto-update.mcpb` checks PyPI for new stable server releases
at each startup. It replaces the same extension and preserves the token location. Future
downloaded versions are outside this review. Install only one edition.

`SHA256SUMS` contains installer checksums. Packages are not code-signed. Google sign-in
and real property access require your own account and are not covered by the offline tests.
