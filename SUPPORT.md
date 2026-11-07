# Support

For setup or non-sensitive bugs, use [GitHub Issues](https://github.com/flin-agency/flin-ga4-mcp/issues).
Include the extension version from Claude, the running `connection_status.server_version`,
OS/processor, Claude version and a sanitized error code. Do not include OAuth secrets,
token files, environment dumps, customer names or private GA4 reports.
Security/privacy reports: **flin@flin.agency**. Never send live credentials in an initial report.

## Connection checks

- `configuration_status: incomplete`: enter the Desktop OAuth client ID and secret from
  your administrator/password manager; the optional property ID must be numeric.
- `unauthenticated`: run `list_properties` and complete browser sign-in.
- `unknown`: saved credentials are not live-verified. Follow `next_step`, then test
  `list_properties` and `get_property` for the chosen property. The offline status does
  not remember those calls and continues to report `live_access: not_checked`.
- Google permission errors: check account/property roles and enabled Data/Admin APIs.
  Report quotas, thresholding and processing delays are governed by Google; status checks
  cannot establish report completeness or freshness.

## Startup and fallback

The updater needs PyPI/package-download access. Existing uv caches can speed startup but
are not an offline guarantee. A failed update/start is visible in Claude's extension logs;
there is no silent downgrade or automatic offline fallback. Check connectivity, allow a
few minutes for a newly published PyPI version to propagate, then fully restart Claude.
The first download/build may be slower, particularly on Intel Macs; source-built dependencies
may require local build tools when no compatible wheel is available.

If the updater remains unavailable, choose the versioned **`-fixed.mcpb`** file in
[GitHub Releases](https://github.com/flin-agency/flin-ga4-mcp/releases). This is an explicit
fallback with updates disabled, not the default. It also needs dependency downloads on first
use and still needs Google connectivity for reports. Keep your OAuth settings when importing
over the same extension. Reimport the standard `flin-ga4-mcp.mcpb` to resume automatic updates.
Do not install two parallel instances against the same token files.

## Sign out and remove local data

Quit Claude before removing the selected token (`token.json`, or `<alias>.json`) from
`~/Library/Application Support/flin-ga4-mcp/` on macOS. Delete the folder only if you intend
to remove all GA4 logins. Environment overrides can change these paths; other platforms
are documented in the README. Remove saved OAuth values in Claude's extension settings
or uninstall the extension as well. Uninstalling alone does not remove the token folder.
Revoke the application's access in your Google account to invalidate Google's authorization;
deleting a local file alone does not revoke it. Existing client conversations/history are
managed separately by the MCP client.
