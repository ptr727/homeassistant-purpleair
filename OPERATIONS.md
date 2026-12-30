# Operations

How this repository is run: the checks to run before pushing, the runbooks for the tasks that recur, and the local rule extensions that apply here on top of the carried fleet rules in [`GOVERNANCE.md`](./GOVERNANCE.md).

## Local Verification

Run the full gate set before pushing or opening a pull request. `ruff` alone covers neither `mypy --strict` nor `pyright`, and both are CI gates, so skipping them locally means finding a trivial type error only after a CI round trip.

```sh
scripts/setup                 # once: provision the uv-managed .venv
scripts/fix                   # apply ruff format and ruff check --fix
scripts/lint                  # verify: ruff format --check, ruff check, mypy --strict, pyright
.venv/bin/pytest              # the test suite with branch coverage, as CI measures it, from the .venv scripts/setup built
.venv/bin/pytest --cov-report=term-missing
                              # the same run, listing each uncovered line
```

`scripts/lint` mirrors the CI ruff and `mypy --strict` checks in the hub validate task's `Lint sources job`, and the `pyright` step of this repository's [validate hook](./.github/actions/validate/action.yml). The `--cov` selector and `-ra` live in `pyproject.toml`'s pytest `addopts`, and the `mypy` settings in its `[tool.mypy]` section. They live there because the hub task runs mypy with no arguments, and pytest with only `--cov-report=xml`. The hub's `Unit test job` runs the suite once per leg in the HA test matrix, and `latest-stable` runs two legs. A local run exercises only the Home Assistant version installed in the `.venv`. A change that depends on Home Assistant behavior is therefore proven across the matrix by CI, not locally. The VS Code **Problems** pane should also be quiet for every file touched. `pylint` is IDE-driven only, configured in [`pyproject.toml`](./pyproject.toml) but installed by nothing here and not a CI gate.

**A `pre-commit` hook runs the four `scripts/lint` checks on every commit.** It is configured in [`.pre-commit-config.yaml`](./.pre-commit-config.yaml) and runs the tools from the `.venv`, so `scripts/setup` has to have run first. It also runs the fleet's diff-scoped prose gate and line-ending check. `hub_fetch_run.py` fetches both fresh from the hub's `main` branch, so a commit needs network access. `scripts/setup` installs `pre-commit` with `uv tool install` and enables the hook in the base clone. A linked worktree shares the base clone's hooks directory, so `scripts/setup` leaves the hook alone there. Each linked worktree still needs its own `.venv` for the hook to run. The light way to build one is `uv venv --python 3.14 && uv pip install -r requirements-test.txt`. That is enough for the lint hooks, but not for `pytest`, which needs `scripts/setup`. Inside a container, `scripts/setup` installs `pre-commit` but not the hook. A checkout bind-mounted from the host keeps the host's `.git`, where a hook installed from the container would point at a container-only Python. Install the hook from the host side there, where the host needs its own `.venv` too. A clone that lives inside the container runs `pre-commit install` in the container instead. Run `pre-commit run --all-files` to run the gate by hand. A commit that adds a code comment on purpose sets `PROSE_ALLOW_COMMENTS=1`, the local counterpart of the `comments` pull request label. The hook runs neither `pytest` nor the doc lint set, so the commands above and below still have to pass before a push.

The hub validate task's `Lint sources job` runs `markdownlint` over all `*.md`, `cspell` over `README.md` and `HISTORY.md`, `actionlint`, and `editorconfig-checker`. It also runs `shellcheck` and `shfmt -d` over every tracked shell script, `scripts/*` included. Its repository gate also shellchecks each composite action's `run:` bodies and schema-checks its `action.yml`. Its prose gate runs on every pull request, where the `comments` label allows added code comments. The `pre-commit` hook's prose gate runs the same check at each commit. **Run all eight locally rather than deferring a check to CI because a tool is not installed.** Where a CLI is not on `PATH`, run it through its official image:

