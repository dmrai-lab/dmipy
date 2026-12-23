"""Build and verify a release manifest, or check the newest published releases."""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import tarfile
import tempfile
import time
import tomllib
import venv
from collections import Counter
from email.parser import BytesParser
from importlib.metadata import version
from pathlib import Path
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve()
ROOT = SCRIPT.parents[1]
MANIFEST = "rehearsal.toml"
CPU = {"JAX_PLATFORMS": "cpu"}
PIN = re.compile(r"[0-9a-f]{40}")


def run(*args, cwd=None, env=None, capture=False, check=True):
    return subprocess.run(
        [str(arg) for arg in args], cwd=cwd, env={**os.environ, **(env or {})},
        check=check, text=True, capture_output=capture,
    )


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def manifest(text=None):
    if text is None:
        text = (ROOT / MANIFEST).read_text(encoding="utf-8")
    return tomllib.loads(text)["packages"]


def affected(before, after):
    """Include changed rows and the reverse closure of runtime, extra and test requirements."""
    changed = {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}
    while True:
        dependents = {
            name for name, row in after.items()
            if changed.intersection(row["bounds"].keys() | set(row.get("test_after", [])))
        }
        if dependents <= changed:
            return [name for name in after if name in changed]
        changed.update(dependents)


def patch_project(path, name, row, packages):
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
    from packaging.version import Version

    text = path.read_text(encoding="utf-8")
    document = tomllib.loads(text)
    project = document["project"]
    if canonicalize_name(project["name"]) != name or "version" not in project:
        raise ValueError(f"{name}: expected matching project name and a static version in {path.name}")
    Version(row["version"])
    bounds = row["bounds"]
    patched = set()
    replacements = {}
    for requirements in [project.get("dependencies", []), *project.get("optional-dependencies", {}).values()]:
        for index, value in enumerate(requirements):
            req = Requirement(value)
            dep = canonicalize_name(req.name)
            if dep in packages and dep != name and dep not in bounds:
                raise ValueError(f"{name}: missing rehearsal bound for {dep}")
            if dep not in bounds:
                continue
            if req.url:
                raise ValueError(f"{name}: expected an index requirement for {dep}")
            extras = f"[{','.join(sorted(req.extras))}]" if req.extras else ""
            marker = f"; {req.marker}" if req.marker else ""
            candidate = Requirement(f"{req.name}{extras}{bounds[dep]}{marker}")
            if not candidate.specifier or Version(packages[dep]["version"]) not in candidate.specifier:
                raise ValueError(f"{name}: {candidate} excludes the candidate version of {dep}")
            requirements[index] = str(candidate)
            replacements[value] = str(candidate)
            patched.add(dep)
    if patched != bounds.keys():
        raise ValueError(f"{name}: bounds name absent requirements: {sorted(bounds.keys() - patched)}")
    project["version"] = row["version"]
    # Apply changes only to TOML version and dependency strings in the relevant tables.
    # Compare parsed documents before writing so unfamiliar formatting fails closed.
    quoted = r"""(?:"(?:[^"\\\n]|\\.)*"|'[^'\n]*')"""
    token = r"#[^\n]*|" + quoted
    table_header = re.compile(r"(?m)^[ \t]*\[+([^\]\n]+)\]+[ \t]*(?:#.*)?$")

    def replace_dependency(match):
        if match[0].startswith("#"):
            return match[0]
        value = tomllib.loads("value = " + match[0])["value"]
        return json.dumps(replacements[value], ensure_ascii=False) if value in replacements else match[0]

    tables = list(table_header.finditer(text))
    for index in reversed(range(len(tables))):
        table = tables[index]
        name_of_table = table[1].strip()
        if name_of_table not in {"project", "project.optional-dependencies"}:
            continue
        end = tables[index + 1].start() if index + 1 < len(tables) else len(text)
        body = text[table.end():end]
        if name_of_table == "project":
            body = re.sub(r"(?m)^([ \t]*version[ \t]*=[ \t]*)" + f"(?:{quoted})",
                          lambda match: match[1] + json.dumps(row["version"]), body, count=1)
            body = re.sub(r"(?m)^([ \t]*dependencies[ \t]*=[ \t]*\[)(.*?)(^\]|\][ \t]*(?:#.*)?$)",
                          lambda match: match[1] + re.sub(token, replace_dependency, match[2])
                          + match[3], body, count=1, flags=re.DOTALL)
        else:
            body = re.sub(token, replace_dependency, body)
        text = text[:table.end()] + body + text[end:]
    if tomllib.loads(text) != document:
        raise ValueError(f"{name}: could not stamp version and dependencies in {path.name}")
    path.write_text(text, encoding="utf-8")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def wheel_metadata(path):
    with ZipFile(path) as wheel:
        [metadata] = [entry for entry in wheel.namelist() if entry.endswith(".dist-info/METADATA")]
        return BytesParser().parsebytes(wheel.read(metadata))


