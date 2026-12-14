# Security policy

ZWebKitGTK is a library fork of WebKitGTK and inherits the upstream WebKit
security model. This fork does not add a new process boundary or ABI; it adds
paged-media layout/print behaviour and a measure-only pass for target-counter.

## Supported versions

| Version | Supported |
|---|---|
| `zwebkitgtk-2.54.5-r2` (and later `rN` on the 2.54.5 line) | Yes |
| `zwebkitgtk-2.54.5-r1`, older 2.54.1 / 2.52.6 forks | No |

Security fixes are delivered by rebasing onto the corresponding upstream
WebKitGTK stable release (with its WebKit security fixes) and publishing a new
fork revision. Keep the consumer-containing application updated to the latest
supported tag/digest.

## Reporting a vulnerability

- Do **not** open a public issue for an unpatched vulnerability.
- Use GitHub's private vulnerability reporting for
  `zipreport/zwebkitgtk` (Security → Advisories → Report a vulnerability), or
  contact the maintainers privately.
- Include the release tag, upstream base, build configuration (`GTK4=ON/OFF`),
  affected code path (library, patches, bindings), a minimal reproducer and
  impact assessment if possible.
- If the issue is in unmodified upstream WebKit, report it through the upstream
  WebKit security process as well.

We aim to acknowledge reports within a few business days and coordinate fixes
with upstream WebKitGTK where applicable. There is no bug-bounty program or SLA.

## Hardening guidance for consumers

- Do not expose JavaScript, plugins, media, storage or file access to untrusted
  documents unless the product requires it; `pyzwebkitgtk`'s default
  `SecurityPolicy` disables them.
- Run untrusted rendering under a network-isolated sandbox (e.g. bubblewrap
  `--unshare-net`); WebKitGTK cannot enforce network isolation itself.
- Serve documents/resources from a confined scheme/bundle root and enforce
  document/asset size and page-count limits (as `pyzwebkitgtk` does).
- Pin the exact ZWebKitGTK release tag/image digest; verify the shipped
  `/usr/share/zwebkitgtk/version` manifest.
- Treat PDF post-processing (Ghostscript/PDF-A, fonts, external validators) as
  separate untrusted-input attack surface with its own sandboxing and updates.
- Keep the build image and runtime packages patched for OS/library CVEs.

## Fork-specific security notes

- The measure-only target-counter marker is an internal root attribute
  (`data-webprint-target-pages-only`). `pyzwebkitgtk` strips it from author HTML
  before injecting it, so an untrusted document cannot force a blank render by
  spoofing the marker; the fork's print path consumes and removes it on pass 1.
- Helper processes and the injected bundle must match the library build; running
  mismatched staged files can cause crashes or stale JavaScript behaviour. Stage
  them from the same build tree.
- `WEBPRINT_TARGET_PAGES_FILE` writes the element-id → page map to an
  operator-chosen file path; do not point it at untrusted-writable locations.
