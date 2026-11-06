# Release requirements

- Published updates must include both a PyPI release and new Claude Desktop MCPB installers.
  Use the matching `vX.Y.Z` tag and `.github/workflows/release.yml`; do not publish only to GitHub.
- The default desktop installer must update the server from PyPI at startup. Preserve the
  extension identity and token paths. Keep Python 3.12 compatibility for installed launchers.
  A fixed installer is an optional edition, never the default download.
- Before declaring a release complete, verify successful PyPI publication, exact artifact
  hashes, the auto-update installer's running server version, and the GitHub download.
- Desktop packaging uses Python ZIP creation and the official vendored JSON Schema.
  Do not reintroduce the removed vulnerable MCPB npm CLI/Zod dependency tree.
