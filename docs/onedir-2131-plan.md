# SoftIP 2.1.31: packaging and migration contract

Source gate: commit 6584e33, APP_VERSION 2.1.30. Shipped EXE SHA-256
d8d4339d127e4edf3b6e0bb2c6f4d83c5c468fb08a26cb11091146d56ec279d2.
Rebuilt onefile has identical entrypoint, 42 application modules and DLL/PYD
contents. Missing build dependencies were recovered verbatim from the shipped
EXE, including numpy 2.5.4, ctranslate2 4.6.3 and sentencepiece 0.2.1.

## Migration selected before implementation

Use option (a), a protocol-1 bootstrap release, version 2.1.31. The bootstrap
contains the unchanged application plus the new update client and updater.
It remains a usable onefile app if the LAN becomes unavailable. The same release
directory contains `onedir/version.json`, its existing-key Ed25519 signature,
and `onedir/SoftIP.zip`. The bootstrap downloads and verifies this signed package
locally before installation; no manual reinstallation or shortcut change.

The first update uses the unmodified 2.1.30 client and updater. On bootstrap
startup, the normal seven-server health acknowledgement completes the old
transaction first. Only after its journal disappears may the bootstrap perform
the second transaction. A busy document task prevents handoff.

The sole equal-version exception is authenticated protocol-2 migration from a
2.1.31 onefile bootstrap with no `_internal` to 2.1.31 onedir. An existing onedir
installation cannot use the exception. All other installs require a newer
version. This avoids inventing an unsupported fourth version component or
silently renumbering the requested final release. Later onedir clients read the
`onedir` channel. The root protocol-1 bridge remains available for old clients.

## Protocol 2 and filesystem boundary

Retain exact signed manifest keys, existing Ed25519 public/private key and
database_contract. Protocol 2 specifies filename SoftIP.zip. Verify signature,
payload size and SHA-256 before extraction or installed-file changes. ZIP allows
only SoftIP.exe and `_internal/**`; reject traversal, Windows device names,
case-insensitive aliases, symlinks, encryption and excessive expansion. Embedded
file inventory requires every file and digest, including runtime executables.

Stage beside the installation on the same volume. Transaction journal, lock and
retained backup live in a deterministic adjacent updater-owned directory, never
inside the mixed installation/user-output folder. Only replace SoftIP.exe and
`_internal`. Require ownership inventory before moving an existing `_internal`.
Journal before mutations. Restore executable and entire old `_internal` on
failure, including first migration back to a state with no `_internal`.
Keep the immediately previous installation after healthy startup. Previous
backup cleanup is allowed only after the new app has acknowledged readiness.

Reuse process identity/wait, disk-space checks, Windows job/process-tree health
handling and Ed25519/SHA-256 validation. Independent updater runs outside SoftIP.
No document, template, GUI, license, model, server or port changes.

## Verification order

1. Source gate and unchanged 2.1.30 baseline (completed before implementation).
2. Signature/archive abuse tests and exact-tree validation.
3. Transaction fault/rollback tests and protected-file hashes/counts.
4. Build onedir and protocol-1 bootstrap with pinned recovered dependencies.
5. Test frozen 2.1.30 -> bootstrap -> onedir using original legacy updater.
6. Roll back to 2.1.30, reopen; compare protected files and license.
7. Existing regression suite and frozen document exports from identical inputs.
8. First launch plus three fully stopped/restarted GUI launches; require seven
   HTTP 200 services, visible native window, valid license and no new _MEI.

Never write to the live SoftIP-Update share or replace the live installed app.
Final report states any unmet acceptance criteria and stops for user approval.