def checkout(row, destination):
    pin = row["commit"]
    extra_refs = row.get("reference_commits", {})
    if not all(PIN.fullmatch(ref) for ref in [pin, *extra_refs.values()]):
        raise ValueError(f"{row['repository']}: supply a full source commit in {MANIFEST}")
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", row["repository"]):
        raise ValueError(f"Invalid GitHub repository: {row['repository']}")
    destination.mkdir(parents=True)
    run("git", "init", "-q", destination)
    refs = [f"{pin}:refs/rehearsal/candidate", *[f"{ref}:refs/rehearsal/{key}" for key, ref in extra_refs.items()]]
    remote = f"https://github.com/{row['repository']}.git"
    if os.environ.get("GITHUB_REPOSITORY") == row["repository"] and not extra_refs:
        local = run("git", "cat-file", "-e", f"{pin}^{{commit}}", cwd=ROOT, capture=True, check=False)
        if local.returncode == 0:
            remote = ROOT.as_uri()
    for attempt in range(3):
        result = run("git", "fetch", "--depth=2", remote, *refs, cwd=destination, capture=True, check=False)
        if result.returncode == 0:
            break
        print(result.stderr, file=sys.stderr)
        if any(reason in result.stderr.lower() for reason in ("not our ref", "couldn't find remote ref", "unadvertised object")):
            raise ValueError(f"{row['repository']}: missing Git commit in {', '.join([pin, *extra_refs.values()])}")
        if attempt == 2:
            raise ValueError(f"{row['repository']}: fetch failed for {pin} after three attempts")
        time.sleep(2 ** attempt)
    run("git", "checkout", "-q", "--detach", pin, cwd=destination)
    if run("git", "rev-parse", "HEAD", cwd=destination, capture=True).stdout.strip() != pin:
        raise ValueError(f"Checkout does not match {pin}")


def stage_driver(out):
    driver = out / "driver"
    (driver / "tools").mkdir(parents=True, exist_ok=True)
    for file in ("tools/rehearsal.py", "tools/run_snippets.py", MANIFEST):
        shutil.copyfile(ROOT / file, driver / file)
    shutil.copytree(ROOT / "docs", driver / "docs", dirs_exist_ok=True)


def build(out, packages):
    from packaging.utils import canonicalize_name
    from packaging.version import Version

    out.mkdir(parents=True, exist_ok=True)
    records = {}
    for name, row in packages.items():
        try:
            with tempfile.TemporaryDirectory() as work:
                source = Path(work) / name
                checkout(row, source)
                archive = out / f"{name}.tar.gz"
                with tarfile.open(archive, "w:gz") as tar:
                    tar.add(source, arcname=name)
                patch_project(source / "pyproject.toml", name, row, packages)
                run(sys.executable, "-m", "build", "--wheel", "--no-isolation", "--outdir", work, cwd=source)
                [wheel] = Path(work).glob("*.whl")
                metadata = wheel_metadata(wheel)
                if (canonicalize_name(metadata["Name"]), Version(metadata["Version"])) != (
                    name, Version(row["version"])
                ):
                    raise ValueError(f"{wheel.name}: built metadata disagrees with {MANIFEST}")
                destination = out / wheel.name
                destination.write_bytes(wheel.read_bytes())
                records[name] = {"file": wheel.name, "sha256": digest(destination)}
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
            print(f"{name}: {error}", file=sys.stderr)
            records[name] = {"error": str(error)}
        save(out / "wheels.json", records)
    (out / "SHA256SUMS").write_text(
        "".join(f"{r['sha256']}  {r['file']}\n" for r in records.values() if "file" in r),
        encoding="utf-8",
    )
    if any("error" in record for record in records.values()):
        return 1
    pool = out / "index"
    pool.mkdir(exist_ok=True)
    wheels = wheel_set(out, packages)
    requirements = {"packaging", "pytest", "ipykernel", "nbclient", "matplotlib", "jaxopt"}
    for row in packages.values():
        requirements.update(row.get("test_requirements", []))
    targets = [
        f"{name}[{','.join(wheel_metadata(wheel).get_all('Provides-Extra', []))}] @ {wheel.as_uri()}"
        if wheel_metadata(wheel).get_all("Provides-Extra") else str(wheel)
        for name, wheel in wheels.items()
    ]
    if any(row.get("torch_cpu") for row in packages.values()):
        run(sys.executable, "-m", "pip", "--retries", "2", "wheel", "--no-deps", "--wheel-dir", pool,
            "--index-url", "https://download.pytorch.org/whl/cpu", "torch")
        requirements.update(str(wheel) for wheel in pool.glob("torch-*.whl"))
    run(sys.executable, "-m", "pip", "--retries", "2", "wheel", "--wheel-dir", pool, *targets, *sorted(requirements))
    return 0


