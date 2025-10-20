#!/usr/bin/env python3
import click
import platform
import json
import sys
import yaml

from enum import StrEnum, auto
from pathlib import Path
from typing import Any, TextIO
from typing_extensions import TypedDict

REPOS_FILE = "repos.yml"
REPOS_FILE_KEY = "base_distros"

PLAN_JOB_NAME = "generate_build_jobs"
BUILD_JOBS_EXTEND_BASE = ".build"
COLLECTION_JOB_NAME = "deploy_packages"

BUILD_ARCH_VARIABLE = "BUILDARCH"
PARENT_PIPELINE_ID_VARIABLE = "BUILD_PARENT_PIPELINE_ID"

STAGE_BUILD_NATIVE = "build_native"
STAGE_BUILD_FOREIGN = "build_foreign"
STAGE_BUILD_COMBINE_RESULTS = "collect_builds"

INCLUDE_FILE = "/.gitlab/build_jobs.gitlab.yml"

CI_JOB_KEYS: list[str] = [
    # "stage",  # stage is actually inherited
    "extends",
    "dependencies",
    "needs",
    "script",
    "before_script",
    "parallel",
    "tags",
    "variables",
]

ARCHES: list[str] = []

GENERATION_JOB_DEPENDENCY = {
    "pipeline": f"${PARENT_PIPELINE_ID_VARIABLE}",
    "job": PLAN_JOB_NAME,
}


def dump_yaml(o: Any, indent: int = 2) -> str:
    return yaml.safe_dump(
        o,
        indent=indent,
        sort_keys=False,
    )


def log(
    msg: str,
    color: str | dict[str, str | bool | int | None] | None = None,
    bold: bool | None = None,
    enable_colors: bool | None = None,
    file=sys.stderr,
    **kwargs,
):
    if color or (bold is not None):
        style: dict[str, str | int | None] = {}
        color if isinstance(color, dict) else {}
        if isinstance(color, dict):
            style = color
            color = style.get("fg") or None  # type: ignore[assignment]
        else:
            style["fg"] = color or None
        if bold is not None:
            assert bold not in style
            style["bold"] = bold
        txt = click.style(msg, **style)  # type: ignore[arg-type]
    else:
        txt = msg
    click.echo(txt, file=file, color=enable_colors, **kwargs)


def load_arches(
    repos_file: str = REPOS_FILE,
    quiet: bool = False,
) -> list[str]:
    global ARCHES

    def raise_on_content_type(
        what: str,
        data: Any,
        expected: str = "a dictionary",
    ) -> None:
        raise Exception(
            f"{repos_file!r} has wrong {what}: got {data if isinstance(data, str) else type(data).__name__}, expected {expected}".lstrip()
        )

    if not Path(repos_file).is_file():
        raise Exception(f"Can't read {repos_file!r}: file does not exist")
    try:
        with open(repos_file) as fd:
            data = yaml.safe_load(fd)
    except Exception as ex:
        raise Exception(f"Failed reading {repos_file!r}: {ex}") from ex
    if not isinstance(data, dict):
        raise_on_content_type("content type", type(data).__name__)
    if REPOS_FILE_KEY not in data:
        raise_on_content_type(
            f"structure: missing key {REPOS_FILE_KEY}",
            data="missing",
        )
    if not isinstance((distro_dict := data.get(REPOS_FILE_KEY)), dict):
        raise_on_content_type(
            f"content type for {REPOS_FILE_KEY}",
            type(distro_dict).__name__,
        )
    if not distro_dict:
        raise_on_content_type(
            f"structure: {REPOS_FILE_KEY!r} dict is empty",
            "empty dict",
            "dict with architectures as keys",
        )
    ARCHES = sorted(distro_dict.keys())
    if not quiet:
        msg = (
            "Loaded architecture list:\n"
            + ("\n".join(f"  - {arch}" for arch in ARCHES))
            + "\n"
        )
        log(msg, color="green")
    return ARCHES


def get_native_arch():
    return platform.machine()


class PlanPkg(TypedDict):
    name: str
    path: str
    arch: str


class PlanLevel(TypedDict):
    level: int
    pkgs: list[PlanPkg]


class ArchitecturePlan(TypedDict):
    arch: str
    levels: list[PlanLevel]


class CiJob(TypedDict):
    name: str
    stage: str
    extends: str | None
    arch: str
    dependencies: list[str] | None
    variables: dict[str, str] | None
    needs: list[str] | list[dict[str, str]] | None


