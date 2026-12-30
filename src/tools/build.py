import io, os, re, shutil, subprocess, sys, time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from .style_service import Style
from .logger import Log, PrintBadge

# Resolve paths
ROOT_DIR: Path = Path(__file__).resolve().parent.parent.parent
SPEC_FILE: Path = ROOT_DIR / "pysidedeploy.spec"
INSTALLER_SCRIPT: Path = ROOT_DIR / "installer" / "installer.iss"
SAMPLE_MANIFEST: Path = ROOT_DIR / "installer" / "sample_mods.json"
SAMPLE_STAGE_DIR: Path = ROOT_DIR / "build_samples"


def resolve_iscc_path() -> Optional[Path]:
    """Locates Inno Setup Compiler from env, PATH, or standard Windows locations."""
    env_override: str = os.environ.get("ISCC_PATH", "").strip()
    if env_override and Path(env_override).is_file():
        return Path(env_override)

    which_iscc: Optional[str] = shutil.which("iscc")
    if which_iscc:
        return Path(which_iscc)

    candidates: tuple[Path, ...] = (
        Path(r"C:\Program Files (x86)\Inno Setup 7\ISCC.exe"),
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"F:\Program Files (x86)\Inno Setup 7\ISCC.exe"),
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def format_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.2f}s"
    minutes, rem_seconds = divmod(seconds, 60)
    hours, rem_minutes = divmod(int(minutes), 60)
    if hours > 0:
        return f"{hours}h {rem_minutes}m {rem_seconds:.2f}s"
    return f"{int(minutes)}m {rem_seconds:.2f}s"


@contextmanager
def track_step(
    label: str, timings: list[tuple[str, float]]
) -> Generator[None]:
    print(f"\n{Style.CYAN}{'=' * 48}")
    print(f"{Style.BOLD}{label}{Style.RESET}")
    print(f"{Style.CYAN}{'=' * 48}{Style.RESET}")

    start: float = time.perf_counter()
    try:
        yield
    finally:
        elapsed: float = time.perf_counter() - start
        timings.append((label, elapsed))
        print(f"{Style.DIM}⏱\t{label} finished in {format_duration(elapsed)}{Style.RESET}")


def print_summary(
    timings: list[tuple[str, float]], total_elapsed: float
) -> None:
    print(f"\n{Style.CYAN}{'=' * 48}")
    print(f"{Style.BOLD}📊 BUILD TIMING SUMMARY{Style.RESET}")
    print(f"{Style.CYAN}{'=' * 48}{Style.RESET}")
    
    for label, elapsed in timings:
        elapsed_dur: str = format_duration(elapsed)
        print(f"\t{label:<34} {Style.YELLOW}{elapsed_dur:>10}{Style.RESET}")
        
    print(f"{Style.DIM}{'-' * 48}{Style.RESET}")
    
    total_elapsed_dur: str = format_duration(total_elapsed)
    print(
        f"\t{Style.BOLD}{'Total Elapsed':<34} "
        f"{Style.GREEN}{total_elapsed_dur:>10}{Style.RESET}"
    )


def clean_build_artifacts() -> None:
    artifact_dirs: list[Path] = [
        ROOT_DIR / "build",
        ROOT_DIR / "build_samples",
        ROOT_DIR / "deployment",
    ]
    artifact_files: list[Path] = [
        ROOT_DIR / "PyToNingans.exe",
    ]

    removed_any: bool = False
    try:
        for directory in artifact_dirs:
            if not directory.exists(): continue
            shutil.rmtree(directory)
            PrintBadge.info()
            old_build_dir: Path = directory.relative_to(ROOT_DIR)
            print(f"Removed old build directory: {old_build_dir}")
            removed_any = True

        for file_path in artifact_files:
            if not file_path.is_file(): continue
            file_path.unlink()
            old_exec_path: Path = file_path.relative_to(ROOT_DIR)
            PrintBadge.info()
            print(f"Removed old executable: {old_exec_path}")
            removed_any = True
    except OSError as exc:
        Log.error(f"\nFailed to clean old build artifacts: {exc}")
        print(
            f"{Style.YELLOW}Close any running instances of "
            f"PyToNingans.exe and try again.{Style.RESET}"
        )
        sys.exit(1)

    if not removed_any:
        Log.info("No previous build artifacts to clean.")