def wheel_set(folder, packages):
    from packaging.utils import canonicalize_name
    from packaging.version import Version

    records = load(folder / "wheels.json")
    result = {}
    for name, row in packages.items():
        record = records[name]
        if "error" in record:
            raise ValueError(f"{name}: {record['error']}")
        wheel = folder / record["file"]
        if digest(wheel) != record["sha256"]:
            raise ValueError(f"{name}: wheel SHA256 mismatch")
        metadata = wheel_metadata(wheel)
        if canonicalize_name(metadata["Name"]) != name or Version(metadata["Version"]) != Version(row["version"]):
            raise ValueError(f"{name}: unexpected wheel name or version")
        result[name] = wheel.resolve()
    return result


def require_site_package(module, roots):
    filename = getattr(module, "__file__", None)
    if filename is None or not any(Path(filename).resolve().is_relative_to(root) for root in roots):
        raise ValueError(f"{module.__name__} resolved to {filename}, outside site-packages")


def installed(packages, root=None, tests_from=None):
    from importlib.metadata import PackageNotFoundError

    roots = {Path(sysconfig.get_path(key)).resolve() for key in ("purelib", "platlib")}
    for name, row in packages.items():
        try:
            found = version(name)
        except PackageNotFoundError:
            if root is None or root == name:
                raise
            continue
        if found != row["version"]:
            raise ValueError(f"{name}: installed {found}, expected {row['version']}")
        module = row["import"]
        if module:
            require_site_package(importlib.import_module(module), roots)
            for imported, value in list(sys.modules.items()):
                if imported.startswith(module + ".") and value is not None:
                    file = getattr(value, "__file__", None)
                    if tests_from and "tests" in imported.split(".") and (
                        file is None or Path(file).is_relative_to(tests_from)
                    ):
                        continue
                    require_site_package(value, roots)


def new_python(directory):
    venv.EnvBuilder(with_pip=True).create(directory)
    return directory / "bin/python"


def pin_checkout_imports(python, source, modules):
    """Keep package imports on wheels even when a test adds its checkout to a child's sys.path."""
    location = run(python, "-c", "import sysconfig; print(sysconfig.get_path('purelib'))", capture=True)
    site = Path(location.stdout.strip())
    code = f"""\
import sys
import sysconfig
from importlib.machinery import PathFinder
from pathlib import Path

source = Path({str(source.resolve())!r})
modules = {sorted(modules)!r}
sites = sorted({{sysconfig.get_path(key) for key in ("purelib", "platlib")}})

class WheelPackageFinder:
    def find_spec(self, name, path=None, target=None):
        if name not in modules:
            return None
        spec = PathFinder.find_spec(name, path, target)
        if spec and spec.origin and Path(spec.origin).resolve().is_relative_to(source):
            wheel = PathFinder.find_spec(name, sites, target)
            if wheel is None:
                raise ModuleNotFoundError(f"{{name}} is only present in the test checkout")
            return wheel
        return None

sys.meta_path.insert(0, WheelPackageFinder())
"""
    (site / "_rehearsal_imports.py").write_text(code, encoding="utf-8")
    (site / "_rehearsal_imports.pth").write_text("import _rehearsal_imports\n", encoding="utf-8")


