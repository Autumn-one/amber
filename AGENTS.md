# AGENTS.md — AI Coding Assistant Guidelines for Amber

This file contains instructions for AI assistants (Grok, Claude, Cursor, etc.) working in this repository.

## Core Commit Policy (IMPORTANT — 无需用户提醒)

**每完成一个功能点（feature）、每修完一个 bug、每做完一次有意义的改动，必须立即提交 Git，形成明确的独立提交。这是默认行为，不要等用户说「提交一下」。**

- **自动提交**：任务验证通过后，在同一轮对话里立刻 `git add` + `git commit`，再回复用户或继续下一项工作。
- **不要积攒**：不要把多个不相关的改动堆在一次提交里，也不要改完却不提交。
- **提交信息**：使用 conventional commits（`feat:`、`fix:`、`chore:`、`docs:` 等）。
- 用户若说「提交一下代码」或「先 commit」，同样立即执行，再继续后续任务。
- 标准流程：
  1. 实现改动
  2. 测试 / 验证
  3. `git add ... && git commit -m "..."`（有 commit skill 时也可用）
  4. 告知提交摘要（含 hash，如有），然后进入下一请求

本项目遵循「早提交、常提交」；维护者正在密集迭代，未提交的改动会造成协作与回溯困难。

## Project Context

- **Primary platform**: Windows (especially Chinese Windows). macOS/Linux support is secondary and not a priority unless explicitly requested.
- **User**: Chinese user with Chinese Windows system. Pay special attention to:
  - Console output encoding (always ensure UTF-8 for Chinese logs).
  - File paths (use `%APPDATA%` style, `pathlib` or `os.path` carefully).
  - UI text, error messages, and logs in Chinese.
- **Tech stack**:
  - Backend: Python 3.13 + pywebview (Edge WebView2 on Windows) + PyYAML
  - Frontend: Vue 3 + TypeScript + Vite + Element Plus + UnoCSS (in `frontend/`)
  - Packaging: Nuitka (see `build.ps1`, `scripts/build_nuitka.py`)
- The app is called "Amber" (Espanso GUI 2). Main entry is `main.py`.

## Current Product Status (2026-09-15)

- **当前维护与发布的产品是 Python 版本**（`main.py` + `frontend/` + `helper/`）。所有新功能、bug 修复和日常开发都针对 Python 代码库进行。
- **`csharp/` 下的 C# 重写已归档暂停**，不是活跃代码库。归档状态保存在本地 git tag `archive/csharp-rewrite`（含 `csharp/MIGRATION_STATUS.md`、`csharp/REWRITE_PLAN.md`、`迁移任务交接文档.md` 中的完整进度记录）。
- 除非用户明确要求恢复 C# 重写，否则不要修改 `csharp/` 下的代码、继续迁移任务或将其视为当前产品。
- 新旧客户端并行运行会争抢同一全局热键；不要同时启动两者做对比之外的操作。

## Project-Level Instructions And Skills

- Keep repository-wide facts, invariants, and prohibitions in this root `AGENTS.md`.
- Put reusable operational workflows in `.agents/skills/`; do not duplicate a long procedure in `AGENTS.md`.
- The repository skill `.agents/skills/amber-telemetry-release` is the canonical workflow for building, publishing, verifying, and handing off Amber telemetry service releases.
- A skill never grants permission for an external mutation. Publishing a GitHub Release still requires explicit authorization in the active task.

## Repository And Credential Boundaries

- The original private history contains credentials. Keep the local branch `archive/local-before-public` and tag `archive/csharp-rewrite` local. Never merge or push their history to GitHub.

- `Autumn-one/amber` is the canonical GitHub repository for Amber application releases, endpoint configuration, and the telemetry service `telemetry-latest` prerelease.
- `Autumn-one/oneinstall` is retired for Amber telemetry distribution. Do not add it back to scripts, documentation, workflow configuration, update commands, or fallbacks.
- `telemetry-registry.json` points endpoint configuration exclusively to `Autumn-one/amber`. The release manager publishes `endpoint.json` to the channel-specific `telemetry-config-amber-{channel}` prerelease in that repository.
- `release-manager-settings.json` contains non-secret release-manager settings. The GitHub PAT is stored in Windows Credential Manager as `Amber.ReleaseManager.GitHubToken`; the telemetry ingest token uses `Amber.ReleaseManager.TelemetryIngestToken`.
- `oneinstall.json`, `maidian.json`, and `release-manager-settings.json` are local ignored configuration. `maidian.json` is obsolete and must not be read by project code, but remains ignored to prevent accidental credential disclosure. Never commit, print, log, copy into artifacts, or expose token values from these files.
- The telemetry admin token remains server-side. The ingest token may be distributed only through the established telemetry endpoint-configuration flow.

