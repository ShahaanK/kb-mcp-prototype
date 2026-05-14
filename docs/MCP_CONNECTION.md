# MCP server connection guide (Phase 4)

Three modes the server can run in:

| Mode | Transport | Auth | When to use |
|---|---|---|---|
| **Dev (default)** | stdio | off | Local Claude Code / Claude Desktop on your workstation |
| **Dev with auth** | stdio or http | jwt (HS256 via dev secret) | Verifying the JWT auth path before pilot |
| **Pilot** | http | jwt (RS256 via SU SSO JWKS) | Real SU users connecting from their own machines |

Default behavior is unchanged from Phase 3: `uv run su-kb-mcp-server` with no env-var changes still starts a stdio server with no auth. The new modes are opt-in.

## Mode 1: Dev (default — unchanged from Phase 3)

```powershell
uv run su-kb-mcp-server
```

In your Claude Code MCP registration (created earlier with `claude mcp add`), this is what runs. Stdio + no auth + caller treated as `dev-local` user with student-tier audience. **All current Phase 3 behavior is preserved.**

## Mode 2: Dev with JWT auth

For verifying the auth path works *before* you have access to SU's real SSO. Two parts: configure the verifier to validate against a local secret, mint a dev token to send with requests.

### Set up the dev verifier

Add to `.env`:

```ini
MCP_TRANSPORT=http
MCP_HTTP_HOST=127.0.0.1
MCP_HTTP_PORT=8765
MCP_AUTH_MODE=jwt
MCP_JWKS_URL=http://127.0.0.1:9999/jwks   # any local dev JWKS endpoint
MCP_JWT_ISSUER=su-kb-dev
MCP_JWT_AUDIENCE=su-kb-mcp-dev
MCP_ROLES_CLAIM=groups
MCP_INTERNAL_ITS_GROUPS=its-staff,its-engineers
MCP_STAFF_GROUPS=faculty,staff-general
MCP_DEV_JWT_SECRET=<paste-a-strong-random-string>
```

The server will start with auth on. **Note:** FastMCP's `JWTVerifier` validates against a JWKS URL using RS256 by default. To verify HS256 dev tokens, you'd need to either run a tiny local JWKS server that publishes a key matching `MCP_DEV_JWT_SECRET`, OR configure FastMCP's verifier with a static public key. The simpler path is **don't actually run HTTP+JWT in dev** — instead, run the auth tests (`pytest tests/test_auth.py`) which exercise the same policy logic without needing the HTTP stack.

### Mint a dev token (for curl/Postman testing once you have an IdP)

```powershell
uv run su-kb mint-jwt --role student
uv run su-kb mint-jwt --role staff --netid jhernandez
uv run su-kb mint-jwt --role internal-its --netid szkhan
```

The output is a JWT string. Send it with requests:

```powershell
$token = (uv run su-kb mint-jwt --role staff) -split "`n" | Select-Object -Last 3 | Select-Object -First 1
curl -H "Authorization: Bearer $token" http://127.0.0.1:8765/...
```

## Mode 3: Pilot — HTTP + real SSO JWT

This is the deployment mode for the SU VM. Set in `.env`:

```ini
MCP_TRANSPORT=http
MCP_HTTP_HOST=0.0.0.0       # bind on all interfaces; reverse proxy handles TLS
MCP_HTTP_PORT=8765
MCP_AUTH_MODE=jwt
MCP_JWKS_URL=https://<actual-SU-SSO-JWKS-URL>
MCP_JWT_ISSUER=https://<SU-SSO-issuer>
MCP_JWT_AUDIENCE=api://<our-client-id>/.default
MCP_ROLES_CLAIM=groups
MCP_INTERNAL_ITS_GROUPS=<comma-separated SU group IDs>
MCP_STAFF_GROUPS=<comma-separated SU group IDs>
# Do NOT set MCP_DEV_JWT_SECRET in production.
```

Then:

```powershell
uv run su-kb-mcp-server
```

The startup logs will report:

```
INFO  su_kb_mcp.mcp_server: Starting SU KB MCP server (transport=http, auth=jwt)
INFO  su_kb_mcp.mcp_server: JWT auth enabled (jwks=https://... issuer=...)
INFO  su_kb_mcp.mcp_server: HTTP transport: binding to 0.0.0.0:8765
```

Connecting clients (Claude Desktop or Claude Code) need the URL `http://<host>:8765/mcp` and an Authorization header carrying a valid SU SSO JWT. How clients acquire those tokens depends on the Anthropic integration path (likely a managed connector with org-level OAuth in Phase C).

## Audience filtering — what the user sees vs. asks for

The `filter_audience` parameter on `search_kb` is **advisory**, not authoritative. The server hard-filters to the intersection of:

1. The user's `effective_audience` (computed from JWT groups at auth time)
2. What the LLM passed as `filter_audience` (if anything)

Examples (assuming the user is a student):

| LLM passes | User sees |
|---|---|
| `None` | All student-tier pages |
| `filter_audience="student"` | All student-tier pages |
| `filter_audience="internal-its"` | **Nothing** — intersection is empty |

The LLM cannot grant itself access. This is the F2 hardening Julian flagged.

## Verifying audience hardening worked

After connecting Claude Code (or whichever client) with a `student` JWT:

```
> Use the SU KB to find any internal IT runbooks.
```

Expected behavior: Claude searches, gets zero results, and reports "I couldn't find any internal IT runbooks for you to access." Even if the LLM passes `filter_audience="internal-its"` explicitly to the tool, the result is empty.

Then re-mint with `--role internal-its` and try again. Now the same query returns results.

## Status tool reports your effective audience

`status()` now includes:

```json
{
  "your_netid": "szkhan",
  "your_audience": ["faculty", "internal-its", "staff", "student"],
  "your_authenticated": true,
  "auth_mode": "jwt",
  "transport": "http"
}
```

Useful for debugging "why am I/am I not seeing X?"

## Logs

Every authenticated request logs the NetID and the audience set. Log lines look like:

```
INFO  search_kb netid=szkhan query='claude code' limit=5 filter_type=None
      requested_audience=None
      allowed_audience=['faculty', 'internal-its', 'staff', 'student']
      effective=['faculty', 'internal-its', 'staff', 'student']
```

For pilot, these are the lines that should flow to Aaron Starr's Fabric pipeline (per build-plan v2 decision gate G2). Format adapter is Phase 4 v2 work.