def install(python, wheels, extras, requirements=(), env=None, root=None):
    folder = next(iter(wheels.values())).parent
    targets = [
        f"{name}{extras[name]} @ {wheel.as_uri()}" if name in extras else str(wheel)
        for name, wheel in wheels.items() if root is None or root == name
    ]
    run(python, "-m", "pip", "install", "--no-index", "--find-links", folder / "index", "--find-links", folder,
        *targets, *requirements, env=env)
    run(python, "-m", "pip", "check", env=env)
    run(python, "-I", SCRIPT, "_installed", *([root] if root else []), env=env)


def smoke(name, wheels, out):
    extras = wheel_metadata(wheels[name]).get_all("Provides-Extra", [])
    results = {}
    for extra in [None, *extras]:
        label = f"{name}[{extra}]" if extra else f"{name} (plain)"
        try:
            with tempfile.TemporaryDirectory() as work:
                install(new_python(Path(work) / "venv"), wheels,
                        {name: f"[{extra}]"} if extra else {}, env=CPU, root=name)
            results[label] = "passed"
        except subprocess.CalledProcessError as error:
            print(f"{label}: {error}", file=sys.stderr)
            results[label] = "failed"
        save(out, results)
    return int("failed" in results.values())


class TestReport:
    def __init__(self):
        self.collected = []
        self.started = []
        self.outcomes = {}
        self.collection_skips = {}

    def pytest_collection_finish(self, session):
        self.collected = [item.nodeid for item in session.items]

    def pytest_collectreport(self, report):
        if report.skipped:
            self.collection_skips[report.nodeid] = report.longrepr[2]

    def pytest_runtest_logstart(self, nodeid, location):
        self.started.append(nodeid)

    def pytest_runtest_logreport(self, report):
        if report.failed:
            self.outcomes[report.nodeid] = ["failed", ""]
        elif report.nodeid in self.outcomes and self.outcomes[report.nodeid][0] == "failed":
            return
        elif report.skipped:
            reason = report.longrepr[2] if isinstance(report.longrepr, tuple) else report.longrepr
            self.outcomes[report.nodeid] = ["skipped", str(reason)]
        elif report.when == "call":
            self.outcomes[report.nodeid] = ["passed", ""]


def pytest_child(args, packages):
    import pytest

    # Tests can import their helpers from the checkout. The installed distributions take precedence.
    installed(packages)
    sys.path.append(str(Path.cwd()))
    report = TestReport()
    result = pytest.main(["--durations=25", "--durations-min=1.0", *args.flags], plugins=[report])
    save(args.out, vars(report))
    installed(packages, tests_from=Path.cwd())
    return result


def account(collected, reports):
    expected = Counter(collected)
    selected = Counter()
    started = Counter()
    finished = Counter()
    totals = Counter()
    reasons = Counter()
    for report in reports:
        selected.update(report["collected"])
        started.update(report["started"])
        finished.update(report["outcomes"].keys())
        for outcome, reason in report["outcomes"].values():
            totals[outcome] += 1
            if outcome == "skipped":
                reasons[reason] += 1
    errors = []
    if not expected or any(n != 1 for n in expected.values()):
        errors.append("Full collection is empty or contains duplicate test IDs")
    for label, observed in (("selected", selected), ("started", started), ("finished", finished)):
        if expected != observed:
            errors.append(f"{label}: missing {dict(expected - observed)}, extra {dict(observed - expected)}")
    return {"collected": len(collected), "run": started.total(), "passed": totals["passed"],
                "failed": totals["failed"], "skipped": totals["skipped"], "reasons": dict(reasons), "errors": errors}


def selections(python, source, row):
    for lane in row["lanes"]:
        if "groups" not in lane:
            yield lane["name"], lane["args"], lane
            continue
        grouper = lane["group_script"]
        size = lane["groups"]
        run(python, grouper, size, "--check", cwd=source)
        for group in range(size):
            files = run(python, grouper, size, group, cwd=source, capture=True).stdout.splitlines()
            if not files or any(not (source / file).is_file() for file in files):
                raise ValueError(f"{grouper}: invalid files for group {group}")
            yield f"{lane['name']}-{group}", [*files, *lane["args"]], lane


