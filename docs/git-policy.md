# Unified Git policy

New task branches use `<type>/<scope>-<task>` without Agent or model prefixes.
Branch types are `feat`, `fix`, `hotfix`, `refactor`, `perf`, `docs`, `test`,
`chore`, and `spike`. Choose the main delivery goal: feature work includes its
tests/docs; bug fixes include regression tests. UI behavior/appearance changes
use feat or fix; code-only formatting uses style in commit messages.

Scope is an existing business module or technical area. Maintain a short scope
dictionary in `.git-policy.json`; use lowercase ASCII letters, numbers and
single hyphens. Task names describe actual goals, for example
`feat/auth-verify-phone` or `fix/auth-123-login-timeout`. Include real issue IDs
only when available. Avoid update/misc/final. Reuse the same branch across
sessions and Agents; names do not encode status, dates or participating models.

Commit subjects and PR titles use `type(scope): description`. Scope is optional;
the description has 1–50 characters and may be Chinese. Types are feat, fix,
refactor, perf, docs, test, chore and style. Hotfix fixes commit as fix. Spike
commits describe the actual change. Real Git merge commits can retain their
generated subjects; this is not a general free-form commit exception.

Keep existing main/master/develop names and actual project integration routes.
Release integration branches are `release/X.Y.Z`; release tags are `vX.Y.Z`.
Projects that ship clients separately list them in `.git-policy.json`, for
example `"clients": ["server", "mac", "mobile"]`. Their tags are then
`<client>-vX.Y.Z`, and plain `vX.Y.Z` or unlisted clients are rejected.
Publishing a syntactically valid tag does not authorize a production release.

The version-branch workflow is the default unless a project has agreed another
route, including projects without `.git-policy.json`. The checker enforces PR
routing only when `.git-policy.json` sets `"workflow": "version-branch"`:
- Versions are `X.Y.Z`: X major, Y minor, Z patch. `main`/`master` represents
  released state only. Release branches are permanent and coexist with `main`;
  never delete them. The current release branch is the one with the highest
  version; new work is based only on it.
- Routine task branches (`feat`, `fix`, `refactor`, `perf`, `docs`, `test`,
  `chore`, `spike`) branch from the current release branch and merge back via
  PR as soon as each task passes verification, then the task branch is deleted.
  Name the PR base explicitly; do not rely on the platform default branch.
- If a newer release branch appears while a task is in progress, target the newer
  one. Work that must ship with the older version merges there first, then syncs.
- Release branches never open PRs against each other. To sync, branch `chore/*`
  from the current release branch, merge the older release branch or `main` into
  it, and open a PR to the current release branch.
- Before creating a task branch, use the version the user named. Otherwise ask
  once, with a recommendation, and create the branch after the answer: small
  change, stay or open a patch branch; large change, open a minor branch; major
  launch, open a major branch; no release branch yet, which version the first
  one gets. Tasks without functional change stay on the current release branch
  without asking. If the user said not to ask, follow the recommendation and
  report the version on delivery. Memory or habit never replaces the question.
- A new release branch is created from the tip of the current one and becomes
  the current release branch; the task branch merges into it.
- Clients that ship separately share one `release/X.Y.0` branch. `X.Y` is the
  product version for all clients; each client raises its own `Z`, without a new
  release branch. Split repositories use the same release branch name, and the
  repository that packages or deploys carries the tag.
- Before the first release branch exists, cut it from `main` with a version the
  user names; until then only `docs/*` and `chore/*` may target `main` via PR.
- Production emergencies use `hotfix/<scope>-<task>` branched from `main`,
  merged back to `main` via PR, tagged with a patch version, and synced back
  into the current release branch. Ask if the tag collides with a release branch.
- To ship, merge the current release branch into `main` via PR after the user
  confirms, then tag `main` when authorized. Keep the release branch.

## Agent execution rules

- Verify the repository, worktree, branch, dirty state, remote and baseline first.
- Use one branch per independently deliverable task and separate worktrees for
  independent parallel writers. Read-only investigations do not need branches.
- Cross-repository work shares a task identifier, separate checks and linked PRs.
- Inspect the diff and stage only task-owned changes; exclude secrets, caches,
  generated validation debris and unrelated user/Agent changes.
- Main/master updates go through PRs. Apply relevant tests before merge.
- Ordinary authorized operations proceed without repeated naming approval.
  Delete task branches after merge; never delete release branches.
  Other destructive cleanup, shared-history changes, force pushes and production
  releases require targeted authorization.
- Report committed, pushed, merged and remaining-work states separately.

## Local enforcement

Run from the actual repository root:

```bash
python3 scripts/git_policy.py branch feat/git-policy-unify-agent-workflow
python3 scripts/git_policy.py subject 'feat(git-policy): 统一分支命名和校验'
python3 scripts/install_git_policy.py --repo "$PWD" --dry-run
python3 scripts/install_git_policy.py --repo "$PWD" --apply
python3 -m unittest discover -s tests -p 'test_git_policy.py' -v
```

pre-commit validates the invoking worktree's branch. commit-msg validates its
subject. pre-push validates destination refs, rejects main/master updates and
deletions, and checks release tag names. Existing executable hooks are chained
with their original arguments, stdin and exit status. The installer creates
backups and is idempotent. Shared external hooksPath is rejected for separate
integration; global hooksPath is never changed.

For other repositories, pass `--repo /absolute/repository/root` and a stable
`--checker /absolute/path/to/git_policy.py`. Create that repository's scope
dictionary first. The checker must remain available for the installed hooks.

## Migration and remote enforcement

Existing task branches use exact `legacy_branches` exceptions. An existing PR
can preserve its exact title through `legacy_pr_titles`, keyed by its grandfathered
branch. The bundled entries preserve ongoing work observed during installation;
they do not authorize creating new Agent-prefixed branches. Remove exceptions
after the corresponding tasks complete. Do not bulk rename branches or rewrite
history. `--grandfather-current` records only the current preexisting branch.

The GitHub workflow checks the PR head ref, base ref routing (when
`"workflow": "version-branch"` is enabled), and title, using environment
variables instead of interpolating untrusted text into shell code. Local hooks
are bypassable. Remote enforcement exists only after the workflow is merged and
the `Git policy` check is required by a branch rule/ruleset. Preserve existing
required tests and review requirements when adding that check.

For a new repository, first enable the workflow, observe its successful check,
then require it for main/master and prohibit force pushes/deletion. Keep the
integration route project-specific. Syntax checks cannot determine whether
changes belong to the task or whether the user authorized an operation.
