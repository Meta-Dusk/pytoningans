from __future__ import annotations

import json
from pathlib import Path
from pprint import pprint
from typing import Any, Optional
import urllib.error
import urllib.parse
import urllib.request

from ..models import parse_semver as _psv
from .base import CloudResult, SupabaseBase


class SupabaseStorageMixin(SupabaseBase):
    """Supabase Storage bucket operations and superseded archive cleanup."""

    def upload_package(self, zip_path: Path, filename: str) -> CloudResult[Optional[str]]:
        """
        Uploads a package zip archive to the 'mods' storage bucket and returns its public URL.
        """
        if not self.is_configured:
            print(
                "[upload_package] Upload status...\n"
                " ok=False\n"
                " msg=\"Cloud storage not configured.\"\n"
                " url=None"
            )
            return CloudResult(
                success=False, message="Cloud storage not configured.", data=None
            )

        if not zip_path.exists():
            print(
                "[upload_package] Upload status...\n"
                " ok=False\n"
                f" msg=\"Zip file does not exist: {zip_path}\"\n"
                " url=None"
            )
            return CloudResult(
                success=False,
                message=f"Zip file does not exist: {zip_path}",
                data=None,
            )

        print(f"Zip file created at: {zip_path}")

        clean_filename: str = urllib.parse.quote(filename.replace(" ", "_"), safe="/")
        endpoint: str = f"{self.base_url}/storage/v1/object/mods/{clean_filename}"

        headers: dict[str, str] = self._headers(requires_auth=True, is_upload=True)
        headers["Content-Type"] = "application/zip"
        headers["x-upsert"] = "true"

        data_bytes: bytes = zip_path.read_bytes()
        req = urllib.request.Request(endpoint, data=data_bytes, headers=headers, method="POST")

        try:
            with urllib.request.urlopen(req, timeout=30):
                public_url = f"{self.base_url}/storage/v1/object/public/mods/{clean_filename}"
                print(
                    "[upload_package] Upload status...\n"
                    " ok=True\n"
                    " msg=\"Uploaded package to cloud storage.\"\n"
                    f" url={public_url}"
                )
                return CloudResult(
                    success=True,
                    message="Uploaded package to cloud storage.",
                    data=public_url,
                )
        except urllib.error.HTTPError as e:
            err_text: str = self._decode_http_error(e)
            pprint(
                "[upload_package] Upload status...\n"
                " ok=False\n"
                f" msg=\"Storage upload failed (HTTP {e.code}): {err_text}\"\n"
                " url=None"
            )
            return CloudResult(
                success=False,
                message=f"Storage upload failed (HTTP {e.code}): {err_text}",
                data=None,
            )
        except Exception as e:
            print(
                "[upload_package] Upload status...\n"
                " ok=False\n"
                f" msg=\"Failed to upload package: {e}\"\n"
                " url=None"
            )
            return CloudResult(
                success=False, message=f"Failed to upload package: {e}", data=None
            )

    def download_package(self, download_url: str, destination_path: Path) -> tuple[bool, str]:
        """Downloads a zip package from a remote URL into destination_path."""
        headers: dict[str, str] = self._headers(requires_auth=False)
        req = urllib.request.Request(download_url, headers=headers, method="GET")

        try:
            destination_path.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(req, timeout=30) as resp, open(destination_path, "wb") as f:
                while chunk := resp.read(65536):
                    f.write(chunk)
            return True, f"Package downloaded ({destination_path.stat().st_size} bytes)."
        except Exception as e:
            if destination_path.exists():
                destination_path.unlink()
            return False, f"Failed to download package: {e}"

    def delete_package(self, filename: str) -> tuple[bool, str]:
        """Deletes a package zip archive from the 'mods' storage bucket."""
        if not self.is_configured:
            return False, "Cloud storage not configured."

        clean_filename: str = urllib.parse.quote(filename.replace(" ", "_"), safe="/")
        endpoint: str = f"{self.base_url}/storage/v1/object/mods/{clean_filename}"
        headers: dict[str, str] = self._headers(requires_auth=True, is_upload=True)

        req = urllib.request.Request(endpoint, headers=headers, method="DELETE")

        try:
            with urllib.request.urlopen(req, timeout=10):
                print(f"[delete_package] Successfully deleted '{filename}' from cloud storage.")
                return True, f"Deleted package '{filename}' from cloud storage."
        except urllib.error.HTTPError as e:
            err_text: str = self._decode_http_error(e)
            pprint(f"[delete_package] Failed to delete '{filename}' (HTTP {e.code}): {err_text}")
            return False, f"Storage delete failed (HTTP {e.code}): {err_text}"
        except Exception as e:
            print(f"[delete_package] Connection error deleting package '{filename}': {e}")
            return False, f"Failed to delete package: {e}"

    def list_bucket_files(
        self, prefix: str = "", limit: int = 1000
    ) -> CloudResult[list[dict[str, Any]]]:
        """Lists all object entries in the 'mods' Supabase Storage bucket."""
        if not self.is_configured:
            return CloudResult(
                success=False, message="Cloud storage not configured.", data=[]
            )

        endpoint: str = f"{self.base_url}/storage/v1/object/list/mods"
        headers: dict[str, str] = self._headers(requires_auth=True)
        all_items: list[dict[str, Any]] = []
        offset: int = 0

        try:
            while True:
                payload: bytes = json.dumps({
                    "prefix": prefix,
                    "limit": limit,
                    "offset": offset,
                    "sortBy": {"column": "name", "order": "asc"},
                }).encode("utf-8")
                req = urllib.request.Request(endpoint, data=payload, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=15) as resp:
                    raw: str = resp.read().decode("utf-8").strip()
                    batch: list[dict[str, Any]] = json.loads(raw) if raw else []
                if not isinstance(batch, list):
                    break
                all_items.extend(
                    entry for entry in batch
                    if isinstance(entry, dict) and entry.get("name") and entry.get("id") is not None
                )
                if len(batch) < limit:
                    break
                offset += limit
            return CloudResult(
                success=True,
                message=f"Listed {len(all_items)} files.",
                data=all_items,
            )
        except urllib.error.HTTPError as e:
            err_body: str = self._decode_http_error(e)
            return CloudResult(
                success=False,
                message=f"Storage list failed (HTTP {e.code}): {err_body}",
                data=[],
            )
        except Exception as e:
            return CloudResult(
                success=False,
                message=f"Failed to list storage bucket: {e}",
                data=[],
            )

    def _collect_db_package_filenames(self, mod_id: str) -> set[str]:
        found: set[str] = set()
        try:
            headers: dict[str, str] = self._headers(requires_auth=True)
            fetch_url: str = (
                f"{self.base_url}/rest/v1/mods?"
                f"id=eq.{urllib.parse.quote(mod_id)}&select=package_url,mod_releases(download_url)"
            )
            req = urllib.request.Request(fetch_url, headers=headers, method="GET")
            with urllib.request.urlopen(req, timeout=8) as resp:
                raw: str = resp.read().decode("utf-8").strip()
                rows: list[dict[str, Any]] = json.loads(raw) if raw else []
        except Exception:
            return found

        if not rows:
            return found
        row: dict[str, Any] = rows[0]
        if (fname := self._extract_storage_filename(row.get("package_url"))) is not None:
            found.add(fname)
        for rel in row.get("mod_releases") or []:
            if fname := self._extract_storage_filename(rel.get("download_url")):
                found.add(fname)
        return found

    def _collect_bucket_mod_zips(self, mod_id: str) -> set[str]:
        found: set[str] = set()
        try:
            list_res = self.list_bucket_files()
        except Exception:
            return found
        if not list_res.success:
            return found

        mod_prefix: str = f"{mod_id}_v"
        norm_prefix: str = f"{mod_id.replace(' ', '_')}_v"
        for entry in list_res.data:
            fname = str(entry.get("name", ""))
            matches_prefix = fname.startswith(mod_prefix) or fname.startswith(norm_prefix)
            if matches_prefix and fname.endswith(".zip"):
                found.add(fname)
        return found

    def cleanup_old_packages(
        self,
        mod_id: str,
        keep_filename: str,
        extra_urls: Optional[list[Optional[str]]] = None,
    ) -> tuple[int, list[str]]:
        """
        Deletes superseded zip archives for `mod_id` from the 'mods' bucket,
        keeping `keep_filename`.
        """
        if not self.is_configured:
            return 0, ["Cloud storage not configured."]

        keep_set: set[str] = {
            keep_filename,
            keep_filename.replace(" ", "_"),
            urllib.parse.unquote(keep_filename),
        }
        candidates: set[str] = set()

        for url in extra_urls or []:
            if (fname := self._extract_storage_filename(url)) is not None:
                candidates.add(fname)
        candidates.update(self._collect_db_package_filenames(mod_id))
        candidates.update(self._collect_bucket_mod_zips(mod_id))

        stale: list[str] = sorted(
            fname for fname in candidates
            if fname not in keep_set and fname.replace(" ", "_") not in keep_set
        )
        deleted_count: int = 0
        errors: list[str] = []
        for fname in stale:
            del_ok, del_msg = self.delete_package(fname)
            if del_ok:
                deleted_count += 1
            else:
                errors.append(del_msg)

        return deleted_count, errors

    def _collect_active_and_release_filenames(
        self, mod_rows: list[dict[str, Any]]
    ) -> tuple[set[str], set[str]]:
        active_filenames: set[str] = set()
        release_filenames: set[str] = set()

        for row in mod_rows:
            main_fname: Optional[str] = self._extract_storage_filename(row.get("package_url"))
            releases: list[dict[str, Any]] = row.get("mod_releases") or []
            if main_fname:
                active_filenames.add(main_fname)
                active_filenames.add(main_fname.replace(" ", "_"))
            elif releases:
                self._add_latest_release_filename(releases, active_filenames)

            for rel in releases:
                if rf := self._extract_storage_filename(rel.get("download_url")):
                    release_filenames.add(rf)

        return active_filenames, release_filenames

    def _add_latest_release_filename(
        self, releases: list[dict[str, Any]], active_filenames: set[str]
    ) -> None:
        best_rel = max(
            (r for r in releases if r.get("download_url")),
            key=lambda r: _psv(str(r.get("version") or "0.0.0")),
            default=None,
        )
        if best_rel is None:
            return
        best_fname = self._extract_storage_filename(best_rel.get("download_url"))
        if not best_fname:
            return
        active_filenames.add(best_fname)
        active_filenames.add(best_fname.replace(" ", "_"))

    def _index_bucket_zips(self) -> tuple[dict[str, int], set[str]]:
        size_map: dict[str, int] = {}
        bucket_zips: set[str] = set()
        list_res = self.list_bucket_files()
        if not list_res.success:
            return size_map, bucket_zips

        for entry in list_res.data:
            fname: str = str(entry.get("name", ""))
            meta: dict[str, Any] = entry.get("metadata") or {}
            raw_size = meta.get("size", 0)
            try:
                size_map[fname] = int(raw_size or 0)
            except (TypeError, ValueError):
                size_map[fname] = 0
            if fname.endswith(".zip"):
                bucket_zips.add(fname)
        return size_map, bucket_zips

    @staticmethod
    def _format_purge_summary(
        deleted: int, failed: int, kept: int, freed_bytes: int
    ) -> str:
        if deleted == 0 and failed == 0:
            return f"Supabase Storage is already clean ({kept} active package(s) kept)."

        size_note: str = ""
        if freed_bytes >= 1024 * 1024:
            size_note = f" ({freed_bytes / (1024 * 1024):.2f} MB freed)"
        elif freed_bytes > 0:
            size_note = f" ({freed_bytes / 1024:.1f} KB freed)"
        summary: str = (
            f"Purged {deleted} old archive(s){size_note}; kept {kept} active package(s)."
        )
        if failed > 0:
            summary += f" ({failed} deletion(s) failed.)"
        return summary

    def purge_all_old_packages(self) -> CloudResult[dict[str, int]]:
        """
        Admin-only cleanup: deletes all superseded or orphaned `.zip` archives
        from the 'mods' storage bucket while keeping the latest version of every mod.
        """
        if not self.is_configured:
            return CloudResult(
                success=False, message="Supabase cloud is not configured.", data={}
            )

        if not self._client().is_admin():
            return CloudResult(
                success=False,
                message="Access denied: Admin privileges are required to purge cloud storage.",
                data={},
            )

        headers: dict[str, str] = self._headers(requires_auth=True)
        endpoint: str = (
            f"{self.base_url}/rest/v1/mods"
            "?select=id,version,package_url,mod_releases(version,download_url)"
        )
        req = urllib.request.Request(endpoint, headers=headers, method="GET")

        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw: str = resp.read().decode("utf-8").strip()
                mod_rows: list[dict[str, Any]] = json.loads(raw) if raw else []
        except urllib.error.HTTPError as e:
            err_body: str = self._decode_http_error(e)
            return CloudResult(
                success=False,
                message=f"Failed to fetch mods metadata (HTTP {e.code}): {err_body}",
                data={},
            )
        except Exception as e:
            return CloudResult(
                success=False, message=f"Failed to fetch mods metadata: {e}", data={}
            )

        active_filenames, release_filenames = self._collect_active_and_release_filenames(mod_rows)
        size_map, bucket_zips = self._index_bucket_zips()

        stale: list[str] = sorted(
            fname for fname in (release_filenames | bucket_zips)
            if fname not in active_filenames and fname.replace(" ", "_") not in active_filenames
        )

        deleted: int = 0
        failed: int = 0
        freed_bytes: int = 0
        for fname in stale:
            del_ok, _ = self.delete_package(fname)
            if del_ok:
                deleted += 1
                freed_bytes += size_map.get(fname, 0)
            else:
                failed += 1

        kept: int = len({f.replace(" ", "_") for f in active_filenames})
        summary: str = self._format_purge_summary(deleted, failed, kept, freed_bytes)

        return CloudResult(
            success=True,
            message=summary,
            data={
                "deleted": deleted,
                "failed": failed,
                "kept": kept,
                "freed_bytes": freed_bytes,
            },
        )