def exercise(name, row, wheels, out, gpu_runner=False):
    if not row.get("lanes"):
        raise ValueError(f"{name}: supply the source CI test selections in {MANIFEST}")
    if gpu_runner and os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise ValueError("The GPU tier requires a GitHub-hosted runner")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        source = Path(work) / name
        archive = next(iter(wheels.values())).parent / f"{name}.tar.gz"
        with tarfile.open(archive) as tar:
            tar.extractall(work, filter="data")
        if run("git", "rev-parse", "HEAD", cwd=source, capture=True).stdout.strip() != row["commit"]:
            raise ValueError(f"{name}: test checkout does not match the wheel commit")
        (Path(work) / "pytest").mkdir()
        python = new_python(Path(work) / "venv")
        tracked = run("git", "ls-files", "-z", "--", "*.ipynb", cwd=source, capture=True).stdout.split("\0")
        notebooks = [path for path in tracked if path]
        requirements = [*row.get("test_requirements", []), "pytest"]
        if notebooks:
            requirements.extend(["ipykernel", "nbclient"])
        install(python, wheels, row.get("test_extras", {}), requirements, env=CPU)
        pin_checkout_imports(python, source, [package["import"] for package in manifest().values() if package["import"]])
        suite = []
        index = next(iter(wheels.values())).parent / "index"
        offline = {"PIP_NO_INDEX": "1", "PIP_FIND_LINKS": str(index)}

        # The import mode stays the package's own, as in its CI: a test module may import its folder's conftest. That the
        # packages themselves come from the wheels is the business of pin_checkout_imports, not of the mode.
        def pytest_run(label, flags, env=CPU):
            result = out / f"{label}.json"
            executed = run(python, "-I", SCRIPT, "_pytest", result, "--",
                           "-q", "-rs", "-p", "no:cacheprovider",
                           "--basetemp", Path(work) / "pytest" / label, *flags,
                           cwd=source, env={**env, **offline}, check=False)
            if executed.returncode:
                suite.append(f"{label}: pytest exited {executed.returncode}")
            if not result.is_file():
                suite.append(f"{label}: result missing")
                return None
            report = load(result)
            if report["collection_skips"]:
                suite.append(f"{label}: tests hidden by collection skips: {report['collection_skips']}")
            return report

        collection = pytest_run("collection", ["--collect-only", *row["test_paths"]])
        reports = []
        for label, flags, lane in selections(python, source, row):
            env = {**CPU, **lane.get("env", {})}
            if lane.get("reference"):
                base = Path(work) / "baseline"
                run("git", "worktree", "add", "--detach", base, f"refs/rehearsal/{lane['reference']}", cwd=source)
                for file in ("tools/record_recorded_bits.py", "tests/recorded_bits.py"):
                    shutil.copyfile(source / file, base / file)
                canary = run(python, "-c", "from tests.recorded_bits import canary; print(canary())",
                             cwd=source, env=env, capture=True).stdout.strip()
                baseline = out / "fixed-step-baseline.json"
                baseline.write_text(run(python, "tools/record_recorded_bits.py", "--json",
                                        "--fixed-step-default", canary, cwd=base, env=env, capture=True).stdout,
                                    encoding="utf-8")
                env["DMIPY_SIM_FIXED_STEP_BASELINE"] = str(baseline)
            if lane.get("gpu"):
                if not gpu_runner:
                    suite.append(f"{label}: missing GitHub-hosted GPU runner")
                    continue
                env["JAX_PLATFORMS"] = "cuda"
                install(python, wheels, {name: "[cuda12]"}, env=env)
            report = pytest_run(label, flags, env)
            if report is not None:
                reports.append(report)
                if lane.get("require_pass") and any(outcome != "passed" for outcome, _ in report["outcomes"].values()):
                    suite.append(f"{label}: all selected tests must pass")
        totals = account(collection["collected"] if collection else [], reports)
        totals["errors"].extend(suite)
        print(f"{name}: collected {totals['collected']}, run {totals['run']}, "
              f"passed {totals['passed']}, skipped {totals['skipped']}")
        for error in totals["errors"]:
            print(f"{name}: {error}", file=sys.stderr)
        save(out / "totals.json", totals)
        notebook_results = run_notebooks(python, source, notebooks, row.get("notebook_skips", {}), out, offline)
        return int(bool(totals["errors"] or totals["failed"] or "failed" in notebook_results.values()))


