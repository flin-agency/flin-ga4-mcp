# Automatic updates for Claude Desktop

Download **[flin-ga4-mcp.mcpb](https://github.com/flin-agency/flin-ga4-mcp/releases/latest/download/flin-ga4-mcp.mcpb)**.
This is now the default installer for Apple Silicon and Intel Macs. It fetches the newest
compatible stable server from PyPI whenever Claude starts the extension. Restart Claude
Desktop to apply updates; normal server/tool updates need no extension reinstallation.

If you previously installed the fixed `0.2.1.mcpb`, replace it with this installer once.
Keep the existing OAuth settings; tokens stay in the same location. The earlier
`0.2.1-auto-update.mcpb` already receives this release without being replaced.
Ask Claude to run `health_check` to see the actual `server_version`.

The remaining Zod build vulnerability is removed: the project no longer uses the MCPB npm
CLI or any npm dependencies. Python builds reproducible MCPB ZIPs and validates the official
manifest schema. No Node.js installation is needed to build the extension.

Every release now requires PyPI publication, a hash comparison of the published wheel and
source archive, and successful startup of the auto-update installer from PyPI at the expected
version before GitHub releases its downloads. CI also tests an unchanged installer upgrading
to a newer stable package while ignoring prereleases.

Files: `flin-ga4-mcp.mcpb` and `flin-ga4-mcp-0.2.2.mcpb` are identical auto-update installers.
`flin-ga4-mcp-0.2.2-fixed.mcpb` is the optional locked edition with no automatic updates.
Install only one edition. Checksums are in `SHA256SUMS`; packages are not code-signed.

Internet access and your own Google Desktop OAuth credentials are required. Server updates
are automatic at restart; future changes to the install form or required Python runtime may
still need a new extension. See [README](https://github.com/flin-agency/flin-ga4-mcp/blob/v0.2.2/README.md)
and [security notes](https://github.com/flin-agency/flin-ga4-mcp/blob/v0.2.2/SECURITY.md).
