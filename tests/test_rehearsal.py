"""Offline contracts for the release rehearsal and the published resolver audit."""
import importlib.util
import json
import tomllib
import venv
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("rehearsal", ROOT / "tools/rehearsal.py")
rehearsal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rehearsal)


def test_stamp_version_and_update_base_and_extra_bounds(tmp_path):
    project = tmp_path / "pyproject.toml"
    project.write_text(
        """[project]
name = "writer"
version = "3.0.2" # candidate
dependencies = [
  "reader>=0.3,<0.4",
  "unrelated>=2",
]
[project.optional-dependencies]
gpu = ["reader[gpu]>=0.3,<0.4; python_version >= '3.12'"]
[tool.other]
version = "3.0.2"
"""
    )
    row = {"version": "4.0.0", "bounds": {"reader": ">=0.4,<0.5"}}
    rehearsal.patch_project(project, "writer", row, {"writer": row, "reader": {"version": "0.4.0"}})
    document = tomllib.loads(project.read_text())
    assert document["project"]["version"] == "4.0.0"
    assert document["project"]["dependencies"] == ["reader<0.5,>=0.4", "unrelated>=2"]
    assert document["project"]["optional-dependencies"]["gpu"] == [
        'reader[gpu]<0.5,>=0.4; python_version >= "3.12"'
    ]
    assert document["tool"]["other"]["version"] == "3.0.2"


def test_rejects_checkout_and_symlink_imports(tmp_path):
    site = tmp_path / "venv/site-packages"
    site.mkdir(parents=True)
    source = tmp_path / "source/writer.py"
    source.parent.mkdir()
    source.touch()
    installed = site / "writer.py"
    installed.touch()
    rehearsal.require_site_package(SimpleNamespace(__name__="writer", __file__=str(installed)), {site})
    impostor = site / "linked.py"
    impostor.symlink_to(source)
    for path in (source, impostor):
        with pytest.raises(ValueError, match="writer.*outside site-packages"):
            rehearsal.require_site_package(SimpleNamespace(__name__="writer", __file__=str(path)), {site})


def test_subprocess_prefers_the_installed_package_to_its_checkout(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "writer.py").write_text('ORIGIN = "checkout"\n')
    environment = tmp_path / "venv"
    venv.EnvBuilder().create(environment)
    python = environment / "bin/python"
    location = rehearsal.run(python, "-c", "import sysconfig; print(sysconfig.get_path('purelib'))", capture=True)
    site = Path(location.stdout.strip())
    (site / "writer.py").write_text('ORIGIN = "wheel"\n')
    environment_vars = {"PYTHONPATH": str(source)}
    command = [python, "-c", "import writer; print(writer.ORIGIN)"]
    assert rehearsal.run(*command, env=environment_vars, capture=True).stdout.strip() == "checkout"
    rehearsal.pin_checkout_imports(python, source, ["writer"])
    assert rehearsal.run(*command, env=environment_vars, capture=True).stdout.strip() == "wheel"


def test_accounts_for_skips_and_rejects_replaced_or_missing_tests():
    suite = ["test_cases.py::test_pass", "test_cases.py::test_optional"]
    reason = "optional hardware unavailable"
    report = {
        "collected": suite,
        "started": suite,
        "outcomes": {suite[0]: ["passed", ""], suite[1]: ["skipped", reason]},
    }
    result = rehearsal.account(suite, [report])
    assert (result["collected"], result["run"], result["passed"], result["skipped"]) == (2, 2, 1, 1)
    assert result["reasons"] == {reason: 1}
    assert not result["errors"]
    repeated = dict(report, started=[suite[0], suite[0]], outcomes={suite[0]: ["passed", ""]})
    errors = rehearsal.account(suite, [repeated])["errors"]
    assert any("started:" in error and all(item in error for item in suite) for error in errors)
    assert any("finished:" in error and suite[1] in error for error in errors)


def test_impact_follows_runtime_and_test_dependencies():
    before = {
        "reader": {"commit": "before", "bounds": {}},
        "writer": {"bounds": {"reader": ">=1"}},
        "umbrella": {"bounds": {}, "test_after": ["writer"]},
        "unrelated": {"bounds": {}},
    }
    after = dict(before, reader={"commit": "after", "bounds": {}})
    assert rehearsal.affected(before, after) == ["reader", "writer", "umbrella"]
    assert rehearsal.affected(after, after) == []


@pytest.fixture
def recorded():
    fixture = ROOT / "tests/data/published_resolutions.json"
    assert rehearsal.digest(fixture) == "66af60bd11518675b947675ec414d42c7f98cc4bce829bba598feb25586162ee"
    return json.loads(fixture.read_text())


def test_published_resolution_names_reader_and_simulator_holds(recorded):
    answer = recorded["held"]
    conflicts = {("dmipy", "dmipy-sim"): "\n".join(answer["forced_conflict"]["dmipy-sim"])}
    failures = rehearsal.audit_published(
        ["dmipy"], answer["latest"], {"dmipy": (answer["report"], "")}, conflicts
    )
    assert len(failures) == 2
    assert failures[0][:2] == ("dmipy", "dmipy-replay")
    assert "0.2.0 resolved, newest is 0.3.5" in failures[0][2]
    assert "dmipy 3.0.0 requires dmipy-replay<0.3,>=0.2" in failures[0][2]
    assert failures[1][:2] == ("dmipy", "dmipy-sim")
    assert "3.0.0 resolved, newest is 3.0.2" in failures[1][2]
    assert "dmipy-sim 3.0.2 depends on dmipy-replay<0.4 and >=0.3.5" in failures[1][2]


def test_published_resolution_accepts_current_versions(recorded):
    answer = recorded["current"]
    assert rehearsal.audit_published(["dmipy"], answer["latest"], {"dmipy": (answer["report"], "")}) == []


def test_published_resolution_fails_on_unresolvable_package(recorded):
    answer = recorded["unresolvable"]
    assert rehearsal.audit_published(
        ["example-package"], answer["latest"], {"example-package": ({}, answer["error"])}
    ) == [("example-package", "example-package", "install failed: " + answer["error"])]


def test_every_action_is_pinned_to_a_full_commit():
    """A commit of one character too many reads like a pin and GitHub refuses the whole workflow."""
    import re

    for path in (ROOT / ".github/workflows").glob("*.yml"):
        for line in path.read_text().splitlines():
            if match := re.search(r"uses:\s*\S+@([0-9a-f]{12,})", line):
                assert len(match[1]) == 40, f"{path.name}: {line.strip()}"


def test_the_manifest_states_every_package_whole():
    manifest = tomllib.loads((ROOT / "rehearsal.toml").read_text())["packages"]
    for name, row in manifest.items():
        assert len(row["commit"]) == 40 and row["version"] and row["lanes"], name


def test_tests_start_in_the_packages_own_import_mode():
    """Under importlib a test module cannot import its folder's conftest, as three packages' tests do."""
    assert "import-mode" not in (ROOT / "tools/rehearsal.py").read_text()
