# ADR 0002: `TRUSTED_PROXIES=private_ranges`

- Status: accepted
- Date: 2026-11-30

## Context

Part-DB sits behind the gateway's reverse proxy (Caddy) and must trust the proxy's `X-Forwarded-*` headers (client
address, scheme, host and the `/part-db` prefix). Symfony only trusts these headers from addresses listed in
`TRUSTED_PROXIES`. The P1 inventory (`docs/fork/inventory-2026-11-30.md`, section 3) found that `gateway.network`
declares no `Subnet=`: Podman chose the subnet itself and may choose another one if the network is ever recreated.

Options:
1. `TRUSTED_PROXIES=private_ranges`: Symfony's keyword for all private and local address ranges.
2. Ask `<gateway-repo>` to pin the gateway subnet and list exactly that subnet.

## Decision

Option 1 (owner, 2026-11-30). The Quadlet sets `TRUSTED_PROXIES=private_ranges`.

## Consequences

- No dependency on the other repository and no breakage if the gateway network is recreated.
- Part-DB is published only on the `gateway` network, and no host port points at it, so only containers on that
  network (in practice Caddy) can send it requests. Trusting private ranges therefore adds no real exposure.
  P3 must keep it that way: no `PublishPort=` on all addresses.
- If Part-DB is ever reachable directly from the LAN, revisit this decision (option 2).
