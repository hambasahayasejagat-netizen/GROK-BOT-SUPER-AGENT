# Server-Side Approval Design

## Status
Design only. This document does not enable authentication, change existing routes, approve operations, or execute tasks. Existing dashboard behavior remains unchanged until a separately reviewed implementation is deployed.

## Security objectives
- Bind every confirmation to an authenticated browser session.
- Prevent CSRF on every state-changing route.
- Bind each pending operation to its exact action, canonical payload digest, session, creation time, and expiry.
- Make approvals single-use and resistant to replay, payload substitution, and concurrent consumption.
- Fail closed when session, CSRF, pending-operation storage, or validation is unavailable.
- Keep betting, financial transactions, shell execution, credential disclosure, and Android/device control outside this approval workflow.

## Proposed request flow
1. Enforce loopback binding; do not trust forwarded host/proxy headers by default.
2. Establish authenticated sessions using a password verifier configured outside the repository. Never store plaintext passwords or default credentials in source control.
3. Use HttpOnly, SameSite=Strict, narrow-path cookies; use Secure when HTTPS is used. Rotate session identifiers after authentication and expire sessions.
4. Issue a per-session CSRF token. Require it for every POST/PATCH/DELETE request and validate Origin/Host as defense in depth.
5. Store pending records server-side with a cryptographically random ID, session binding, exact action, canonical payload digest, timestamps, expiry, and state.
6. Show the exact pending operation. Confirmation must come from the same authenticated session with a valid CSRF token.
7. Atomically verify session, CSRF, expiry, state, action, and payload digest; consume exactly once; then perform only the allowlisted mutation.
8. Record minimal audit events without secrets. Reject expired, malformed, replayed, mismatched, or unavailable records.

## Storage and concurrency
- Prefer SQLite transactions and uniqueness constraints; do not rely on in-memory dictionaries for multi-request correctness.
- Restrict database file permissions and reject symlinked storage paths where supported.
- Keep session and pending-operation lifetimes short and bounded.
- Never accept approved=true, caller-supplied user IDs, or a static shared token as proof of consent.

## Rollout order
1. Add security tests and document deployment prerequisites.
2. Implement authentication/session and CSRF middleware without changing mutation semantics; test login/logout/session rotation and direct API protection.
3. Add pending-operation storage and atomic one-time confirmation endpoints.
4. Migrate task mutations, then facts, then memory/history mutations, each with direct-API bypass and UI regression tests.
5. Run CI on supported Python versions and non-destructive Termux validation.
6. Deploy only after explicit owner approval; preserve local data and document rollback.

## Required regression tests
- Unauthenticated requests and session expiry.
- Missing, invalid, cross-session, and replayed CSRF tokens.
- Cross-origin POST rejection.
- Session fixation and session rotation.
- Approval from a different session rejected.
- Expired, consumed, malformed, and unknown operation IDs rejected.
- Action or payload tampering rejected.
- Concurrent double-confirmation results in exactly one mutation.
- Direct calls to legacy mutation routes cannot bypass approval.
- Existing task/fact/memory UI behavior remains correct after migration.
- Storage corruption, permission failure, and unavailable database fail closed.

## Deployment decisions still required
- Choose how the owner supplies and rotates the dashboard password without committing it.
- Confirm whether the dashboard remains strictly loopback-only or needs authenticated LAN access (default: loopback only).
- Choose HTTPS termination if remote access is ever required. Never expose the unauthenticated Flask development server to LAN or the public internet.