```sh
docker run --rm -v "$PWD:/workdir" -w /workdir ghcr.io/streetsidesoftware/cspell:latest --no-progress --config cspell.json README.md HISTORY.md
docker run --rm -v "$PWD:/workdir" -w /workdir davidanson/markdownlint-cli2:latest '**/*.md'
docker run --rm -v "$PWD:/workdir" -w /workdir rhysd/actionlint:latest -color
docker run --rm -v "$PWD":/check --workdir /check mstruebing/editorconfig-checker:latest
docker run --rm -v "$PWD:/workdir" -w /workdir koalaman/shellcheck:latest scripts/*
uv run --no-project python hub_fetch_run.py scripts/docker_lint.py --linter shfmt
uvx check-jsonschema --builtin-schema vendor.github-actions -- .github/actions/*/action.yml
```

The devcontainer has no Docker, so run these there instead. `markdownlint-cli2` and `shellcheck` are already installed there.

```sh
npx -y cspell@9 --no-progress --config cspell.json README.md HISTORY.md
uvx --from actionlint-py actionlint
uvx --from editorconfig-checker ec
uvx --from shfmt-py shfmt -d scripts/*
```

The VS Code **Lint** tasks in [`.vscode/tasks.json`](./.vscode/tasks.json) run the EditorConfig, workflow, Markdown, spelling, ShellCheck, shfmt, EOL configuration, and prose checks on demand. The first six of those need Docker. **Lint: All** runs those and the **Lint: ruff + mypy + pyright (verify)** task.

The composite-action shellcheck has no one-line form of its own. Run the hub's repository gate from a fresh hub checkout, `python3 <hub>/.github/actions/repo-gate/repo_gate.py --root . --check composite-actions`, which runs both halves the CI step runs.

**What CI cannot exercise is the integration running inside Home Assistant.** `scripts/develop` boots a local Home Assistant against the gitignored `config/` directory with this integration loaded, on port 8123. A change to the config flow, entity naming, translations, or device registry behavior is worth a manual pass through the UI before merge, since the test harness mocks the parts a user sees. [`DEVCONTAINER.md`](./DEVCONTAINER.md) covers running and debugging it.

## Runbooks

### Add a Feature or Fix a Bug

Feature branch from `develop`, then code plus tests, then `scripts/fix`, `scripts/lint`, and `pytest`, then a pull request against `develop` with a descriptive title.

### Cut a Stable Release

Merge `develop -> main` with a merge commit, then dispatch the publisher on `main`:

```sh
gh workflow run publish-release.yml --ref main
```

The promotion merge publishes nothing by itself. Never dispatch a publish without explicit maintainer instruction.

### Cut a Prerelease

Dispatch the publisher on `develop` when a beta-tester build is wanted, with `gh workflow run publish-release.yml --ref develop`. NBGV versions it as `X.Y.Z-g<sha>` and the GitHub Release is marked a prerelease.

**Never manually create a GitHub release or a tag.** The pipeline owns this end to end.

### Raise the Minimum Home Assistant Version

Bumping the matrix `minimum` is intentional and rare. Do it in one pull request that updates every place carrying the minimum:

- The `minimum` slot in [`.github/ha-test-versions.json`](./.github/ha-test-versions.json). `pytest-homeassistant` needs a release of the same number.
- The `homeassistant` field in `hacs.json`.
- The README's Home Assistant version badge, its "Requirements" section, and its release notes. The current entry in `HISTORY.md` states it too.
- The version in "Tool Usage" below, and the reason it gives.
- The version in the header comment of the [`ha-test-matrix`](./.github/actions/ha-test-matrix/action.yml) action, and the reason it gives.
- Any code that needs the newer API.

The tests in `test_minimum_version.py` fail when `hacs.json`, the badge, or the "Requirements" section differs from the `minimum` slot. Nothing checks the other places, so update those by hand.