def run_notebooks(python, source, notebooks, skips, out, offline):
    results = {}
    if skips.keys() - set(notebooks):
        raise ValueError(f"Unknown notebook names in {MANIFEST}: {sorted(skips.keys() - set(notebooks))}")
    if notebooks:
        run(python, "-m", "ipykernel", "install", "--sys-prefix", "--name", "rehearsal", env=CPU)
    for path in notebooks:
        if path in skips:
            results[path] = f"skipped: {skips[path]}"
        else:
            result = run(python, "-I", SCRIPT, "_notebook", source / path, cwd=source,
                         env={**CPU, **offline}, check=False)
            results[path] = "failed" if result.returncode else "passed"
        print(f"{path}: {results[path]}")
        save(out / "notebooks.json", results)
    save(out / "notebooks.json", results)
    return results


def notebook_child(path):
    import nbformat
    from nbclient import NotebookClient

    guard = f"""
import runpy as _rehearsal_runpy
_rehearsal = _rehearsal_runpy.run_path({str(SCRIPT)!r})
_rehearsal["installed"](_rehearsal["manifest"]())
"""
    notebook = nbformat.read(path, as_version=4)
    # Keep the notebook's working directory for its data, while resolving package imports from the venv.
    bootstrap = """
import sys as _rehearsal_sys
from pathlib import Path as _RehearsalPath
_rehearsal_cwd = _RehearsalPath.cwd()
_rehearsal_sys.path[:] = [p for p in _rehearsal_sys.path if _RehearsalPath(p).resolve() != _rehearsal_cwd]
_rehearsal_sys.path.append(str(_rehearsal_cwd))
"""
    notebook.cells.insert(0, nbformat.v4.new_code_cell(bootstrap + guard))
    notebook.cells.append(nbformat.v4.new_code_cell(guard))
    NotebookClient(notebook, timeout=900, kernel_name="rehearsal",
                   resources={"metadata": {"path": str(path.parent)}}).execute()


def documentation(wheels, report):
    with tempfile.TemporaryDirectory() as work:
        temp = Path(work)
        python = new_python(temp / "venv")
        install(python, wheels, {}, ["matplotlib", "jaxopt"], env=CPU)
        shutil.copytree(ROOT / "docs", temp / "docs")
        checker = temp / "tools/run_snippets.py"
        checker.parent.mkdir()
        shutil.copyfile(ROOT / "tools/run_snippets.py", checker)
        result = run(python, "-I", checker, "--report", report, cwd=temp, env=CPU, check=False)
        if not report.is_file() or not load(report):
            raise ValueError("Documentation checker did not account for any code blocks")
        return result.returncode


def blockers(report, root, target, newest):
    """Find active installed requirements that exclude the newest version of target."""
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    installed_rows = {canonicalize_name(row["metadata"]["name"]): row["metadata"] for row in report["install"]}
    active = {root: set()}
    found = set()
    while True:
        changed = False
        for owner, extras in list(active.items()):
            metadata = installed_rows[owner]
            for requirement in metadata.get("requires_dist", []):
                req = Requirement(requirement)
                if req.marker and not any(req.marker.evaluate({"extra": extra}) for extra in {"", *extras}):
                    continue
                dep = canonicalize_name(req.name)
                if dep == target and not req.specifier.contains(newest, prereleases=True):
                    found.add(f"{owner} {metadata['version']} requires {req}")
                if dep in installed_rows and (dep not in active or req.extras - active[dep]):
                    active.setdefault(dep, set()).update(req.extras)
                    changed = True
        if not changed:
            return sorted(found)


def audit_published(names, latest, resolutions, conflicts=None):
    from packaging.utils import canonicalize_name
    from packaging.version import Version

    failures = []
    for name in names:
        report, error = resolutions[name]
        if name not in latest:
            failures.append((name, name, "no newest release returned by the published index"))
        if error:
            failures.append((name, name, f"install failed: {error}"))
            continue
        installed_versions = {
            canonicalize_name(row["metadata"]["name"]): row["metadata"]["version"] for row in report["install"]
        }
        if name not in installed_versions:
            failures.append((name, name, "install report omitted the requested package"))
        for dep in sorted(installed_versions.keys() & latest.keys()):
            selected = installed_versions[dep]
            newest = latest[dep]
            if Version(selected) != Version(newest):
                restrictions = blockers(report, name, dep, newest)
                conflict = (conflicts or {}).get((name, dep))
                detail = "; ".join(restrictions) or conflict or "resolver did not select the newest release"
                failures.append((name, dep, f"{selected} resolved, newest is {newest}. {detail}"))
    return failures


