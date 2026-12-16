import json
import multiprocessing
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from scripts import git_policy
from scripts import skill_evolution as evolution


BASE = "# Procedure\nCompare inputs directly.\nKeep unrelated values.\nApply only to paths.\n"
FIXED = "# Procedure\nNormalize before comparing inputs.\nKeep unrelated values.\nApply only to paths.\n"

HARNESS = """import json, pathlib, sys
request = json.load(sys.stdin)
text = (pathlib.Path(request["package_root"]) / "references/development-spec.md").read_text()
case = request["case"]["id"]
checks = {
  "target": "Normalize before comparing inputs." in text,
  "normal": "Keep unrelated values." in text,
  "counterexample": "Apply only to paths." in text,
  "scope": "Apply only to paths." in text,
}
print(json.dumps({"passed": checks[case], "scope_matches": request["scope"] == "path-comparison"}))
"""


def concurrent_publish(root, candidate_id, queue, started=None):
    try:
        if started:
            started.set()
        result = evolution.publish(Path(root), candidate_id)
        queue.put(("published", result["version"]))
    except evolution.EvolutionError as exc:
        queue.put(("rejected", str(exc)))


class EvolutionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.parent = Path(self.temporary.name).resolve()
        self.root = self.parent / "skill"
        (self.root / "references").mkdir(parents=True)
        (self.root / "scripts").mkdir()
        (self.root / "SKILL.md").write_text("# Personal development skill\n")
        (self.root / "references/development-spec.md").write_text(BASE)
        (self.root / "scripts/helper.py").write_text("print('original')\n")
        self.base = evolution.initialize_manifest(self.root)
        self.harness = self.parent / "acceptance.py"
        self.harness.write_text(HARNESS)
        self.policy = {
            "harness": [sys.executable, str(self.harness)],
            "harness_artifacts": [str(self.harness)],
            "scope": "path-comparison",
            "approval_source_locator": "user:acceptance-policy-installation",
            "cases": [
                {"id": kind, "kind": kind}
                for kind in ("target", "normal", "counterexample", "scope")
            ],
        }
        evolution.configure_policy(self.root, self.policy)

    def proposal(self, text=FIXED, task="task-1", **changes):
        return {
            "task_id": task,
            "focus": "normalize path comparison",
            "reason": "comparison correction",
            "scope": "path-comparison",
            "source_locators": ["ep:source/task-1#correction"],
            "kind": "inferred_experience",
            "edits": {"references/development-spec.md": text},
            **changes,
        }

    def stage(self, **kwargs):
        return evolution.stage(self.root, self.proposal(**kwargs))

    def test_target_improvement_and_independent_cases_publish(self):
        candidate = self.stage()
        result = evolution.validate(self.root, candidate["id"])
        self.assertTrue(result["accepted"])
        self.assertEqual(len(result["cases"]), 4)
        manifest = evolution.publish(self.root, candidate["id"])
        self.assertEqual(manifest["version"], 2)
        self.assertEqual(
            (self.root / "references/development-spec.md").read_text(), FIXED
        )
        self.assertEqual(evolution.verify_manifest(self.root), manifest)

    def test_explicit_correction_still_requires_regression_evidence(self):
        candidate = self.stage(
            kind="user_correction", text=FIXED.replace("Keep unrelated values.\n", "")
        )
        with self.assertRaisesRegex(evolution.EvolutionError, "remains pending"):
            evolution.publish(self.root, candidate["id"])
        self.assertEqual(evolution.verify_manifest(self.root)["version"], 1)

    def test_single_unverified_inference_stays_pending(self):
        candidate = self.stage()
        (self.root / evolution.STATE / "policy.json").unlink()
        with self.assertRaisesRegex(evolution.EvolutionError, "mode changed"):
            evolution.publish(self.root, candidate["id"])
        restaged = self.stage()
        with self.assertRaisesRegex(evolution.EvolutionError, "user approval"):
            evolution.publish(self.root, restaged["id"])
        self.assertEqual(
            evolution.status(self.root)["candidates"][0]["state"], "pending"
        )

    def test_missing_provenance_and_shadow_logs_rejected(self):
        for changes in ({"source_locators": []}, {"raw_session_log": "transcript"}):
            with (
                self.subTest(changes=changes),
                self.assertRaises(evolution.EvolutionError),
            ):
                self.stage(**changes)

    def test_scope_mismatch_rejected_before_running_harness(self):
        candidate = self.stage(scope="all inputs everywhere")
        with mock.patch.object(evolution, "_run_case") as run:
            with self.assertRaisesRegex(
                evolution.EvolutionError, "scope does not match"
            ):
                evolution.validate(self.root, candidate["id"])
            run.assert_not_called()

    def test_counterexample_and_scope_overgeneralization_block_publication(self):
        candidate = self.stage(
            text=FIXED.replace("Apply only to paths.", "Apply universally.")
        )
        validation = evolution.validate(self.root, candidate["id"])
        self.assertFalse(validation["accepted"])
        with self.assertRaises(evolution.EvolutionError):
            evolution.publish(self.root, candidate["id"])

    def test_positive_score_without_target_improvement_is_insufficient(self):
        candidate = self.stage(text=BASE + "Use clear descriptions.\n")
        self.assertFalse(
            evolution.validate(self.root, candidate["id"])["target_improved"]
        )
        with self.assertRaises(evolution.EvolutionError):
            evolution.publish(self.root, candidate["id"])

    def test_forged_validation_file_cannot_approve_candidate(self):
        candidate = self.stage(text=BASE + "Additional revision.\n")
        directory = self.root / evolution.STATE / "candidates" / candidate["id"]
        (directory / "validation.json").write_text('{"accepted": true}')
        with self.assertRaisesRegex(evolution.EvolutionError, "remains pending"):
            evolution.publish(self.root, candidate["id"])

    def test_verifier_policy_scripts_and_test_changes_are_not_auto_editable(self):
        for path in (
            "scripts/skill_evolution.py",
            "tests/acceptance.py",
            "../escape",
            ".evolution/policy.json",
            "references/evolution.md",
        ):
            with (
                self.subTest(path=path),
                self.assertRaisesRegex(evolution.EvolutionError, "cannot alter"),
            ):
                self.stage(edits={path: "change"})

    def test_protected_change_requires_exact_scoped_authorization(self):
        candidate = self.stage(text=FIXED + "Change memory routing.\n")
        with self.assertRaisesRegex(
            evolution.EvolutionError, "scoped user authorization"
        ):
            evolution.validate(self.root, candidate["id"])
        authorization = {
            "source_locator": "user:approve-specific-routing-change",
            "base_sha256": candidate["base_sha256"],
            "candidate_sha256": candidate["candidate_sha256"],
            "changed_paths": candidate["changed_paths"],
            "authorized_scope": "only this routing correction",
        }
        invalid = {**authorization, "candidate_sha256": "bad"}
        with self.assertRaises(evolution.EvolutionError):
            evolution.publish(self.root, candidate["id"], invalid)
        self.assertEqual(
            evolution.publish(self.root, candidate["id"], authorization)["version"], 2
        )

    def test_candidate_and_external_harness_digests_are_bound(self):
        candidate = self.stage()
        self.harness.write_text(HARNESS + "# changed acceptance\n")
        with self.assertRaisesRegex(evolution.EvolutionError, "harness changed"):
            evolution.publish(self.root, candidate["id"])
        self.harness.write_text(HARNESS)
        package = (
            self.root / evolution.STATE / "candidates" / candidate["id"] / "package"
        )
        (package / "references/development-spec.md").write_text(FIXED + "extra")
        with self.assertRaisesRegex(evolution.EvolutionError, "changed after staging"):
            evolution.publish(self.root, candidate["id"])

    def test_stale_baseline_and_one_revision_per_task(self):
        first = self.stage()
        stale = self.stage(task="task-2")
        evolution.publish(self.root, first["id"])
        with self.assertRaisesRegex(evolution.EvolutionError, "stale baseline"):
            evolution.publish(self.root, stale["id"])
        same_task = self.stage(text=FIXED + "Minor followup.\n")
        with self.assertRaisesRegex(evolution.EvolutionError, "one automatic revision"):
            evolution.publish(self.root, same_task["id"])

    def test_two_hosts_publish_same_baseline_exactly_once(self):
        first = self.stage()
        second = self.stage(task="task-2")
        context = multiprocessing.get_context("spawn")
        queue = context.Queue()
        processes = [
            context.Process(
                target=concurrent_publish, args=(str(self.root), candidate["id"], queue)
            )
            for candidate in (first, second)
        ]
        for process in processes:
            process.start()
        for process in processes:
            process.join(15)
            self.assertFalse(process.is_alive())
            self.assertEqual(process.exitcode, 0)
        outcomes = [queue.get(timeout=3), queue.get(timeout=3)]
        self.assertEqual(
            sorted(item[0] for item in outcomes), ["published", "rejected"]
        )
        self.assertEqual(evolution.verify_manifest(self.root)["version"], 2)

    def test_reader_keeps_manifest_and_text_consistent_while_publisher_waits(self):
        candidate = self.stage()
        context = multiprocessing.get_context("spawn")
        outcomes = context.Queue()
        started = context.Event()
        publisher = context.Process(
            target=concurrent_publish,
            args=(str(self.root), candidate["id"], outcomes, started),
        )
        try:
            with evolution.read_verified_package(self.root) as manifest:
                publisher.start()
                self.assertTrue(started.wait(5))
                with self.assertRaises(queue.Empty):
                    outcomes.get(timeout=0.25)
                self.assertEqual(manifest["version"], 1)
                self.assertEqual(
                    (self.root / "references/development-spec.md").read_text(), BASE
                )
            self.assertEqual(outcomes.get(timeout=10), ("published", 2))
            publisher.join(5)
            self.assertEqual(publisher.exitcode, 0)
            with evolution.read_verified_package(self.root) as manifest:
                self.assertEqual(manifest["version"], 2)
                self.assertEqual(
                    (self.root / "references/development-spec.md").read_text(), FIXED
                )
        finally:
            if publisher.is_alive():
                publisher.terminate()
                publisher.join(5)

    def test_snapshot_rollback_restores_scripts_and_references_and_removes_added_files(
        self,
    ):
        candidate = self.stage()
        published = evolution.publish(self.root, candidate["id"])
        # Simulate a separately authorized full-package maintenance revision.
        (self.root / "scripts/helper.py").write_text("print('new')\n")
        (self.root / "scripts/new-helper.py").write_text("new file\n")
        manual = evolution._manifest(
            self.root, 3, "authorized maintenance", published_tasks=["task-1"]
        )
        evolution._atomic(self.root / evolution.MANIFEST, evolution._json(manual))
        manifest = evolution.rollback(
            self.root, published["previous_snapshot"], "regression found"
        )
        self.assertEqual(manifest["version"], 4)
        self.assertEqual(manifest["package_sha256"], self.base["package_sha256"])
        self.assertEqual(
            (self.root / "scripts/helper.py").read_text(), "print('original')\n"
        )
        self.assertEqual(
            (self.root / "references/development-spec.md").read_text(), BASE
        )
        self.assertFalse((self.root / "scripts/new-helper.py").exists())
        self.assertEqual(manifest["published_tasks"], ["task-1"])

    def test_unrelated_local_edits_are_preserved_by_rejecting_rollback(self):
        candidate = self.stage()
        manifest = evolution.publish(self.root, candidate["id"])
        helper = self.root / "scripts/helper.py"
        helper.write_text("unrelated work\n")
        with self.assertRaisesRegex(evolution.EvolutionError, "integrity mismatch"):
            evolution.rollback(self.root, manifest["previous_snapshot"], "restore")
        self.assertEqual(helper.read_text(), "unrelated work\n")

    def test_interrupted_publish_restores_entire_snapshot(self):
        candidate = self.stage()
        original = evolution._atomic
        raised = False

        def fail_manifest_once(path, raw):
            nonlocal raised
            if path == self.root / evolution.MANIFEST and not raised:
                raised = True
                raise OSError("disk error")
            return original(path, raw)

        with mock.patch.object(evolution, "_atomic", side_effect=fail_manifest_once):
            with self.assertRaisesRegex(OSError, "disk error"):
                evolution.publish(self.root, candidate["id"])
        self.assertEqual(
            evolution.verify_manifest(self.root)["package_sha256"],
            self.base["package_sha256"],
        )
        self.assertFalse((self.root / evolution.STATE / "transaction.json").exists())

    def test_manifest_integrity_covers_tests_and_excludes_caches(self):
        (self.root / "__pycache__").mkdir()
        (self.root / "__pycache__/ignored.pyc").write_bytes(b"cache")
        self.assertEqual(evolution.verify_manifest(self.root), self.base)
        (self.root / "tests").mkdir()
        (self.root / "tests/acceptance.py").write_text("changed\n")
        with self.assertRaisesRegex(evolution.EvolutionError, "integrity mismatch"):
            evolution.verify_manifest(self.root)
        with self.assertRaises(evolution.EvolutionError):
            evolution.initialize_manifest(
                self.root
            )  # Cannot bless drift by re-initializing.

    def test_crash_marker_blocks_loading_and_recovers_only_recorded_snapshot(self):
        snapshot = evolution._snapshot(self.root, self.base)
        (self.root / "references/development-spec.md").write_text(FIXED)
        transaction = {
            "snapshot_id": snapshot,
            "known_paths": list(self.base["files"]),
            "base_version": 1,
        }
        evolution._atomic(
            self.root / evolution.STATE / "transaction.json",
            evolution._json(transaction),
        )
        with self.assertRaisesRegex(
            evolution.EvolutionError, "unfinished skill publication"
        ):
            evolution.verify_manifest(self.root)
        observed = evolution.status(self.root)
        self.assertEqual(observed["unfinished_transaction"]["snapshot_id"], snapshot)
        self.assertIsNone(observed["manifest"])
        other_snapshot = "v1-other"
        # A syntactically valid, existing different snapshot may not be substituted.
        other = self.root / evolution.STATE / "snapshots" / other_snapshot
        evolution._copy_package(
            self.root / evolution.STATE / "snapshots" / snapshot, other
        )
        with self.assertRaisesRegex(
            evolution.EvolutionError, "interrupted transaction"
        ):
            evolution.rollback(self.root, other_snapshot, "wrong recovery")
        recovered = evolution.rollback(
            self.root, snapshot, "interrupted publication recovery"
        )
        self.assertEqual(recovered["package_sha256"], self.base["package_sha256"])
        self.assertEqual(
            (self.root / "references/development-spec.md").read_text(), BASE
        )

    def test_candidate_cannot_smuggle_verifier_change_after_stage(self):
        candidate = self.stage()
        directory = self.root / evolution.STATE / "candidates" / candidate["id"]
        (directory / "package/scripts/helper.py").write_text("altered verifier")
        metadata = json.loads((directory / "proposal.json").read_text())
        metadata["candidate_sha256"] = evolution.package_digest(directory / "package")
        metadata["changed_paths"].append("scripts/helper.py")
        (directory / "proposal.json").write_text(json.dumps(metadata))
        with self.assertRaisesRegex(
            evolution.EvolutionError, "fixed automatic evolution boundary"
        ):
            evolution.publish(self.root, candidate["id"])