Leave the `requirements.txt` `homeassistant==` pin alone, since it tracks `latest-stable` rather than the minimum. Consider raising the base `major.minor` in [`version.json`](./version.json) in the same change, which also adds the `HISTORY.md` entry naming the new line. Dropping older Home Assistant versions breaks users still on them.

### Test Against the Live API

The unit tests mock the client, so a check against real accounts and real sensors runs through the dev loop instead. Its credentials live in one host file outside every checkout, `~/.secrets/aiopurpleair_live_test.env`, which the client library's live tests read too. The file follows the library's [`.env.test.example`](https://github.com/ptr727/aiopurpleair/blob/develop/.env.test.example). This integration uses `PURPLEAIR_API_KEY`, a read key. It also uses `PURPLEAIR_SENSOR_INDEX_1` and `PURPLEAIR_SENSOR_INDEX_2`, two owned sensors, with their `PURPLEAIR_SENSOR_READ_KEY_1` and `PURPLEAIR_SENSOR_READ_KEY_2`. The other keys serve only the library's own tests.

**Nothing in this repository reads the file by itself.** No script, test, or hook loads it, so a contributor without it sees no change. The dev loop still takes the key through the UI. An agent reads it only when the maintainer asks for a live check, and only to run the steps below. It never copies a value from the file into a commit, an issue, a pull request, or a log. The values do land in `config/.storage/` once an entry is added, which "Configuration Layout" already covers.

An agent runs a live check against the Home Assistant REST API at `http://localhost:8123`:

1. Start Home Assistant with `scripts/develop` in the background, from a task worktree whose `config/` has never been onboarded. Each check starts that way, so no token or entry is carried from one check to the next.
2. Finish onboarding with `/api/onboarding/users`, then trade the returned code for an access token at `/auth/token`.
3. Post `{"handler": "ptr727_purpleair"}` to `/api/config/config_entries/flow`, then answer the flow's `api_key` step with `PURPLEAIR_API_KEY`.
4. Add each sensor as a subentry. Post `{"handler": ["<entry_id>", "sensor"]}` to `/api/config/config_entries/subentries/flow`, choose `add_sensor_index` at the menu, then answer with `sensor_index` and `sensor_read_key`. Wait about 10 seconds before adding the next sensor, because one added sooner can stay unavailable for 5 minutes.
5. Read the new entities from `/api/states`, and read the integration's debug log from the `scripts/develop` output, since `scripts/init-config` turns it on.
6. Stop Home Assistant by posting to `/api/services/homeassistant/stop` with the token, and wait for the `hass` process to exit. Then delete that worktree's `config/`, since it now holds the API key and the throwaway user.

### Close an Issue From a Pull Request

**Put issue-closing keywords (`Closes #N`) only in the `develop -> main` promotion pull request's body**, per [`GOVERNANCE.md`](./GOVERNANCE.md) "Branching Model". A feature or `develop` pull request's body carries none. A squash merge can copy that body into its commit, and a keyword there would close the issue once the promotion reaches `main`. Name the issues such a pull request fixes on an inert `Closes on promotion:` line instead. Tag the promotion pull request's description, or close the issue by hand once the fix reaches `main`.

### Add a Dependabot Ecosystem

Edit [`.github/dependabot.yml`](./.github/dependabot.yml). Do not add `homeassistant` to it, since that package is explicitly ignored there and [`check-ha-version.yml`](./.github/workflows/check-ha-version.yml) owns it.

## Backup and Recovery

The repository is the artifact, and GitHub holds the only copy that matters. The Marketplace installs from published GitHub Releases. A bad release is therefore superseded by the next dispatch rather than edited in place. The local `config/` directory is development state that `scripts/init-config` re-seeds, and deleting it loses nothing the repository needs, though see "Configuration Layout" for what it holds.

## Logs and Debugging

CI logs are the primary record: the PR gate in [`test-pull-request.yml`](./.github/workflows/test-pull-request.yml), the weekly retest and dispatches in [`publish-release.yml`](./.github/workflows/publish-release.yml), and the daily bump bot in [`check-ha-version.yml`](./.github/workflows/check-ha-version.yml). Coverage uploads to Codecov.

Locally, `scripts/develop` runs Home Assistant with `--debug`, and the "Home Assistant (debug)" launch configuration in [`.vscode/launch.json`](./.vscode/launch.json) runs the same under the debugger. Integration diagnostics are downloadable from the device page in the Home Assistant UI, served by [`diagnostics.py`](./custom_components/ptr727_purpleair/diagnostics.py).

## Tool Usage

- **Issue tracker and pull requests**: prefer the `gh` CLI, such as `gh pr view`, `gh pr list`, and `gh api repos/ptr727/homeassistant-purpleair/pulls/<N>/comments`.
- **Home Assistant core API reference**: when adding or changing entity behavior, check upstream conventions in `home-assistant/core`. The matrix `minimum` is 2026.11.0, the first release with the Marketplace and the first with a `pytest-homeassistant` release.
- **The client library**: the `aiopurpleair` client this integration depends on is maintained at [`ptr727/aiopurpleair`](https://github.com/ptr727/aiopurpleair) and published as `ptr727-aiopurpleair`. Client-side changes, such as a new endpoint or error code, belong there rather than here. `scripts/setup` clones its `develop` branch into the gitignored `./aiopurpleair` and installs it editable, so a library change can be exercised here before it is published.
- **The upstream core proposal was abandoned.** This integration is independent of the built-in Home Assistant PurpleAir integration, and the README's Credits section keeps the historical attribution. Do not mirror changes upstream.

## Configuration Layout

- **Bot identity.** The merge bot and the HA-version bump bot run as the `ptr727-codegen[bot]` App. Its repository secrets are `CODEGEN_APP_CLIENT_ID` (the App's Client ID) and `CODEGEN_APP_PRIVATE_KEY` (the App's private key, PEM contents), required in **both** the Actions and Dependabot secret stores, since a Dependabot-triggered run reads the Dependabot store. Workflows mint App tokens with `actions/create-github-app-token`, never a hard-coded value or a PAT.
- The App authors the squash-merges in [`merge-bot-pull-request.yml`](./.github/workflows/merge-bot-pull-request.yml), for Dependabot and HA-version bump pull requests, and authors the bump pull request itself in [`check-ha-version.yml`](./.github/workflows/check-ha-version.yml). [`publish-release.yml`](./.github/workflows/publish-release.yml) uses the default `GITHUB_TOKEN` instead, since nothing downstream listens for its release tag, so the tag is created by `github-actions[bot]`. That token can still dispatch the publisher again for the `WORKFLOW.md` D4.8 supersede, because `workflow_dispatch` is exempt from its rule against triggering workflows.
- `CODECOV_TOKEN` is the Codecov upload token the pytest matrix uses, in both stores for the same reason.
- With no "Require approvals" on `develop` or `main`, bot pull requests auto-merge as soon as `Check pull request workflow status job` is green. If approvals are ever turned on, both `ptr727-codegen[bot]` and `dependabot[bot]` need to be on the bypass list. If a tag ruleset ever restricts tag creation, `github-actions[bot]` must be allowed to create release tags.
- **Local state on disk** is the `.venv`, the gitignored `config/` directory, and the gitignored `./aiopurpleair` checkout. **`config/` holds real credentials once the dev loop is used.** Adding the PurpleAir integration stores its API key under `config/.storage/`. Connecting the Marketplace to GitHub stores a token there too. Never commit, share, or copy `config/` as though it were secret-free.

## Local Rule Extensions

Rules that apply in this repository on top of the carried fleet rules. Most are here because they are specific to this integration. Each one that departs from a fleet default says so. **Where an extension here and a carried rule disagree, the extension wins in this repository**.

### Built-in Integration

Home Assistant's built-in PurpleAir integration owns the `purpleair` domain, and users can run it beside this one. **This integration never reads or changes a `purpleair` config entry, device, entity, or issue.** `test_setup_leaves_built_in_integration_unchanged` guards that.

The README's "Differences From the Built-in Integration" table names the Home Assistant version it was checked against. Check each row against the built-in integration's code before you change that version or add a row.

### Supported Platforms

Development is **Linux only**: native Linux, WSL2, or the devcontainer. This is the narrowing [`GOVERNANCE.md`](./GOVERNANCE.md) "Supported Development Platforms" describes, recorded here as that section requires. Home Assistant Core has POSIX-only dependencies and does not run natively on Windows, so a Windows-native environment can neither boot the integration with `scripts/develop` nor reliably run the Home Assistant test harness. The `scripts/*` dev loop and the `scripts/lint` gate assume a POSIX shell, and there is no "could not run `scripts/lint` on Windows" exception, since every supported environment has bash.

### Bash Dev Loop

The `scripts/*` dev loop (`setup`, `fix`, `lint`, `develop`, `init-config`) stays Bash. This departs from the fleet default in [`CODESTYLE.md`](./CODESTYLE.md) "Shell", which writes a bootstrap in shell and logic needing failure-case tests in Python. It is the Home Assistant integration-scaffold convention, which integration contributors already know. The devcontainer's `postCreateCommand` and the VS Code tasks also call these paths. A script outside this dev loop follows the fleet default.

Each script opens with `set -Eeuo pipefail`, answers `-h` and `--help`, and refuses any other argument with exit status 64. `scripts/develop` `exec`s Home Assistant, and each other script traps `INT` and `TERM`. The hub validate task's `Lint sources job` runs `shellcheck` and `shfmt -d` over them.

`scripts/setup` runs its download in the background, and the scripts run their other commands in the foreground, where Ctrl+C reaches them. This departs from the background rule in `CODESTYLE.md` "Interrupts in Shell". A `SIGTERM` sent to such a script alone therefore waits for the running command to return, including long `mypy`, `git`, or `npm` runs. Ctrl+C during `pyright` also prints a traceback from its Python launcher.

### Branching Facts

- **Mirror to `develop` any change that lands on `main` outside the feature, `develop`, `main` flow.** A reconciliation fix made to resolve a promotion conflict, or a security pull request that merges only to `main`, leaves `develop` behind on that content, and `develop` never back-merges to catch up. Before basing new work on `develop`, or diagnosing a defect from it, check `git diff origin/develop origin/main`. A non-empty content diff means `develop` is stale and the defect may already be fixed on `main`.

### Versioning Facts

The version is derived by [Nerdbank.GitVersioning](https://github.com/dotnet/Nerdbank.GitVersioning) (NBGV) from [`version.json`](./version.json) and git history, so nothing in the committed working tree carries the real version number.

- [`version.json`](./version.json) holds the base `major.minor`, the `publicReleaseRefSpec` regex matching `^refs/heads/main$`, and a `versionHeightOffset` so the first release of a series is `.0`. NBGV adds the adjusted commit height as the patch component, and on any ref not matching `publicReleaseRefSpec` appends a `-g{sha}` prerelease segment. So `main` produces clean SemVer such as `X.Y.Z`, and `develop` produces prereleases such as `X.Y.Z-g{sha}`.
- Bump the base `version` field by hand only when opening a new major or minor series. NBGV handles the patch.
- The `version` in [`manifest.json`](./custom_components/ptr727_purpleair/manifest.json) is an all-zero placeholder. **Do not edit it.** The [`build-release-asset`](./.github/actions/build-release-asset/action.yml) hook, which the hub's release task runs, overwrites it on the runner with the NBGV-computed version before zipping. The published HACS zip therefore carries the real version while git stays clean.
- [`manifest.json`](./custom_components/ptr727_purpleair/manifest.json) declares `ptr727-aiopurpleair` as a **minimum** (`>=`), not an exact pin. HA installs the newest release the minimum allows whenever the library is missing. That happens on a new install, and on every Core update of a Docker-based install, since the update replaces the container and library. Otherwise HA leaves an installed library alone while it satisfies the minimum. A venv install therefore moves forward only when the minimum rises above what it has. [`requirements-test.txt`](./requirements-test.txt) pins the exact version CI tests, and Dependabot bumps only that pin. Two pytest legs install the manifest's minimum over that pin, one on the `minimum` Home Assistant and one on `latest-stable`. Both run `mypy --strict` and the tests against the oldest allowed release. The `latest-stable` one covers a venv install that keeps upgrading Home Assistant. The tests mock the API client without a spec, so only the type check catches a call to a method or keyword the minimum lacks. `tests/components/ptr727_purpleair/test_manifest.py` fails when the tested pin falls outside the manifest's requirement. Raise the manifest minimum by hand when the integration starts depending on a newer library release.
- [`hacs.json`](./hacs.json) has no `version` field. The Marketplace takes the version from the release tag, and refuses a manifest without a valid one. Its `homeassistant` field is the **minimum** supported Home Assistant version, hand-maintained alongside the matrix `minimum`.

### HA Test Matrix

- [`.github/ha-test-versions.json`](./.github/ha-test-versions.json) drives the pytest matrix through three slots. The [`ha-test-matrix`](./.github/actions/ha-test-matrix/action.yml) action reads it at run time. In [`test-pull-request.yml`](./.github/workflows/test-pull-request.yml) and [`publish-release.yml`](./.github/workflows/publish-release.yml), the `validate` job passes the `Read HA test matrix job`'s output to the hub `validate-task.yml` as its `test-matrix` input. The hub's `Unit test job` runs one leg per entry on the Python 3.14 the callers name in `python-versions`. It installs `requirements*.txt` into `.venv`, calls the [`install-test-deps`](./.github/actions/install-test-deps/action.yml) hook with the leg, and then runs pytest without re-syncing. The hook installs the leg's version of both `homeassistant` and `pytest-homeassistant`, under that version's `package_constraints.txt`. The two packages are released together under one number, so a slot is a single version. `minimum` is hand-maintained and must match `hacs.json`'s `homeassistant`. The `requirements.txt` `homeassistant==` pin is the development and bootstrap install. It tracks `latest-stable`, and [`check-ha-version.yml`](./.github/workflows/check-ha-version.yml) rewrites it with that slot. The hub's type check and the validate hook's pyright install it, so they check against `latest-stable` rather than the minimum. `latest-stable` is bot-maintained, the highest stable `pytest-homeassistant` release. `latest-beta` is bot-maintained, the highest pre-release newer than `latest-stable`. It is `null` when no such beta exists.
- Each matrix leg also carries an `aiopurpleair` field, set to `minimum` or `pin`. A `minimum` leg replaces the `requirements-test.txt` pin of `ptr727-aiopurpleair` with the `>=` minimum from `manifest.json`. It then runs `mypy --strict` against that minimum before the tests. A `pin` leg keeps the pin. The `minimum` slot runs the minimum library, and `latest-beta` runs the pin. `latest-stable` runs twice, once per library, and its second leg is labeled `latest-stable-min-lib`. That leg tests a venv install, which keeps an old library while it upgrades Home Assistant. The hook runs that type check, since the leg's environment exists only inside the hub's `Unit test job`. On the `minimum` slot's leg it also runs against the minimum Home Assistant, which the hub's own type check does not. A typing failure there but not on `latest-stable-min-lib` points at the minimum Home Assistant.
- **All three slots gate equally.** There is no `continue-on-error` and no `gating: false` field, so a regression against any of them fails the pull request. The integration is meant to keep up with Home Assistant betas, and a failure is real signal rather than noise.
- The bump bot, [`check-ha-version.yml`](./.github/workflows/check-ha-version.yml), runs **daily at 06:00 UTC**. It resolves both slots from the `pytest-homeassistant` releases on PyPI. It then opens **one bundled pull request** on the rolling branch `ha-version-bump/matrix` covering whichever slots changed. Bundling is deliberate. In an earlier two-PR design, a beta-clear pull request could auto-merge before the matching stable bump. That left `develop` with a stale stable slot and a null beta until the second landed.
- **The bump bot's run fails when `pytest-homeassistant` falls behind.** Its last step fails when a stable Home Assistant release newer than the newest stable `pytest-homeassistant` is more than 14 days old. The error names each such release. Until the package catches up, CI tests no newer Home Assistant and every daily run fails. Look for the cause on the package's PyPI page and in its source repository. If the release is only late, wait, since the run passes again once PyPI has it. If the package has stopped or moved, open an issue to change what the matrix installs.

### Release Flow

[`publish-release.yml`](./.github/workflows/publish-release.yml) is **dispatch-only**, and **merges never publish**. The publishing model is `dispatch-only`, per [`GOVERNANCE.md`](./GOVERNANCE.md) "Release Model" and [`WORKFLOW.md`](./WORKFLOW.md) "Release Model". No merge publishes, the bot's included. The Marketplace offers every new GitHub Release to users as an update, so a release on every merge would prompt all of them each time. The maintainer keeps both branches ready to release and ships on demand.

- A `workflow_dispatch` on `main` cuts a **stable** release, and on `develop` a **prerelease**. The `plan` job, the hub's `publish-plan-task.yml`, refuses a dispatch from any other ref. The `validate` job, the same hub validate task with the same inputs that gate pull requests, runs first, and `publish` proceeds only on `needs.validate.result == 'success'`. NBGV computes the version, and the hub's release task runs this repository's `build-release-asset` hook to stamp it into `manifest.json` and build `ptr727_purpleair.zip`. The release carries that one zip, plus the `README.md` and `LICENSE` the hub task attaches to every release.
- **A bot's workflow push during a publish of a new version supersedes it.** A dispatch that refreshes an existing release skips this check. `GITHUB_TOKEN` cannot tag a commit whose workflow files differ from the branch head. Where only the codegen App or Dependabot pushed since the dispatch, the hub task dispatches the publisher again on that branch and cancels the run. The new run retests and publishes the newer head. Any other push fails the run. This keeps the dispatch-only rule, since only a maintainer dispatch starts the release, and neither bot writes to `custom_components/`, so the zip's code is unchanged. `WORKFLOW.md` D4.8 lists three gaps in that hand-off, so confirm the release appeared.
- **The weekly schedule retests `main` and never publishes.** A Monday cron runs `validate` against the shipped `main`, and `publish` is gated on `github.event_name == 'workflow_dispatch'`, so the schedule stops after testing. The hub plan reports `publish=true` for a schedule, its Docker-refresh case, so that event gate is what keeps the retest from shipping. Separately, `validate` runs on any successful plan rather than on that output. The schedule catches upstream Home Assistant drift breaking the released integration, the publisher-side complement to the bump bot, which retests `develop`.
- **Each ref serializes on its own.** The publisher's concurrency group is ref-scoped with `cancel-in-progress: false`, per `WORKFLOW.md` D7.1. A `main` and a `develop` dispatch build different tags and branch-scoped artifacts, so they run side by side. GitHub keeps one pending run per group and a newer one replaces it. So the schedule's retest takes a per-run group and never replaces a pending dispatch.
- **This is the HACS zip-deploy model**, and it is the reference for any future HACS repository. The committed `manifest.json` keeps the placeholder version, and the build injects the real one into the zip. The release carries that one zip rather than a per-target asset set. Home Assistant reads the version from the manifest inside the zip, not from an asset name.

### Release-Train Invariants

When reviewing a pull request that touches [`.github/workflows/`](./.github/workflows/) or [`.github/ha-test-versions.json`](./.github/ha-test-versions.json), check the change against these invariants. Each one is intentional and was reached after a real failure mode, so flag any drift, and escalate to the maintainer rather than implementing a relaxation, since these are explicit maintainer decisions rather than lint rules.

- **All test matrix slots gate equally.** Reject a change that adds `continue-on-error` or a `gating: false` field to any slot, or that drops or renames a slot. `latest-beta` may legitimately be `null`, but it never becomes advisory.
- **Publishing requires a green suite.** `publish` requires `needs.validate.result == 'success'` exactly. Reject a change that loosens it to `!= 'failure'` or re-allows `'skipped'`.
- **Merges never publish.** Reject any `push` trigger on the publisher, for `develop`, `main`, or both. `publish` stays gated on `github.event_name == 'workflow_dispatch'`, so the schedule retests but never ships.
- **The bump bot uses one rolling branch and runs daily.** Reject a change that splits it back into per-slot branches, which re-introduces the beta-clear race, that switches to per-version branch names, which accumulate stale red pull requests, or that drops the cron back to weekly.
- **Beta failures do not silently merge.** A failing `validate` on a bot pull request keeps it open, and `develop`'s pin lags upstream until a human ports the integration. That is the intended outcome, so do not suggest skipping or demoting the beta slot.
- **Dependabot auto-merges every tier, and the required checks are the gate rather than the bump magnitude.** The merge bot enables auto-merge on every Dependabot pull request, semver-major included, and a bump that breaks a covered path reds the required checks and stays open. Reject a change that re-introduces an `update-type` or `version-update:semver-major` filter on the merge step.
- **The merge bot carries an `ha-version-bump/` rule.** The hub's `merge-bot-task.yml` auto-merges App pull requests only for its built-in branch pairs. So [`merge-bot-pull-request.yml`](./.github/workflows/merge-bot-pull-request.yml) passes a `rules` entry for an `ha-version-bump/` head into `develop`, which covers the bundled bump pull request. Reject a change that drops it, since that pull request would then get a warning annotation instead of auto-merge.

### Workflow Gotchas

Each of these bit this repository at least once. Multi-line `if:` conditions and boolean inputs across `workflow_call` and `workflow_dispatch` are covered by [`GOVERNANCE.md`](./GOVERNANCE.md) "Workflow YAML Conventions" and are not restated here.

- **Job-level `permissions:` in a reusable workflow are validated against the caller before the job's `if:` runs**, so a skipped job with `contents: write` still causes a `startup_failure` on a caller that grants less. Declare permissions at the call site, or omit the inner block and inherit.
- **`actions/upload-artifact` accepts duplicate names from sibling reusable-workflow invocations in the same run.** That is undocumented behavior, so gate the duplicate path with an input flag rather than relying on it.

### Documentation Rules

- **The abandoned upstream core pull request is mentioned only in the README's Credits section.** Describe a limitation by what would resolve it, never by pointing at that pull request. Scattered references would each need updating.
- **Quantitative claims in [`README.md`](./README.md)**, such as percentages, counts, and timings, are verified against current code or a reproducible measurement before being added or carried forward. Where a claim depends on a source constant, such as `STATIC_DEVICE_FIELDS`, `UPDATE_INTERVAL`, or the default-enabled entity set, add a one-line comment at that constant saying the README depends on it, so a refactor updates both.

### Commit Trailers

This departs from the `GOVERNANCE.md` default, which allows a `Co-Authored-By:` line. Commit messages and pull request descriptions in this repository carry none unless requested, and the repository's rule wins over that default.

### Commit Message Examples

[`GOVERNANCE.md`](./GOVERNANCE.md) "Pull Request Title and Commit Message Conventions" carries the rules. These are worked examples in this repository's own subject matter.

```text
Surface 24-hour PM2.5 average as a separate sensor
Skip empty PurpleAir API responses during polling
Drop support for Home Assistant < 2026.4
Bump ptr727-aiopurpleair from X.Y.Z to X.Y.(Z+1)
Clarify HACS install steps in README
```
