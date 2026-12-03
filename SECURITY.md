# Security policy

## Scope

AutoHotkey Map operates on the local Windows machine and can start native AutoHotkey scripts with the user's permissions. It is not a sandbox, antivirus or trust verifier. Review code and dependencies before execution. A successful syntax check, manifest check or checksum does not establish that a script is safe.

Use a trusted editor/interpreter and keep the local service local. Do not expose it to the network, share session URLs/tokens, or import unknown projects into a personal installation. Back up data before destructive operations. The portable's dependency licenses and provenance are documented in [third-party notices](THIRD_PARTY_NOTICES.md).

## Reporting a vulnerability

Please report suspected vulnerabilities privately through GitHub's [private vulnerability reporting](https://github.com/Trial4life/AutoHotkey-Map/security/advisories) feature (Report a vulnerability). If the option is unavailable, do not publish exploit details or sensitive attachments in a public issue; use a private contact route if one is available.

Include the affected version, Windows and interpreter versions, minimal reproducible steps, impact and a sanitized proof of concept. Do not send real credentials, personal project archives or destructive scripts. Give the maintainer a reasonable opportunity to investigate and coordinate disclosure. There is no promised response time or bounty.

## Supported versions

The current public prerelease is 1.0.0-RC2. Security reports for the current public prerelease are welcome. No maintenance of older versions or response time is promised. Check [Releases](https://github.com/Trial4life/AutoHotkey-Map/releases) for available updates. The bundled Python runtime is pinned, and its dependencies may receive upstream security updates after release. The Map is not intended for FIPS-compliance use.
