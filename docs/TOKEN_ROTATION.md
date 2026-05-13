# Rotating the Atlassian API token

The Atlassian API token is the single credential this service uses to read
Confluence content. It lives in `.env` (locally) and will live in a secret
manager once the service moves to the SU VM in Phase 4.

## When to rotate

| Trigger | Action |
|---|---|
| **Calendar:** every 90 days | Routine rotation; calendar reminder |
| **Suspected leak** | Immediate; treat as compromised |
| **Token holder loses Confluence access** (e.g., leaves SU) | Immediate; generate from new token holder's account |
| **Phase 4 service-account migration** | One-time; switch from personal token to service-account token |

## How to rotate (Phase 1 — personal API token)

1. Generate a new token at <https://id.atlassian.com/manage-profile/security/api-tokens>.
   - Name it descriptively: `su-kb-mcp-phase-1-2026-08`
   - Set 90-day expiration so it auto-expires if forgotten
   - **Copy the token immediately** — Atlassian won't show it again.

2. Update the token wherever it's stored:
   - **Local dev:** edit `.env`, set `CONFLUENCE_API_TOKEN=<new-token>`
   - **VM (Phase 4):** update the secret-manager entry; restart the service

3. Verify the new token works:
   ```bash
   uv run su-kb status     # should print auth_ok: true
   ```

4. **Revoke the old token** in the Atlassian UI at the same URL.

5. Note the rotation in `docs/operational-log.md` with date and reason.

## How to rotate (Phase 4 — service-account token)

Same steps, but performed by the Atlassian admin against the service account
rather than against a personal account. The intent is:
- Service-account email: `su-kb-svc@syr.edu` (or whatever ITS provides)
- Permissions: read-only on the spaces this service indexes
- Token rotation done by an admin, with the operational owner notified

## Things never to do

- **Never commit `.env` or the token to git.** `.env` is gitignored, but verify
  before pushing if you ever touched the file. `git status` should never show `.env`.
- **Never paste the full token in chat, screenshots, or shared documents.**
  Even pydantic-truncated fragments (e.g., `ATATT3xFf...JsI=D59D6327`) leak
  enough entropy to weaken the token.
- **Never share the token between people.** Each operator generates their own.
- **Never reuse this token for unrelated projects.** One token per service.

## What happens if a token leaks

1. **Revoke it immediately** at <https://id.atlassian.com/manage-profile/security/api-tokens>.
2. **Generate a replacement** and update the service.
3. **Audit logs** at Atlassian for any unexpected activity in the previous 24 hours.
4. **Notify your supervisor** (during business hours; not immediately if it's 2 AM).
5. Note the incident in `docs/operational-log.md`.

## Token scope and limitations

- Atlassian classic API tokens grant the **full permissions of the owning account**.
  There is no fine-grained scope on classic tokens.
- The token can do everything the owning user can do, including writes if the
  user has write permission. **Our code never writes**, but a leaked token still
  has write capability, which is why service-account migration matters.
- Atlassian's newer "scoped" API tokens exist but are not yet stable enough
  for production use, and complicate the auth path. Revisit in 2027.

## Reminders

- Add a calendar reminder for **90 days from token generation date** to rotate.
- If you generate the token in May 2026, rotate by mid-August 2026.