def published(packages, output):
    from urllib.error import HTTPError
    from urllib.request import urlopen

    latest = {}
    resolutions = {}
    conflicts = {}
    errors = []
    for name in packages:
        for attempt in range(3):
            try:
                with urlopen(f"https://pypi.org/pypi/{name}/json", timeout=30) as response:
                    # PyPI's latest release is independent of this runner's Python and platform.
                    latest[name] = json.load(response)["info"]["version"]
                break
            except (OSError, ValueError, KeyError) as error:
                if attempt == 2 or (isinstance(error, HTTPError) and error.code == 404):
                    errors.append((name, name, f"index query failed: {error}"))
                    break
                time.sleep(2 ** attempt)
    for name in packages:
        with tempfile.TemporaryDirectory() as work:
            directory = Path(work)
            python = new_python(directory / "venv")
            report = directory / "install.json"
            command = [python, "-m", "pip", "--isolated", "--retries", "2",
                       "install", "--index-url", "https://pypi.org/simple"]
            result = run(*command, "--report", report, name, capture=True, check=False)
            if result.returncode:
                resolutions[name] = ({}, result.stdout + result.stderr)
            else:
                resolutions[name] = (load(report), "")
                check = run(python, "-m", "pip", "check", capture=True, check=False)
                if check.returncode:
                    errors.append((name, name, f"pip check failed: {check.stdout}{check.stderr}"))
                for root, dep, detail in audit_published([name], latest, resolutions):
                    if dep not in latest or "resolver did not select" not in detail:
                        continue
                    probe = run(*command, "--dry-run", "--ignore-installed", root, f"{dep}=={latest[dep]}",
                                capture=True, check=False)
                    if probe.returncode:
                        conflicts[root, dep] = probe.stdout + probe.stderr
    failures = audit_published(packages, latest, resolutions, conflicts) + errors
    lines = ["## Published release resolution", "", "| Install | Package | Result |", "| --- | --- | --- |"]
    lines.extend(f"| {name} | {name} | newest {latest[name]} |" for name in packages
                 if all(row[0] != name for row in failures))
    lines.extend(f"| {root} | {dep} | {cell(detail)} |" for root, dep, detail in failures)
    write_summary(output, lines)
    return int(bool(failures))


def cell(value):
    return str(value).replace("|", "&#124;").replace("\n", "<br>")


def write_summary(path, lines):
    text = "\n".join(lines)
    print(text)
    if path:
        with path.open("a", encoding="utf-8") as summary:
            print(text, file=summary)


def summary(artifacts, packages, output, job_status):
    builds = artifacts / "rehearsal-wheels/wheels.json"
    records = load(builds) if builds.is_file() else {}
    selection = artifacts / "rehearsal-wheels/selection.json"
    selected = load(selection) if selection.is_file() else list(packages)
    docs = artifacts / "rehearsal-docs/blocks.json"
    blocks = load(docs) if docs.is_file() else []
    block_counts = Counter(block["outcome"] for block in blocks)
    errors = [f"{job}: {entry['result']}" for job, entry in job_status.items() if entry["result"] != "success"
              and (job != "tests" or selected or entry["result"] != "skipped")]
    if not blocks:
        errors.append("Documentation block report missing")
    if block_counts["failed"]:
        errors.append("Documentation blocks failed")
    detail = [f"{block['name']}: {block['outcome']} — {block['detail']}"
              for block in blocks if block["outcome"] != "passed"]
    lines = ["## Joint release rehearsal", "", "Affected packages: " + (", ".join(selected) or "(none)"), "",
             "| Package | Commit | Wheel SHA256 | Collected | Run / Passed / Skipped | Notebooks | Blocks |",
             "| --- | --- | --- | ---: | --- | --- | --- |"]
    for name, row in packages.items():
        record = records.get(name, {})
        wheel = record.get("sha256", "missing")
        if "sha256" not in record:
            errors.append(f"{name}: {record.get('error', 'wheel report missing')}")
        tests = "unaffected"
        collected = "—"
        notebooks = "unaffected"
        if name in selected:
            report = artifacts / f"rehearsal-{name}"
            totals = report / "tests/totals.json"
            smoke_file = report / "install.json"
            notebook_file = report / "tests/notebooks.json"
            if totals.is_file():
                counts = load(totals)
                collected = counts["collected"]
                tests = f"{counts['run']} / {counts['passed']} / {counts['skipped']}"
                if counts["failed"]:
                    errors.append(f"{name}: {counts['failed']} tests failed")
                tests += "".join(f"<br>{count} × {cell(reason)}" for reason, count in sorted(counts["reasons"].items()))
                errors.extend(f"{name}: {message}" for message in counts["errors"])
            else:
                tests = "missing"
                errors.append(f"{name}: test report missing")
            if notebook_file.is_file():
                results = load(notebook_file)
                counts = Counter(outcome.split(":")[0] for outcome in results.values())
                notebooks = outcomes(counts)
                detail.extend(f"{name} {path}: {outcome}" for path, outcome in results.items() if outcome != "passed")
                if counts["failed"]:
                    errors.append(f"{name}: notebook execution failed")
            else:
                notebooks = "missing"
                errors.append(f"{name}: notebook report missing")
            if not smoke_file.is_file() or not load(smoke_file) or "failed" in load(smoke_file).values():
                errors.append(f"{name}: plain or extras install check failed or missing")
        doc_result = (outcomes(block_counts) if blocks else "missing") if name == "dmipy" else "—"
        lines.append(f"| {name} {row['version']} | {row['commit'] or '(missing)'} | {wheel} | "
                     f"{collected} | {tests} | {notebooks} | {doc_result} |")
    lines.extend(["", *[f"- {cell(error)}" for error in errors], *[f"- {cell(item)}" for item in detail]])
    write_summary(output, lines)
    return int(bool(errors))


