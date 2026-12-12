# 0.2.4 — Manual Google sign-in links

- Run `start_google_login`, open the returned Google link in the intended browser
  on the same machine, and explicitly choose the Google account. No MCP tool
  opens the browser automatically.
- Check the result using `google_login_status` with the returned `login_id`.
  The Desktop OAuth link expires in three minutes and uses a loopback callback,
  state validation and PKCE.
- Permissions and token locations are unchanged. Existing sign-ins keep working;
  a selected alias is replaced only after successful new sign-in.

Existing automatic-update installers load a compatible release after restart. The
GitHub release includes the matching Claude Desktop installer and checksums.

Validation: 176 automated tests, a real MCP stdio handshake, simulated loopback
authorization, and package and desktop verification. No live Google account used.