## Telemetry Service Contracts

- `telemetry-server/` is a Go service with embedded administration assets, SQLite persistence, Linux installation, and Windows database synchronization.
- The admin landing page is device-focused: one row per machine, active devices first, latest device state, and cumulative runtime.
- Device-specific pages show only that device's session history. Do not restore an all-device session-history table to the landing page.
- Preserve authentication, exact machine filtering on device history, database export, pagination, and the existing SQLite schema unless the task explicitly changes those contracts.

## Telemetry Release And Deployment

- Canonical release: `https://github.com/Autumn-one/amber/releases/tag/telemetry-latest`.
- Canonical Linux update command:
  `curl -fsSL https://github.com/Autumn-one/amber/releases/download/telemetry-latest/amber-telemetry-install.sh | sudo bash`
- Use the repository skill `amber-telemetry-release` for telemetry release work. Its default script mode builds and validates locally; `-Publish` performs the authorized external mutation.
- Telemetry service code or embedded-admin changes are not remotely deployed merely because they were committed. When publication is in scope, build all supported targets, publish all eight canonical assets, verify public hashes/downloads, and run the publicly downloaded Windows binary.
- Use the fixed ignored output directory `telemetry-server/build/publish/telemetry-latest`; do not scatter release artifacts.
- If publication is not authorized or cannot complete, report that the remote server still receives the previous Release. Never present a local build or commit as a deployed update.

## Amber Application Release And Deployment

- `publish-release.bat` is the canonical single-command Amber application release entry point. It delegates to `scripts/publish_release.ps1 -Publish` and performs versioning, focused version commit, tests, clean build, npm and GitHub publication, public download verification, installation, and runtime health verification.
- Running `scripts/publish_release.ps1` without `-Publish` is read-only planning. Do not run the publishing entry point unless the active task explicitly authorizes the npm and GitHub mutations.
- Application release output and resumable state stay in the fixed ignored `release/` and `.build-cache/` locations. On interruption, rerun the same command so it resumes or verifies the selected version instead of manually skipping to another version.
- A successful upload is not sufficient verification. Require the public feed and manifests, the publicly downloaded installer hash, the installed build identity, the exact running executable path, and current startup logs to match the new build.

## Development Rules

- （仅当 C# 重写被明确恢复时适用）C# 重写以功能实现和小目标闭环为优先：每步只做改动相关的针对性测试和必要实机验证，整套回归留到模块收尾或共享契约重大变更时；不要反复验证未受影响的旧流程或借测试排障扩大实现范围。
- 实机 UI 测试必须在非主屏的扩展屏进行，首次显示前定位，子窗口和弹出菜单也不得遮挡主屏。没有可用扩展屏时停止实机测试，不得回退到主屏；不改变用户正常启动的位置规则。
- 实机测试启动设置 `AMBER_UI_TEST_SECONDARY_SCREEN=1`，使三个窗口首次显示及后续置中均使用扩展屏；缺少扩展屏时启动失败。该变量仅用于测试进程，不设置为系统或用户持久环境变量。
- Prefer **relative paths** in tool calls and code when possible.
- 任何影响行为的代码改动，完成后都必须提交，不是「考虑要不要提交」。
- When the user asks to "提交代码以后" or "commit first", do the commit before starting the next piece of work.
- For UI changes (especially dev-only features like the devtools button), make sure behavior differs correctly between dev (`frozen=False`) and release builds (`frozen=True` via Nuitka, shim in `main.py`).
- Keep changes minimal and focused. One logical feature = one commit (or small related commits).

## File Conventions

- Python source files should handle Chinese text safely (UTF-8).
- Launch scripts (`.bat`, `.ps1`) should set `chcp 65001` or equivalent UTF-8 output where they launch Python.
- Do **not** commit build artifacts (`dist/`, `build/`, `__pycache__/`, `node_modules/`, stray `nul` files, etc.).
- New AI instructions or project rules should be added to this `AGENTS.md` file.

## When Working on Tasks

1. Explore with tools (`read_file`, `grep`, `list_dir`, terminal commands) before editing.
2. Make the change.
3. Verify (syntax check, manual test if possible).
4. **Commit promptly**.
5. Inform the user of the commit hash / summary when relevant.

## Other Notes

- This repo previously had issues with Windows-specific code, encoding, process name detection (`espansod.exe`), and dev-only UI elements leaking into releases.
- Always consider the "built program" (Nuitka output) vs development run when adding debug/dev features.
- If no AI preset file exists when you start, you are encouraged to create/update `AGENTS.md`.

Last updated: 2026-09-15 (归档 C# 重写，明确 Python 版为当前产品；强化逐项提交要求)

---
Follow the commit policy strictly. It is the most important rule in this file.