class DocSkillEvolutionTests(unittest.TestCase):
    REAL_POLICY_PATH = Path(__file__).resolve().parents[1] / ".git-policy.json"

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.parent = Path(self.temporary.name).resolve()
        self.root = self.parent / "skill"
        (self.root / "references").mkdir(parents=True)
        (self.root / "scripts").mkdir()
        (self.root / "skills/hao").mkdir(parents=True)
        (self.root / "skills/doc-format/references").mkdir(parents=True)
        (self.root / "skills/doc-format/scripts").mkdir(parents=True)
        (self.root / "SKILL.md").write_text("# Dev skill\n", encoding="utf-8")
        (self.root / "references/development-spec.md").write_text(BASE, encoding="utf-8")
        (self.root / "skills/hao/SKILL.md").write_text("# hao router\n", encoding="utf-8")
        (self.root / "skills/doc-format/SKILL.md").write_text(
            "# doc-format\n", encoding="utf-8"
        )
        (self.root / "skills/doc-format/references/docx.md").write_text(
            "# docx\nRule A\n", encoding="utf-8"
        )
        (self.root / "skills/doc-format/scripts/audit_docx.py").write_text(
            "print('audit')\n", encoding="utf-8"
        )
        shutil.copy2(self.REAL_POLICY_PATH, self.root / ".git-policy.json")
        self.base = evolution.initialize_manifest(self.root)

    def _proposal(self, edits=None, task="doc-task-1", focus="docx table border rule"):
        return {
            "task_id": task,
            "focus": focus,
            "reason": "user corrected table border guidance",
            "scope": "doc-format",
            "source_locators": ["chat:user-msg-1"],
            "kind": "user_correction",
            "edits": edits
            or {
                "skills/doc-format/references/docx.md": "# docx\nRule A\nRule B\n"
            },
        }

    def _approval(self, candidate, **overrides):
        payload = {
            "source_locator": "user:approved-doc-skill-change",
            "authorized_scope": "only doc-format docx border rule",
            "base_sha256": candidate["base_sha256"],
            "candidate_sha256": candidate["candidate_sha256"],
            "changed_paths": list(candidate["changed_paths"]),
        }
        payload.update(overrides)
        return payload

    def _make_git_repo(self) -> Path:
        repo = self.parent / "repo"
        repo.mkdir()
        for rel in self.base["files"]:
            dest = repo / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.root / rel, dest)
        shutil.copy2(self.REAL_POLICY_PATH, repo / ".git-policy.json")
        for cmd in (
            ["git", "-C", str(repo), "init", "-b", "release/0.1.0"],
            ["git", "-C", str(repo), "config", "user.name", "Test User"],
            ["git", "-C", str(repo), "config", "user.email", "test@example.com"],
            ["git", "-C", str(repo), "add", "."],
            ["git", "-C", str(repo), "commit", "-m", "chore: seed repo"],
        ):
            subprocess.run(cmd, check=True, capture_output=True)
        return repo

    def test_doc_skill_user_approval_stage_validate_publish_and_rollback_without_policy(
        self,
    ):
        self.assertFalse((self.root / evolution.STATE / "policy.json").exists())
        candidate = evolution.stage(self.root, self._proposal())
        self.assertEqual(candidate["evolution_mode"], "user_approval")

        approval = self._approval(candidate)
        validation = evolution.validate(self.root, candidate["id"], approval)
        self.assertEqual(validation["mode"], "user_approval")
        self.assertTrue(validation["accepted"])

        manifest = evolution.publish(self.root, candidate["id"], approval)
        self.assertEqual(manifest["version"], 2)
        self.assertEqual(manifest["evolution_mode"], "user_approval")
        self.assertEqual(
            manifest["approval_source_locator"], "user:approved-doc-skill-change"
        )
        self.assertIn(
            "Rule B",
            (self.root / "skills/doc-format/references/docx.md").read_text(
                encoding="utf-8"
            ),
        )

        restored = evolution.rollback(
            self.root, manifest["previous_snapshot"], "backport PR rejected"
        )
        self.assertEqual(restored["version"], 3)
        self.assertEqual(restored["package_sha256"], self.base["package_sha256"])

    def test_doc_skill_missing_or_mismatched_approval_rejected(self):
        candidate = evolution.stage(self.root, self._proposal())
        valid = self._approval(candidate)

        for bad in (
            None,
            {**valid, "source_locator": "   "},
            {**valid, "authorized_scope": ""},
            {**valid, "base_sha256": "0" * 64},
            {**valid, "candidate_sha256": "1" * 64},
            {**valid, "changed_paths": ["skills/doc-format/SKILL.md"]},
        ):
            with (
                self.subTest(bad=bad),
                self.assertRaisesRegex(evolution.EvolutionError, "user approval"),
            ):
                evolution.validate(self.root, candidate["id"], bad)
            with self.assertRaisesRegex(evolution.EvolutionError, "user approval"):
                evolution.publish(self.root, candidate["id"], bad)

        self.assertEqual(
            evolution.status(self.root)["candidates"][0]["state"], "pending"
        )

        pkg_file = (
            self.root
            / evolution.STATE
            / "candidates"
            / candidate["id"]
            / "package/skills/doc-format/references/docx.md"
        )
        pkg_file.write_text("# tampered\n", encoding="utf-8")
        with self.assertRaisesRegex(evolution.EvolutionError, "changed after staging"):
            evolution.publish(self.root, candidate["id"], valid)

    def test_doc_skill_boundary_rejects_scripts_hao_extras_unknown_skill_and_mixed_tracks(
        self,
    ):
        for bad_path in (
            "skills/doc-format/scripts/audit_docx.py",
            "skills/hao/references/extra.md",
            "skills/doc-unknown/SKILL.md",
            "skills/doc-format/references/../scripts/audit_docx.py",
        ):
            with (
                self.subTest(bad_path=bad_path),
                self.assertRaisesRegex(evolution.EvolutionError, "cannot alter"),
            ):
                evolution.stage(self.root, self._proposal(edits={bad_path: "edit\n"}))

        with self.assertRaisesRegex(evolution.EvolutionError, "cannot mix"):
            evolution.stage(
                self.root,
                self._proposal(
                    edits={
                        "SKILL.md": "# Changed dev\n",
                        "skills/doc-format/SKILL.md": "# Changed doc\n",
                    }
                ),
            )

    def test_hao_router_and_core_spec_publish_by_approval_and_backport(self):
        cases = (
            ("skills/hao/SKILL.md", r"^docs/doc-skills-hao-evolve-", "docs(doc-skills): "),
            ("references/development-spec.md", r"^docs/dev-spec-evolve-", "docs(dev-spec): "),
        )
        repo = self._make_git_repo()
        policy = git_policy.load_policy(repo)
        for path, branch, subject in cases:
            with self.subTest(path=path):
                candidate = evolution.stage(
                    self.root, self._proposal(edits={path: FIXED}, task=path)
                )
                self.assertEqual(candidate["evolution_mode"], "user_approval")
                with self.assertRaisesRegex(evolution.EvolutionError, "user approval"):
                    evolution.publish(self.root, candidate["id"])
                evolution.publish(self.root, candidate["id"], self._approval(candidate))
                self.assertEqual((self.root / path).read_text(), FIXED)
                record = evolution.backport(
                    self.root, candidate["id"], repo, base_ref="release/0.1.0"
                )
                self.assertRegex(record["branch"], branch)
                self.assertIsNone(git_policy.branch_error(record["branch"], policy))
                title = subprocess.run(
                    ["git", "-C", str(repo), "log", "-1", "--format=%s", record["branch"]],
                    check=True, capture_output=True, text=True,
                ).stdout.strip()
                self.assertTrue(title.startswith(subject), title)
                self.assertIsNone(git_policy.subject_error(title, policy))

    def test_configured_harness_cannot_be_bypassed_with_user_approval(self):
        edits = {"references/development-spec.md": FIXED}
        early = evolution.stage(self.root, self._proposal(edits=edits))
        harness = self.parent / "acceptance.py"
        harness.write_text("import json; print(json.dumps({'passed': False, 'scope_matches': True}))")
        evolution.configure_policy(
            self.root,
            {
                "harness": [sys.executable, str(harness)],
                "harness_artifacts": [str(harness)],
                "scope": "doc-format",
                "approval_source_locator": "user:policy",
                "cases": [
                    {"id": kind, "kind": kind}
                    for kind in ("target", "normal", "counterexample", "scope")
                ],
            },
        )
        with self.assertRaisesRegex(evolution.EvolutionError, "mode changed"):
            evolution.publish(self.root, early["id"], self._approval(early))
        late = evolution.stage(self.root, self._proposal(edits=edits))
        self.assertEqual(late["evolution_mode"], "harness")
        with self.assertRaisesRegex(evolution.EvolutionError, "remains pending"):
            evolution.publish(self.root, late["id"], self._approval(late))

    def test_doc_skill_allows_adding_new_reference_in_existing_skill(self):
        repo = self._make_git_repo()
        proposal = self._proposal(
            edits={"skills/doc-format/references/excel.md": "# Excel\nNew spec\n"},
            focus="add excel format rules",
        )
        candidate = evolution.stage(self.root, proposal)
        evolution.publish(self.root, candidate["id"], self._approval(candidate))
        self.assertTrue(
            (self.root / "skills/doc-format/references/excel.md").is_file()
        )

        record = evolution.backport(
            self.root, candidate["id"], repo, base_ref="release/0.1.0"
        )
        self.assertRegex(
            record["branch"], r"^docs/doc-skills-format-evolve-[0-9a-f]{8}$"
        )
        self.assertTrue((repo / "skills/doc-format/references/excel.md").is_file())
        sync = evolution.check_sync(self.root, repo, ref=record["branch"])
        self.assertTrue(sync["in_sync"], sync)

    def test_backport_creates_policy_compliant_branch_commit_and_sync_checks(self):
        repo = self._make_git_repo()
        candidate = evolution.stage(self.root, self._proposal())

        with self.assertRaisesRegex(evolution.EvolutionError, "only published"):
            evolution.backport(self.root, candidate["id"], repo)

        evolution.publish(self.root, candidate["id"], self._approval(candidate))
        before_sync = evolution.check_sync(self.root, repo, ref="release/0.1.0")
        self.assertFalse(before_sync["in_sync"])
        self.assertEqual(
            before_sync["modified"], ["skills/doc-format/references/docx.md"]
        )

        dirty_marker = repo / "untracked.txt"
        dirty_marker.write_text("dirty\n", encoding="utf-8")
        with self.assertRaisesRegex(evolution.EvolutionError, "uncommitted"):
            evolution.backport(self.root, candidate["id"], repo)
        dirty_marker.unlink()

        record = evolution.backport(
            self.root, candidate["id"], repo, base_ref="release/0.1.0"
        )
        policy = git_policy.load_policy(repo)
        self.assertIsNone(git_policy.branch_error(record["branch"], policy))
        subject = subprocess.run(
            ["git", "-C", str(repo), "log", "-1", "--format=%s", record["commit"]],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        self.assertIsNone(git_policy.subject_error(subject, policy))

        after_sync = evolution.check_sync(self.root, repo, ref=record["branch"])
        self.assertTrue(after_sync["in_sync"], after_sync)

        with self.assertRaisesRegex(evolution.EvolutionError, "branch already exists"):
            evolution.backport(
                self.root, candidate["id"], repo, branch=record["branch"]
            )

        subprocess.run(
            ["git", "-C", str(repo), "checkout", "release/0.1.0"],
            check=True,
            capture_output=True,
        )
        (repo / "skills/doc-format/references/docx.md").write_text(
            "# docx\nDrifted\n", encoding="utf-8"
        )
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-am", "docs(doc-skills): drift"],
            check=True,
            capture_output=True,
        )
        with self.assertRaisesRegex(evolution.EvolutionError, "drifted"):
            evolution.backport(
                self.root,
                candidate["id"],
                repo,
                base_ref="release/0.1.0",
                branch="docs/doc-skills-format-evolve-drift",
            )
        override = evolution.backport(
            self.root,
            candidate["id"],
            repo,
            base_ref="release/0.1.0",
            branch="docs/doc-skills-format-evolve-override",
            allow_base_drift=True,
        )
        self.assertTrue(
            evolution.check_sync(self.root, repo, ref=override["branch"])["in_sync"]
        )

    def test_cli_approval_backport_and_check_sync_exit_codes(self):
        repo = self._make_git_repo()
        proposal_path = self.parent / "proposal.json"
        proposal_path.write_text(json.dumps(self._proposal()), encoding="utf-8")

        stage_out = subprocess.run(
            [
                sys.executable,
                str(Path(evolution.__file__).resolve()),
                "--root",
                str(self.root),
                "stage",
                str(proposal_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        candidate = json.loads(stage_out)

        approval_path = self.parent / "approval.json"
        approval_path.write_text(
            json.dumps(self._approval(candidate)), encoding="utf-8"
        )

        subprocess.run(
            [
                sys.executable,
                str(Path(evolution.__file__).resolve()),
                "--root",
                str(self.root),
                "validate",
                candidate["id"],
                "--approval",
                str(approval_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            [
                sys.executable,
                str(Path(evolution.__file__).resolve()),
                "--root",
                str(self.root),
                "publish",
                candidate["id"],
                "--approval",
                str(approval_path),
            ],
            check=True,
            capture_output=True,
            text=True,
        )

        drift_proc = subprocess.run(
            [
                sys.executable,
                str(Path(evolution.__file__).resolve()),
                "--root",
                str(self.root),
                "check-sync",
                "--repo",
                str(repo),
                "--ref",
                "release/0.1.0",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(drift_proc.returncode, 1)
        self.assertFalse(json.loads(drift_proc.stdout)["in_sync"])

        bp_out = subprocess.run(
            [
                sys.executable,
                str(Path(evolution.__file__).resolve()),
                "--root",
                str(self.root),
                "backport",
                candidate["id"],
                "--repo",
                str(repo),
                "--base-ref",
                "release/0.1.0",
            ],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        bp_record = json.loads(bp_out)

        ok_proc = subprocess.run(
            [
                sys.executable,
                str(Path(evolution.__file__).resolve()),
                "--root",
                str(self.root),
                "check-sync",
                "--repo",
                str(repo),
                "--ref",
                bp_record["branch"],
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(ok_proc.returncode, 0, ok_proc.stdout + ok_proc.stderr)
        self.assertTrue(json.loads(ok_proc.stdout)["in_sync"])


if __name__ == "__main__":
    unittest.main()