def get_arch_plan(
    file_path: str,
) -> ArchitecturePlan:
    try:
        with open(file_path) as fd:
            data = json.load(fd)
        if not isinstance(data, (dict, type(None))):
            raise Exception(
                f"Data has wrong data type: {type(data).__name__}, expected list"
            )
        if not data:
            raise Exception("File is empty")
        assert data
        assert isinstance(data, dict)
        plan: ArchitecturePlan = data  # type: ignore[assignment]
        levels: list[PlanLevel] | None = data.get("levels")
        if "arch" not in plan:
            raise Exception("Build Plan lacks 'arch' field")
        arch = plan["arch"]
        if not arch:
            raise Exception(f"Build Plan's architecture is empty: {arch!r}")
        if arch not in ARCHES:
            raise Exception(
                f"Build Plan has unknown architecture {arch!r}.\n"
                f"Known architectures: {ARCHES}"
            )
        if not isinstance(levels, list):
            raise Exception(
                f"Incorrect data type for key 'levels': expected list, got {type(levels).__name__}"
            )
        for level in levels:
            for pkg in level["pkgs"]:
                if (pkg_arch := pkg["arch"]) not in ("any", arch):
                    if pkg_arch not in ARCHES:
                        raise Exception(
                            f"Package {pkg['path']!r} has unknown arch: {pkg_arch!r}"
                        )
    except Exception as ex:
        raise click.Abort(
            f"Failed to load Build Plan from {file_path!r}:\n{ex}"
        ) from ex
    return ArchitecturePlan(
        arch=arch,
        levels=levels,
    )


def get_job(
    arch: str,
    stage: str,
    dependencies: list[str] | None = None,
    needs: list[str | dict[str, str]] | None = None,
    extends: str | None = None,
    variables: dict[str, str] | None = None,
) -> CiJob:
    return CiJob(
        name=f"build_{arch}",
        extends=extends,
        arch=arch,
        stage=stage,
        needs=needs,
        dependencies=dependencies,
        variables=variables,
    )


def get_native_job(
    native_arch: str,
    dependencies: list[str] | None = None,
    needs: list[str | dict[str, str]] = [GENERATION_JOB_DEPENDENCY],
) -> CiJob:
    return get_job(
        arch=native_arch,
        dependencies=dependencies,
        needs=needs,
        stage=STAGE_BUILD_NATIVE,
        extends=f"{BUILD_JOBS_EXTEND_BASE}_native",
        variables={BUILD_ARCH_VARIABLE: native_arch},
    )


def get_foreign_job(arch: str, native_job: CiJob | None) -> CiJob:
    return get_job(
        arch=arch,
        stage=STAGE_BUILD_FOREIGN,
        dependencies=[native_job["name"]] if native_job else None,
        needs=[native_job["name"] if native_job else GENERATION_JOB_DEPENDENCY],
        extends=f"{BUILD_JOBS_EXTEND_BASE}_foreign",
        variables={BUILD_ARCH_VARIABLE: arch},
    )


def render_build_job(job: CiJob, indent: int = 2, allow_none: bool = False) -> str:
    job_name = job["name"]
    job_data: dict[str, str | list[str] | None] = {
        k: v  # type: ignore[misc]
        for k, v in job.items()
        if k in CI_JOB_KEYS and (v is not None or allow_none)
    }
    return yaml.safe_dump({job_name: job_data}, indent=indent, sort_keys=False)


NATIVE_ARCH = get_native_arch()


def yaml_dump(
    o,
    sort_keys: bool = False,
    **kwargs,
) -> str:
    return yaml.safe_dump(o, sort_keys=sort_keys, **kwargs)


@click.group()
def cli():
    pass


class OutputFormat(StrEnum):
    JSON = auto()
    LINES = auto()


@cli.command("arches")
@click.argument(
    "output_format",
    type=click.Choice(list(OutputFormat)),
    default=OutputFormat.LINES,
)
def cmd_arches(output_format: OutputFormat = OutputFormat.LINES):
    """
    List known architectures (based on available base distros)
    """
    output_format = OutputFormat(output_format)
    arches = load_arches(quiet=sys.stdout.isatty())
    match output_format:
        case OutputFormat.JSON:
            s = json.dumps(arches)
        case OutputFormat.LINES:
            s = "\n".join(arches)
        case _:
            raise Exception(f"Unknown output format {output_format!r}")
    click.echo(
        click.style(
            s,
            fg="blue",
            bold=True,
        )
    )


