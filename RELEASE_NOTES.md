# Desktop onboarding and safe connection status

Download **[flin-ga4-mcp.mcpb](https://github.com/flin-agency/flin-ga4-mcp/releases/latest/download/flin-ga4-mcp.mcpb)**.
The README now starts with Apple Silicon desktop installation, administrator/password-manager
fields, Google sign-in and a concrete property-access check. Intel/Windows support remains.

New additive tool **connection_status** reports the running server version, configuration,
authentication uncertainty, live_access and a specific next step. It never opens a browser,
refreshes credentials, calls Google or writes files. Cached tokens are reported as unknown;
live_access is always not_checked. Existing health_check and all 17 previous tool inputs remain.

**Import this starter once over a 0.2.1/0.2.2 installation** to apply the new version bound:
stable `>=0.2.3,<0.3`, Python 3.12, unchanged configuration/extension identity/token paths.
Future compatible 0.2.x releases load at restart without reinstalling or interrupting sessions.
The extension's displayed version is separate from connection_status.server_version.

PyPI connectivity is still required; there is no new silent offline fallback. See SUPPORT.md
for troubleshooting and the explicit optional `-fixed.mcpb` recovery package, which does not
update. Manifest/schema validation and simulated upgrades check settings/token retention,
prerelease exclusion and refusal of 0.3/1.0 releases. Release verification also starts the real
PyPI-backed installer outside the source directory and checks its actual version/status.

Local and CI startup tests do not establish access to a real customer Google account.
Installers are unsigned; SHA256SUMS provides download integrity checks.