def prepare_deploy_spec(mode: str, spec_path: Optional[Path] = None) -> None:
    """Updates `pysidedeploy.spec` paths, console mode, and optional cloud config."""
    target_spec: Path = spec_path or SPEC_FILE
    if not target_spec.is_file():
        Log.error(f"Spec file not found at {target_spec}.")
        sys.exit(1)

    content: str = target_spec.read_text(encoding="utf-8")

    # Normalize machine-specific paths so local and CI runners build cleanly
    exec_dir: str = str(ROOT_DIR / "build")
    icon_path: str = str(ROOT_DIR / "assets" / "icon.ico")
    python_path: str = str(Path(sys.executable))
    content = re.sub(
        r"^exec_directory\s*=.*$",
        lambda _: f"exec_directory = {exec_dir}",
        content,
        flags=re.MULTILINE,
    )
    content = re.sub(
        r"^icon\s*=.*$",
        lambda _: f"icon = {icon_path}",
        content,
        flags=re.MULTILINE,
    )
    content = re.sub(
        r"^python_path\s*=.*$",
        lambda _: f"python_path = {python_path}",
        content,
        flags=re.MULTILINE,
    )

    # Toggle console mode, non-interactive downloads, and optional cloud_config.json
    content = re.sub(
        r"\s*--windows-console-mode=(disable|force|attach|hide)", "", content
    )
    content = re.sub(
        r"\s*--assume-yes-for-downloads", "", content
    )
    content = re.sub(
        r"\s*--include-data-files=cloud_config\.json=cloud_config\.json", "", content
    )

    extra_tokens: list[str] = ["--assume-yes-for-downloads"]
    if (ROOT_DIR / "cloud_config.json").is_file():
        extra_tokens.append("--include-data-files=cloud_config.json=cloud_config.json")
    console_mode: str = "disable" if mode == "release" else "force"
    extra_tokens.append(f"--windows-console-mode={console_mode}")
    suffix_str: str = " ".join(extra_tokens)

    content = re.sub(
        r"^(extra_args\s*=.*)$",
        lambda m: f"{m.group(1)} {suffix_str}",
        content,
        flags=re.MULTILINE,
    )
    target_spec.write_text(content, encoding="utf-8")
    PrintBadge.info()
    print(f"Prepared deploy spec (--windows-console-mode={console_mode})")


def run_deploy(mode: str) -> None:
    prepare_deploy_spec(mode)
    result: subprocess.CompletedProcess[bytes] = subprocess.run(
        ["pyside6-deploy", "-c", "pysidedeploy.spec"], cwd=ROOT_DIR
    )

    if result.returncode != 0:
        Log.error(f"\npyside6-deploy failed for {mode} mode.")
        sys.exit(1)

    # Ensure cloud_config.json is present in the build distribution folder
    src_config: Path = ROOT_DIR / "cloud_config.json"
    dist_dir: Path = ROOT_DIR / "build" / "PyToNingans.dist"
    if src_config.is_file() and dist_dir.is_dir():
        dest_config: Path = dist_dir / "cloud_config.json"
        shutil.copy2(src_config, dest_config)
        PrintBadge.info()
        print(f"Copied {src_config.name} to {dest_config}")


def stage_installer_samples() -> None:
    """Stages optional sample modpacks declared in `installer/sample_mods.json`."""
    from .sample_mods import stage_sample_mods

    result = stage_sample_mods(SAMPLE_MANIFEST, SAMPLE_STAGE_DIR)
    if result.staged:
        PrintBadge.success()
        print(f"Staged {len(result.staged)} sample modpack(s): {', '.join(result.staged)}")
    elif not result.errors:
        Log.info("No sample modpacks configured in installer/sample_mods.json.")


