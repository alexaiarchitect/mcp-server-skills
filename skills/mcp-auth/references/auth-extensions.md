# Authorization extensions: machine-to-machine and enterprise-managed access

The core profile ([oauth-checklist.md](oauth-checklist.md)) assumes a person
who consents interactively. Two official extensions, both Stable and
specified in the ext-auth repository, cover the cases where that does not
fit. Like every extension they are off unless both sides opt in.

For the server the important point is what does **not** change: it is still
an OAuth resource server. Every item of the checklist on token validation
applies to tokens obtained through either extension, and no `AUT` rule is
relaxed for them. Most of the work is in the client and the authorization
server.

## OAuth Client Credentials

`io.modelcontextprotocol/oauth-client-credentials`. For integrations with no
human in the loop: background services, CI pipelines, server-to-server calls.
If a user should explicitly authorize access, use the core flow instead.

The client asks the authorization server's token endpoint for a token with
`grant_type=client_credentials` and a `resource` parameter naming the MCP
server. It authenticates in one of two ways:

| Credential | How | Notes |
|---|---|---|
| JWT bearer assertion (recommended) | the client signs a JWT with its private key (RFC 7523) | `iss` and `sub` are the client id; `aud` is the authorization server's `issuer` value and nothing else |
| Client secret | a shared secret | simpler, weaker: the secret must be stored and rotated |

**What the server does.**

| Step | Detail | Related id |
|---|---|---|
| Validate the token | on each request verify the signature and claims against the authorization server's keys, usually a JWKS endpoint | AUT022 |
| Check the audience | the token must have been issued for this server; the client sent `resource` for exactly this | AUT020 |
| Check scopes | the token must carry the scopes the operation needs; 403 `insufficient_scope` otherwise | AUT012 |
| Advertise support (optional, recommended) | list the identifier under `capabilities.extensions` in the `server/discover` result | — |

There is no user behind such a token, so anything the server keys by user
(handles, per-user caches, audit trails) needs a decision about what the
*client* identity means. Do not treat a missing `sub`-as-user as anonymous.

Amazon Cognito note: Cognito resource binding does not apply to
`client_credentials`, so audience has to be enforced through scopes or an
allow-list of client ids; see [cognito.md](cognito.md). The Alexa+ profile
uses `client_credentials` for its service-level calls (ALX051).

## Enterprise-Managed Authorization

`io.modelcontextprotocol/enterprise-managed-authorization`. For organizations
whose identity provider (IdP) decides which MCP servers an employee may use,
without a consent prompt per server.

The flow, from the server's side of the wire:

1. The employee signs in to the MCP client through the enterprise IdP; the
   client keeps the resulting identity assertion.
2. The client exchanges it at the IdP for an ID-JAG (an identity assertion
   authorization grant). The IdP evaluates policy here: an employee without
   access never gets one.
3. The client presents the ID-JAG to the MCP authorization server, which
   validates it and issues an ordinary MCP access token.
4. The client calls the MCP server with that access token.

**What the server does.** Declare the extension in the server's authorization
metadata so clients know to use the enterprise flow, and optionally publish a
resource descriptor through the IdP's admin APIs. Then validate access tokens
exactly as before: step 4 is indistinguishable from the core profile.

**What the MCP authorization server does** (yours, if you run one):

- Validate ID-JAGs: signature against the IdP's JWKS, audience, issuer, expiry.
- Map the IdP's claims to permissions.
- Link accounts on the `sub` claim as the stable identifier, falling back to
  an email claim only where that is safe for your user model.

Revocation and policy live at the IdP, so a server should not cache
authorization decisions longer than its access tokens live.

## What these extensions do not change

- Tokens still travel in the `Authorization` header, never the query string (AUT023).
- The server still MUST NOT pass the incoming token downstream (AUT021).
- Protected Resource Metadata is still required (AUT002).
- stdio servers still take credentials from the environment.

`lint_auth.py` and `check_prm.py` add no finding for either extension: use
of them is a deployment choice that cannot be read reliably from server code.

---

Sources: https://modelcontextprotocol.io/extensions/auth/overview,
https://modelcontextprotocol.io/extensions/auth/oauth-client-credentials,
https://modelcontextprotocol.io/extensions/auth/enterprise-managed-authorization,
https://modelcontextprotocol.io/extensions/overview
(page sources read from the specification repository on 2026-12-01);
Cognito behaviour per
https://docs.aws.amazon.com/cognito/latest/developerguide/cognito-user-pools-define-resource-servers.html.
