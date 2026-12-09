# Security policy

## Scope

AutoHotkey Map operates on the local Windows machine and can start native AutoHotkey scripts with the user's permissions. It is not a sandbox, antivirus or trust verifier. Review code and dependencies before execution. A successful syntax check, manifest check or checksum does not establish that a script is safe.

Use a trusted editor/interpreter and keep the local service local. Do not expose it to the network, share session URLs/tokens, or import unknown projects into a personal installation. Back up data before destructive operations. The portable's dependency licenses and provenance are documented in [third-party notices](THIRD_PARTY_NOTICES.md).

## Reporting a vulnerability

Please report suspected vulnerabilities privately through GitHub's [private vulnerability reporting](https://github.com/Trial4life/AutoHotkey-Map/security/advisories) feature (Report a vulnerability). If the option is unavailable, do not publish exploit details or sensitive attachments in a public issue; use a private contact route if one is available.

Include the affected version and release tag or ZIP checksum (or source commit), Windows and interpreter versions, minimal reproducible steps, impact and a sanitized proof of concept. Do not send real credentials, personal project archives or destructive scripts. Give the maintainer a reasonable opportunity to investigate and coordinate disclosure. There is no promised response time or bounty.

## Supported versions

Security reports for the latest public release or prerelease are welcome. Development checkouts are not published releases; include the commit ID when reporting an issue in one. No maintenance of older versions or response time is promised. Check [Releases](https://github.com/Trial4life/AutoHotkey-Map/releases) for available updates. The bundled Python runtime is pinned, and its dependencies may receive upstream security updates after release. The Map is not intended for FIPS-compliance use.

## Local boundaries and updates

The service binds to loopback, uses a per-instance session token and checks the expected Host, Origin and control header for mutations. The Map preview runs in a restricted iframe; the shell checks the active frame and routes supported actions. Source ownership, stale-state checks, staged writes and archive checks reduce accidental or unauthorized changes within their intended scope. These controls do not protect against a hostile local process with the same account privileges or make imported AHK safe to execute.

Runtime pinning establishes byte identity, not absence of vulnerabilities. Review [CPython security updates](https://www.python.org/downloads/) and upstream component notices before publishing a new package. Keep Windows, the browser and the separately installed AHK interpreter updated as appropriate. Do not disable browser or source validation to resolve a project error.
