# Client-First Encrypted Remote Envelope and Decoupled Official Public Relay

We decided to connect mobile and desktop over zero-config mDNS/QR pairing using an application-layer end-to-end encrypted envelope (tested over LAN and self-managed tunnels first), carve out the Official Public Relay server as a separate external backend subproject, require Android `minSdkVersion 23+` + hardware/DPAPI desktop secret storage, enforce fail-closed SSRF blocks with explicit LAN opt-ins for NAS/Ollama, and confine remote control to pairing-ready whitelisted settings and sandboxed code execution without ever exposing plaintext API keys or arbitrary host shell access.

## Considered Options

- **Keep strict loopback-only 403 blocking (`G-06`)**: Safe, but rejects the product requirement that paired mobile clients operate as an optional remote terminal anywhere.
- **Keep Android API 22 plaintext `b64:` fallback or permissive HTTP**: Supports 10-year-old devices, but violates public-release credential protection.
- **Bundle cloud relay server engineering into Phase 4**: Ensures day-one WAN convenience, but couples local desktop/mobile release cycles to heavy public server operations and SLAs.

## Consequences

- Desktop and mobile releases harden pairing auth (`kwdev_`), encrypted envelopes, loopback-only guards for unauthenticated admin/export/wipe endpoints, and local-network WebDAV/tunnel sync without blocking on cloud relay infra.
- "Enabled by default" means pairing-ready out of the box (no buried developer flags after pairing), never unauthenticated access from the network.