@cli.command("gen_ci_build_jobs")
@click.argument("plan_files", required=True, nargs=-1)
@click.option(
    "-o",
    "--output-file",
    required=False,
    type=click.File(mode="w"),
    help="Write output to file instead of stdout",
)
@click.option(
    "--native-arch",
    default=NATIVE_ARCH,
    help="override the architecture that the runner considers native",
)
@click.option("-n", "--no-print", is_flag=True, help="Don't print generated file")
@click.option("--repos-file", required=False, default=REPOS_FILE)
@click.option(
    "--include-stages",
    is_flag=True,
    default=False,
    help="Output a definition of stages",
)
def cmd_dump_jobs(
    plan_files: list[str],
    output_file: TextIO | None = None,
    repos_file: str = REPOS_FILE,
    native_arch: str = NATIVE_ARCH,
    no_print: bool = False,
    include_stages: bool = False,
):
    """
    Generate a number of Gitlab CI Jobs from a number of buildplan files.

    You can generate these plan files with `kupferbootstrap packages plan`
    """
    assert plan_files
    arches = load_arches(repos_file)
    assert native_arch in arches, (
        f"native_arch is unknown: {native_arch!r}; known: {arches}"
    )

    arch_plans = {}
    try:
        for f in plan_files:
            plan = get_arch_plan(file_path=f)
            plan_arch = plan["arch"]
            pkg_count = sum([0, *(len(l or []) for l in plan["levels"])])
            log(
                f"Loaded Build Plan for Architecture {plan_arch!r} from {f!r}"
                f" ({pkg_count} pkgs across {len(plan['levels'])} levels)",
                color="blue",
            )
            if plan_arch in arch_plans:
                raise Exception(f"Duplicate Architecture {plan_arch!r}")
            arch_plans[plan_arch] = plan
    except Exception as ex:
        log(
            f"ERROR: {ex}",
            err=True,
            color="red",
            bold=True,
        )
        raise click.Abort(str(ex)) from ex

    for arch in list(arch_plans.keys()):
        if not ((plan := arch_plans[arch]) and plan["levels"] and any(plan["levels"])):
            log(f"Skipping empty plan for Architecture {arch!r}")
            arch_plans.pop(arch)

    native_plan = arch_plans.pop(native_arch, None)
    ind = "  "
    log(
        f"\nGenerating build jobs for arches:\n"
        f"{ind}native: {native_arch if native_plan else None!r}\n"
        f"{ind}foreign: {sorted(arch_plans.keys())}\n",
        color="magenta",
    )
    jobs = []
    native_job: CiJob | None = None
    if native_plan:
        native_job = get_native_job(native_arch=native_arch)
        jobs.append(native_job)
    for arch, plan in arch_plans.items():
        assert plan["levels"]
        jobs.append(get_foreign_job(arch, native_job=native_job))
    stages: list[str] = []
    rendered = ""
    if jobs:
        collection_jobs = []
        for prefix in ("", "test_"):
            deps = [j["name"] for j in jobs]
            collection_jobs.append(
                CiJob(
                    name=f"{prefix}{COLLECTION_JOB_NAME}",
                    extends=f".{prefix}{COLLECTION_JOB_NAME}",
                    stage=STAGE_BUILD_COMBINE_RESULTS,
                    dependencies=deps,
                    needs=deps,
                    arch=native_arch,
                    variables=None,
                )
            )
        jobs.extend(collection_jobs)
        rendered += "\n".join(["", yaml_dump({"include": [INCLUDE_FILE]}), "", ""])
    else:
        log(
            "WARNING: No CI jobs generated!",
            color="yellow",
        )
        job = CiJob(
            name="noop",
            arch=native_arch,
            extends=None,
            dependencies=None,
            stage=STAGE_BUILD_NATIVE,
            needs=None,
            variables=None,
        )
        job["script"] = ["echo 'nothing to do! 🎉'"]  # type: ignore[typeddict-unknown-key]
        jobs.append(job)
    for job in jobs:
        rendered += render_build_job(job) + "\n\n"
        if (stage := job["stage"]) not in stages:
            stages.append(stage)
    if stages and include_stages:
        rendered = yaml.safe_dump({"stages": stages}) + "\n" + rendered
    if not no_print:
        click.echo("\n" + rendered)
    if not output_file:
        return
    output_file.write(rendered)
    log(
        f"Successfully wrote {len(rendered)} bytes to {output_file.name!r}",
        color="green",
        bold=True,
    )


if __name__ == "__main__":
    cli()
