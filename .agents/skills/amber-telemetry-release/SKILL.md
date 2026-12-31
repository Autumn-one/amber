---
name: amber-telemetry-release
description: Build, publish, verify, and hand off Amber telemetry service releases from telemetry-server to the Autumn-one/amber telemetry-latest prerelease. Use for telemetry service release, deployment, remote update, distribution, or post-publish verification work; do not use for Amber application releases or endpoint-config publication.
---

# Amber Telemetry Release

Use [scripts/publish.ps1](scripts/publish.ps1) as the canonical deterministic entrypoint.

## Boundaries

- The binary distribution repository is `Autumn-one/amber`; the tag is `telemetry-latest`.
- `Autumn-one/oneinstall` is retired and must not be used as a mirror or fallback.
- The Amber release manager publishes endpoint configuration to `telemetry-config-amber-{channel}`; this skill manages server binaries only.
- Load the release credential only through `Amber.ReleaseManager.GitHubToken` in Windows Credential Manager. Never print or persist it.
- Do not run `-Publish` without explicit authorization for the GitHub Release mutation. A request to edit or test code alone is not publication authorization.
- A request to change the telemetry service and then provide or run the remote-server update command is a deployment request and explicitly puts publication to the canonical `telemetry-latest` Release in scope, unless the user says not to publish.
- Never hand off the remote update command while its public assets still contain the previous build. If publication or public verification cannot complete, report the blocker and do not present the command as actionable.

## Workflow

1. Inspect `git status --short`, the telemetry diff, the current public Release, and relevant tests. Preserve unrelated worktree changes.
2. Complete and commit the telemetry change before publication. Publishing requires a clean tracked worktree; ignored build outputs and unrelated untracked files are allowed.
3. Build and validate locally:

   ```powershell
   pwsh -NoLogo -NoProfile -File .agents/skills/amber-telemetry-release/scripts/publish.ps1
   ```

4. Inspect the eight artifacts in `telemetry-server/build/publish/telemetry-latest` and their SHA-256 values.
5. After explicit publication authorization, publish and verify:

   ```powershell
   pwsh -NoLogo -NoProfile -File .agents/skills/amber-telemetry-release/scripts/publish.ps1 -Publish
   ```

6. Run the publicly downloaded Windows binary from `telemetry-server/build/publish/telemetry-latest/public-verification`, using an isolated database and an unused local port. Verify the exact process path, `/healthz`, the device-only admin landing page, the device history page, and startup logs. Stop that verification process afterward.
7. Only after the public assets have been verified to match the current build, give the user the canonical remote update command and state whether the remote server itself was actually updated:

   ```bash
   curl -fsSL https://github.com/Autumn-one/amber/releases/download/telemetry-latest/amber-telemetry-install.sh | sudo bash
   ```

## Acceptance Criteria

- Go tests, `go vet`, Linux installer syntax, Windows sync regression, and diff checks pass.
- Linux amd64, Linux arm64, and Windows amd64 binaries plus three checksum files and two installers are present.
- GitHub reports exactly eight canonical assets with sizes and digests matching local artifacts.
- Anonymous downloads of the installers/checksums match local SHA-256, and the Linux amd64 URL resolves with the expected content length.
- The public Windows binary demonstrates the requested behavior at runtime.
- The remote update command is handed off only after the public Release is proven to contain the current build.
- No tracked distribution path references the retired repository or a cross-repository distribution secret.
