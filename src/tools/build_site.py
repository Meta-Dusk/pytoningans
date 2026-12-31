"""
Builds the combined GitHub Pages artifact: showcase site at `/` and MkDocs at `/docs/`.
"""
from __future__ import annotations

import argparse, shutil, subprocess, sys
from pathlib import Path

ROOT_DIR: Path = Path(__file__).resolve().parent.parent.parent
WEBSITE_DIR: Path = ROOT_DIR / "website"


def build_combined_site(output_dir: Path) -> None:
    """Assembles `website/` + strict MkDocs output (`docs/`) into `output_dir`."""
    resolved_out: Path = output_dir.resolve()
    if resolved_out.exists():
        shutil.rmtree(resolved_out)
    resolved_out.mkdir(parents=True, exist_ok=True)

    if not WEBSITE_DIR.is_dir():
        raise FileNotFoundError(f"Website source directory not found: {WEBSITE_DIR}")

    shutil.copytree(WEBSITE_DIR, resolved_out, dirs_exist_ok=True)

    docs_out: Path = resolved_out / "docs"
    cmd: list[str] = [
        sys.executable,
        "-m",
        "mkdocs",
        "build",
        "--strict",
        "-d",
        str(docs_out),
    ]
    result = subprocess.run(cmd, cwd=str(ROOT_DIR), check=False)
    if result.returncode != 0:
        raise RuntimeError(f"mkdocs build --strict failed with code {result.returncode}.")

    (resolved_out / ".nojekyll").write_text("", encoding="utf-8")

    if not (resolved_out / "index.html").is_file():
        raise RuntimeError("Missing website index.html in combined site output.")
    if not (docs_out / "index.html").is_file():
        raise RuntimeError("Missing docs/index.html in combined site output.")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build combined PyToNingans showcase website and MkDocs documentation."
    )
    parser.add_argument(
        "--out",
        default="site",
        help="Output directory for the combined static site (default: site).",
    )
    args = parser.parse_args()
    out_path = Path(args.out)
    build_combined_site(out_path)
    print(f"Combined site built successfully at: {out_path.resolve()}")


if __name__ == "__main__":
    main()