def outcomes(counts):
    return f"{counts['passed']} passed, {counts['skipped']} skipped, {counts['failed']} failed"


def plan(packages, out, baseline, github_output):
    stage_driver(out.parent)
    selected = list(packages)
    if baseline and baseline != "0" * 40:
        if not PIN.fullmatch(baseline):
            raise ValueError("The comparison revision must be a full Git commit")
        old = run("git", "show", f"{baseline}:{MANIFEST}", cwd=ROOT, capture=True, check=False)
        machinery = run(
            "git", "diff", "--quiet", baseline, "HEAD", "--",
            "tools/rehearsal.py", ".github/workflows/rehearsal.yml",
            cwd=ROOT, check=False,
        )
        if old.returncode == machinery.returncode == 0:
            selected = affected(manifest(old.stdout), packages)
    save(out, selected)
    with github_output.open("a", encoding="utf-8") as output:
        print(f"packages={json.dumps(selected, separators=(',', ':'))}", file=output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("build", "docs", "summary", "newest", "plan", "smoke", "test", "_pytest", "_notebook", "_installed"):
        command = commands.add_parser(name)
        if name in {"build", "plan", "docs", "smoke", "test", "_pytest"}:
            command.add_argument("out", type=lambda path: Path(path).resolve())
        if name in {"docs", "smoke", "test"}:
            command.add_argument("wheels", type=Path)
        if name in {"smoke", "test"}:
            command.add_argument("package")
        if name == "test":
            command.add_argument("--gpu-runner", action="store_true")
        if name == "summary":
            command.add_argument("artifacts", type=Path)
        if name == "plan":
            command.add_argument("baseline")
            command.add_argument("github_output", type=Path)
        if name == "_pytest":
            command.add_argument("flags", nargs=argparse.REMAINDER)
        if name == "_notebook":
            command.add_argument("notebook", type=Path)
        if name == "_installed":
            command.add_argument("root", nargs="?")
    args = parser.parse_args()
    packages = manifest()
    if args.command == "_installed":
        installed(packages, args.root)
        return 0
    if args.command == "_pytest":
        return pytest_child(args, packages)
    if args.command == "_notebook":
        notebook_child(args.notebook)
        return 0
    if args.command == "plan":
        plan(packages, args.out, args.baseline, args.github_output)
        return 0
    if args.command == "build":
        return build(args.out, packages)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    output = Path(summary_path) if summary_path else None
    if args.command == "newest":
        return published(packages, output)
    if args.command == "summary":
        return summary(args.artifacts, packages, output, json.loads(os.environ["REHEARSAL_JOBS"]))
    wheels = wheel_set(args.wheels, packages)
    if args.command == "docs":
        return documentation(wheels, args.out)
    if args.command == "smoke":
        return smoke(args.package, wheels, args.out)
    return exercise(args.package, packages[args.package], wheels, args.out, args.gpu_runner)


if __name__ == "__main__":
    sys.exit(main())