def run_inno_setup(suffix: str) -> None:
    iscc_path: Optional[Path] = resolve_iscc_path()
    if iscc_path is None:
        Log.error("Inno Setup Compiler (ISCC.exe) not found.")
        print(
            f"{Style.YELLOW}Please add ISCC.exe to your system PATH or "
            f"set ISCC_PATH in your environment.{Style.RESET}"
        )
        sys.exit(1)

    # Extract version for a clean installer name
    content: str = INSTALLER_SCRIPT.read_text(encoding="utf-8")
    match: Optional[re.Match[str]] = re.search(
        r'^#define MyAppVersion\s+"([^"]+)"', content, re.MULTILINE
    )
    version: str = match.group(1) if match else "Unknown"

    # The /F flag forces Inno Setup to override the OutputBaseFilename
    output_name: str = f"PyToNingans-v{version}{suffix}-Win64-Installer"
    cmd: list[str] = [str(iscc_path), f"/F{output_name}"]

    sign_tool_cmd: str = os.environ.get("INNO_SIGN_TOOL", "").strip()
    no_sign: bool = os.environ.get("INNO_NO_SIGN", "").strip().lower() in (
        "1", "true", "yes"
    )
    if no_sign:
        cmd.append("/DNoSign")
        Log.warn("Building unsigned installer (INNO_NO_SIGN is enabled).")
    elif sign_tool_cmd:
        cmd.append(f"/Ssigntool={sign_tool_cmd}")

    cmd.append(str(INSTALLER_SCRIPT))

    PrintBadge.info()
    print("Running Inno Setup Compiler...")
    result: subprocess.CompletedProcess[bytes] = subprocess.run(cmd, cwd=ROOT_DIR)

    if result.returncode != 0:
        print("\n")
        Log.error("Inno Setup compilation failed.")
        sys.exit(1)
    
    PrintBadge.success()
    print(f"Installer created: {Style.BOLD}{output_name}.exe{Style.RESET}")


def main() -> None:
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if isinstance(sys.stderr, io.TextIOWrapper):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    args: list[str] = [arg.lower() for arg in sys.argv[1:]]
    clean: bool = "--clean" in args
    positional: list[str] = [arg for arg in args if arg != "--clean"]

    if len(positional) != 1 or positional[0] not in ["release", "debug", "both"]:
        print(
            f"{Style.YELLOW}Usage:{Style.RESET} "
            "uv run tools/build.py [release|debug|both] [--clean]"
        )
        sys.exit(1)

    target: str = positional[0]
    total_start: float = time.perf_counter()
    timings: list[tuple[str, float]] = []

    try:
        if clean:
            with track_step("🧹 CLEANING BUILD ARTIFACTS", timings):
                clean_build_artifacts()

        if target == "both":
            with track_step("🚀 BUILDING APP (RELEASE)", timings):
                run_deploy("release")
            with track_step("🎁 STAGING SAMPLE MODPACKS", timings):
                stage_installer_samples()
            with track_step("📦 PACKAGING INSTALLER (RELEASE)", timings):
                run_inno_setup("")

            with track_step("🚀 BUILDING APP (DEBUG)", timings):
                run_deploy("debug")
            with track_step("📦 PACKAGING INSTALLER (DEBUG)", timings):
                run_inno_setup("-with-console")
        else:
            with track_step(f"🚀 BUILDING APP ({target.upper()})", timings):
                run_deploy(target)
            with track_step("🎁 STAGING SAMPLE MODPACKS", timings):
                stage_installer_samples()
            suffix: str = "" if target == "release" else "-with-console"
            with track_step(f"📦 PACKAGING INSTALLER ({target.upper()})", timings):
                run_inno_setup(suffix)
    finally:
        if timings:
            print_summary(timings, time.perf_counter() - total_start)

    msg: str = "both versions" if target == "both" else f"{target} version"
    print("\n")
    Log.success(f"{Style.BOLD}Successfully built and packaged {msg}!")


if __name__ == "__main__":
    main()